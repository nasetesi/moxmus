"""2.1: library sharing between MOXMUS servers (federation).

Pairing uses a one-time share code (or link). After that, every server-to-server
call is an Ed25519-signed HTTP request using this server's identity key
(data/secrets/server_ed25519). Tokens and share codes are stored hashed.
Public docs use 192.0.2.10; this module never logs secrets or raw codes.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Optional
from urllib.parse import urlparse

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse, StreamingResponse

from . import auth, config, db, keys, netutil, push, settings, subtracks, useractivity
from .version import __version__

log = logging.getLogger("media-server")

ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CODE_LEN = 12
CODE_TTL = 48 * 3600
SKEW_S = 5 * 60
NONCE_TTL = 10 * 60
TICKET_TTL = 6 * 3600
SYNC_EVERY = 6 * 3600
START_LIMIT, START_WINDOW = 8, 10 * 60
PAIR_LIMIT, PAIR_WINDOW = 20, 10 * 60
HELLO_LIMIT, HELLO_WINDOW = 30, 10 * 60           # 2.7: GET /api/fed/hello per client address
BAD_LIMIT, BAD_WINDOW = 8, 15 * 60                # wrong codes per address, then blocked for the window
GLOBAL_BAD_LIMIT, GLOBAL_BAD_WINDOW, GLOBAL_PAUSE = 100, 3600, 15 * 60
PROTO = 2                                         # 2.7: signed pair reply, server-id check, stateless tickets
_pause_until = 0.0

_hits: dict = {}
_nonces: dict = {}
_nonce_lock = threading.Lock()
_tickets: dict = {}
_ticket_lock = threading.Lock()
_stop = False


def _hash(kind, val) -> str:
    return hashlib.sha256(("ms-fed:%s:%s" % (kind, val or "")).encode()).hexdigest()


def code_hash(code, v=2) -> str:
    """v1 = plain sha256 (2.1 to 2.6 codes). v2 = HMAC-SHA256 keyed from the server key, so a copied database alone
    cannot be used to brute-force a code that is still unused."""
    c = normalize_code(code)
    if v == 1:
        return _hash("code", c)
    try:
        key = keys.derive_key("share-code/v2")
    except Exception:
        return _hash("code", c)
    return hmac.new(key, ("code:" + c).encode(), hashlib.sha256).hexdigest()


def reply_message(body_sha256: str, nonce: str) -> bytes:
    return ("movinite-pair-reply\n%s\n%s" % (body_sha256, nonce)).encode()


def verify_reply(pub_b64: str, body_sha256: str, nonce: str, sig_b64: str) -> bool:
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        Ed25519PublicKey.from_public_bytes(base64.b64decode(pub_b64)).verify(base64.b64decode(sig_b64),
                                                                           reply_message(body_sha256, nonce))
        return True
    except Exception:
        return False


def normalize_code(code: str) -> str:
    return (code or "").strip().upper().replace(" ", "").replace("-", "")


def display_code(code: str) -> str:
    c = normalize_code(code)
    if len(c) == 12:
        return "%s-%s-%s" % (c[0:4], c[4:8], c[8:12])
    return c


def new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))


def server_name() -> str:
    n = (settings.get("server_name") or "").strip()
    if n:
        return n[:80]
    try:
        return (os.uname().nodename or "MOXMUS")[:80]
    except Exception:
        return "MOXMUS"


def pubkey_b64() -> str:
    return base64.b64encode(keys.public_bytes()).decode()


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def unb64url(s: str) -> bytes:
    pad = "=" * ((4 - len(s) % 4) % 4)
    return base64.urlsafe_b64decode((s or "") + pad)


def _allowed(bucket, ip, limit, window) -> bool:
    now = time.time()
    key = "%s:%s" % (bucket, ip or "?")
    lst = [t for t in _hits.get(key, []) if now - t < window]
    if len(lst) >= limit:
        _hits[key] = lst
        return False
    lst.append(now)
    _hits[key] = lst
    if len(_hits) > 4000:
        for k in [k for k, v in list(_hits.items()) if not v or now - v[-1] > window]:
            _hits.pop(k, None)
    return True


def _peek(bucket, ip, window) -> int:
    now = time.time()
    return len([t for t in _hits.get("%s:%s" % (bucket, ip or "?"), []) if now - t < window])


def _note_bad(ip, bucket="hellobad"):
    """A wrong code from this address. Too many of them anywhere pauses every redemption for 15 minutes."""
    global _pause_until
    now = time.time()
    for bk, key, win in ((bucket, ip, BAD_WINDOW), ("badall", "all", GLOBAL_BAD_WINDOW)):
        k = "%s:%s" % (bk, key or "?")
        lst = [t for t in _hits.get(k, []) if now - t < win]
        lst.append(now)
        _hits[k] = lst
    if bucket == "pairbad":                         # the same address counts once in each place
        k = "hellobad:%s" % (ip or "?")
        _hits[k] = [t for t in _hits.get(k, []) if now - t < BAD_WINDOW] + [now]
    if _peek("badall", "all", GLOBAL_BAD_WINDOW) >= GLOBAL_BAD_LIMIT:
        _pause_until = now + GLOBAL_PAUSE


def _check_pause():
    if time.time() < _pause_until:
        raise HTTPException(429, "Share codes are paused for a few minutes after too many wrong tries")


def reset_limits():
    """Test helper."""
    global _pause_until
    _hits.clear()
    _pause_until = 0.0


# ---- URL policy -------------------------------------------------------------
def is_lan_host(host: str) -> bool:
    host = (host or "").split("%")[0]
    if not host or host in ("localhost", "127.0.0.1", "::1"):
        return True
    try:
        ip = ipaddress.ip_address(host)
        return bool(ip.is_private or ip.is_loopback or ip.is_link_local)
    except ValueError:
        return False


def check_peer_url(url: str, typed_by_admin: bool = False) -> str:
    """Return a cleaned URL or raise. HTTPS is required except for LAN addresses an admin types."""
    u = (url or "").strip().rstrip("/")
    if not u:
        raise HTTPException(400, "Enter the other server's address")
    p = urlparse(u)
    if p.scheme not in ("http", "https") or not p.netloc:
        raise HTTPException(400, "Enter a full URL, for example https://media.example.com")
    host = (p.hostname or "")
    if p.scheme == "http" and not is_lan_host(host):
        if not typed_by_admin:
            raise HTTPException(400, "Public server addresses must use HTTPS")
        raise HTTPException(400, "Public server addresses must use HTTPS (plain HTTP is only for a LAN address)")
    return u


# ---- signed HTTP ------------------------------------------------------------
def canonical(method, path, query, date, body, nonce) -> bytes:
    digest = hashlib.sha256(body or b"").hexdigest()
    q = query or ""
    if q.startswith("?"):
        q = q[1:]
    return ("\n".join([method.upper(), path, q, date, digest, nonce])).encode()


def sign_headers(method, path, query="", body=b"", extra=None) -> dict:
    if not keys.ensure():
        raise HTTPException(503, "This server's identity key is not available")
    date = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    nonce = secrets.token_hex(16)
    sig = base64.b64encode(keys.sign(canonical(method, path, query, date, body or b"", nonce))).decode()
    h = {
        "X-Movinite-Server": keys.server_id(),
        "X-Movinite-Key": pubkey_b64(),
        "X-Movinite-Date": date,
        "X-Movinite-Nonce": nonce,
        "X-Movinite-Signature": sig,
        "User-Agent": "Movinite/%s" % __version__,
        "Accept": "application/json",
    }
    if extra:
        h.update(extra)
    return h


def _parse_date(s: str) -> int:
    s = (s or "").strip()
    try:
        return int(time.mktime(time.strptime(s, "%Y-%m-%dT%H:%M:%SZ")) - time.timezone)
    except Exception:
        raise HTTPException(401, "Bad date")


def _remember_nonce(nonce: str):
    now = time.time()
    with _nonce_lock:
        if nonce in _nonces and now - _nonces[nonce] < NONCE_TTL:
            raise HTTPException(401, "Replay")
        _nonces[nonce] = now
        if len(_nonces) > 8000:
            cut = now - NONCE_TTL
            for k, t in list(_nonces.items()):
                if t < cut:
                    _nonces.pop(k, None)


def verify_signed(request: Request, body: bytes, require_peer: bool = True, allow_key: Optional[str] = None):
    """Verify an incoming signed request. Returns (peer_row_or_None, server_id, pubkey_b64)."""
    hid = request.headers.get("x-movinite-server") or ""
    hkey = request.headers.get("x-movinite-key") or allow_key or ""
    date = request.headers.get("x-movinite-date") or ""
    nonce = request.headers.get("x-movinite-nonce") or ""
    sig = request.headers.get("x-movinite-signature") or ""
    if not (hid and date and nonce and sig):
        raise HTTPException(401, "Missing signature headers")
    ts = _parse_date(date)
    if abs(int(time.time()) - ts) > SKEW_S:
        raise HTTPException(401, "Clock skew too large")
    if len(nonce) < 8 or len(nonce) > 80:
        raise HTTPException(401, "Bad nonce")
    _remember_nonce(nonce)
    peer = db.row("SELECT * FROM peers WHERE server_id=?", (hid,))
    pub = None
    if peer and peer.get("pubkey"):
        pub = peer["pubkey"]
    elif hkey:
        pub = hkey
    if not pub:
        raise HTTPException(401, "Unknown peer")
    if require_peer:
        if not peer or peer["status"] != "active":
            raise HTTPException(403, {"message": "Peer is not active", "code": "peer_revoked"})
    try:
        raw_pub = base64.b64decode(pub)
        raw_sig = base64.b64decode(sig)
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        path = request.url.path
        query = request.url.query or ""
        Ed25519PublicKey.from_public_bytes(raw_pub).verify(
            raw_sig, canonical(request.method, path, query, date, body or b"", nonce))
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(401, "Bad signature")
    if hid != _server_id_from_pub(pub):
        # The stated server id must match the key, so a stolen id cannot ride on another key.
        if hid != (peer["server_id"] if peer else _server_id_from_pub(pub)):
            raise HTTPException(401, "Server id does not match the key")
    return peer, hid, pub


def _server_id_from_pub(pub_b64: str) -> str:
    raw = base64.b64decode(pub_b64)
    return base64.b32encode(hashlib.sha256(raw).digest()).decode().rstrip("=")[:20]


class FedError(HTTPException):
    """An error answer from another MOXMUS server. .code is its machine-readable reason, if it sent one."""

    def __init__(self, status_code, detail, code=None):
        super().__init__(status_code, detail)
        self.code = code


def call(url_base, method, path, query="", obj=None, timeout=20, extra_headers=None, meta=None):
    """Signed HTTP call to another MOXMUS server. Returns (status, parsed json or bytes, headers)."""
    body = b""
    if obj is not None:
        body = json.dumps(obj).encode()
    base = (url_base or "").rstrip("/")
    q = ("?" + query) if query else ""
    url = base + path + q
    headers = sign_headers(method, path, query, body, extra_headers)
    if meta is not None:
        meta["nonce"] = headers["X-Movinite-Nonce"]
        meta["body_sha256"] = hashlib.sha256(body or b"").hexdigest()
    if body:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body or None, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            ctype = resp.headers.get("Content-Type") or ""
            out = json.loads(data.decode()) if "json" in ctype or (data[:1] in (b"{", b"[")) else data
            return resp.status, out, dict(resp.headers)
    except urllib.error.HTTPError as e:
        data = e.read()
        code = None
        try:
            j = json.loads(data.decode())
            d = j.get("detail")
            if isinstance(d, dict):
                msg, code = d.get("message") or str(d)[:300], d.get("code")
            else:
                msg, code = d or data.decode()[:300], j.get("code")
        except Exception:
            msg = (data or b"").decode("utf-8", "replace")[:300] or e.reason
        raise FedError(e.code, msg, code)
    except urllib.error.URLError as e:
        raise FedError(502, "Could not reach the other server (%s)" % (getattr(e, "reason", e) or "network"), "unreachable")


# ---- hello / identity -------------------------------------------------------
def hello_public(code: str = "", ip: str = None) -> dict:
    _check_pause()
    if ip is not None and not _allowed("hello", ip, HELLO_LIMIT, HELLO_WINDOW):
        raise HTTPException(429, "Too many requests; wait a few minutes")
    out = {
        "name": server_name(),
        "server_id": keys.server_id() if keys.ensure() else None,
        "fingerprint": keys.fingerprint() if keys.ensure() else None,
        "version": __version__,
        "pubkey": pubkey_b64() if keys.ensure() else None,
        "proto": PROTO,
    }
    c = normalize_code(code)
    if c:
        if ip is not None and _peek("hellobad", ip, BAD_WINDOW) >= BAD_LIMIT:
            raise HTTPException(429, "Too many wrong codes; wait 15 minutes")
        row = _find_code(c)
        if not row:
            _note_bad(ip)
            raise HTTPException(404, "That share code is not valid or has expired")
        out["offered"] = _offered_from_code(row)
        out["label"] = row.get("label")
        out["expires_at"] = row["expires_at"]
        out["shared_by"] = row.get("shared_by")
        out["perms"] = row.get("perms")
        try:
            out["limits"] = json.loads(row.get("limits") or "{}")
        except Exception:
            out["limits"] = {}
    return out


def _find_code(code: str):
    now = int(time.time())
    c = normalize_code(code)
    row = db.row("SELECT * FROM share_codes WHERE code_hash IN (?,?) AND revoked_at IS NULL AND used_at IS NULL AND expires_at>?",
                 (code_hash(c, 2), code_hash(c, 1), now))
    return row


def _offered_from_code(row) -> list:
    try:
        ids = json.loads(row["libraries"] or "[]")
    except Exception:
        ids = []
    out = []
    for i in ids:
        lib = db.row("SELECT id, name, kind FROM libraries WHERE id=?", (int(i),))
        if not lib:
            continue
        n = db.row("SELECT COUNT(*) n FROM items WHERE library_id=?", (lib["id"],))["n"]
        out.append({"id": lib["id"], "name": lib["name"], "kind": lib["kind"], "item_count": n})
    return out


# ---- admin: create / list share codes ---------------------------------------
def sharer_name(admin) -> str:
    """How the sharer is named to the other hoster: the Google profile name if there is one, else the username."""
    try:
        g = db.row("SELECT display_name FROM gmail_accounts WHERE user_id=?", (admin["id"],))
        if g and g.get("display_name"):
            return g["display_name"][:80]
    except Exception:
        pass
    return (admin.get("username") or "An admin")[:80]


def create_share_code(admin, body: dict, base_url: str = "", invite_id=None, email=None) -> dict:
    if not keys.ensure():
        raise HTTPException(503, "This server's identity key is not available")
    libs = body.get("libraries") or body.get("library_ids") or []
    if not isinstance(libs, list) or not libs or not all(str(x).isdigit() or isinstance(x, int) for x in libs):
        raise HTTPException(400, "Pick one or more libraries to share")
    # 2.7.1: only this server's own libraries can be shared on (a library shared WITH this server has a negative id)
    ids = [int(x) for x in libs if int(x) > 0]
    if not ids:
        raise HTTPException(400, "Pick one or more of this server's own libraries to share")
    for i in ids:
        if not db.row("SELECT id FROM libraries WHERE id=?", (i,)):
            raise HTTPException(400, "Unknown library %s" % i)
        if db.row("SELECT id FROM libraries WHERE id=? AND kind='photos'", (i,)):
            raise HTTPException(400, "Photo libraries can't be shared with another server")   # 2.11
    perms = (body.get("perms") or body.get("permission") or "stream").strip().lower()
    if perms not in ("stream", "download", "stream+download"):
        perms = "stream" if perms != "download" else "download"
    if perms == "stream+download":
        perms = "download"
    def _int(v, d, lo, hi):
        try:
            return max(lo, min(int(v), hi))
        except (TypeError, ValueError):
            return d
    limits = {
        "max_quality": (str(body.get("max_quality") or "1080p").lower() if str(body.get("max_quality") or "1080p").lower() in QUALITIES else "1080p"),
        "max_streams": _int(body.get("max_streams"), 2, 1, 20),
        "max_streams_per_user": _int(body.get("max_streams_per_user"), 1, 1, 10),
        "max_mbps": _int(body.get("max_mbps"), 20, 1, 1000),
        "allow_transcode": 0 if body.get("allow_transcode") in (0, False, "0") else 1,
        "can_download": 1 if perms == "download" else 0,
    }
    ttl = int(body.get("ttl") or CODE_TTL)
    ttl = max(3600, min(ttl, 30 * 86400))
    now = int(time.time())
    raw = new_code()
    shared_by = sharer_name(admin)
    with db.tx() as c:
        c.execute("INSERT INTO share_codes(code_hash, libraries, perms, limits, label, created_by, created_at, expires_at, "
                  "invite_id, email, hash_v, shared_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                  (code_hash(raw, 2), json.dumps(ids), perms, json.dumps(limits),
                   (body.get("label") or "").strip()[:80] or None, admin["id"], now, now + ttl,
                   invite_id, (email or None), 2, shared_by))
        cid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    useractivity.record("share_code", user=admin, actor=admin.get("username"),
                        detail={"event": "created", "email": email, "libraries": len(ids)})
    code = display_code(raw)
    origin = (base_url or "").rstrip("/")
    link = "%s/#/share/%s" % (origin, raw) if origin else "#/share/%s" % raw
    return {
        "id": cid, "code": code, "link": link,
        "fingerprint": keys.fingerprint(), "name": server_name(), "shared_by": shared_by,
        "expires_at": now + ttl, "libraries": _offered_from_code({"libraries": json.dumps(ids), **{"expires_at": now + ttl}}),
        "perms": perms, "limits": limits,
    }


def list_codes():
    now = int(time.time())
    rows = db.rows("SELECT * FROM share_codes ORDER BY created_at DESC LIMIT 50")
    out = []
    for r in rows:
        st = "revoked" if r.get("revoked_at") else ("used" if r.get("used_at") else ("expired" if r["expires_at"] <= now else "pending"))
        out.append({
            "id": r["id"], "status": st, "label": r.get("label"), "perms": r["perms"],
            "libraries": _offered_from_code(r), "created_at": r["created_at"], "expires_at": r["expires_at"],
            "used_at": r.get("used_at"), "used_by_peer": r.get("used_by_peer"),
            "email": r.get("email"), "invite_id": r.get("invite_id"),
        })
    return out


def revoke_code(code_id: int, admin):
    with db.tx() as c:
        row = c.execute("SELECT * FROM share_codes WHERE id=?", (code_id,)).fetchone()
        if not row:
            raise HTTPException(404, "No such share code")
        c.execute("UPDATE share_codes SET revoked_at=? WHERE id=?", (int(time.time()), code_id))
    useractivity.record("share_code", user=admin, detail="revoked a share link")
    return {"ok": True}


# ---- pairing ----------------------------------------------------------------
def pair_incoming(request: Request, body: dict):
    """A: B is redeeming a share code."""
    raw = request.state._fed_body if hasattr(request.state, "_fed_body") else json.dumps(body).encode()
    if not isinstance(raw, (bytes, bytearray)):
        raw = json.dumps(body).encode()
    ip = netutil.client_ip(request)
    _check_pause()
    if not _allowed("pair", ip, PAIR_LIMIT, PAIR_WINDOW):
        raise HTTPException(429, "Too many pairing attempts; wait a few minutes")
    if _peek("pairbad", ip, BAD_WINDOW) >= BAD_LIMIT:
        raise HTTPException(429, "Too many wrong codes; wait 15 minutes")
    peer, hid, pub = verify_signed(request, raw, require_peer=False, allow_key=body.get("pubkey"))
    code = normalize_code(body.get("code") or "")
    row = _find_code(code)
    if not row:
        _note_bad(ip, "pairbad")
        raise HTTPException(404, "That share code is not valid or has expired")
    name = (body.get("name") or "").strip()[:80] or "Shared server"
    url = (body.get("url") or "").strip()
    if url:
        try:
            url = check_peer_url(url, typed_by_admin=is_lan_host(urlparse(url).hostname or ""))
        except HTTPException:
            url = url.rstrip("/")
    expose = 0 if body.get("expose_names") in (0, False, "0", "false") else 1
    now = int(time.time())
    libs = json.loads(row["libraries"] or "[]")
    limits = json.loads(row["limits"] or "{}")
    can_dl = 1 if (row["perms"] == "download" or limits.get("can_download")) else 0
    with db.tx() as c:
        # claim the code first and atomically: two simultaneous redeems cannot both win
        n = c.execute("UPDATE share_codes SET used_at=? WHERE id=? AND used_at IS NULL AND revoked_at IS NULL AND expires_at>?",
                      (now, row["id"], now)).rowcount
        if not n:
            raise HTTPException(404, "That share code is not valid or has expired")
        existing = c.execute("SELECT * FROM peers WHERE server_id=?", (hid,)).fetchone()
        if existing:
            pid = existing["id"]
            if existing["direction"] in ("incoming", "both"):
                direction = "both"
            elif existing["direction"] == "outgoing":
                direction = "outgoing"
            else:
                direction = existing["direction"] or "outgoing"
            c.execute("UPDATE peers SET name=?, url=COALESCE(NULLIF(?,''), url), pubkey=?, direction=?, status='active', "
                      "last_seen=?, last_error=NULL, expose_names=? WHERE id=?",
                      (name, url, pub, direction, now, expose, pid))
        else:
            c.execute("INSERT INTO peers(server_id, name, url, pubkey, direction, status, created_at, last_seen, expose_names) "
                      "VALUES(?,?,?,?, 'outgoing','active',?,?,?)",
                      (hid, name, url or None, pub, now, now, expose))
            pid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        c.execute("DELETE FROM peer_grants WHERE peer_id=?", (pid,))
        for lid in libs:
            c.execute("INSERT INTO peer_grants(peer_id, library_id, can_stream, can_download, max_quality, max_streams, "
                      "max_mbps, allow_transcode, max_streams_per_user) VALUES(?,?,1,?,?,?,?,?,?)",
                      (pid, int(lid), can_dl, limits.get("max_quality") or "1080p",
                       int(limits.get("max_streams") or 2), int(limits.get("max_mbps") or 20),
                       int(limits.get("allow_transcode") if limits.get("allow_transcode") is not None else 1),
                       int(limits.get("max_streams_per_user") or 1)))
        c.execute("UPDATE share_codes SET used_by_peer=? WHERE id=?", (pid, row["id"]))
        if row.get("invite_id"):
            c.execute("UPDATE invites SET accepted_at=?, accepted_via='server', accepted_peer_id=? "
                      "WHERE id=? AND accepted_at IS NULL", (now, pid, row["invite_id"]))
    offered = _offered_from_code(row)
    useractivity.record("share_pair", ip=ip, actor=name,
                        detail={"event": "connected", "peer": name, "fingerprint": _fp(hid), "from_ip": ip,
                                "email": row.get("email"), "libraries": [l["name"] for l in offered],
                                "shows_names": bool(expose)})
    nonce = request.headers.get("x-movinite-nonce") or ""
    reply_sig = base64.b64encode(keys.sign(reply_message(hashlib.sha256(raw).hexdigest(), nonce))).decode()
    return {
        "ok": True,
        "name": server_name(),
        "shared_by": row.get("shared_by"),
        "server_id": keys.server_id(),
        "fingerprint": keys.fingerprint(),
        "pubkey": pubkey_b64(),
        "libraries": offered,
        "peer_id": pid,
        "proto": PROTO,
        "sig": reply_sig,
    }


def _parse_share_link(link: str):
    """(url, code, fp) from https://host/#/share/CODE?fp=MOVI-... (or ?c=, or /share/CODE)."""
    p = urlparse((link or "").strip())
    url = "%s://%s" % (p.scheme, p.netloc) if p.scheme and p.netloc else ""
    code, fp = "", ""
    frag = p.fragment or ""
    if "/share/" in frag:
        tail = frag.split("/share/")[-1]
        code = normalize_code(tail.split("?")[0].split("&")[0])
        if "?" in tail:
            qs = urllib.parse.parse_qs(tail.split("?", 1)[1])
            fp = (qs.get("fp") or [""])[0]
    qs = urllib.parse.parse_qs(p.query)
    if qs.get("c"):
        code = normalize_code(qs["c"][0])
    if qs.get("fp"):
        fp = qs["fp"][0]
    if "/share/" in (p.path or ""):
        code = normalize_code((p.path or "").split("/share/")[-1])
    return url, code, fp


def check_link_url(url: str) -> str:
    """A server address that came from a link or an email (not typed by the admin): HTTPS, the normal port,
    and a name that resolves only to public addresses, so a crafted link cannot point this server at its own LAN."""
    u = check_peer_url(url)
    p = urlparse(u)
    if p.scheme != "https":
        raise HTTPException(400, "A server address from a link must use HTTPS. Type the address in by hand to use a LAN address.")
    if p.port not in (None, 443):
        raise HTTPException(400, "A server address from a link must use the normal HTTPS port. Type it in by hand to use another port.")
    host = p.hostname or ""
    try:
        addrs = [ipaddress.ip_address(host)]
    except ValueError:
        try:
            addrs = [ipaddress.ip_address(ai[4][0].split("%")[0]) for ai in socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)]
        except OSError:
            raise HTTPException(502, "Could not find that server's address")
    if not addrs or not all(a.is_global for a in addrs):
        raise HTTPException(400, "That address points inside a private network. Type it in by hand if you meant that.")
    return u


def _http_hello(url: str, code: str = "") -> dict:
    req = urllib.request.Request(url.rstrip("/") + "/api/fed/hello" + (("?c=" + urllib.parse.quote(code)) if code else ""),
                                 headers={"Accept": "application/json", "User-Agent": "Movinite/%s" % __version__})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads((e.read() or b"{}").decode()).get("detail")
        except Exception:
            msg = None
        raise HTTPException(e.code, (msg if isinstance(msg, str) else None) or "The other server refused the code")
    except Exception:
        raise HTTPException(502, "Could not reach the other server")


def accept_share(admin, body: dict):
    """B: paste a link or URL + code, then accept. Creates an incoming peer and syncs the catalog."""
    if not keys.ensure():
        raise HTTPException(503, "This server's identity key is not available")
    url = (body.get("url") or "").strip()
    code = normalize_code(body.get("code") or "")
    link = (body.get("link") or "").strip()
    expect_fp = (body.get("expect_fp") or "").strip().upper()
    source = (body.get("source") or "").strip().lower()
    if link:
        # 2.7.3: parse the link even when the page also sends the address (the Accept click sends both; 2.7.2 and before
        # skipped the link then, had no code, and answered "Paste the share link ...")
        purl, lcode, lfp = _parse_share_link(link)
        url = url or purl
        code = code or lcode
        expect_fp = expect_fp or lfp.upper()
        source = source or "link"
    if not url or not code:
        raise HTTPException(400, "Paste the share link, or the other server's address and the code")
    url = check_link_url(url) if source == "link" else check_peer_url(url, typed_by_admin=True)
    info = _http_hello(url, code)
    pub = info.get("pubkey") or ""
    if pub:
        try:
            if info.get("server_id") != _server_id_from_pub(pub):
                raise HTTPException(502, "That server's identity does not match its key. Do not continue.")
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(502, "That server sent an identity this server cannot read")
    fp_ok = None
    if expect_fp:
        fp_ok = (info.get("fingerprint") or "").upper() == expect_fp
    known = db.row("SELECT id, name, pubkey FROM peers WHERE server_id=?", (info.get("server_id"),)) if info.get("server_id") else None
    if known and pub and known["pubkey"] != pub:
        raise HTTPException(409, "This server was added before with a different identity. Remove it first if that is expected.")
    if not body.get("confirm"):
        return {"preview": True, "hello": info, "url": url, "code": display_code(code), "fingerprint_match": fp_ok,
                "expect_fp": expect_fp or None, "known": bool(known)}
    if fp_ok is False:
        raise HTTPException(400, "The fingerprint does not match the one in the invite (%s). Do not continue." % expect_fp)
    my_url = (body.get("my_url") or "").strip()
    expose = 0 if body.get("expose_names") in (0, False, "0", "false") else 1
    payload = {"code": code, "name": server_name(), "url": my_url, "pubkey": pubkey_b64(), "expose_names": expose,
               "proto": PROTO}
    log.info("accept: pairing with %s", url)
    meta = {}
    status, data, _h = call(url, "POST", "/api/fed/pair", obj=payload, timeout=20, meta=meta)
    log.info("accept: pair returned %s", status)
    if not isinstance(data, dict) or not data.get("ok"):
        raise HTTPException(status, "Pairing failed")
    pub = data.get("pubkey")
    sid = data.get("server_id") or (_server_id_from_pub(pub) if pub else None)
    if not sid or not pub:
        raise HTTPException(502, "The other server did not return its identity")
    try:
        if sid != _server_id_from_pub(pub):
            raise HTTPException(502, "That server's identity does not match its key. Do not continue.")
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, "The other server returned an identity this server cannot read")
    older = False
    if int(data.get("proto") or 1) >= 2:
        if not verify_reply(pub, meta.get("body_sha256", ""), meta.get("nonce", ""), data.get("sig") or ""):
            raise HTTPException(502, "The other server's reply was not signed by its key. Do not continue.")
    else:
        older = True        # a 2.1 to 2.6 server: replies are not signed; the HTTPS address is all we have
    now = int(time.time())
    name = (data.get("name") or "Shared server")[:80]
    shared_by = (data.get("shared_by") or info.get("shared_by") or "")[:80] or None
    already = False
    with db.tx() as c:
        existing = c.execute("SELECT * FROM peers WHERE server_id=?", (sid,)).fetchone()
        if existing:
            already = True
            pid = existing["id"]
            direction = "both" if existing["direction"] in ("outgoing", "both") else "incoming"
            c.execute("UPDATE peers SET name=?, url=?, pubkey=?, direction=?, status='active', last_seen=?, last_error=NULL, "
                      "shared_by=?, remote_state='ok', expose_names=? WHERE id=?",
                      (name, url, pub, direction, now, shared_by, expose, pid))
        else:
            c.execute("INSERT INTO peers(server_id, name, url, pubkey, direction, status, created_at, last_seen, proxy, shared_by, "
                      "remote_state, expose_names) VALUES(?,?,?,?,'incoming','active',?,?,?,?,'ok',?)",
                      (sid, name, url, pub, now, now, 0 if urlparse(url).scheme == "https" else 1, shared_by, expose))
            pid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
        for lib in data.get("libraries") or []:
            row = c.execute("SELECT id FROM remote_libraries WHERE peer_id=? AND remote_library_id=?",
                            (pid, int(lib["id"]))).fetchone()
            if row:
                c.execute("UPDATE remote_libraries SET name=?, kind=?, item_count=?, hidden_at=NULL, "
                          "visible_to=CASE WHEN visible_to=? THEN NULL ELSE visible_to END WHERE id=?",
                          (lib.get("name"), lib.get("kind"), lib.get("item_count"), DECLINED, row[0]))
                rlid = row[0]
            else:
                c.execute("INSERT INTO remote_libraries(peer_id, remote_library_id, name, kind, item_count) "
                          "VALUES(?,?,?,?,?)",
                          (pid, int(lib["id"]), lib.get("name"), lib.get("kind"), lib.get("item_count") or 0))
                rlid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
    useractivity.record("share_accept", user=admin, detail={"event": "added", "peer": name, "fingerprint": _fp(sid),
                                                                           "libraries": [l.get("name") for l in data.get("libraries") or []]})
    # 2.12.5: pair is done; do not keep the Accept request open for the first catalog sync.
    # That sync can take a long time (or stall) over the public address, and it holds a database
    # write while it fetches titles, so the browser used to sit on Accept with no feedback.
    def _sync():
        try:
            log.info("accept: syncing catalog for peer %s", pid)
            sync_peer(pid)
            log.info("accept: sync done")
        except Exception:
            log.exception("catalog sync after pair")
    t = threading.Thread(target=_sync, daemon=True, name="fed-sync-accept-%s" % pid)
    t.start()
    t.join(3)
    if t.is_alive():
        log.info("accept: catalog sync continues in the background for peer %s", pid)
    return {"ok": True, "peer_id": pid, "name": name, "shared_by": shared_by, "fingerprint": data.get("fingerprint"),
            "older_server": older, "already": already, "libraries": list_remote_libraries(pid)}


# ---- catalog (A side + B sync) ----------------------------------------------
def _grant(peer_id, library_id):
    return db.row("SELECT * FROM peer_grants WHERE peer_id=? AND library_id=?", (peer_id, library_id))


def fed_libraries(peer) -> list:
    out = []
    for g in db.rows("SELECT g.*, l.name, l.kind FROM peer_grants g JOIN libraries l ON l.id=g.library_id WHERE g.peer_id=?",
                     (peer["id"],)):
        n = db.row("SELECT COUNT(*) n FROM items WHERE library_id=?", (g["library_id"],))["n"]
        out.append({"id": g["library_id"], "name": g["name"], "kind": g["kind"], "item_count": n,
                    "can_stream": bool(g["can_stream"]), "can_download": bool(g["can_download"]),
                    "max_quality": g["max_quality"]})
    return out


def _item_summary(it) -> dict:
    # keep this small: titles, year, artwork names, tmdb, overview for the hero
    from .tmdb import series_card_art
    poster = it.get("poster")
    backdrop = it.get("backdrop")
    show_poster = it.get("show_poster")
    show_backdrop = it.get("show_backdrop")
    if it.get("kind") == "episode":
        # The catalog stores the series portrait as poster so even an older
        # peer shows the right card art; thumb keeps the episode still.
        poster = series_card_art(it) or poster
        backdrop = show_backdrop or backdrop
    out = {
        "id": it["id"],
        "kind": it.get("kind") or "movie",
        "title": it.get("title"),
        "year": it.get("year"),
        "tmdb_id": it.get("tmdb_id"),
        "sort_title": it.get("sort_title") or it.get("title"),
        "duration": it.get("duration"),
        "poster": poster,
        "backdrop": backdrop,
        "overview": it.get("overview"),
        "runtime": it.get("runtime"),
        "certification": it.get("certification"),
        "rating": it.get("rating"),
        "genres": it.get("genres") if isinstance(it.get("genres"), str) else json.dumps(it.get("genres") or []),
        "added_at": it.get("added_at"),
        "updated_at": it.get("added_at"),
    }
    if it.get("kind") == "episode":
        out.update({
            "show": it.get("show"),
            "season": it.get("season"),
            "episode": it.get("episode"),
            "episode_title": it.get("episode_title") or it.get("title"),
            "thumb": it.get("thumb"),
            "show_poster": show_poster or poster,
            "season_poster": it.get("season_poster"),
            "show_title": it.get("show_title") or it.get("show"),
            "show_backdrop": show_backdrop or backdrop,
            "show_overview": it.get("show_overview"),
        })
    return out


def fed_library_items(peer, library_id: int, since: int = 0, offset: int = 0, limit: int = 200) -> dict:
    if not _grant(peer["id"], library_id):
        raise HTTPException(403, "This library is not shared with you")
    lib = db.row("SELECT id, name, kind FROM libraries WHERE id=?", (library_id,))
    if not lib or lib["kind"] == "photos":       # 2.11: photo libraries never leave this server
        raise HTTPException(404, "No such library")
    limit = max(1, min(int(limit or 200), 500))
    offset = max(0, int(offset or 0))
    since = int(since or 0)
    rows = db.rows(
        "SELECT * FROM items WHERE library_id=? AND COALESCE(added_at, 0) >= ? "
        "ORDER BY id LIMIT ? OFFSET ?", (library_id, since, limit, offset))
    total = db.row("SELECT COUNT(*) n FROM items WHERE library_id=? AND COALESCE(added_at, 0) >= ?",
                   (library_id, since))["n"]
    # enrich from metadata so the other server can show a hero
    try:
        from . import tmdb
        items = [dict(r) for r in rows]
        tmdb.enrich(items)
    except Exception:
        items = [dict(r) for r in rows]
    return {"library": {"id": lib["id"], "name": lib["name"], "kind": lib["kind"]},
            "total": total, "offset": offset, "items": [_item_summary(i) for i in items]}


def fed_item(peer, item_id: int) -> dict:
    it = db.row("SELECT * FROM items WHERE id=?", (item_id,))
    if not it:
        raise HTTPException(404, "No such item")
    if not _grant(peer["id"], it["library_id"]):
        raise HTTPException(403, "This library is not shared with you")
    item = dict(it)
    try:
        from . import tmdb
        tmdb.enrich([item])
    except Exception:
        pass
    # never leak file paths
    for k in ("path", "audio_streams", "subtitle_streams", "external_subs"):
        item.pop(k, None)
    out = _item_summary(item)
    # 2.7.1: cast, directors, writers and similar titles for the other server's details page. Names only (no photos or
    # person pages cross servers); similar titles are this library's item ids, which the other server maps to its copy.
    out.update(_credits_for_peer(dict(it)))
    try:
        out["play"] = play_offer(dict(it), dict(_grant(peer["id"], it["library_id"]) or {}))
    except Exception:
        log.debug("play offer", exc_info=True)
    return out


CREDIT_PROVIDERS = {}      # filled in by server.py: {"people": fn(item)->dict, "similar": fn(item, user_id)->list}


def _credits_for_peer(it: dict) -> dict:
    out = {"cast": [], "directors": [], "writers": [], "similar": []}
    if it.get("kind") != "movie":
        return out
    try:
        fp = CREDIT_PROVIDERS.get("people")
        if fp:
            pp = fp(it) or {}
            # 2.7.2: "pid" + "photo" let the other server ask for the picture (signed) without any person page
            out["cast"] = [{"name": str(x["name"])[:120], "character": (str(x.get("character"))[:120] if x.get("character") else None),
                            "pid": (int(x["id"]) if x.get("id") is not None and x.get("has_photo") else None),
                            "photo": bool(x.get("has_photo") and x.get("id") is not None)}
                           for x in (pp.get("cast") or [])[:20] if x.get("name")]
            out["directors"] = [{"name": str(x["name"])[:120]} for x in (pp.get("directors") or [])[:6] if x.get("name")]
            out["writers"] = [{"name": str(x["name"])[:120]} for x in (pp.get("writers") or [])[:6] if x.get("name")]
    except Exception:
        log.debug("credits for peer", exc_info=True)
    try:
        fs = CREDIT_PROVIDERS.get("similar")
        if fs:
            out["similar"] = [{"id": x["id"], "reason": x.get("reason")} for x in (fs(it, 0) or [])[:20]
                              if _grant_ok_item(x)]
    except Exception:
        log.debug("similar for peer", exc_info=True)
    return out


def _grant_ok_item(x) -> bool:
    return bool(x and x.get("id"))


_extras = {}               # (peer_id, remote_item_id) -> (fetched_at, data)
EXTRAS_TTL = 6 * 3600
PLAY_TTL = 60


def remote_extras(ri: dict) -> dict:
    """Recipient side: cast / crew / similar for a shared title, asked from the sharer once and kept for a few hours.
    Returns {} (quietly) when the sharer is offline or runs a version that does not send them."""
    rl = db.row("SELECT id, peer_id, remote_library_id FROM remote_libraries WHERE id=?", (ri["remote_library_id"],))
    peer = db.row("SELECT * FROM peers WHERE id=?", (rl["peer_id"],)) if rl else None
    if not peer or peer["status"] != "active" or (peer.get("remote_state") or "ok") != "ok" or not peer.get("url"):
        return {}
    key = (peer["id"], int(ri["remote_item_id"]))
    hit = _extras.get(key)
    # credits keep for hours; the play offer follows the sharing server's grant (Edit share), so it is re-asked each minute
    if hit and time.time() - hit[0] < (PLAY_TTL if hit[1].get("play") is not None else EXTRAS_TTL):
        return hit[1]
    try:
        _st, data, _h = call(peer["url"], "GET", "/api/fed/items/%d" % int(ri["remote_item_id"]), timeout=4)
    except Exception:
        return {}
    if not isinstance(data, dict):
        return {}
    clean = {"cast": [], "directors": [], "writers": [], "similar": []}
    for k in ("cast", "directors", "writers"):
        for x in (data.get(k) or [])[:20]:
            if isinstance(x, dict) and isinstance(x.get("name"), str) and x["name"].strip():
                ent = {"name": x["name"][:120], "character": (x.get("character") or None)
                       if isinstance(x.get("character"), str) else None}
                if k == "cast":
                    try:
                        ent["pid"] = int(x["pid"]) if x.get("photo") and x.get("pid") is not None else None
                    except (TypeError, ValueError):
                        ent["pid"] = None
                clean[k].append(ent)
    for x in (data.get("similar") or [])[:20]:
        try:
            clean["similar"].append({"id": int(x["id"]), "reason": str(x.get("reason") or "")[:80]})
        except (KeyError, TypeError, ValueError):
            continue
    clean["play"] = _clean_offer(data.get("play"))
    if len(_extras) > 2000:
        _extras.clear()
    _extras[key] = (time.time(), clean)
    return clean


def _clean_offer(o):
    """The other server's play offer, checked: only known quality names, flags and short strings. None when absent
    (an older server) so the viewer keeps its default list."""
    if not isinstance(o, dict):
        return None
    ok_std = [p for p in ("1080p", "720p", "480p", "360p")]
    out = {"profiles": [p for p in (o.get("profiles") or []) if p in ok_std],
           "hires": [p for p in (o.get("hires") or []) if p in ("2160p", "1440p")],
           "remux": bool(o.get("remux")),
           "remux_codec": o.get("remux_codec") if o.get("remux_codec") in ("h264", "hevc") else "",
           "hdr": str(o.get("hdr") or "")[:24], "hires_kbps": {}}
    for k, v in (o.get("hires_kbps") or {}).items() if isinstance(o.get("hires_kbps"), dict) else []:
        if k in out["hires"] and isinstance(v, dict):
            try:
                out["hires_kbps"][k] = {"h264": int(v.get("h264") or 0), "hevc": int(v.get("hevc") or 0)}
            except (TypeError, ValueError):
                pass
    if not out["remux"]:
        out["remux_codec"] = ""
    out["subtitles"] = subtracks.clean(o.get("subtitles"))
    return out


def _hello_identity(peer):
    """The other server's public identity, or None when it cannot be reached."""
    try:
        return _http_hello(peer["url"])
    except Exception:
        return None


def _note_remote_state(peer_id, state, err=None):
    with db.tx() as c:
        c.execute("UPDATE peers SET remote_state=?, last_error=COALESCE(?, last_error), last_seen=? WHERE id=?",
                  (state, err, int(time.time()), peer_id))
    push.peer_state(peer_id, state, err)         # 2.7.6


DECLINED = "declined"      # remote_libraries.visible_to marker: the admin removed this library; keep it removed


def sync_peer(peer_id: int):
    peer = db.row("SELECT * FROM peers WHERE id=?", (peer_id,))
    if not peer or peer["status"] != "active" or not peer.get("url"):
        return
    info = _hello_identity(peer)
    if info and info.get("server_id") and info.get("server_id") != peer["server_id"]:
        _note_remote_state(peer_id, "identity_changed", "The server at this address has a different identity now")
        raise HTTPException(409, "The server at this address has a different identity now")
    try:
        _st, data, _h = call(peer["url"], "GET", "/api/fed/libraries", timeout=20)
    except HTTPException as e:
        code = getattr(e, "code", None)
        if e.status_code == 403 and (code == "peer_revoked" or "not active" in str(e.detail).lower()):
            state = None
            _remote_stopped(peer_id)
        elif e.status_code in (502, 503, 504):
            state = "unreachable"
        else:
            state = None
        with db.tx() as c:
            c.execute("UPDATE peers SET last_error=?, last_seen=? WHERE id=?",
                      (str(e.detail)[:200], int(time.time()), peer_id))
        if state:
            _note_remote_state(peer_id, state)
        raise
    libs = data if isinstance(data, list) else (data.get("libraries") or [])
    now = int(time.time())
    seen = set()
    work = []
    gone = []
    # 2.12.5: keep this transaction short (library rows only). Item pages and posters
    # used to be fetched inside it, which locked the database for minutes on a large share.
    with db.tx() as c:
        c.execute("UPDATE peers SET last_seen=?, last_error=NULL, remote_state='ok' WHERE id=?", (now, peer_id))
        push._recovered(peer_id)
        for lib in libs:
            rid = int(lib["id"])
            seen.add(rid)
            row = c.execute("SELECT id, last_sync, visible_to FROM remote_libraries WHERE peer_id=? AND remote_library_id=?",
                            (peer_id, rid)).fetchone()
            if row and row[2] == DECLINED:
                continue            # the admin removed this one on purpose; do not bring it back
            if row:
                c.execute("UPDATE remote_libraries SET name=?, kind=?, hidden_at=NULL WHERE id=?",
                          (lib.get("name"), lib.get("kind"), row[0]))
                rlid = row[0]
                since = row[1] or 0
            else:
                # item_count stays 0 until the first page commits, so the UI does not show
                # "2044 items" over an empty grid
                c.execute("INSERT INTO remote_libraries(peer_id, remote_library_id, name, kind, item_count) "
                          "VALUES(?,?,?,?,?)",
                          (peer_id, rid, lib.get("name"), lib.get("kind"), 0))
                rlid = c.execute("SELECT last_insert_rowid()").fetchone()[0]
                since = 0
            work.append((rlid, rid, since))
        # libraries no longer offered: gone from this server at once (2.7.1; before, they lingered greyed out)
        for old in c.execute("SELECT id, remote_library_id, name FROM remote_libraries WHERE peer_id=?",
                             (peer_id,)).fetchall():
            if old[1] not in seen:
                gone.append(old[2])
                c.execute("DELETE FROM remote_items WHERE remote_library_id=?", (old[0],))
                c.execute("DELETE FROM remote_libraries WHERE id=?", (old[0],))
    for rlid, rid, since in work:
        _sync_items(peer, rlid, rid, since)
        with db.tx() as c:
            c.execute("UPDATE remote_libraries SET last_sync=?, item_count=("
                      "SELECT COUNT(*) FROM remote_items WHERE remote_library_id=?) WHERE id=?",
                      (now, rlid, rlid))
    if gone:
        useractivity.record("share_revoked", actor=peer.get("name"),
                            detail={"peer": peer.get("name"), "libraries": [g for g in gone if g][:10]})
        if not db.row("SELECT id FROM remote_libraries WHERE peer_id=? AND hidden_at IS NULL", (peer_id,)):
            _remote_stopped(peer_id, record=False)      # everything they shared is gone: leave the dismissible notice
        else:
            with db.tx() as c:
                _settle_peer(c, peer_id)


def _item_values(rlid, it):
    return (rlid, int(it["id"]), it.get("kind") or "movie", it.get("title"), it.get("year"), it.get("tmdb_id"),
            it.get("sort_title") or it.get("title"), it.get("duration"), it.get("poster"), it.get("backdrop"),
            it.get("overview"), it.get("runtime"), it.get("certification"), it.get("rating"),
            it.get("genres") if isinstance(it.get("genres"), str) else json.dumps(it.get("genres") or []),
            it.get("added_at"), it.get("added_at"),
            it.get("show"), it.get("season"), it.get("episode"), it.get("episode_title"),
            it.get("thumb"), it.get("show_poster"), it.get("season_poster"), it.get("show_title"),
            it.get("show_backdrop"))


def _sync_items(peer, rlid, remote_lib_id, since):
    """Pull one remote library a page at a time and commit each page so titles appear
    before the whole catalog (and its posters) have been fetched. 2.12.5."""
    offset = 0
    pending_art = []
    while True:
        _st, data, _h = call(peer["url"], "GET", "/api/fed/libraries/%d/items" % remote_lib_id,
                             query="since=%d&offset=%d&limit=200" % (int(since or 0), offset), timeout=30)
        items = (data or {}).get("items") or []
        if items:
            with db.tx() as c:
                for it in items:
                    c.execute(
                        "INSERT INTO remote_items(remote_library_id, remote_item_id, kind, title, year, tmdb_id, sort_title, "
                        "duration, poster, backdrop, overview, runtime, certification, rating, genres, added_at, updated_at, "
                        "show, season, episode, episode_title, thumb, show_poster, season_poster, show_title, show_backdrop) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(remote_library_id, remote_item_id) DO UPDATE SET "
                        "kind=excluded.kind, title=excluded.title, year=excluded.year, tmdb_id=excluded.tmdb_id, "
                        "sort_title=excluded.sort_title, duration=excluded.duration, poster=excluded.poster, "
                        "backdrop=excluded.backdrop, overview=excluded.overview, runtime=excluded.runtime, "
                        "certification=excluded.certification, rating=excluded.rating, genres=excluded.genres, "
                        "added_at=excluded.added_at, updated_at=excluded.updated_at, "
                        "show=excluded.show, season=excluded.season, episode=excluded.episode, "
                        "episode_title=excluded.episode_title, thumb=excluded.thumb, show_poster=excluded.show_poster, "
                        "season_poster=excluded.season_poster, show_title=excluded.show_title, "
                        "show_backdrop=excluded.show_backdrop",
                        _item_values(rlid, it))
                    for key in ("poster", "backdrop", "thumb", "show_poster", "season_poster", "show_backdrop"):
                        if it.get(key):
                            pending_art.append(it.get(key))
                c.execute("UPDATE remote_libraries SET item_count=("
                          "SELECT COUNT(*) FROM remote_items WHERE remote_library_id=?) WHERE id=?",
                          (rlid, rlid))
        total = int((data or {}).get("total") or 0)
        offset += len(items)
        if not items or offset >= total:
            break
    # posters after the titles are visible; never hold a write lock during the fetches
    seen = set()
    for name in pending_art:
        if name and name not in seen:
            seen.add(name)
            _cache_art(peer, name)


def fed_thumb(peer, name: str):
    """A: serve a cached thumb/poster to a signed-in peer."""
    import re
    if not re.match(r"^[0-9a-f]{40}\.(jpg|jpeg|png|webp)$", name or ""):
        raise HTTPException(404)
    for folder in ("thumbs", "logos"):
        pth = config.DATA_DIR / folder / name
        if pth.is_file():
            from fastapi.responses import FileResponse
            return FileResponse(str(pth), media_type="image/jpeg" if name.endswith((".jpg", ".jpeg")) else "image/png")
    raise HTTPException(404)


def fed_person_photo(peer, person_id: int):
    """A: a cast member's photo for a signed-in peer, only for people in titles of libraries shared with that peer."""
    from fastapi.responses import FileResponse
    ok = db.row("SELECT 1 FROM movie_cast c JOIN items i ON i.tmdb_id=c.tmdb_id "
                "JOIN peer_grants g ON g.library_id=i.library_id AND g.peer_id=? WHERE c.person_id=? LIMIT 1",
                (peer["id"], int(person_id)))
    if not ok:
        raise HTTPException(404)
    from . import tmdb
    row = db.row("SELECT photo FROM people WHERE id=?", (int(person_id),))
    name = row and row["photo"]
    if not (name and (config.THUMB_DIR / name).is_file()):
        name = tmdb.person_photo(int(person_id)) if settings.tmdb_enabled() else None
    if not name or not (config.THUMB_DIR / name).is_file():
        raise HTTPException(404)
    return FileResponse(str(config.THUMB_DIR / name), media_type="image/jpeg",
                        headers={"Cache-Control": "private, max-age=604800"})


SUB_PROVIDER = {}          # filled in by server.py: {"get": fn(item, key) -> (status, bytes)}


def fed_subtitle(peer, item_id: int, key: str):
    """A: a text subtitle track of a shared title as WebVTT, for a signed-in peer (only for libraries shared to it for
    streaming). Returns (200, cues) or (202, empty file) while the track is being made."""
    it = db.row("SELECT * FROM items WHERE id=?", (int(item_id),))
    if not it:
        raise HTTPException(404, "No such item")
    grant = _grant(peer["id"], it["library_id"])
    if not grant or not grant["can_stream"]:
        raise HTTPException(403, "This library is not shared with you")
    if not subtracks.KEY_RE.match(key or "") or "get" not in SUB_PROVIDER:
        raise HTTPException(404)
    return SUB_PROVIDER["get"](dict(it), key)


_sub_miss = {}             # (peer_id, remote item, key) -> time of the last failed fetch
SUB_TTL = 7 * 86400
SUB_MAX_BYTES = 4_000_000


def remote_subtitle(user, item_id_neg: int, key: str):
    """B: (status, bytes) of a shared title's text subtitle track. The track comes from the sharing server with the
    signed call (never a request from the browser to the other server), is kept here for a week, and is served from
    this server like one of our own. (202, empty file) while the other server is still making it; (404) when it has
    none or is an older version. Raises 404 for a title the person cannot see."""
    it = local_item(-int(item_id_neg), user)
    if not it:
        raise HTTPException(404, "No such item")
    rl = get_remote_lib(it["library_id"], user)
    peer = db.row("SELECT * FROM peers WHERE id=?", (rl["peer_id"],)) if rl else None
    if not peer or peer["status"] != "active" or not peer.get("url"):
        raise HTTPException(404, "That server is not reachable right now")
    rid = int(it["remote_item_id"])
    folder = config.DATA_DIR / "peer-subs"
    path = folder / ("%d-%d-%s.vtt" % (peer["id"], rid, key))
    if path.is_file() and time.time() - path.stat().st_mtime < SUB_TTL:
        return 200, path.read_bytes()
    mk = (peer["id"], rid, key)
    if time.time() - _sub_miss.get(mk, 0) < 60:
        raise HTTPException(404)
    try:
        st, data, _h = call(peer["url"], "GET", "/api/fed/items/%d/subs/%s.vtt" % (rid, key), timeout=15)
    except FedError as e:
        _sub_miss[mk] = time.time()
        raise HTTPException(404 if e.status_code in (403, 404) else 502, "No subtitles from that server")
    if not isinstance(data, (bytes, bytearray)) or len(data) > SUB_MAX_BYTES or not bytes(data[:6]) == b"WEBVTT":
        _sub_miss[mk] = time.time()
        raise HTTPException(502, "That server sent subtitles in a format this one does not know")
    if st == 202:
        return 202, b"WEBVTT\n\n"
    folder.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(bytes(data))
    tmp.replace(path)
    if len(_sub_miss) > 2000:
        _sub_miss.clear()
    return 200, bytes(data)


_photo_miss = {}           # (peer_id, person_id) -> time of the last failed fetch
PHOTO_TTL = 30 * 86400


def remote_person_photo(peer_id: int, person_id: int):
    """B: the path of a cached cast photo from the sharing server (fetched once with the signed call, kept 30 days),
    or None. Never raises for an offline sharer or an older version that has no photos."""
    peer = db.row("SELECT * FROM peers WHERE id=?", (int(peer_id),))
    if not peer or peer["status"] != "active" or not peer.get("url"):
        return None
    if not db.row("SELECT 1 FROM remote_libraries WHERE peer_id=? LIMIT 1", (peer["id"],)):
        return None
    folder = config.DATA_DIR / "peer-people"
    path = folder / ("%d-%d.jpg" % (int(peer_id), int(person_id)))
    if path.is_file() and time.time() - path.stat().st_mtime < PHOTO_TTL:
        return path
    if time.time() - _photo_miss.get((peer["id"], int(person_id)), 0) < 600:
        return path if path.is_file() else None
    try:
        _st, data, _h = call(peer["url"], "GET", "/api/fed/people/%d/photo" % int(person_id), timeout=8)
    except Exception:
        _photo_miss[(peer["id"], int(person_id))] = time.time()
        return path if path.is_file() else None
    if not isinstance(data, (bytes, bytearray)) or not data[:3] == b"\xff\xd8\xff" or len(data) > 2_000_000:
        _photo_miss[(peer["id"], int(person_id))] = time.time()
        return path if path.is_file() else None
    folder.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(bytes(data))
    tmp.replace(path)
    return path


def _cache_art(peer, name):
    import re
    if not name or not re.match(r"^[0-9a-f]{40}\.(jpg|jpeg|png|webp)$", str(name)):
        return
    dest = config.DATA_DIR / "thumbs"
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / name
    if path.is_file():
        return
    try:
        _st, data, _h = call(peer["url"], "GET", "/api/fed/thumb/%s" % name, timeout=20)
        if isinstance(data, (bytes, bytearray)) and 32 < len(data) <= 8 * 1024 * 1024:
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_bytes(data)
            tmp.replace(path)
    except Exception:
        log.debug("thumb fetch failed for %s", name, exc_info=True)


def sync_loop(stop_flag):
    """Background catalog refresh every 6 hours (plus a first pass a minute after start)."""
    time.sleep(8)
    while not stop_flag():
        try:
            for p in db.rows("SELECT id FROM peers WHERE status='active' AND url IS NOT NULL AND "
                             "(direction='incoming' OR direction='both')"):
                try:
                    sync_peer(p["id"])
                except Exception:
                    log.exception("sync peer %s", p["id"])
        except Exception:
            log.exception("fed sync loop")
        # wake often so stop_flag is noticed; only sync when last_sync is stale
        for _ in range(60):
            if stop_flag():
                return
            time.sleep(30)


def list_remote_libraries(peer_id=None, user=None) -> list:
    q = "SELECT rl.*, p.name AS peer_name, p.url AS peer_url, p.status AS peer_status, p.last_seen, p.proxy, p.id AS peer_id_join, " \
        "p.remote_state, p.shared_by " \
        "FROM remote_libraries rl JOIN peers p ON p.id=rl.peer_id WHERE rl.hidden_at IS NULL"
    args = []
    if peer_id:
        q += " AND rl.peer_id=?"
        args.append(peer_id)
    q += " ORDER BY p.name COLLATE NOCASE, rl.name COLLATE NOCASE"
    out = []
    for r in db.rows(q, args):
        if user and not can_see_remote(user, r):
            continue
        out.append(_remote_lib_out(r))
    return out


def can_see_remote(u, rl) -> bool:
    if not u:
        return False
    if u.get("is_admin"):
        return True
    vis = rl.get("visible_to")
    if not vis:
        return True
    try:
        ids = json.loads(vis)
    except Exception:
        return True
    return int(u["id"]) in [int(x) for x in ids]


# 2.7.1: the dot beside a shared server. green = answered a signed check recently, red = cannot be reached,
# grey = sharing stopped. (2.7.0 never showed green and went red when the OTHER side removed its copy.)
_health = {}            # peer_id -> {"at": last check started, "ok": last success time}
_health_lock = threading.Lock()
HEALTH_MIN_GAP_S = 60
HEALTH_TIMEOUT_S = 6


def _health_out(r) -> dict:
    st = r.get("peer_status")
    rs = r.get("remote_state") or "ok"
    pid = r.get("peer_id") or r.get("peer_id_join")
    name = r.get("peer_name") or "That server"
    with _health_lock:
        h = dict(_health.get(pid) or {})
    age = int(time.time() - h["ok"]) if h.get("ok") else None
    if age is None and r.get("last_seen"):
        age = max(0, int(time.time() - int(r["last_seen"])))
    if st != "active" or rs == "revoked_by_remote":
        return {"state": "stopped", "reason": "%s stopped sharing" % name, "age_s": None}
    if rs == "identity_changed":
        return {"state": "offline", "reason": "%s answered with a different identity" % name, "age_s": age}
    if rs == "unreachable":
        return {"state": "offline", "reason": "can't reach %s" % name, "age_s": age}
    return {"state": "online", "reason": "", "age_s": age}


def _remote_lib_out(r) -> dict:
    name = r.get("local_name") or r.get("name") or "Library"
    peer_name = r.get("peer_name") or "Shared"
    return {
        "id": -int(r["id"]),
        "name": name,
        "kind": r.get("kind") or "movies",
        "is_remote": True,
        "remote_library_id": r.get("remote_library_id"),
        "peer_id": r.get("peer_id") or r.get("peer_id_join"),
        "peer_name": peer_name,
        "source_name": peer_name,
        "item_count": r.get("item_count") or 0,
        "last_sync": r.get("last_sync"),
        "online": r.get("peer_status") == "active" and (r.get("remote_state") or "ok") == "ok",
        "state": (r.get("remote_state") or "ok") if r.get("peer_status") == "active" else "revoked",
        "shared_by": r.get("shared_by"),
        "display_name": "%s (%s)" % (name, peer_name),      # for apps that cannot group by server (Roku)
        "group": peer_name,
        "share": {"name": peer_name, "kind": "peer", "remote": r.get("peer_url")},
        "health": _health_out(r),
        "path": None,
        "share_id": None,
    }


def get_remote_lib(lib_id_neg: int, user=None):
    """lib_id_neg is the negative API id, or pass positive local remote_libraries.id via abs."""
    rid = abs(int(lib_id_neg))
    r = db.row("SELECT rl.*, p.name AS peer_name, p.url AS peer_url, p.status AS peer_status, p.last_seen, p.proxy, "
               "p.remote_state, p.shared_by, p.expose_names "
               "FROM remote_libraries rl JOIN peers p ON p.id=rl.peer_id WHERE rl.id=?", (rid,))
    if not r or r.get("hidden_at"):
        return None
    if user and not can_see_remote(user, r):
        raise HTTPException(403, "You do not have access to this shared library")
    return r


def library_items(lib_id_neg: int, q: str = "", offset: int = 0, limit: int = 200, user=None) -> dict:
    rl = get_remote_lib(lib_id_neg, user)
    if not rl:
        raise HTTPException(404, "No such library")
    limit = max(1, min(int(limit or 200), 10000))
    offset = max(0, int(offset or 0))
    like = "%" + (q or "").strip() + "%"
    rows = db.rows("SELECT * FROM remote_items WHERE remote_library_id=? AND title LIKE ? "
                   "ORDER BY sort_title COLLATE NOCASE LIMIT ? OFFSET ?",
                   (rl["id"], like, limit, offset))
    total = db.row("SELECT COUNT(*) n FROM remote_items WHERE remote_library_id=? AND title LIKE ?",
                   (rl["id"], like))["n"]
    items = [item_as_local(r, rl) for r in rows]
    return {"library": _remote_lib_out(rl), "view": "items", "items": items, "total": total}


def item_as_local(ri, rl=None) -> dict:
    if rl is None:
        rl = get_remote_lib(ri["remote_library_id"])
    genres = ri.get("genres")
    try:
        genres_l = json.loads(genres) if isinstance(genres, str) else (genres or [])
    except Exception:
        genres_l = []
    poster = ri.get("poster")
    backdrop = ri.get("backdrop")
    out = {
        "id": -int(ri["id"]),
        "library_id": -int(ri["remote_library_id"]),
        "kind": ri.get("kind") or "movie",
        "media_type": "video",
        "title": ri.get("title"),
        "sort_title": ri.get("sort_title") or ri.get("title"),
        "year": ri.get("year"),
        "tmdb_id": ri.get("tmdb_id"),
        "duration": ri.get("duration"),
        "poster": poster,
        "backdrop": backdrop,
        "overview": ri.get("overview"),
        "runtime": ri.get("runtime"),
        "certification": ri.get("certification"),
        "rating": ri.get("rating"),
        "genres": genres_l,
        "added_at": ri.get("added_at"),
        "is_remote": True,
        "peer_name": (rl or {}).get("peer_name"),
        "source_name": (rl or {}).get("peer_name"),
        "remote_item_id": ri.get("remote_item_id"),
        "path": None,
        "has_art": bool(poster),
    }
    if (ri.get("kind") or "") == "episode" or ri.get("show") or ri.get("show_poster"):
        out.update({
            "show": ri.get("show"),
            "season": ri.get("season"),
            "episode": ri.get("episode"),
            "episode_title": ri.get("episode_title") or ri.get("title"),
            "thumb": ri.get("thumb"),
            "show_poster": ri.get("show_poster") or poster,
            "season_poster": ri.get("season_poster"),
            "show_title": ri.get("show_title") or ri.get("show"),
            "show_backdrop": ri.get("show_backdrop") or backdrop,
        })
        if out.get("show_backdrop") and not out.get("backdrop"):
            out["backdrop"] = out["show_backdrop"]
    return out


def local_item(local_remote_item_id: int, user=None):
    ri = db.row("SELECT * FROM remote_items WHERE id=?", (int(local_remote_item_id),))
    if not ri:
        return None
    rl = get_remote_lib(ri["remote_library_id"], user)
    if not rl:
        return None
    return item_as_local(ri, rl)


def title_key_of_remote(ri) -> str:
    """Same title-key shape as titles.key_sql(), so a shared film can share a Continue Watching card with a local copy."""
    kind = (ri.get("kind") or "movie")
    if kind == "movie" and ri.get("tmdb_id"):
        return "m%s|" % ri["tmdb_id"]
    if kind == "movie":
        return "n%s|%s|" % ((ri.get("title") or "").lower(), ri.get("year") or "")
    return "r%s" % ri["id"]


def local_twins_for_remote(ri) -> list:
    """Local item ids that are the same title as this shared catalog row (best-effort: TMDB movies, or title+year)."""
    kind = ri.get("kind") or "movie"
    if kind == "movie" and ri.get("tmdb_id"):
        return [r["id"] for r in db.rows(
            "SELECT id FROM items WHERE kind='movie' AND tmdb_id=?", (int(ri["tmdb_id"]),))]
    if kind == "movie" and ri.get("title"):
        return [r["id"] for r in db.rows(
            "SELECT id FROM items WHERE kind='movie' AND tmdb_id IS NULL AND lower(title)=? AND COALESCE(year,0)=?",
            ((ri.get("title") or "").lower(), int(ri.get("year") or 0)))]
    return []


def remote_twins_for_local(item_id) -> list:
    """remote_items.id values that match this local title."""
    it = db.row("SELECT kind, title, year, tmdb_id FROM items WHERE id=?", (item_id,))
    if not it:
        return []
    if it["kind"] == "movie" and it.get("tmdb_id"):
        return [r["id"] for r in db.rows(
            "SELECT id FROM remote_items WHERE kind='movie' AND tmdb_id=?", (int(it["tmdb_id"]),))]
    if it["kind"] == "movie" and it.get("title"):
        return [r["id"] for r in db.rows(
            "SELECT id FROM remote_items WHERE kind='movie' AND tmdb_id IS NULL AND lower(title)=? AND COALESCE(year,0)=?",
            ((it.get("title") or "").lower(), int(it.get("year") or 0)))]
    return []


def save_remote_progress(user_id, remote_items_id, position, duration, watched, now):
    with db.tx() as c:
        c.execute(
            "INSERT INTO remote_progress(user_id,remote_item_id,position,duration,watched,updated_at) "
            "VALUES(?,?,?,?,?,?) "
            "ON CONFLICT(user_id,remote_item_id) DO UPDATE SET position=excluded.position, "
            "duration=excluded.duration, watched=MAX(watched, excluded.watched), updated_at=excluded.updated_at",
            (user_id, int(remote_items_id), position, duration, 1 if watched else 0, now))
        if watched:
            c.execute("UPDATE remote_progress SET position=0 WHERE user_id=? AND remote_item_id=?",
                      (user_id, int(remote_items_id)))


def set_remote_watched(user_id, remote_items_id, watched, now):
    with db.tx() as c:
        c.execute(
            "INSERT INTO remote_progress(user_id,remote_item_id,position,watched,updated_at) VALUES(?,?,0,?,?) "
            "ON CONFLICT(user_id,remote_item_id) DO UPDATE SET watched=excluded.watched, position=0, "
            "updated_at=excluded.updated_at",
            (user_id, int(remote_items_id), 1 if watched else 0, now))


def progress_for(user_id, remote_items_id):
    return db.row("SELECT position, duration, watched, updated_at FROM remote_progress "
                  "WHERE user_id=? AND remote_item_id=?", (user_id, int(remote_items_id)))


def _continue_clause():
    return ("p.watched=0 AND p.position>30 AND (COALESCE(p.duration, ri.duration, 0) <= 0 OR "
            "p.position < 0.95 * COALESCE(p.duration, ri.duration))")


def continue_items(user) -> list:
    """Shared titles this user has in progress, newest first. Never talks to the remote server (so home cannot fail
    if the peer is offline); those rows are marked unavailable instead."""
    rows = db.rows(
        "SELECT ri.*, p.position, p.updated_at, p.duration AS pduration, p.watched, "
        "rl.kind AS lib_kind, rl.hidden_at, rl.visible_to, p2.name AS peer_name, p2.status AS peer_status, p2.id AS peer_id "
        "FROM remote_progress p "
        "JOIN remote_items ri ON ri.id=p.remote_item_id "
        "JOIN remote_libraries rl ON rl.id=ri.remote_library_id "
        "JOIN peers p2 ON p2.id=rl.peer_id "
        "WHERE p.user_id=? AND " + _continue_clause() + " "
        "AND COALESCE(rl.kind,'movies') IN ('movies','tv') "
        "AND rl.hidden_at IS NULL "
        "ORDER BY p.updated_at DESC LIMIT 80", (user["id"],))
    out = []
    for r in rows:
        if user and not can_see_remote(user, r):
            continue
        rl = get_remote_lib(r["remote_library_id"], user=None)
        item = item_as_local(r, rl)
        item["position"] = r.get("position") or 0
        item["watched"] = bool(r.get("watched"))
        item["updated_at"] = r.get("updated_at")
        item["duration"] = item.get("duration") or r.get("pduration")
        item["title_key"] = title_key_of_remote(r)
        online = (r.get("peer_status") == "active")
        item["unavailable"] = not online
        item["online"] = online
        item["peer_name"] = r.get("peer_name")
        item["source_name"] = r.get("peer_name")
        out.append(item)
    return out


def watched_items(user) -> list:
    rows = db.rows(
        "SELECT ri.*, p.position, p.updated_at, p.watched, "
        "rl.kind AS lib_kind, rl.hidden_at, rl.visible_to, p2.name AS peer_name, p2.status AS peer_status "
        "FROM remote_progress p "
        "JOIN remote_items ri ON ri.id=p.remote_item_id "
        "JOIN remote_libraries rl ON rl.id=ri.remote_library_id "
        "JOIN peers p2 ON p2.id=rl.peer_id "
        "WHERE p.user_id=? AND p.watched=1 AND COALESCE(rl.kind,'movies') IN ('movies','tv') "
        "AND rl.hidden_at IS NULL "
        "ORDER BY p.updated_at DESC LIMIT 240", (user["id"],))
    out = []
    for r in rows:
        if user and not can_see_remote(user, r):
            continue
        rl = get_remote_lib(r["remote_library_id"], user=None)
        item = item_as_local(r, rl)
        item["position"] = 0
        item["watched"] = True
        item["updated_at"] = r.get("updated_at")
        item["title_key"] = title_key_of_remote(r)
        online = (r.get("peer_status") == "active")
        item["unavailable"] = not online
        item["online"] = online
        item["peer_name"] = r.get("peer_name")
        item["source_name"] = r.get("peer_name")
        out.append(item)
    return out


def home_sections(user) -> list:
    out = []
    for rl in list_remote_libraries(user=user):
        if (rl.get("kind") or "movies") not in ("movies", "tv"):
            continue
        rows = db.rows("SELECT * FROM remote_items WHERE remote_library_id=? ORDER BY COALESCE(added_at,0) DESC, "
                       "sort_title COLLATE NOCASE LIMIT 20", (abs(rl["id"]),))
        items = [item_as_local(r, get_remote_lib(rl["id"])) for r in rows]
        lib = dict(rl)
        out.append({"library": lib, "items": items, "smart_rows": [
            {"key": "added", "title": "Recently added", "items": items, "note": ""}
        ], "genre_rows": []})
    return out


def search_items(q: str, user, limit=40) -> list:
    like = "%" + q + "%"
    rows = db.rows("SELECT ri.* FROM remote_items ri JOIN remote_libraries rl ON rl.id=ri.remote_library_id "
                   "JOIN peers p ON p.id=rl.peer_id WHERE rl.hidden_at IS NULL AND p.status='active' "
                   "AND ri.title LIKE ? ORDER BY ri.sort_title COLLATE NOCASE LIMIT ?", (like, limit))
    out = []
    for r in rows:
        rl = get_remote_lib(r["remote_library_id"], user=None)
        if not rl or (user and not can_see_remote(user, rl)):
            continue
        out.append(item_as_local(r, rl))
    return out


# ---- tickets + play ---------------------------------------------------------
QUALITY_RANK = {"original": 4, "4k": 4, "2160p": 4, "1440p": 3.5, "1080p": 3, "720p": 2, "480p": 1, "360p": 0.5, "audio": 0}
LADDER = ["2160p", "1440p", "1080p", "720p", "480p", "360p"]
LIVE_S = 45                    # a stream is live while its playlist/segments were fetched in the last 45 s
TOUCH_EVERY = 10               # write last_seen at most every 10 s per stream
_touched: dict = {}
_ticket_key_cache = {"k": None}


def _kbps(base):
    from . import transcode as tc
    maxh, vk, ak = tc.PROFILES.get(base, tc.PROFILES["720p"])
    return vk + ak


def _real_kbps(it, base, vc=""):
    """Video + audio kbps a transcode of this profile really uses (the source caps the high-res and now every
    profile); the nominal profile rate when the item is unknown."""
    from . import transcode as tc
    if not it:
        return _kbps(base)
    return tc.video_kbps(it, base, vc == "hevc") + tc.PROFILES.get(base, tc.PROFILES["720p"])[2]


def _remux_allowed(grant, it, cap_base, orig_ok) -> bool:
    """2.7.3: the original (no re-encode) may be sent when the file can be remuxed, its keyframe plan is ready, and
    either the grant allows original quality or the file already fits the grant's quality and rate."""
    from . import transcode as tc
    if not it or not tc.remux_ready(it):
        return False
    if orig_ok:
        return True
    if not tc.source_fits_cap(it, cap_base):
        return False
    try:
        mbps = float(grant.get("max_mbps") or 0)
    except (TypeError, ValueError):
        mbps = 0
    src = int((it.get("bitrate") or 0) / 1000)
    return mbps <= 0 or (src > 0 and src <= mbps * 1000)


def _cap_profile(grant, profile: str, it=None) -> str:
    """The quality a peer may get: not above the grant's max quality, and whose bitrate fits max_mbps (2.7).
    Returns a transcode profile name, or 'remux' (original quality, no transcode).
    2.7.3: with the item, 'remux' is only returned when it can really be remuxed and the grant allows it (a file that
    already fits the grant's quality counts), and the rate check uses the real, source-capped bitrate (2.7.2 compared
    the nominal 25 Mbit/s of 4K with a 20 Mbit/s limit and quietly served 1440p to a server allowed 4K)."""
    from . import transcode as tc
    want = (profile or "1080p").lower()
    base, _, vc = want.partition(".")
    cap = (grant.get("max_quality") or "1080p").lower()
    orig_ok = cap in ("original", "4k")
    cap_base = "2160p" if orig_ok else cap.partition(".")[0]
    if cap_base not in LADDER:
        cap_base = "1080p"
    if base == "4k":
        base = "2160p"
    if base in ("original", "direct", "remux"):
        if _remux_allowed(grant, it, cap_base, orig_ok) if it else orig_ok:
            return "remux"
        base, vc = ("1080p" if orig_ok else cap_base), ""
    if not grant.get("allow_transcode"):
        # nothing may be re-encoded: only the original, and only when it is allowed
        if (_remux_allowed(grant, it, cap_base, orig_ok) if it else orig_ok):
            return "remux"
        raise HTTPException(409, "This server only shares originals, and this title's quality is capped")
    if base == "audio":
        return "audio"
    if base not in LADDER:
        base = "1080p"
    if not orig_ok and QUALITY_RANK.get(base, 3) > QUALITY_RANK.get(cap_base, 3):
        # 2.7.10: keep HEVC where the capped tier has it (a 4K phone on a 1440p share gets 2K HEVC, not 2K H.264)
        base, vc = cap_base, (vc if (vc == "hevc" and tc.valid_profile(cap_base + ".hevc")) else "")
    try:
        mbps = float(grant.get("max_mbps") or 0)
    except (TypeError, ValueError):
        mbps = 0
    if mbps > 0:
        i = LADDER.index(base)
        cur_vc = vc if (vc == "hevc" and tc.valid_profile(base + ".hevc")) else ""
        while i < len(LADDER) - 1 and _real_kbps(it, LADDER[i], cur_vc) > mbps * 1000:
            i += 1
            # 2.7.4: keep HEVC on the way down where the lower tier has it (2.7.3 dropped to H.264 2K for a 4K HEVC request,
            # which at the old nominal rate was why "4K" so often came out as a bigger, plainer 2K)
            cur_vc = vc if (vc == "hevc" and tc.valid_profile(LADDER[i] + ".hevc")) else ""
        if LADDER[i] != base:
            base = LADDER[i]
            vc = cur_vc
    return base + ("." + vc if vc == "hevc" and tc.valid_profile(base + ".hevc") else "")


def play_offer(it, grant) -> dict:
    """2.7.3: what this server will actually give a peer for this title (the viewing server shows exactly this):
    the normal qualities up to the grant's cap, 2K / 4K when the grant allows them and this server has the hardware,
    and the original (remux) when allowed. 2.7.2 showed a fixed 1080p / 720p / 480p list whatever the grant said."""
    from . import transcode as tc, hwaccel
    out = {"profiles": [], "hires": [], "remux": False, "remux_codec": "", "hdr": "", "hires_kbps": {}, "subtitles": []}
    if not it or it.get("media_type") != "video":
        return out
    cap = (grant.get("max_quality") or "1080p").lower()
    orig_ok = cap in ("original", "4k")
    cap_base = "2160p" if orig_ok else cap.partition(".")[0]
    if cap_base not in LADDER:
        cap_base = "1080p"
    try:
        mbps = float(grant.get("max_mbps") or 0)
    except (TypeError, ValueError):
        mbps = 0
    ranked = lambda b: QUALITY_RANK.get(b, 0) <= QUALITY_RANK.get(cap_base, 3)
    fits = lambda b, vc="": mbps <= 0 or _real_kbps(it, b, vc) <= mbps * 1000
    src_h = it.get("height") or 0
    if grant.get("allow_transcode"):
        out["profiles"] = [p for p, (h, _v, _a) in tc.PROFILES.items()
                           if p != "audio" and p not in tc.HIRES and h <= max(src_h, 360) and ranked(p) and fits(p)] or []
        if not out["profiles"] and ranked("480p"):
            out["profiles"] = ["480p"]
        try:
            hw = bool(hwaccel.active()[0])
        except Exception:
            hw = False
        if hw:
            out["hires"] = [p for p in tc.HIRES if tc.hires_ok(it, p) and ranked(p) and (fits(p) or fits(p, "hevc"))]
            out["hires_kbps"] = {p: {"h264": tc.video_kbps(it, p), "hevc": tc.video_kbps(it, p, True)} for p in out["hires"]}
        try:
            out["hdr"] = tc.hdr_info(it) or ""
        except Exception:
            out["hdr"] = ""
    if _remux_allowed(grant, it, cap_base, orig_ok):
        out["remux"] = True
        out["remux_codec"] = tc.remux_codec(it)
    try:        # 2.7.5: the Subtitles menu (text tracks are sent on request as WebVTT; image tracks are burned into a transcode)
        out["subtitles"] = subtracks.tracks(it)
    except Exception:
        out["subtitles"] = []
    return out


def _tkey() -> bytes:
    k = _ticket_key_cache["k"]
    if k is None:
        k = _ticket_key_cache["k"] = keys.derive_key("fed-ticket/v1")
    return k


def _sign_ticket(payload: dict) -> str:
    body = b64url(json.dumps(payload, separators=(",", ":")).encode())
    mac = b64url(hmac.new(_tkey(), body.encode(), hashlib.sha256).digest())
    return body + "." + mac


def _parse_ticket(tok: str):
    try:
        body, mac = (tok or "").split(".", 1)
        good = b64url(hmac.new(_tkey(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(good, mac):
            return None
        return json.loads(unb64url(body).decode())
    except Exception:
        return None


def _live_rows(peer_id: int, remote_user=None):
    now = int(time.time())
    q = "SELECT * FROM peer_streams WHERE peer_id=? AND ended_at IS NULL AND last_seen>=?"
    a = [peer_id, now - LIVE_S]
    if remote_user is not None:
        q += " AND remote_user=?"
        a.append(remote_user)
    return db.rows(q + " ORDER BY started_at", a)


def _active_peer_streams(peer_id: int) -> int:
    return len(_live_rows(peer_id))


def now_playing_peers():
    """2.7.7: live inbound shared plays, in the same shape as useractivity.now_playing()."""
    now = int(time.time())
    rows = db.rows(
        "SELECT s.*, p.name AS peer_name, i.title, i.library_id, i.year, i.kind, i.duration, i.poster, i.thumb, "
        "i.show, i.season, i.episode, i.episode_title, i.media_type, i.artist "
        "FROM peer_streams s JOIN peers p ON p.id=s.peer_id "
        "LEFT JOIN items i ON i.id=s.item_id "
        "WHERE s.ended_at IS NULL AND s.last_seen>=?",
        (now - LIVE_S,))
    out = []
    for r in rows:
        ru = r.get("remote_user") or "x"
        who = r.get("display") or ("Person %s" % ru[-4:])
        it = {k: r.get(k) for k in ("library_id", "title", "show", "season", "episode", "episode_title",
                                    "artist", "media_type", "kind", "duration", "poster", "thumb", "year")}
        it["id"] = r.get("item_id")
        out.append({
            "user_id": 0,
            "username": "%s via %s" % (who, r.get("peer_name") or "a shared server"),
            "item": it,
            "player": "",
            "started": int(r["started_at"] or now),
            "idle_s": max(0, now - int(r["last_seen"] or now)),
            "mode": "shared",
            "profile": r.get("profile"),
            "transcode": None,
            "ip": None,
            "device": r.get("peer_name"),
            "position": None,
            "progress": None,
            "jti": r["jti"],
            "peer_id": r["peer_id"],
            "peer_name": r.get("peer_name"),
            "shared": True,
        })
    out.sort(key=lambda x: -x["started"])
    return out


def merge_now_playing():
    """Local now-playing plus live peer streams (merged here so useractivity does not import fed)."""
    rows = list(useractivity.now_playing()) + now_playing_peers()
    rows.sort(key=lambda x: -int(x.get("started") or 0))
    return rows


def end_stream_by_jti(jti: str) -> int:
    """2.7.7: Activity > Now can stop a shared inbound stream by its ticket id."""
    jti = (jti or "").strip()
    if not jti:
        return 0
    row = db.row("SELECT peer_id FROM peer_streams WHERE jti=?", (jti,))
    if not row:
        return 0
    return _end_streams(row["peer_id"], jti=jti, why="admin_stop")


def _peer_player(peer_id, remote_user, jti) -> str:
    from . import transcode
    return transcode.normalize_player(transcode.PEER_PLAYER_PREFIX + "%d-%s-%s" % (peer_id, remote_user or "x", (jti or "")[:6]))


def _end_streams(peer_id, library_id=None, remote_user=None, jti=None, why="ended"):
    """Mark streams ended and stop their transcode sessions (the ticket then fails on its next request)."""
    from . import transcode
    now = int(time.time())
    q = "SELECT s.*, i.library_id lib FROM peer_streams s LEFT JOIN items i ON i.id=s.item_id " \
        "WHERE s.peer_id=? AND s.ended_at IS NULL AND s.started_at>=?"
    a = [peer_id, now - TICKET_TTL]
    if jti:
        q += " AND s.jti=?"
        a.append(jti)
    if remote_user is not None:
        q += " AND s.remote_user=?"
        a.append(remote_user)
    n = 0
    for r in db.rows(q, a):
        if library_id and r.get("lib") != library_id:
            continue
        with db.tx() as c:
            c.execute("UPDATE peer_streams SET ended_at=? WHERE jti=?", (now, r["jti"]))
        pid = _peer_player(peer_id, r["remote_user"], r["jti"])
        for sid, s in list(transcode._sessions.items()):
            if getattr(s, "player_id", "") == pid:
                transcode.stop_session(sid, "peer_" + why)
        n += 1
    return n


def issue_ticket(peer, body: dict) -> dict:
    item_id = int(body.get("item") or body.get("item_id") or 0)
    it = db.row("SELECT * FROM items WHERE id=?", (item_id,))
    if not it:
        raise HTTPException(404, "No such item")
    grant = _grant(peer["id"], it["library_id"])
    if not grant or not grant["can_stream"]:
        raise HTTPException(403, "This title is not shared for streaming")
    remote_user = "".join(ch for ch in str(body.get("remote_user") or "") if ch.isalnum() or ch in "-_")[:40] or "x"
    display = str(body.get("display") or "")[:80] if peer.get("expose_names", 1) else ""
    per_user = max(1, int(grant.get("max_streams_per_user") or 1))
    # newest wins: starting a stream ends this person's older streams beyond their limit (no lock-out after a Back press)
    mine = _live_rows(peer["id"], remote_user)
    for old in mine[:max(0, len(mine) - per_user + 1)]:
        _end_streams(peer["id"], jti=old["jti"], why="replaced")
    max_streams = max(1, int(grant["max_streams"] or 2))
    if _active_peer_streams(peer["id"]) >= max_streams:
        raise HTTPException(429, {"message": "%s's server is busy" % server_name(), "code": "busy"})
    # local viewers win: when this server is nearly at its transcode limit, peers wait
    try:
        from . import transcode as tc
        if tc.peers_blocked():
            raise HTTPException(429, {"message": "%s's server is busy, try again soon" % server_name(), "code": "busy"})
    except HTTPException:
        raise
    except Exception:
        log.exception("peers_blocked")
    profile = _cap_profile(grant, body.get("profile") or "1080p", dict(it))
    cps = body.get("caps")
    if isinstance(cps, dict):
        # 2.7.4: the viewer's own screen / decoder limits (an older viewer sends none). Never above what the share allows.
        try:
            from . import transcode as tc2
            npro, _dc, _ch = tc2.clamp_profile(profile, dict(it), int(cps.get("disp") or 0), int(cps.get("dec") or 0),
                                               bool(int(cps.get("nocap") or 0)), tc2.soft_level(cps.get("soft")),
                                               bool(int(cps.get("hsm", 1))))
            if npro and npro != "remux" and npro != profile and tc2.valid_profile(npro):
                profile = npro
        except Exception:
            log.debug("viewer caps", exc_info=True)
    # 2.7.10: this server's 4K limit: another 2160p stream than this viewer's own makes a new one start at 1440p
    try:
        from . import transcode as tc3
        if profile != "remux" and tc3.valid_profile(profile):
            profile = tc3.limit_4k(profile, exclude_prefix=tc3.PEER_PLAYER_PREFIX + "%d-%s-" % (peer["id"], remote_user or "x"))
    except Exception:
        log.debug("4k limit", exc_info=True)
    # 2.7.5: an image subtitle (PGS / VobSub) the viewer picked is burned into the picture, which needs a transcode:
    # only a stream this title really has, and an original (remux) request becomes a transcode within the grant.
    burn = 0
    try:
        want = int(body.get("burn") or 0)
    except (TypeError, ValueError):
        want = 0
    if want > 0 and any(t["key"] == "s%d" % want and t["kind"] == "image" for t in subtracks.tracks(dict(it))):
        if not grant.get("allow_transcode"):
            raise HTTPException(409, "Burned-in subtitles need a transcode, which this share does not allow")
        burn = want
        if profile == "remux":
            profile = _cap_profile(grant, "1080p", dict(it))
    now = int(time.time())
    jti = secrets.token_hex(8)
    payload = {"p": peer["id"], "i": item_id, "pr": profile, "ru": remote_user, "d": display, "e": now + TICKET_TTL,
               "j": jti, "ep": int(peer.get("ticket_epoch") or 0)}
    if burn:
        payload["bn"] = burn
    tok = _sign_ticket(payload)
    with db.tx() as c:
        c.execute("INSERT INTO peer_streams(jti, peer_id, remote_user, display, item_id, profile, started_at, last_seen) "
                  "VALUES(?,?,?,?,?,?,?,?)", (jti, peer["id"], remote_user, display or None, item_id, profile, now, now))
        if secrets.randbelow(50) == 0:
            c.execute("DELETE FROM peer_streams WHERE started_at<?", (now - 14 * 86400,))
    who = display or ("Person %s" % remote_user[-4:])
    useractivity.record("share_play", item=it, actor="%s via %s" % (who, peer.get("name") or "a shared server"),
                        device=profile, detail={"peer": peer.get("name"), "peer_id": peer["id"], "remote_user": remote_user,
                                                "person": who, "profile": profile})
    return {"ticket": tok, "profile": profile, "expires_at": payload["e"],
            "path": "/api/fed/play/%s/index.m3u8" % tok}


def get_ticket(tok: str):
    t = _parse_ticket(tok)
    if not t or int(t.get("e") or 0) < time.time():
        raise HTTPException(403, {"message": "This playback ticket has expired", "code": "ticket_expired"})
    peer = db.row("SELECT * FROM peers WHERE id=?", (t.get("p"),))
    if not peer or peer["status"] != "active" or int(peer.get("ticket_epoch") or 0) != int(t.get("ep") or 0):
        raise HTTPException(403, {"message": "Sharing has been stopped", "code": "peer_revoked"})
    it = db.row("SELECT library_id FROM items WHERE id=?", (t.get("i"),))
    grant = _grant(peer["id"], it["library_id"]) if it else None
    if not grant or not grant["can_stream"]:
        raise HTTPException(403, {"message": "This library is no longer shared", "code": "library_revoked"})
    row = db.row("SELECT ended_at FROM peer_streams WHERE jti=?", (t.get("j"),))
    if row and row["ended_at"]:
        raise HTTPException(403, {"message": "This stream was replaced by a newer one", "code": "stream_replaced"})
    _touch(peer, t, row is None)
    return {"tok": tok, "peer_id": peer["id"], "item_id": int(t["i"]), "profile": t["pr"], "remote_user": t.get("ru"),
            "display": t.get("d"), "jti": t.get("j"), "exp": int(t["e"]), "burn": int(t.get("bn") or 0)}


def _touch(peer, t, missing=False):
    now = time.time()
    j = t.get("j")
    with _ticket_lock:
        last = _touched.get(j, 0)
        if now - last < TOUCH_EVERY and not missing:
            return
        _touched[j] = now
        if len(_touched) > 5000:
            for k in [k for k, v in _touched.items() if now - v > 3600]:
                _touched.pop(k, None)
    try:
        with db.tx() as c:
            if missing:     # row pruned or lost: recreate so limits keep counting this stream
                c.execute("INSERT OR IGNORE INTO peer_streams(jti, peer_id, remote_user, display, item_id, profile, started_at, last_seen) "
                          "VALUES(?,?,?,?,?,?,?,?)", (j, peer["id"], t.get("ru"), t.get("d") or None, t.get("i"), t.get("pr"),
                                                      int(now), int(now)))
            c.execute("UPDATE peer_streams SET last_seen=? WHERE jti=?", (int(now), j))
    except Exception:
        log.debug("touch stream", exc_info=True)


def _peer_session(t, start=0, kick=True):
    from . import transcode
    it = db.row("SELECT * FROM items WHERE id=?", (t["item_id"],))
    if not it:
        raise HTTPException(404, "No such item")
    player = _peer_player(t["peer_id"], t.get("remote_user"), t.get("jti"))
    try:
        start = max(0, int(start or 0))
    except (TypeError, ValueError):
        start = 0
    try:
        sess = transcode.get_session(it, t["profile"], 0, 0, player, burn=int(t.get("burn") or 0))
        # 2.7.8: honor the viewer's resume start= (2.7.7 always kicked off at 0, so ExoPlayer
        # then sought mid-VOD and ffmpeg was restarted before the first 2K HEVC segment landed).
        if kick:             # 2.7.9: only the playlist request starts (or moves) the encode; a segment request does not
            transcode.kickoff(sess, start)
    except transcode.ServerBusy:                     # 2.12.4: this server's transcode limit is full
        raise HTTPException(429, {"message": "%s's server is busy, try again soon" % server_name(), "code": "busy"})
    except ValueError as e:
        raise HTTPException(409 if "remux" in str(e) else 429, str(e))
    return it, sess, transcode


def query_from_request(request: Request) -> str:
    """The query string from a playlist request, without a leading ?."""
    try:
        return str(request.url.query or "")
    except Exception:
        return ""


def with_request_query(src: str, request: Request) -> str:
    """2.7.8: keep start= (and the rest of the player query) on a shared-HLS redirect."""
    q = query_from_request(request)
    if not src or not q:
        return src
    return src + ("&" if "?" in src else "?") + q


def play_index(tok: str, request: Request):
    t = get_ticket(tok)
    try:
        start = int((request.query_params.get("start") if request is not None else 0) or 0)
    except (TypeError, ValueError, AttributeError):
        start = 0
    start = max(0, start)
    it, sess, transcode = _peer_session(t, start=start)
    need_init = transcode.split_profile(t["profile"])[1] == "hevc" or (
        t["profile"] == "remux" and transcode.remux_codec(it) == "hevc")
    init = ("init.mp4?audio=0") if need_init else None
    # 2.7.3: an H.264 remux is cut at the file's real keyframes, so the playlist must list those cut points. It used
    # to list even 2-second pieces, so the viewer asked for segments the remux never made (fragLoadError after ~2 s).
    bounds = transcode.remux_bounds(it) if (t["profile"] == "remux" and not need_init) else None
    play_start = max(0, int(getattr(sess, "start_seg", start) or 0))
    text = transcode.playlist(it, "?audio=0", bounds, init, start=play_start)
    text = _rewrite_playlist(text, "/api/fed/play/%s/" % tok)
    return PlainTextResponse(text, media_type="application/vnd.apple.mpegurl",
                             headers=_play_cors(request, no_store=True))


def play_status(tok: str, request: Request):
    """2.7.3: what this server is doing for one shared stream, for the viewing server's player overlay: the server's name,
    whether it is a remux or a transcode (and the quality), the encoder actually in use (the video card or software),
    and this server's own load. It starts nothing: a stream that has not begun yet just reports the plan."""
    from . import transcode as tc, sysstat
    t = get_ticket(tok)
    prof = t["profile"]
    pid = _peer_player(t["peer_id"], t.get("remote_user"), t.get("jti"))
    sess = None
    with tc._slock:
        for x in tc._sessions.values():
            if getattr(x, "player_id", "") == pid and x.item.get("id") == t["item_id"]:
                sess = x
                break
    mode = "remux" if prof == "remux" else "transcode"
    enc = None
    if sess is not None:
        enc = "copy" if mode == "remux" else (getattr(sess, "encoder", None) or "cpu")
    elif mode == "remux":
        enc = "copy"
    try:
        snap = sysstat.status()
    except Exception:
        snap = {}
    hw = dict(snap.get("hw") or {})
    out = {"ok": True, "server": server_name(), "version": __version__, "mode": mode, "profile": prof,
           "encoder": enc, "running": bool(sess is not None and sess.running()),
           "hw": {k: hw.get(k) for k in ("method", "label", "name", "mode", "streams")},
           "cpu": snap.get("cpu"), "ncpu": snap.get("ncpu"),
           "mem": {"used": (snap.get("mem") or {}).get("used", 0), "total": (snap.get("mem") or {}).get("total", 0)}}
    return JSONResponse(out, headers=_play_cors(request, no_store=True))


def _rewrite_playlist(text: str, prefix: str) -> str:
    out = []
    for line in text.splitlines():
        if line and not line.startswith("#") and "://" not in line:
            # relative segment or init
            name = line.split("?")[0].lstrip("./")
            qs = ""
            if "?" in line:
                qs = "?" + line.split("?", 1)[1]
            out.append(prefix + name + qs)
        else:
            out.append(line)
    return "\n".join(out) + "\n"


_PART_SEG = re.compile(r"^seg(\d{1,8})\.(m4s|ts)$")
_PART_INIT = re.compile(r"^init\d{0,8}\.mp4$")
FAR_SEG_WARN = 15          # segments (~30 s): a request this far from the playhead is logged
_far_logged = {}


def parse_part_name(name: str):
    """2.7.9: ('seg', n, 'm4s'|'ts') for seg<N>.<ext>, ('init', None, 'mp4') for init.mp4 / init<N>.mp4, else None.
    2.7.8 and before kept every digit of the whole name, so seg232.m4s ('m4s' has a 4) became segment 2324: every
    shared HEVC (fMP4) stream asked the sharing server for segments 10 times too far ahead and restarted ffmpeg."""
    name = (name or "").split("?")[0].split("/")[-1]
    m = _PART_SEG.match(name)
    if m:
        return ("seg", int(m.group(1)), m.group(2))
    if _PART_INIT.match(name):
        return ("init", None, "mp4")
    return None


def _warn_far(sess, num: int):
    """2.7.9: say so in the journal when a viewer asks for a segment far from where this stream is (a seek, or a
    numbering fault like the 2.7.8 one). At most one line per stream per 10 s."""
    try:
        cur = max(int(getattr(sess, "last_req", 0) or 0), int(getattr(sess, "start_seg", 0) or 0))
        if abs(num - cur) <= FAR_SEG_WARN or not getattr(sess, "last_req", 0):
            return
        now = time.time()
        sid = getattr(sess, "sid", "?")
        if now - _far_logged.get(sid, 0) < 10:
            return
        _far_logged[sid] = now
        if len(_far_logged) > 500:
            _far_logged.clear()
        log.warning("shared play %s: segment %d requested but the stream is at %d (start %s): a seek, or a numbering fault",
                    sid, num, cur, getattr(sess, "start_seg", "?"))
    except Exception:
        pass


def play_part(tok: str, name: str, request: Request):
    t = get_ticket(tok)
    it, sess, transcode = _peer_session(t, kick=False)
    if not sess.running():          # a live encode needs no kick (it also made one 'keeping start' log line per segment)
        transcode.kickoff(sess, 0)
    headers = _play_cors(request, no_store=True)
    part = parse_part_name(name)
    if part is None:
        raise HTTPException(404, "No such segment")
    if part[0] == "init":
        pth = sess.get_init(0)
        if not pth:
            raise HTTPException(500, "Transcode failed")
        return Response(pth.read_bytes(), media_type="video/mp4", headers=headers)
    num, ext = part[1], part[2]
    if num >= getattr(sess, "nseg", 10 ** 9):
        raise HTTPException(404, "No such segment")
    _warn_far(sess, num)
    pth = sess.get_segment(num)
    if not pth:
        raise HTTPException(500, "Transcode failed")
    try:
        data = pth.read_bytes()
    except FileNotFoundError:
        raise HTTPException(503, "Segment expired, retry")
    ctype = "video/iso.segment" if ext == "m4s" else "video/mp2t"
    return Response(data, media_type=ctype, headers=headers)


def _play_cors(request: Request, no_store=False) -> dict:
    """2.7: a ticket is the credential and no cookie is involved, so any origin may play it (no credentials mode).
    This also works when the other server's people reach it by more than one address."""
    h = {"Access-Control-Allow-Origin": "*", "Vary": "Origin"}
    if no_store:
        h["Cache-Control"] = "private, no-store"
    return h


def cors_preflight(request: Request):
    h = {"Access-Control-Allow-Methods": "GET, POST, OPTIONS",
         "Access-Control-Allow-Headers": "Content-Type, Range, X-Movinite-Server, X-Movinite-Key, X-Movinite-Date, "
                                          "X-Movinite-Nonce, X-Movinite-Signature",
         "Access-Control-Allow-Origin": "*", "Access-Control-Max-Age": "600"}
    return Response(status_code=204, headers=h)


# ---- B: start play for a local user -----------------------------------------
def remote_user_id(user_id) -> str:
    """An opaque, stable id for one of this server's people, so the other server can tell them apart (and limit
    them) without learning user ids. Not reversible without this server's key."""
    mac = hmac.new(keys.derive_key("fed-remote-user/v1"), str(int(user_id)).encode(), hashlib.sha256).hexdigest()
    return "u-" + mac[:8]


def start_remote_play(user, local_item_id: int, profile: str, request: Request, my_base: str = "", caps=None, burn=0) -> dict:
    it = local_item(-int(local_item_id) if local_item_id < 0 else local_item_id, user)
    # local_item expects the positive remote_items.id
    if local_item_id < 0:
        it = local_item(-local_item_id, user)
    if not it:
        raise HTTPException(404, "No such item")
    rl = get_remote_lib(it["library_id"], user)
    peer = db.row("SELECT * FROM peers WHERE id=?", (rl["peer_id"],))
    if not peer or not peer.get("url") or peer["status"] != "active":
        raise HTTPException(503, "That server is not reachable right now")
    payload = {"item": it["remote_item_id"], "profile": profile or "1080p",
               "remote_user": remote_user_id(user["id"]),
               "display": (user.get("username") or "user") if peer.get("expose_names", 1) else ""}
    try:
        if int(burn or 0) > 0:      # 2.7.5: burn this image subtitle stream into the picture (the sharing server checks it)
            payload["burn"] = int(burn)
    except (TypeError, ValueError):
        pass
    if caps:       # 2.7.4: this device's screen / decoder limits, so the sharing server holds the line too
        try:
            payload["caps"] = {"disp": int(caps.get("disp") or 0), "dec": int(caps.get("dec") or 0),
                               "nocap": 1 if int(caps.get("nocap") or 0) else 0, "soft": 1 if int(caps.get("soft") or 0) else 0,
                               "hsm": 0 if str(caps.get("hsm", 1)) in ("0", "False") else 1}
        except (TypeError, ValueError):
            pass
    try:
        _st, data, _h = call(peer["url"], "POST", "/api/fed/tickets", obj=payload, timeout=20)
    except FedError as e:
        if e.status_code == 403 and (e.code == "peer_revoked" or "not active" in str(e.detail).lower()):
            _note_remote_state(peer["id"], "revoked_by_remote", str(e.detail)[:200])
            raise HTTPException(403, "%s stopped sharing with this server" % (peer.get("name") or "That server"))
        if e.status_code == 429:
            raise HTTPException(429, str(e.detail) or "That server is busy right now, try again soon")
        raise
    ticket = data.get("ticket")
    if not ticket:
        raise HTTPException(502, "The other server did not start playback")
    use_proxy = bool(peer.get("proxy"))
    if (peer.get("proxy") in (None, 0)) and urlparse(peer["url"]).scheme == "https":
        use_proxy = False
    if urlparse(peer["url"]).scheme == "http" and not is_lan_host(urlparse(peer["url"]).hostname or ""):
        use_proxy = True
    a_path = data.get("path") or ("/api/fed/play/%s/index.m3u8" % ticket)
    with _ticket_lock:      # 2.7.3: so the player overlay can ask the sharing server what it is doing for this stream
        _tickets["last:%s:%s" % (user["id"], int(local_item_id))] = {
            "base": peer["url"].rstrip("/") + a_path.rsplit("/", 1)[0], "peer_id": peer["id"], "peer_name": peer.get("name"),
            "profile": data.get("profile") or profile, "exp": int(time.time()) + TICKET_TTL}
    if use_proxy:
        src = "/api/sharing/proxy/%s/index.m3u8" % ticket
        # remember how to reach A
        with _ticket_lock:
            _tickets["proxy:" + ticket] = {"url": peer["url"].rstrip("/") + a_path.rsplit("/", 1)[0],
                                           "peer_id": peer["id"], "exp": int(time.time()) + TICKET_TTL}
    else:
        src = peer["url"].rstrip("/") + a_path
    # 2.7.7: record this play on the viewing server (HLS and progress used to skip Activity because the
    # request guard only matched positive item ids, and start_remote_play never called touch).
    try:
        ip = netutil.client_ip(request) if request is not None else None
        ua = ""
        try:
            ua = request.headers.get("user-agent") if request is not None else ""
        except Exception:
            ua = ""
        useractivity.touch(user, it, "shared", data.get("profile") or profile, "", ip,
                           auth._device_name(ua), extra={"peer": peer.get("name")})
    except Exception:
        log.debug("viewer share play activity", exc_info=True)
    return {"src": src, "ticket": ticket, "proxy": use_proxy, "profile": data.get("profile") or profile,
            "peer_name": peer.get("name")}


def remote_stream_status(user, item_id: int) -> dict:
    """2.7.3: the viewing side of the player overlay for a shared title: who is sharing it and what that server is doing
    for this stream (asked of the sharing server with the stream's own ticket; older servers have no answer)."""
    with _ticket_lock:
        meta = _tickets.get("last:%s:%s" % (user["id"], int(item_id)))
    if not meta or meta["exp"] < time.time():
        return {"shared": True, "peer_name": None, "remote": None}
    out = {"shared": True, "peer_name": meta.get("peer_name"), "profile": meta.get("profile"), "remote": None}
    req = urllib.request.Request(meta["base"] + "/status.json", headers={"User-Agent": "Movinite/%s" % __version__, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=6) as resp:
            d = json.loads(resp.read().decode())
        if isinstance(d, dict) and d.get("ok"):
            out["remote"] = d
    except Exception:
        pass
    return out


def proxy_part(ticket: str, name: str, request: Request):
    with _ticket_lock:
        meta = _tickets.get("proxy:" + ticket)
    if not meta or meta["exp"] < time.time():
        raise HTTPException(403, "This playback ticket has expired")
    if ".." in name.split("/") or name.startswith("/"):
        raise HTTPException(400, "Bad path")
    url = meta["url"].rstrip("/") + "/" + name
    # 2.7.1: pass the query string on. A segment address carries ?audio=..&... and the other server answered 404
    # without it, so a proxied shared movie got its playlist and then no video.
    qs = str(request.url.query or "")
    if qs:
        url += "?" + qs
    req = urllib.request.Request(url, headers={"User-Agent": "Movinite/%s" % __version__})
    try:
        resp = urllib.request.urlopen(req, timeout=30)
        data = resp.read()
        ctype = resp.headers.get("Content-Type") or "application/octet-stream"
        if name.endswith("m3u8") or "mpegurl" in ctype:
            text = data.decode()
            prefix = "/api/sharing/proxy/%s/" % ticket
            # rewrite A-absolute and relative URIs onto our proxy
            lines = []
            base = meta["url"].rstrip("/") + "/"
            for line in text.splitlines():
                if line and not line.startswith("#"):
                    if line.startswith(base):
                        line = prefix + line[len(base):]
                    elif "/api/fed/play/" in line:
                        # 2.7.1: the sharer writes path-absolute segment lines (/api/fed/play/<ticket>/seg0.ts?..);
                        # 2.7.0 treated them as relative and asked for api/fed/play/... under the ticket -> 404
                        line = prefix + line.rsplit("/", 1)[-1]
                    elif "://" not in line:
                        line = prefix + line.lstrip("./")
                lines.append(line)
            return PlainTextResponse("\n".join(lines) + "\n", media_type="application/vnd.apple.mpegurl",
                                     headers={"Cache-Control": "private, no-store"})
        return Response(data, media_type=ctype, headers={"Cache-Control": "private, no-store"})
    except urllib.error.HTTPError as e:
        try:
            why = e.read()[:160].decode("utf-8", "replace")
        except Exception:
            why = ""
        log.info("proxy %s -> %s %s", name.split("?")[0], e.code, why)
        raise HTTPException(e.code, "The other server closed this stream")
    except Exception:
        raise HTTPException(502, "Could not reach the other server")


# ---- revoke / admin lists ---------------------------------------------------
def list_peers():
    out = []
    for p in db.rows("SELECT * FROM peers ORDER BY name COLLATE NOCASE"):
        grants, live = [], _active_peer_streams(p["id"])
        for g in db.rows("SELECT g.*, l.name, l.kind FROM peer_grants g JOIN libraries l ON l.id=g.library_id WHERE g.peer_id=?",
                         (p["id"],)):
            grants.append({"library_id": g["library_id"], "name": g["name"], "kind": g["kind"],
                           "can_stream": bool(g["can_stream"]), "can_download": bool(g["can_download"]),
                           "max_quality": g["max_quality"], "max_streams": g["max_streams"],
                           "max_mbps": g["max_mbps"], "allow_transcode": bool(g["allow_transcode"]),
                           "max_streams_per_user": g.get("max_streams_per_user") or 1})
        remotes = list_remote_libraries(p["id"])
        out.append({
            "id": p["id"], "server_id": p["server_id"], "name": p["name"], "url": p["url"],
            "fingerprint": _fp(p["server_id"]), "direction": p["direction"], "status": p["status"],
            "created_at": p["created_at"], "last_seen": p["last_seen"], "last_error": p["last_error"],
            "proxy": bool(p.get("proxy")), "grants": grants, "live_streams": live, "remote": remotes,
            "remote_state": p.get("remote_state") or "ok", "shared_by": p.get("shared_by"),
            "expose_names": bool(p.get("expose_names", 1)),
        })
    return out


def _fp(server_id: str) -> str:
    s = server_id or ""
    return "MOVI-%s-%s-%s" % (s[0:4], s[4:8], s[8:12]) if len(s) >= 12 else s


def _notify_revoked(peer):
    """Best effort: tell the other server at once (it also finds out on its next sync or play)."""
    if not peer.get("url"):
        return

    def _go():
        try:
            call(peer["url"], "POST", "/api/fed/revoked", obj={"reason": "stopped"}, timeout=8)
        except Exception:
            log.debug("revoke notice failed", exc_info=True)
    threading.Thread(target=_go, daemon=True, name="fed-revoked").start()


def _settle_peer(c, peer_id: int):
    """2.7.1: one place that decides what a peer row is after something was removed. The row serves BOTH directions
    (what I share to them, and what they share to me), so stopping one direction must never cut the other:
      both lists non-empty -> 'both' / active;  only theirs -> 'incoming' / active;  only mine -> 'outgoing' / active;
      nothing left -> status 'revoked'.  (2.7.0 revoked the whole row, which cut off the libraries still shared to me.)"""
    recv = c.execute("SELECT COUNT(*) FROM remote_libraries WHERE peer_id=? AND hidden_at IS NULL", (peer_id,)).fetchone()[0]
    out = c.execute("SELECT COUNT(*) FROM peer_grants WHERE peer_id=?", (peer_id,)).fetchone()[0]
    if recv and out:
        c.execute("UPDATE peers SET direction='both', status='active' WHERE id=?", (peer_id,))
    elif recv:
        c.execute("UPDATE peers SET direction='incoming', status='active' WHERE id=?", (peer_id,))
    elif out:
        c.execute("UPDATE peers SET direction='outgoing', status='active' WHERE id=?", (peer_id,))
    else:
        c.execute("UPDATE peers SET status='revoked' WHERE id=?", (peer_id,))
    return recv, out


def stop_sharing(admin, peer_id: int, library_id: int = None):
    peer = db.row("SELECT * FROM peers WHERE id=?", (peer_id,))
    if not peer:
        raise HTTPException(404, "No such peer")
    with db.tx() as c:
        if library_id:
            c.execute("DELETE FROM peer_grants WHERE peer_id=? AND library_id=?", (peer_id, library_id))
        else:
            c.execute("DELETE FROM peer_grants WHERE peer_id=?", (peer_id,))
        _recv, out = _settle_peer(c, peer_id)
        if not out:
            c.execute("UPDATE peers SET ticket_epoch=ticket_epoch+1 WHERE id=?", (peer_id,))
    # revoking is immediate: tickets carry the epoch, and the peer's running transcodes are stopped now
    ended = _end_streams(peer_id, library_id=library_id, why="revoked")
    _notify_revoked(peer)
    useractivity.record("share_stop", user=admin,
                        detail={"peer": peer.get("name"), "library_id": library_id, "streams_ended": ended})
    return {"ok": True}


def _drop_remote_libs(c, peer_id: int):
    for r in c.execute("SELECT id FROM remote_libraries WHERE peer_id=?", (peer_id,)).fetchall():
        c.execute("DELETE FROM remote_items WHERE remote_library_id=?", (r[0],))
    c.execute("DELETE FROM remote_libraries WHERE peer_id=?", (peer_id,))


def _remote_stopped(peer_id: int, record=True):
    """The other server stopped sharing with us. The libraries leave this server at once (2.7.0 kept them playable-looking
    until the admin pressed Remove); a dismissible notice (peers.remote_state) says why they went."""
    peer = db.row("SELECT * FROM peers WHERE id=?", (peer_id,))
    if not peer:
        return
    names = [r["name"] for r in db.rows("SELECT name FROM remote_libraries WHERE peer_id=? AND hidden_at IS NULL", (peer_id,))]
    with db.tx() as c:
        _drop_remote_libs(c, peer_id)
        c.execute("UPDATE peers SET remote_state='revoked_by_remote', last_error=?, last_seen=? WHERE id=?",
                  ("%s stopped sharing" % (peer.get("name") or "The other server"), int(time.time()), peer_id))
        _settle_peer(c, peer_id)
    if record:
        useractivity.record("share_revoked", actor=peer.get("name"),
                            detail={"peer": peer.get("name"), "libraries": [n for n in names if n][:10]})


def remove_remote(admin, remote_lib_id: int, tell=True):
    rl = db.row("SELECT rl.*, p.url, p.name AS peer_name, p.server_id FROM remote_libraries rl "
                "JOIN peers p ON p.id=rl.peer_id WHERE rl.id=?", (abs(int(remote_lib_id)),))
    if not rl:
        raise HTTPException(404, "No such shared library")
    with db.tx() as c:
        c.execute("DELETE FROM remote_items WHERE remote_library_id=?", (rl["id"],))
        left = c.execute("SELECT COUNT(*) FROM remote_libraries WHERE peer_id=? AND hidden_at IS NULL AND id<>?",
                         (rl["peer_id"], rl["id"])).fetchone()[0]
        if left:
            # others from this server remain: keep a tombstone so a later sync does not quietly bring this one back
            c.execute("UPDATE remote_libraries SET hidden_at=?, visible_to=? WHERE id=?",
                      (int(time.time()), DECLINED, rl["id"]))
        else:
            c.execute("DELETE FROM remote_libraries WHERE peer_id=?", (rl["peer_id"],))
        _settle_peer(c, rl["peer_id"])
    # 2.7.1: tell the other server once, when the last of its libraries goes (2.7.0 sent one notice per library,
    # and the second one was refused with a 403 and logged as an error).
    if tell and not left and rl.get("url"):
        try:
            call(rl["url"], "POST", "/api/fed/leave", obj={"reason": "removed"}, timeout=10)
        except HTTPException as e:
            if e.status_code == 403:
                log.info("leave notice: %s already had us marked as not active", rl.get("peer_name"))
            else:
                log.warning("leave notice to %s failed: %s", rl.get("peer_name"), e.detail)
        except Exception as e:
            log.warning("leave notice to %s failed: %s", rl.get("peer_name"), e)
    useractivity.record("share_remove", user=admin, detail="removed libraries from %s" % rl.get("peer_name"))
    return {"ok": True}


def set_visible(admin, remote_lib_id: int, user_ids):
    rl = db.row("SELECT * FROM remote_libraries WHERE id=?", (abs(int(remote_lib_id)),))
    if not rl:
        raise HTTPException(404, "No such shared library")
    vis = None if not user_ids else json.dumps([int(x) for x in user_ids])
    with db.tx() as c:
        c.execute("UPDATE remote_libraries SET visible_to=? WHERE id=?", (vis, rl["id"]))
    return {"ok": True}


def set_expose_names(admin, peer_id: int, expose: bool):
    """B: whether the sharer's admin sees this server's people by name (otherwise only 'a viewer on <server>').
    Applies to plays from now on."""
    if not db.row("SELECT id FROM peers WHERE id=?", (peer_id,)):
        raise HTTPException(404, "No such server")
    with db.tx() as c:
        c.execute("UPDATE peers SET expose_names=? WHERE id=?", (1 if expose else 0, peer_id))
    return {"ok": True, "expose_names": bool(expose)}


def set_proxy(admin, peer_id: int, proxy: bool):
    with db.tx() as c:
        if not c.execute("SELECT id FROM peers WHERE id=?", (peer_id,)).fetchone():
            raise HTTPException(404, "No such peer")
        c.execute("UPDATE peers SET proxy=? WHERE id=?", (1 if proxy else 0, peer_id))
    return {"ok": True}


QUALITIES = ("480p", "720p", "1080p", "original")


def set_grants(admin, peer_id: int, grants: list):
    """Edit what is shared with a server: which libraries, the quality cap and the stream limits (2.7.1).
    Libraries that stay keep every setting the request does not name (2.7.0 reset streams-per-person to 1 and
    silently dropped downloads); libraries that are taken off end their running streams at once."""
    peer = db.row("SELECT * FROM peers WHERE id=?", (peer_id,))
    if not peer:
        raise HTTPException(404, "No such peer")
    if peer["status"] != "active":
        raise HTTPException(400, "That server is not connected any more")
    if not isinstance(grants, list):
        raise HTTPException(400, "Pick the libraries to share")

    def _int(v, d, lo, hi):
        try:
            return max(lo, min(int(v), hi))
        except (TypeError, ValueError):
            return d
    cur = {g["library_id"]: g for g in db.rows("SELECT * FROM peer_grants WHERE peer_id=?", (peer_id,))}
    wanted = {}
    for g in grants:
        try:
            lid = int(g["library_id"])
        except (KeyError, TypeError, ValueError):
            raise HTTPException(400, "Bad library")
        if lid <= 0 or not db.row("SELECT id FROM libraries WHERE id=?", (lid,)):
            raise HTTPException(400, "Unknown library %s" % lid)
        if db.row("SELECT id FROM libraries WHERE id=? AND kind='photos'", (lid,)):
            raise HTTPException(400, "Photo libraries can't be shared with another server")   # 2.11
        old = cur.get(lid) or {}
        q = str(g.get("max_quality") or old.get("max_quality") or "1080p").lower()
        if q not in QUALITIES:
            raise HTTPException(400, "Unknown quality %s" % q)
        wanted[lid] = {
            "can_stream": 0 if g.get("can_stream") in (0, False, "0") else 1,
            "can_download": 1 if g.get("can_download", old.get("can_download", 0)) else 0,
            "max_quality": q,
            "max_streams": _int(g.get("max_streams", old.get("max_streams")), 2, 1, 20),
            "max_streams_per_user": _int(g.get("max_streams_per_user", old.get("max_streams_per_user")), 1, 1, 10),
            "max_mbps": _int(g.get("max_mbps", old.get("max_mbps")), 20, 1, 1000),
            "allow_transcode": 0 if g.get("allow_transcode", old.get("allow_transcode", 1)) in (0, False, "0") else 1,
        }
    removed = [lid for lid in cur if lid not in wanted]
    added = [lid for lid in wanted if lid not in cur]
    with db.tx() as c:
        for lid in removed:
            c.execute("DELETE FROM peer_grants WHERE peer_id=? AND library_id=?", (peer_id, lid))
        for lid, w in wanted.items():
            if lid in cur:
                c.execute("UPDATE peer_grants SET can_stream=?, can_download=?, max_quality=?, max_streams=?, "
                          "max_streams_per_user=?, max_mbps=?, allow_transcode=? WHERE peer_id=? AND library_id=?",
                          (w["can_stream"], w["can_download"], w["max_quality"], w["max_streams"],
                           w["max_streams_per_user"], w["max_mbps"], w["allow_transcode"], peer_id, lid))
            else:
                c.execute("INSERT INTO peer_grants(peer_id, library_id, can_stream, can_download, max_quality, max_streams, "
                          "max_streams_per_user, max_mbps, allow_transcode) VALUES(?,?,?,?,?,?,?,?,?)",
                          (peer_id, lid, w["can_stream"], w["can_download"], w["max_quality"], w["max_streams"],
                           w["max_streams_per_user"], w["max_mbps"], w["allow_transcode"]))
        _recv, out = _settle_peer(c, peer_id)
        if not out:
            c.execute("UPDATE peers SET ticket_epoch=ticket_epoch+1 WHERE id=?", (peer_id,))
    ended = 0
    for lid in removed:
        ended += _end_streams(peer_id, library_id=lid, why="revoked")
    if removed:
        _notify_revoked(peer)
    useractivity.record("share_edit", user=admin, detail={
        "peer": peer.get("name"), "libraries": len(wanted), "added": len(added), "removed": len(removed),
        "streams_ended": ended})
    return {"ok": True, "streams_ended": ended, "peers": list_peers()}


def leave_incoming(peer):
    """The other server is leaving (it removed what I shared to it). Drop my grants for it, end its streams and refuse its
    tickets -- but if it still shares libraries TO me, that direction stays up (2.7.0 revoked the whole row and cut me off)."""
    now = int(time.time())
    with db.tx() as c:
        c.execute("DELETE FROM peer_grants WHERE peer_id=?", (peer["id"],))
        c.execute("UPDATE peers SET last_seen=?, ticket_epoch=ticket_epoch+1 WHERE id=?", (now, peer["id"]))
        _settle_peer(c, peer["id"])
    _end_streams(peer["id"], why="left")
    useractivity.record("share_left", detail={"peer": peer.get("name"), "fingerprint": _fp(peer.get("server_id"))},
                        actor=peer.get("name"))
    return {"ok": True}


def revoked_by_remote(peer):
    """The other server says it stopped sharing (all of it, or some libraries). Look at what it still offers: whatever it
    no longer offers goes away from this server at once. Done in the background so the notice returns quickly."""
    pid = peer["id"]

    def _go():
        try:
            sync_peer(pid)
        except Exception:
            log.debug("sync after stop notice", exc_info=True)
    threading.Thread(target=_go, daemon=True, name="fed-after-notice").start()
    return {"ok": True}


def dismiss_peer(admin, peer_id: int):
    """B: clear the notice of a server that stopped sharing (or whose identity changed), and any libraries still listed."""
    peer = db.row("SELECT * FROM peers WHERE id=?", (peer_id,))
    if not peer:
        raise HTTPException(404, "No such server")
    for rl in db.rows("SELECT id FROM remote_libraries WHERE peer_id=? AND hidden_at IS NULL", (peer_id,)):
        remove_remote(admin, rl["id"], tell=False)
    with db.tx() as c:
        c.execute("DELETE FROM remote_libraries WHERE peer_id=?", (peer_id,))
        c.execute("UPDATE peers SET remote_state='ok', last_error=NULL WHERE id=?", (peer_id,))
        _settle_peer(c, peer_id)
    return {"ok": True}


def repair_peers():
    """2.7.1, runs at every start and is safe to repeat. Puts right the rows that 2.7.0's stop/leave bugs left behind:
      - a server that still shares libraries to me but whose row was marked 'revoked' (its leave notice cut both
        directions) becomes active again;
      - libraries still listed from a server that told us it stopped sharing are removed;
      - a stale 'revoked_by_remote' flag with nothing left to show is cleared after the notice is kept once."""
    fixed = []
    for p in db.rows("SELECT * FROM peers"):
        pid = p["id"]
        recv = db.row("SELECT COUNT(*) n FROM remote_libraries WHERE peer_id=? AND hidden_at IS NULL", (pid,))["n"]
        if (p.get("remote_state") or "ok") == "revoked_by_remote" and recv:
            with db.tx() as c:
                _drop_remote_libs(c, pid)
                _settle_peer(c, pid)
            fixed.append((pid, "removed libraries of a server that stopped sharing"))
        elif p["status"] == "revoked" and recv and (p.get("remote_state") or "ok") == "ok":
            with db.tx() as c:
                _settle_peer(c, pid)
            fixed.append((pid, "re-activated: it still shares libraries to this server"))
    for pid, what in fixed:
        log.info("repair peers: %s -> %s", pid, what)
    return fixed


# ---- 2.7.1 health: a cheap signed check of each server that shares with me, so the dot tells the truth ------------
def _health_job(pid: int):
    failed = False
    try:
        check_health(pid)
    except Exception:
        failed = True
        log.debug("health check %s", pid, exc_info=True)
    finally:
        with _health_lock:
            h = _health.setdefault(pid, {})
            h["busy"] = False
            h["failed"] = failed or h.get("failed_state", False)


def health_refresh(force=False):
    """Start a background check for every server that shares with me and was not checked recently. Never blocks."""
    now = time.time()
    try:
        peers = db.rows("SELECT id FROM peers WHERE status='active' AND url IS NOT NULL "
                        "AND (direction='incoming' OR direction='both')")
    except Exception:
        return
    for p in peers:
        pid = p["id"]
        with _health_lock:
            h = _health.setdefault(pid, {})
            gap = 30 if h.get("failed") else HEALTH_MIN_GAP_S
            if h.get("busy") or (not force and now - h.get("at", 0) < gap):
                continue
            h["busy"] = True
            h["at"] = now
        threading.Thread(target=_health_job, args=(pid,), daemon=True, name="fed-health").start()


def check_health(pid: int):
    """One signed GET /api/fed/libraries. Success = online; a connection failure = unreachable; a 403 = it stopped sharing.
    If what it offers changed (a library added or removed, or an item count moved) the catalog is synced now."""
    peer = db.row("SELECT * FROM peers WHERE id=?", (pid,))
    if not peer or peer["status"] != "active" or not peer.get("url") or peer["direction"] == "outgoing":
        return
    try:
        _st, data, _h = call(peer["url"], "GET", "/api/fed/libraries", timeout=HEALTH_TIMEOUT_S)
    except HTTPException as e:
        code = getattr(e, "code", None)
        if e.status_code == 403 and (code == "peer_revoked" or "not active" in str(e.detail).lower()):
            _remote_stopped(pid)
        elif e.status_code in (502, 503, 504):
            _soft_state(pid, "unreachable", str(e.detail)[:200])
            with _health_lock:
                _health.setdefault(pid, {})["failed_state"] = True
        return
    now = int(time.time())
    libs = data if isinstance(data, list) else ((data or {}).get("libraries") or [])
    offered = {int(l["id"]): int(l.get("item_count") or 0) for l in libs}
    mine = {r["remote_library_id"] for r in db.rows("SELECT remote_library_id FROM remote_libraries WHERE peer_id=?", (pid,))}
    with _health_lock:
        h = _health.setdefault(pid, {})
        before = h.get("counts")
        h["ok"] = now
        h["failed_state"] = False
        h["counts"] = offered
    _soft_state(pid, "ok", None)
    if set(offered) != mine or (before is not None and before != offered):
        sync_peer(pid)


def _soft_state(pid: int, state: str, err):
    """ok <-> unreachable only; never overwrites 'revoked_by_remote' or 'identity_changed'."""
    now = int(time.time())
    with db.tx() as c:
        if state == "ok":
            c.execute("UPDATE peers SET last_seen=?, last_error=NULL, remote_state='ok' "
                      "WHERE id=? AND remote_state IN ('ok','unreachable')", (now, pid))
        else:
            c.execute("UPDATE peers SET last_error=?, remote_state=? WHERE id=? AND remote_state IN ('ok','unreachable')",
                      (err, state, pid))
    push.peer_state(pid, state, err)           # 2.7.6


def identity_payload() -> dict:
    return {
        "name": server_name(),
        "server_id": keys.server_id() if keys.ensure() else None,
        "fingerprint": keys.fingerprint() if keys.ensure() else None,
        "version": __version__,
    }


def set_server_name(admin, name: str):
    name = (name or "").strip()[:80]
    settings.put("server_name", name)
    return {"ok": True, "name": server_name(), "fingerprint": keys.fingerprint() if keys.ensure() else None}
