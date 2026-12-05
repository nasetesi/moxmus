"""2.12.0: built-in HTTPS next to plain HTTP -- local CA + server certificate (files, permissions, names, renewal on
address change), a real uvicorn with both listeners (TLS handshake and chain check against the downloaded CA,
/api/tls/info fingerprints, cookies, links, turning it off and on, a new certificate without a restart, an own
certificate and a broken one, a busy port, MS_HTTPS=off), and the update.sh / install.sh pieces.

    python3 tests/test_v2120.py
"""
import datetime
import hashlib
import http.cookies
import json
import os
import socket
import ssl
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v2120-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
os.environ.pop("MS_HTTPS", None)
from app import auth, db, tls, version  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def mode(p):
    return stat.S_IMODE(os.stat(p).st_mode)


from cryptography import x509  # noqa: E402
from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec  # noqa: E402
from cryptography.x509.oid import NameOID  # noqa: E402


# ------------------------------------------------------------------------------------------------ unit
def unit():
    print("2.12.0 certificates (unit)")
    check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 12, 0), "version is 2.12.0 or later (%s)" % version.__version__)
    db.migrate()
    ca, _ = tls.ensure_ca()
    check(tls.CA_PEM.is_file() and tls.CA_KEY.is_file(), "local CA made on first use")
    check(mode(tls.TLS_DIR) == 0o700 and mode(tls.TLS_DIR.parent) == 0o700, "tls folder and secrets folder are 0700")
    bc = ca.extensions.get_extension_for_class(x509.BasicConstraints).value
    check(bc.ca and bc.path_length == 0, "CA: basicConstraints CA, pathlen 0")
    check((ca.not_valid_after_utc - ca.not_valid_before_utc).days >= 3640, "CA valid about 10 years")
    ca2, _ = tls.ensure_ca()
    check(tls._fp(ca2) == tls._fp(ca), "CA is kept on the next start (the apps pin it)")
    why = tls.ensure_leaf()
    check(why == "missing", "server certificate made (%s)" % why)
    for p in (tls.CA_KEY, tls.CA_PEM, tls.LEAF_KEY, tls.LEAF_PEM, tls.LEAF_JSON):
        check(mode(p) == 0o600, "%s is 0600 (%o)" % (p.name, mode(p)))
    chain = x509.load_pem_x509_certificates(tls.LEAF_PEM.read_bytes())
    leaf = chain[0]
    check(len(chain) == 2 and tls._fp(chain[1]) == tls._fp(ca), "leaf.pem is the full chain (server certificate + CA)")
    try:
        leaf.verify_directly_issued_by(ca)
        okv = True
    except Exception:
        okv = False
    check(okv, "server certificate is signed by this server's CA")
    names = tls.cert_info(leaf)["names"]
    host = socket.gethostname().split(".")[0].lower()
    check(host in names and host + ".local" in names and "localhost" in names, "covers hostname, hostname.local, localhost (%s)" % names[:4])
    check("127.0.0.1" in names and "::1" in names, "covers 127.0.0.1 and ::1")
    lan = tls.lan_ips()
    check(all(ip in names for ip in lan), "covers every LAN address (%s)" % lan)
    eku = leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    check(x509.oid.ExtendedKeyUsageOID.SERVER_AUTH in list(eku), "server certificate has serverAuth")
    days = (leaf.not_valid_after_utc - leaf.not_valid_before_utc).days
    check(80 <= days <= 397, "server certificate lifetime %d days (<= 397 for Apple/Chrome)" % days)
    check(tls.ensure_leaf() is None, "nothing to do on the next check")
    orig = tls.lan_ips
    tls.lan_ips = lambda: orig() + ["192.0.2.77"]
    try:
        why = tls.ensure_leaf()
        check(why == "names or addresses changed", "new LAN address -> new server certificate (%s)" % why)
        check("192.0.2.77" in tls.cert_info(x509.load_pem_x509_certificates(tls.LEAF_PEM.read_bytes())[0])["names"], "the new address is covered")
    finally:
        tls.lan_ips = orig
    check(tls.ensure_leaf() == "names or addresses changed", "address gone again -> re-made")
    tls.RENEW_DAYS = 200
    check(tls.ensure_leaf() == "expires soon", "renewed when it is close to expiry")
    tls.RENEW_DAYS = 30
    check(tls._fp(tls.ensure_ca()[0]) == tls._fp(ca), "CA unchanged by renewals")
    # info
    st = tls.status()
    check(st["ca"]["sha256"] == tls._fp(ca) and st["pin"]["type"] == "ca" and st["pin"]["sha256"] == tls._fp(ca), "status(): pin is the CA SHA-256")
    check(len(st["ca"]["sha256_colon"].split(":")) == 32 and st["ca"]["spki_sha256"].endswith("="), "colon form and base64 SPKI pin present")
    # on/off
    from app import settings
    check(tls.enabled(), "on by default")
    settings.put("https_enabled", "0")
    check(not tls.enabled(), "Settings toggle turns it off")
    settings.put("https_enabled", "1")
    os.environ["MS_HTTPS"] = "off"
    check(not tls.enabled() and tls.env_off(), "MS_HTTPS=off turns it off")
    os.environ.pop("MS_HTTPS")
    # cookies: X-Forwarded-Proto only from a trusted proxy
    from app import server

    class R:
        def __init__(self, scheme, peer, xfp=None):
            self.url = type("U", (), {"scheme": scheme})()
            self.client = type("C", (), {"host": peer})()
            self.headers = {"x-forwarded-proto": xfp} if xfp else {}
    check(server._is_https(R("https", "192.0.2.5")), "https request -> Secure")
    check(not server._is_https(R("http", "192.0.2.5", "https")), "forged X-Forwarded-Proto from an untrusted address -> not Secure")
    check(server._is_https(R("http", "127.0.0.1", "https")), "X-Forwarded-Proto from 127.0.0.1 (trusted) -> Secure")
    check(server._host_only("192.0.2.10:8443") == "192.0.2.10" and server._host_only("[::1]:8443") == "[::1]" and server._host_only("example.com") == "example.com", "host without port")


# ------------------------------------------------------------------------------------------------ integration
def start(name, extra_env=None, port=None, hport=None):
    port = port or free_port()
    hport = hport or free_port()
    env = dict(os.environ)
    env.update({"MS_DATA_DIR": TMP + "/" + name, "MS_HTTPS_PORT": str(hport), "MS_HTTPS_CHECK_S": "2", "MS_HTTPS_RETRY_S": "2"})
    env.update(extra_env or {})
    log = open(Path(TMP) / (name + ".log"), "w")
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port),
                          "--log-level", "warning", "--timeout-graceful-shutdown", "5"],
                         cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(150):
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/api/health" % port, timeout=2)
            break
        except Exception:
            time.sleep(0.2)
    return p, port, hport, log


def stop(p, log):
    t = time.time()
    p.terminate()
    try:
        p.wait(15)
    except Exception:
        p.kill()
    log.close()
    return time.time() - t


NOVERIFY = ssl.create_default_context()
NOVERIFY.check_hostname = False
NOVERIFY.verify_mode = ssl.CERT_NONE


def peer_fp(hport, timeout=3):
    with socket.create_connection(("127.0.0.1", hport), timeout=timeout) as s, NOVERIFY.wrap_socket(s) as t:
        return hashlib.sha256(t.getpeercert(True)).hexdigest()


def https_up(hport):
    try:
        peer_fp(hport, 1)
        return True
    except Exception:
        return False


def wait_for(fn, secs=15):
    end = time.time() + secs
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.25)
    return False


def req(url, tok=None, method="GET", body=None, ctx=None, headers=None):
    h = dict(headers or {})
    if tok:
        h["Cookie"] = "ms_session=" + tok
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    r = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=10, context=ctx) as resp:
            raw = resp.read()
            return resp.status, (json.loads(raw) if raw[:1] in (b"{", b"[") else raw), resp.headers
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw), e.headers
        except Exception:
            return e.code, raw, e.headers


def cookies(headers):
    out = {}
    for v in headers.get_all("set-cookie") or []:
        c = http.cookies.SimpleCookie()
        c.load(v)
        for k, m in c.items():
            out[k] = {"value": m.value, "secure": bool(m["secure"]) or "secure" in v.lower().split(";")[1:] and True}
            out[k]["secure"] = any(x.strip().lower() == "secure" for x in v.split(";")[1:])
    return out


def selfsigned(path):
    k = ec.generate_private_key(ec.SECP256R1())
    n = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "own.example.com")])
    now = datetime.datetime.now(datetime.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(x509.random_serial_number())
         .not_valid_before(now).not_valid_after(now + datetime.timedelta(days=30))
         .add_extension(x509.SubjectAlternativeName([x509.DNSName("own.example.com")]), False).sign(k, hashes.SHA256()))
    Path(path + ".key").write_bytes(k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    Path(path + ".pem").write_bytes(c.public_bytes(serialization.Encoding.PEM))
    return hashlib.sha256(c.public_bytes(serialization.Encoding.DER)).hexdigest()


def integration():
    print("2.12.0 both listeners (real uvicorn)")
    # an admin in the server's own database
    os.environ["MS_DATA_DIR"] = TMP + "/srv1"
    import importlib
    from app import config
    importlib.reload(config)
    importlib.reload(db)
    db.migrate()
    auth.create_user("admin2120", "AdminPass2120!", role="admin", must_change=False)
    p, port, hport, log = start("srv1")
    H, S = "http://127.0.0.1:%d" % port, "https://127.0.0.1:%d" % hport
    try:
        check(wait_for(lambda: https_up(hport)), "HTTPS answers on its own port")
        s, h, _ = req(H + "/api/health")
        check(s == 200, "HTTP still answers on the main port")
        s, h, _ = req(S + "/api/health", ctx=NOVERIFY)
        check(s == 200 and h.get("version") == version.__version__, "same app over HTTPS (%s)" % s)
        s, info, _ = req(H + "/api/tls/info")
        check(s == 200 and info["running"] and info["port"] == hport and info["source"] == "local", "/api/tls/info without sign-in: running, port, local")
        check(info["pin"]["type"] == "ca" and info["pin"]["sha256"] == info["ca"]["sha256"], "pin = local CA")
        check(info["https_url"] == "https://127.0.0.1:%d" % hport, "https_url for this host (%s)" % info["https_url"])
        check(peer_fp(hport) == info["leaf"]["sha256"], "handshake certificate == /api/tls/info leaf fingerprint")
        s, pem, _ = req(H + "/api/tls/ca.pem")
        check(s == 200 and pem.startswith(b"-----BEGIN CERTIFICATE"), "CA download (.pem)")
        check(hashlib.sha256(x509.load_pem_x509_certificate(pem).public_bytes(serialization.Encoding.DER)).hexdigest() == info["pin"]["sha256"], "downloaded CA matches the pin")
        s, der, _ = req(H + "/api/tls/ca.crt")
        check(s == 200 and hashlib.sha256(der).hexdigest() == info["pin"]["sha256"], "CA download (.crt, DER)")
        cafile = Path(TMP) / "ca.pem"
        cafile.write_bytes(pem)
        strict = ssl.create_default_context(cafile=str(cafile))
        for nm in ("localhost", "127.0.0.1"):
            try:
                with socket.create_connection(("127.0.0.1", hport), timeout=3) as so, strict.wrap_socket(so, server_hostname=nm):
                    okv = True
            except Exception as e:
                okv = False
                print("   ", e)
            check(okv, "full verification against the downloaded CA as %s (chain + name)" % nm)
        try:
            with socket.create_connection(("127.0.0.1", hport), timeout=3) as so, ssl.create_default_context().wrap_socket(so, server_hostname="localhost"):
                sysok = True
        except ssl.SSLCertVerificationError:
            sysok = False
        check(not sysok, "not trusted by the system store (expected: local CA)")
        old = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        old.check_hostname = False
        old.verify_mode = ssl.CERT_NONE
        try:
            old.minimum_version = ssl.TLSVersion.TLSv1
            old.maximum_version = ssl.TLSVersion.TLSv1_1
            with socket.create_connection(("127.0.0.1", hport), timeout=3) as so, old.wrap_socket(so):
                oldok = True
        except Exception:
            oldok = False
        check(not oldok, "TLS 1.0/1.1 refused")
        # sign in over both
        s, _, hn = req(H + "/api/login", method="POST", body={"username": "admin2120", "password": "AdminPass2120!"})
        check([v.split("=")[0] for v in hn.get_all("set-cookie")] == ["ms_session"], "native client (no X-MS-Web) gets only ms_session")
        s, _, hh = req(H + "/api/login", method="POST", body={"username": "admin2120", "password": "AdminPass2120!"}, headers={"X-MS-Web": "1"})
        ch = cookies(hh)
        check(s == 200 and "ms_session" in ch and not ch["ms_session"]["secure"], "HTTP sign-in: ms_session without Secure")
        check("ms_http_session" in ch and ch["ms_http_session"]["value"] == ch["ms_session"]["value"], "HTTP sign-in from a browser: plain-HTTP twin cookie set too")
        allc = [v.split("=")[0] for v in hh.get_all("set-cookie")]
        check(allc[-1] == "ms_session", "ms_session is the last Set-Cookie (map-style header readers keep it) %s" % allc)
        s, _, hr = req(H + "/api/login", method="POST", body={"username": "admin2120", "password": "AdminPass2120!"}, headers={"User-Agent": "Roku/DVP-14.0 MoviniteRoku", "X-MS-Web": "1"})
        check([v.split("=")[0] for v in hr.get_all("set-cookie")] == ["ms_session"], "Roku sign-in gets only ms_session")
        tok = ch["ms_session"]["value"]
        s, me, _ = req(H + "/api/me", headers={"Cookie": "ms_http_session=" + tok})
        check(s == 200 and me.get("username") == "admin2120", "the twin cookie alone signs in over HTTP (browser kept a Secure ms_session)")
        s, _, hh = req(S + "/api/login", method="POST", body={"username": "admin2120", "password": "AdminPass2120!"}, ctx=NOVERIFY, headers={"X-MS-Web": "1"})
        cs = cookies(hh)
        check(s == 200 and cs.get("ms_session", {}).get("secure") and "ms_http_session" not in cs, "HTTPS sign-in: ms_session with Secure, no twin")
        stok = cs["ms_session"]["value"]
        s, me, _ = req(S + "/api/me", stok, ctx=NOVERIFY)
        check(s == 200, "HTTPS session works over HTTPS")
        s, _, hh = req(H + "/api/logout", tok, method="POST")
        names = [v.split("=")[0] for v in hh.get_all("set-cookie") or []]
        check("ms_session" in names and "ms_http_session" in names, "sign-out clears both cookies")
        # links: on the built-in port with the local certificate, links use http on the LAN port
        s, em, _ = req(S + "/api/settings/email", stok, ctx=NOVERIFY)
        check(s == 200 and em["effective_base_url"] == "http://127.0.0.1:%d" % port, "invite/share links from the HTTPS port use http://host:%d (%s)" % (port, em.get("effective_base_url")))
        s, em, _ = req(H + "/api/settings/email", stok)
        check(em["effective_base_url"] == H, "links from the HTTP port unchanged")
        s, pl, _ = req(S + "/api/play-on/targets", stok, ctx=NOVERIFY)
        check(s in (200, 404), "Play on TV targets answer over HTTPS (%s)" % s)
        # settings
        s, st, _ = req(H + "/api/settings/https", stok)
        check(s == 200 and st["setting_enabled"] and st["ca"] and st["leaf"], "admin settings view")
        s, _, _ = req(H + "/api/settings/https", None)
        check(s in (401, 403), "settings need an admin (%s)" % s)
        ca_fp, leaf_fp = info["ca"]["sha256"], info["leaf"]["sha256"]
        s, _, _ = req(H + "/api/settings/https/renew", stok, "POST")
        check(s == 200 and wait_for(lambda: peer_fp(hport) != leaf_fp), "new server certificate served without a restart")
        s, info2, _ = req(H + "/api/tls/info")
        check(info2["ca"]["sha256"] == ca_fp and peer_fp(hport) == info2["leaf"]["sha256"], "CA (the pin) unchanged; info shows the new certificate")
        # an open connection survives a reload
        so = NOVERIFY.wrap_socket(socket.create_connection(("127.0.0.1", hport), timeout=5))
        req(H + "/api/settings/https/renew", stok, "POST")
        time.sleep(3)
        so.sendall(b"GET /api/health HTTP/1.1\r\nHost: x\r\nConnection: close\r\n\r\n")
        check(so.recv(100).startswith(b"HTTP/1.1 200"), "a connection opened before the reload keeps working")
        so.close()
        # own certificate, then a broken one
        own = str(Path(TMP) / "own")
        own_fp = selfsigned(own)
        s, _, _ = req(H + "/api/settings/https", stok, "PUT", {"cert_path": own + ".pem", "key_path": own + ".key"})
        check(s == 200 and wait_for(lambda: peer_fp(hport) == own_fp), "own certificate picked up without a restart")
        s, i3, _ = req(H + "/api/tls/info")
        check(i3["source"] == "custom" and i3["pin"]["type"] == "leaf", "info: custom, pin type leaf")
        s, em, _ = req(S + "/api/settings/email", stok, ctx=NOVERIFY)
        check(em["effective_base_url"].startswith("https://"), "with an own certificate links keep https (%s)" % em["effective_base_url"])
        s, e, _ = req(H + "/api/settings/https", stok, "PUT", {"cert_path": "/nonexistent.pem", "key_path": own + ".key"})
        check(s == 400, "unusable files refused (%s)" % s)
        Path(own + ".pem").write_text("garbage")
        check(wait_for(lambda: peer_fp(hport) != own_fp), "own certificate broken on disk -> falls back to the server's own certificate")
        s, i4, _ = req(H + "/api/tls/info")
        s, st, _ = req(H + "/api/settings/https", stok)
        check(i4["running"] and i4["source"] == "local" and st["custom_error"], "still running, local, error shown (%s)" % (st["custom_error"] or "")[:60])
        s, _, _ = req(H + "/api/settings/https", stok, "PUT", {"cert_path": "", "key_path": ""})
        # off and on from Settings
        s, _, _ = req(H + "/api/settings/https", stok, "PUT", {"enabled": False})
        check(s == 200 and wait_for(lambda: not https_up(hport)), "Settings off closes the HTTPS port")
        s, h, _ = req(H + "/api/health")
        check(s == 200, "HTTP unaffected")
        s, _, _ = req(H + "/api/settings/https", stok, "PUT", {"enabled": True})
        check(wait_for(lambda: https_up(hport)), "Settings on opens it again")
        check(peer_fp(hport) == req(H + "/api/tls/info")[1]["leaf"]["sha256"], "same certificate after re-opening")
    finally:
        took = stop(p, log)
    check(p.returncode is not None and took < 14, "service stops cleanly with HTTPS running (%.1fs)" % took)
    txt = (Path(TMP) / "srv1.log").read_text()
    check("Traceback" not in txt, "no tracebacks in the server log")

    print("2.12.0 failures never stop HTTP")
    # busy port
    busy = socket.socket()
    busy.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    busy.bind(("127.0.0.1", 0))
    busy.listen(1)
    bport = busy.getsockname()[1]
    p, port, hport, log = start("srv2", hport=bport)
    try:
        s, h, _ = req("http://127.0.0.1:%d/api/health" % port)
        check(s == 200, "port taken: HTTP serves")
        s, info, _ = req("http://127.0.0.1:%d/api/settings/https" % port)
        s, ti, _ = req("http://127.0.0.1:%d/api/tls/info" % port)
        check(not ti["running"], "port taken: not running, reported")
        busy.close()
        check(wait_for(lambda: https_up(bport), 20), "port freed: HTTPS opens by itself on the next retry")
    finally:
        stop(p, log)
    # broken local CA file
    d = Path(TMP) / "srv3" / "secrets" / "tls"
    d.mkdir(parents=True)
    (d / "ca.pem").write_text("garbage")
    (d / "ca.key").write_text("garbage")
    p, port, hport, log = start("srv3")
    try:
        check(wait_for(lambda: https_up(hport)), "unreadable CA: moved aside, a new one made, HTTPS runs")
        check(any(x.name.startswith("ca-unreadable-") for x in d.iterdir()), "the unreadable files are kept, not deleted")
    finally:
        stop(p, log)
    # MS_HTTPS=off
    p, port, hport, log = start("srv4", {"MS_HTTPS": "off"})
    try:
        s, h, _ = req("http://127.0.0.1:%d/api/health" % port)
        time.sleep(1)
        s2, ti, _ = req("http://127.0.0.1:%d/api/tls/info" % port)
        check(s == 200 and not https_up(hport) and ti["enabled"] is False and not ti["running"], "MS_HTTPS=off: no HTTPS port, HTTP serves")
        check(not (Path(TMP) / "srv4" / "secrets" / "tls" / "ca.key").exists(), "MS_HTTPS=off: no certificates made")
    finally:
        stop(p, log)


def scripts():
    print("2.12.0 install.sh / update.sh")
    ins = (ROOT / "install.sh").read_text()
    upd = (ROOT / "update.sh").read_text()
    unit_line = [l for l in ins.splitlines() if l.startswith("ExecStart=")]
    check(unit_line and "--port ${APP_PORT}" in unit_line[0] and "ssl" not in unit_line[0], "service file unchanged: HTTPS is opened by the app (%s)" % (unit_line[:1]))
    check("8443" in ins and "firewall" in ins.lower(), "install.sh tells about 8443 and the firewall")
    check("https_note" in upd and "never changes firewall rules" in upd, "update.sh tells about HTTPS; firewall untouched")
    check("ufw" not in upd.replace("# ", "") or "ufw allow" not in upd, "update.sh does not run ufw")
    check("KEEP_TLS" in upd and "-type f -exec chmod 600" in upd, "rollback keeps today's local CA when the backup predates 2.12 and fixes modes per file")
    check('cp -a "$PROJECT_DIR/data/secrets" "$tmp/data/secrets"' in upd, "update backups include data/secrets (and so secrets/tls)")
    env = (ROOT / ".env.example").read_text()
    check("MS_HTTPS=off" in env and "MS_TLS_CERT" in env, ".env.example documents the switches")
    js = (ROOT / "app" / "static" / "app.js").read_text()
    check('"X-MS-Web": "1"' in js, "the web page marks its requests (X-MS-Web) for the HTTP twin cookie")
    check("async function httpsPanel" in js and "/api/settings/https" in js and "https-ca-fp" in js, "Settings > System has the HTTPS panel with the CA fingerprint")


if __name__ == "__main__":
    try:
        unit()
        integration()
        scripts()
    except Exception:
        import traceback
        traceback.print_exc()
        fails.append("exception")
    if fails:
        for f in Path(TMP).glob("*.log"):
            print("----", f.name)
            print(f.read_text()[-3000:])
    print("\n%d failed" % len(fails))
    sys.exit(1 if fails else 0)
