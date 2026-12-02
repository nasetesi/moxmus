"""2.9.5: is this viewer on the server's own network, but reaching it the long way round?

On 2026-12-01 a 4K film buffered in a browser two rooms from the server: the page was opened through the
public name, so the video went out to the proxy service on the internet and back in (about 5 Mbps), while
the server's LAN address gave 57 MB/s. A page loaded over https cannot test or switch to an http LAN
address by itself, so the server works it out and the page offers the link.

How: every few hours the server asks its own public address "which address do you see me coming from?"
(/api/whoami-ip, answered only for a one-time code this process made up). That is the public address of
the network the server sits in. A signed-in viewer who arrives through the trusted proxy from the same
public address is on that network. IPv4: the same address. IPv6: the same /56 (2.9.6; it was /64, which
is one VLAN -- a TV on another VLAN behind the same router has another /64 of the same delegated prefix).

Nothing here changes how anyone connects. No outside service is asked.
"""
import hmac
import ipaddress
import json
import logging
import secrets
import threading
import time
import urllib.request

from . import discover, netutil, settings

log = logging.getLogger("media-server.samenet")
PROBE_EVERY_S = 6 * 3600
RETRY_S = 600
KEEP = 4                      # the last few answers (IPv4 and IPv6 can both turn up)
MAX_AGE_S = 7 * 86400
KEY = "self_public_ips"
V6_PREFIX = 56                # 2.9.6: the usual size of the prefix a router is given; settings same_network_v6_prefix (48-64)
_lock = threading.Lock()
_state = {"nonce": "", "ips": None, "last_try": 0.0}


def _load():
    if _state["ips"] is None:
        try:
            raw = json.loads(settings.get(KEY) or "[]")
            _state["ips"] = [{"ip": str(x["ip"]), "at": float(x["at"])} for x in raw if x.get("ip")]
        except Exception:
            _state["ips"] = []
    return _state["ips"]


def public_ips(now=None):
    """The server's own public addresses seen recently (strings)."""
    now = time.time() if now is None else now
    with _lock:
        return [x["ip"] for x in _load() if now - x["at"] < MAX_AGE_S]


def _public(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return None
    if a.is_private or a.is_loopback or a.is_link_local or a.is_multicast or a.is_unspecified or a.is_reserved:
        return None
    return a


def note_public_ip(ip, now=None):
    now = time.time() if now is None else now
    a = _public(ip)
    if a is None:
        return False
    with _lock:
        ips = [x for x in _load() if x["ip"] != str(a)]
        ips.append({"ip": str(a), "at": now})
        _state["ips"] = ips[-KEEP:]
        try:
            settings.put(KEY, json.dumps(_state["ips"]))
        except Exception:
            log.exception("samenet save")
    return True


def v6_prefix():
    try:
        n = int(settings.get("same_network_v6_prefix", V6_PREFIX) or V6_PREFIX)
    except (TypeError, ValueError):
        n = V6_PREFIX
    return max(48, min(64, n))


def same_network(client_ip, now=None):
    """True when client_ip is the server's own public address (IPv6: the same /56, see v6_prefix)."""
    c = _public(client_ip)
    if c is None:
        return False
    bits = v6_prefix()
    for ip in public_ips(now):
        s = _public(ip)
        if s is None or s.version != c.version:
            continue
        if c.version == 4 and c == s:
            return True
        if c.version == 6 and ipaddress.ip_network("%s/%d" % (c, bits), strict=False) == ipaddress.ip_network("%s/%d" % (s, bits), strict=False):
            return True
    return False


def new_nonce():
    with _lock:
        _state["nonce"] = secrets.token_urlsafe(18)
        return _state["nonce"]


def nonce_ok(n):
    with _lock:
        cur = _state["nonce"]
    return bool(cur) and bool(n) and hmac.compare_digest(str(n), cur)


def probe(fetch=None):
    """Ask our own public address which address it sees us coming from. Returns the address or None."""
    base = (settings.get("public_url") or "").strip().rstrip("/")
    _state["last_try"] = time.time()
    if not base.lower().startswith("https://"):
        return None
    n = new_nonce()
    url = base + "/api/whoami-ip?n=" + n
    try:
        if fetch is None:
            req = urllib.request.Request(url, headers={"User-Agent": "moxmus-self-check", "Accept": "application/json"})
            with urllib.request.urlopen(req, timeout=8) as r:
                body = r.read(2000).decode("utf-8", "replace")
        else:
            body = fetch(url)
        ip = str(json.loads(body).get("ip") or "")
    except Exception as e:
        log.info("self check through %s failed: %s", base, str(e)[:120])
        return None
    finally:
        with _lock:
            _state["nonce"] = ""              # one use
    if note_public_ip(ip):
        log.info("this server's public address, as %s sees it: %s", base, ip)
        return ip
    return None


def lan_url():
    addrs = discover._addresses()
    return ("http://%s:%d" % (addrs[0], discover.listen_port())) if addrs else None


def hint(peer, headers):
    """{"same": True, "url": "http://<lan address>:<port>"} for a viewer on our network who came through the
    proxy; {"same": False} for everyone else (a direct LAN connection needs no hint)."""
    no = {"same": False}
    try:
        if str(settings.get("same_network_hint", "1")).strip().lower() in ("0", "false", "off", "no"):
            return no
        if not peer or not netutil._is_trusted(peer, netutil.trusted_nets()):
            return no                         # connected straight to us: already on the short path
        if not (headers.get("cf-connecting-ip") or headers.get("x-real-ip") or headers.get("x-forwarded-for")):
            return no
        if not same_network(netutil.client_ip_from(peer, headers)):
            return no
        url = lan_url()
        return {"same": True, "url": url} if url else no
    except Exception:
        log.exception("samenet hint")
        return no


def loop(stop):
    for _ in range(40):
        if stop():
            return
        time.sleep(1)
    while not stop():
        try:
            got = probe()
        except Exception:
            log.exception("samenet probe")
            got = None
        wait = PROBE_EVERY_S if got else RETRY_S
        for _ in range(int(wait)):
            if stop():
                return
            time.sleep(1)
