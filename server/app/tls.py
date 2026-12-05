"""2.12.0: built-in HTTPS on a second port (default 8443), served by the same process next to plain HTTP on MS_PORT (8099).

    data/secrets/tls/                 0700, owned by the service user
      ca.key  ca.pem                  this server's own local certificate authority (EC P-256, 10 years).
                                      Apps pin its SHA-256 fingerprint. Kept in update backups (Nase, 2026-12-04).
      leaf.key  leaf.pem              the server certificate (EC P-256, 90 days) signed by the CA; leaf.pem is the
                                      full chain (leaf + CA). Re-made 30 days before expiry and when the names or
                                      LAN addresses it covers change; the running listener picks it up without a restart.
      leaf.json                       what the leaf covers
    every file 0600

Turn it off with MS_HTTPS=off in .env, or Settings > System > HTTPS.  Own certificate: MS_TLS_CERT + MS_TLS_KEY
(full-chain PEM + key) or the same two paths in Settings.  Port: MS_HTTPS_PORT (default 8443).
Nothing here may stop the server: every failure is logged, shown by /api/tls/info and Settings, and HTTP keeps serving.

How it runs: a second uvicorn.Server for the same ASGI app, started from the app's startup hook on a socket bound
here (so a busy port is an ordinary error, never uvicorn's sys.exit), with lifespan off and signal handling left to
the main server.  The SSLContext is kept and load_cert_chain() is called again on renewal: new handshakes get the
new certificate, open connections (streams, long polls) are not touched.  Tested in the 2.12.0 spike.
"""
from __future__ import annotations

import asyncio
import base64
import contextlib
import datetime
import fcntl
import hashlib
import ipaddress
import json
import logging
import os
import socket
import ssl
import struct
import sys
import threading
import time

from . import config

log = logging.getLogger("media-server")

TLS_DIR = config.DATA_DIR / "secrets" / "tls"
CA_KEY, CA_PEM = TLS_DIR / "ca.key", TLS_DIR / "ca.pem"
LEAF_KEY, LEAF_PEM, LEAF_JSON = TLS_DIR / "leaf.key", TLS_DIR / "leaf.pem", TLS_DIR / "leaf.json"
CA_DAYS = 3650
LEAF_DAYS = 90
RENEW_DAYS = 30
CHECK_EVERY = config._int("MS_HTTPS_CHECK_S", 600)   # s between certificate checks (names, addresses, expiry, own-certificate changes)
RETRY_EVERY = config._int("MS_HTTPS_RETRY_S", 60)     # s between attempts to open the port after a failure

_lock = threading.RLock()
_state = {"running": False, "port": None, "host": None, "source": None, "error": None, "since": None,
          "cert_file": None, "key_file": None, "loaded_fp": None, "custom_mtime": None, "custom_error": None}
_srv = None
_task = None
_ctx = None
_monitor = None
_wake = None
_loop = None


# ----------------------------------------------------------------------------------------------- settings
def port():
    return config._int("MS_HTTPS_PORT", 8443)


def env_off():
    return (os.environ.get("MS_HTTPS") or "").strip().lower() in ("off", "0", "false", "no", "disabled")


def _setting(key, default=""):
    try:
        from . import settings
        v = settings.get(key, default)
        return default if v is None else v
    except Exception:
        return default


def enabled():
    """On unless MS_HTTPS=off or Settings > System > HTTPS is off (Nase 2026-12-04: on by default, also on upgrade)."""
    return not env_off() and _setting("https_enabled", "1") != "0"


def _argv_host():
    a = sys.argv
    for i, x in enumerate(a):
        if x == "--host" and i + 1 < len(a):
            return a[i + 1]
        if x.startswith("--host="):
            return x.split("=", 1)[1]
    return None


def http_port():
    """The plain-HTTP port this process serves: the main server's --port (the systemd unit sets it), else MS_PORT."""
    a = sys.argv
    for i, x in enumerate(a):
        v = a[i + 1] if x == "--port" and i + 1 < len(a) else (x.split("=", 1)[1] if x.startswith("--port=") else None)
        if v:
            try:
                return int(v)
            except ValueError:
                pass
    return config.PORT


def bind_host():
    """MS_HTTPS_HOST, else the --host the main server was started with (a proxy setup bound to 127.0.0.1 stays local),
    else every address."""
    return (os.environ.get("MS_HTTPS_HOST") or "").strip() or _argv_host() or "0.0.0.0"


def custom_paths():
    c = (os.environ.get("MS_TLS_CERT") or "").strip() or (_setting("https_cert_path", "") or "").strip()
    k = (os.environ.get("MS_TLS_KEY") or "").strip() or (_setting("https_key_path", "") or "").strip()
    return (c, k) if c and k else (None, None)


# ----------------------------------------------------------------------------------------------- files
def _ensure_dir():
    TLS_DIR.mkdir(parents=True, exist_ok=True)
    for d in (TLS_DIR.parent, TLS_DIR):
        try:
            os.chmod(d, 0o700)
        except OSError:
            pass


def _write(path, data: bytes):
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


# ----------------------------------------------------------------------------------------------- names
def _iface_ipv4():
    """Every IPv4 address on this machine's interfaces (Linux ioctl; no subprocess)."""
    out = []
    try:
        names = [n for _, n in socket.if_nameindex()]
    except OSError:
        names = []
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for n in names:
            try:
                r = fcntl.ioctl(s.fileno(), 0x8915, struct.pack("256s", n[:15].encode()))   # SIOCGIFADDR
                out.append(socket.inet_ntoa(r[20:24]))
            except OSError:
                continue
    finally:
        s.close()
    return out


def lan_ips():
    ips = []
    try:
        from . import discover
        ips += discover._addresses()
    except Exception:
        pass
    ips += _iface_ipv4()
    out = []
    for ip in ips:
        try:
            a = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if a.is_loopback or a.is_unspecified or a.is_link_local or str(a) in out:
            continue
        out.append(str(a))
    return out


def wanted_names():
    """(dns names, ip addresses) the leaf should cover: hostname, hostname.local, localhost, MS_TLS_NAMES,
    the Public address host, 127.0.0.1, ::1 and every LAN address."""
    dns = []
    def add(n):
        n = (n or "").strip().lower().rstrip(".")
        if n and n not in dns:
            try:
                ipaddress.ip_address(n)
                return
            except ValueError:
                dns.append(n)
    host = socket.gethostname()
    short = host.split(".")[0]
    add(host)
    add(short)
    add(short + ".local")
    add("localhost")
    for n in (os.environ.get("MS_TLS_NAMES") or "").split(","):
        add(n)
    for n in (_setting("https_names", "") or "").split(","):   # 2.12.1: "Use my own domain" in the setup wizard / Settings
        add(n)
    pu = (_setting("public_url", "") or "").strip()
    if "://" in pu:
        h = pu.split("://", 1)[1].split("/")[0]
        if not h.startswith("["):
            add(h.rsplit(":", 1)[0] if h.count(":") == 1 else h)
    ips = ["127.0.0.1", "::1"] + lan_ips()
    return sorted(dns), sorted(set(ips), key=lambda x: (":" in x, x))


# ----------------------------------------------------------------------------------------------- certificates
def _x():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    return x509, hashes, serialization, ec, NameOID, ExtendedKeyUsageOID


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _server_label():
    try:
        from . import keys
        if keys.available():
            return keys.fingerprint()[:8]
    except Exception:
        pass
    return socket.gethostname().split(".")[0][:20]


def _key_pem(k):
    _, _, serialization, _, _, _ = _x()
    return k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def _load_ca():
    x509, _, serialization, _, _, _ = _x()
    cert = x509.load_pem_x509_certificate(CA_PEM.read_bytes())
    key = serialization.load_pem_private_key(CA_KEY.read_bytes(), password=None)
    return cert, key


def ensure_ca():
    """Load this server's local CA, or make one (first start, also on upgrade). Never replaced automatically:
    apps pin it."""
    with _lock:
        _ensure_dir()
        if CA_PEM.is_file() and CA_KEY.is_file():
            try:
                return _load_ca()
            except Exception as e:
                bad = TLS_DIR / ("ca-unreadable-%d" % int(time.time()))
                bad.mkdir(mode=0o700)
                for p in (CA_PEM, CA_KEY):
                    if p.exists():
                        os.replace(p, bad / p.name)
                log.error("HTTPS: the local CA could not be read (%s); moved to %s and making a new one. "
                          "Apps that pinned the old one must re-pair.", e, bad)
        x509, hashes, serialization, ec, NameOID, _ = _x()
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "MOXMUS"),
                          x509.NameAttribute(NameOID.COMMON_NAME, "MOXMUS local CA %s" % _server_label())])
        now = _now()
        ski = x509.SubjectKeyIdentifier.from_public_key(key.public_key())
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(minutes=5))
                .not_valid_after(now + datetime.timedelta(days=CA_DAYS))
                .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                .add_extension(x509.KeyUsage(digital_signature=False, content_commitment=False, key_encipherment=False,
                                             data_encipherment=False, key_agreement=False, key_cert_sign=True,
                                             crl_sign=True, encipher_only=False, decipher_only=False), critical=True)
                .add_extension(ski, critical=False)
                .sign(key, hashes.SHA256()))
        _write(CA_KEY, _key_pem(key))
        _write(CA_PEM, cert.public_bytes(serialization.Encoding.PEM))
        log.info("HTTPS: made this server's local CA, SHA-256 %s", _fp(cert))
        return cert, key


def _leaf_needs(ca_cert, dns, ips):
    """Why the leaf must be (re)made, or None."""
    x509, _, _, _, _, _ = _x()
    if not (LEAF_PEM.is_file() and LEAF_KEY.is_file()):
        return "missing"
    try:
        certs = x509.load_pem_x509_certificates(LEAF_PEM.read_bytes())
        leaf = certs[0]
        leaf.verify_directly_issued_by(ca_cert)
    except Exception:
        return "not issued by this server's CA"
    if leaf.not_valid_after_utc - _now() < datetime.timedelta(days=RENEW_DAYS):
        return "expires soon"
    try:
        meta = json.loads(LEAF_JSON.read_text())
    except Exception:
        meta = {}
    if meta.get("dns") != dns or meta.get("ips") != ips:
        return "names or addresses changed"
    return None


def ensure_leaf(force=False):
    """Make sure leaf.pem covers today's names and addresses. Returns the reason it was re-made, or None."""
    with _lock:
        ca_cert, ca_key = ensure_ca()
        dns, ips = wanted_names()
        why = "asked" if force else _leaf_needs(ca_cert, dns, ips)
        if not why:
            return None
        x509, hashes, serialization, ec, NameOID, EKU = _x()
        key = ec.generate_private_key(ec.SECP256R1())
        now = _now()
        short = socket.gethostname().split(".")[0].lower()
        cn = short if short in dns else (dns[0] if dns else (ips[0] if ips else "moxmus"))
        san = [x509.DNSName(n) for n in dns] + [x509.IPAddress(ipaddress.ip_address(i)) for i in ips]
        cert = (x509.CertificateBuilder()
                .subject_name(x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "MOXMUS"),
                                         x509.NameAttribute(NameOID.COMMON_NAME, cn[:64])]))
                .issuer_name(ca_cert.subject).public_key(key.public_key())
                .serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(minutes=5))
                .not_valid_after(now + datetime.timedelta(days=LEAF_DAYS))
                .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                             data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                             crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
                .add_extension(x509.ExtendedKeyUsage([EKU.SERVER_AUTH]), critical=False)
                .add_extension(x509.SubjectAlternativeName(san), critical=False)
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
                .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_cert.public_key()), critical=False)
                .sign(ca_key, hashes.SHA256()))
        chain = cert.public_bytes(serialization.Encoding.PEM) + ca_cert.public_bytes(serialization.Encoding.PEM)
        _write(LEAF_KEY, _key_pem(key))
        _write(LEAF_PEM, chain)
        _write(LEAF_JSON, json.dumps({"dns": dns, "ips": ips, "made": int(time.time()), "why": why}).encode())
        log.info("HTTPS: new server certificate (%s) for %s", why, ", ".join(dns + ips))
        return why


def _fp(cert):
    _, _, serialization, _, _, _ = _x()
    return hashlib.sha256(cert.public_bytes(serialization.Encoding.DER)).hexdigest()


def _spki(cert):
    _, _, serialization, _, _, _ = _x()
    der = cert.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return base64.b64encode(hashlib.sha256(der).digest()).decode()


def _colon(h):
    return ":".join(h[i:i + 2] for i in range(0, len(h), 2)).upper()


def cert_info(cert):
    x509 = _x()[0]
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        names = [str(v) for v in san.get_values_for_type(x509.DNSName)] + \
                [str(v) for v in san.get_values_for_type(x509.IPAddress)]
    except Exception:
        names = []
    h = _fp(cert)
    return {"sha256": h, "sha256_colon": _colon(h), "spki_sha256": _spki(cert),
            "subject": cert.subject.rfc4514_string(), "issuer": cert.issuer.rfc4514_string(),
            "not_before": int(cert.not_valid_before_utc.timestamp()), "not_after": int(cert.not_valid_after_utc.timestamp()),
            "names": names}


CUSTOM_PEM = TLS_DIR / "custom-fullchain.pem"   # 2.12.1: an uploaded certificate (Settings / setup wizard)
CUSTOM_KEY = TLS_DIR / "custom-key.pem"


def save_upload(cert_pem: str, key_pem: str):
    """2.12.1: store an uploaded certificate chain + key (0600, data/secrets/tls) and return their paths.
    Raises ValueError when they don't load as a pair (nothing is kept then)."""
    cert_pem, key_pem = (cert_pem or "").strip(), (key_pem or "").strip()
    if "BEGIN CERTIFICATE" not in cert_pem or "PRIVATE KEY" not in key_pem:
        raise ValueError("Paste or choose a PEM certificate (BEGIN CERTIFICATE) and its PEM private key (BEGIN ... PRIVATE KEY)")
    if len(cert_pem) > 200000 or len(key_pem) > 50000:
        raise ValueError("Those files are too large to be a certificate and key")
    _ensure_dir()
    tc, tk = TLS_DIR / "upload-check.pem", TLS_DIR / "upload-check.key"
    try:
        _write(tc, (cert_pem + "\n").encode())
        _write(tk, (key_pem + "\n").encode())
        try:
            check_pair(str(tc), str(tk))
        except Exception as e:
            raise ValueError("The certificate and key don't load as a pair: %s" % e)
        os.replace(tk, CUSTOM_KEY)
        os.replace(tc, CUSTOM_PEM)
    finally:
        for f in (tc, tk):
            with contextlib.suppress(OSError):
                f.unlink()
    return str(CUSTOM_PEM), str(CUSTOM_KEY)


def redirect_on():
    """2.12.1: send browsers that open the web page over plain HTTP to the HTTPS port (off by default)."""
    return _setting("https_redirect", "0") == "1"


def check_pair(cert_file, key_file):
    """Raises if the files are not a usable certificate + key."""
    c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    c.load_cert_chain(cert_file, key_file)


def _pick_files():
    """(source, cert_file, key_file): the admin's own certificate when it loads, else the local one."""
    c, k = custom_paths()
    _state["custom_error"] = None
    if c:
        try:
            check_pair(c, k)
            return "custom", c, k
        except Exception as e:
            _state["custom_error"] = "Your certificate (%s) could not be used: %s. Using this server's own certificate." % (c, e)
            log.error("HTTPS: %s", _state["custom_error"])
    ensure_leaf()
    return "local", str(LEAF_PEM), str(LEAF_KEY)


def _mtime(*paths):
    try:
        return tuple(os.stat(p).st_mtime_ns for p in paths)
    except OSError:
        return None


# ----------------------------------------------------------------------------------------------- listener
def _server_class():
    import uvicorn

    class _Quiet(uvicorn.Server):
        """The main server owns SIGTERM/SIGINT; this one is told to stop from there."""
        @contextlib.contextmanager
        def capture_signals(self):
            yield

    return _Quiet


def _bind(host, p):
    fam = socket.AF_INET6 if ":" in host else socket.AF_INET
    s = socket.socket(fam, socket.SOCK_STREAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if fam == socket.AF_INET6:
            with contextlib.suppress(OSError):
                s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        s.bind((host, p))
        s.listen(2048)
        s.setblocking(False)
    except Exception:
        s.close()
        raise
    return s


async def start(app):
    """Open the HTTPS port. Never raises; on failure the reason is in status()['error']."""
    global _srv, _task, _ctx
    if _state["running"]:
        return True
    import uvicorn
    host, p = bind_host(), port()
    try:
        source, cf, kf = await asyncio.to_thread(_pick_files)
        cfg = uvicorn.Config(app, ssl_certfile=cf, ssl_keyfile=kf, lifespan="off", log_config=None, access_log=False,
                             timeout_graceful_shutdown=5, server_header=False)
        cfg.load()
        cfg.ssl.minimum_version = ssl.TLSVersion.TLSv1_2
        sock = _bind(host, p)
    except Exception as e:
        msg = "HTTPS could not start on %s:%s: %s" % (host, p, e)
        if msg != _state["error"]:          # retried every minute: log each new reason once
            log.error("HTTPS: %s. Plain HTTP on port %s keeps working.", msg, http_port())
        _state.update(running=False, error=msg)
        return False
    srv = _server_class()(cfg)

    async def run():
        try:
            await srv.serve(sockets=[sock])
        except BaseException as e:            # incl. SystemExit from uvicorn: must not reach the main loop
            if not srv.should_exit:
                _state["error"] = "HTTPS listener stopped: %r" % (e,)
                log.error("HTTPS: %s", _state["error"])
        finally:
            _state["running"] = False
            with contextlib.suppress(Exception):
                sock.close()

    _srv, _ctx = srv, cfg.ssl
    _task = asyncio.create_task(run(), name="https-listener")
    for _ in range(50):
        if srv.started or _task.done():
            break
        await asyncio.sleep(0.05)
    if not srv.started:
        if not _state["error"]:
            _state["error"] = "HTTPS listener did not start"
        await stop()
        return False
    _state.update(running=True, port=p, host=host, source=source, error=None, since=int(time.time()),
                  cert_file=cf, key_file=kf, loaded_fp=_file_fp(cf),
                  custom_mtime=_mtime(cf, kf) if source == "custom" else None)
    log.info("HTTPS: listening on %s:%s (%s certificate); plain HTTP stays on port %s", host, p, source, http_port())
    return True


async def stop():
    global _srv, _task, _ctx
    srv, task = _srv, _task
    if srv is not None:
        srv.should_exit = True
    if task is not None:
        try:
            await asyncio.wait_for(asyncio.shield(task), 8)
        except Exception:
            if srv is not None:
                srv.force_exit = True
            with contextlib.suppress(Exception):
                await asyncio.wait_for(task, 2)
    _srv = _task = _ctx = None
    _state.update(running=False, since=None)


def _file_fp(cf):
    try:
        x509 = _x()[0]
        with open(cf, "rb") as f:
            return _fp(x509.load_pem_x509_certificates(f.read())[0])
    except Exception:
        return None


def reload_now():
    """Load the current certificate files into the running listener (new handshakes only)."""
    if _ctx is None:
        return False
    source, cf, kf = _pick_files()
    _ctx.load_cert_chain(cf, kf)
    _state.update(source=source, cert_file=cf, key_file=kf, loaded_fp=_file_fp(cf),
                  custom_mtime=_mtime(cf, kf) if source == "custom" else None)
    log.info("HTTPS: certificate reloaded (%s)", source)
    return True


async def _check(app):
    if not enabled():
        if _state["running"]:
            await stop()
            log.info("HTTPS: turned off")
        _state["error"] = None
        return
    if not _state["running"]:
        await start(app)
        return
    c, k = custom_paths()
    want_custom = bool(c)
    changed = False
    if want_custom and (_state["source"] != "custom" or _mtime(c, k) != _state["custom_mtime"]):
        changed = True
    elif not want_custom and _state["source"] == "custom":
        changed = True
    else:
        why = await asyncio.to_thread(ensure_leaf)
        changed = bool(why) and _state["source"] == "local"
        if not changed and _state["source"] == "local" and _file_fp(str(LEAF_PEM)) != _state["loaded_fp"]:
            changed = True
    if changed:
        try:
            await asyncio.to_thread(reload_now)
        except Exception as e:
            _state["error"] = "certificate reload failed: %s" % e
            log.error("HTTPS: %s (the previous certificate stays in use)", _state["error"])


async def _monitor_loop(app):
    while True:
        try:
            await _check(app)
        except Exception:
            log.exception("HTTPS check")
        wait = RETRY_EVERY if (enabled() and not _state["running"]) else CHECK_EVERY
        try:
            await asyncio.wait_for(_wake.wait(), wait)
        except asyncio.TimeoutError:
            pass
        _wake.clear()


def poke():
    """Re-check now (Settings changed). Safe from any thread."""
    if _loop is not None and _wake is not None:
        with contextlib.suppress(RuntimeError):
            _loop.call_soon_threadsafe(_wake.set)


def _chain_signals():
    import signal

    def chain(old):
        def handler(signum, frame):
            if _srv is not None:
                _srv.should_exit = True
            if callable(old):
                old(signum, frame)
        return handler
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(Exception):
            old = signal.getsignal(sig)
            if callable(old):
                signal.signal(sig, chain(old))


async def boot(app):
    """App startup: first check (makes the CA and certificate, opens the port) and the background check loop."""
    global _monitor, _wake, _loop
    _loop = asyncio.get_running_loop()
    _wake = asyncio.Event()
    if threading.current_thread() is threading.main_thread():
        _chain_signals()
    try:
        from . import keys
        if not keys.available():
            _state["error"] = "Python package 'cryptography' is missing"
            return
    except Exception:
        pass
    try:
        await _check(app)
    except Exception:
        log.exception("HTTPS start")
    _monitor = asyncio.create_task(_monitor_loop(app), name="https-monitor")


async def shutdown():
    global _monitor
    if _monitor is not None:
        _monitor.cancel()
        with contextlib.suppress(BaseException):
            await _monitor
        _monitor = None
    await stop()


# ----------------------------------------------------------------------------------------------- requests and status
def on_builtin(request):
    """True when the request came in on this process's own HTTPS port (not through a reverse proxy)."""
    try:
        if not _state["running"] or request.scope.get("scheme") != "https":
            return False
        srv = request.scope.get("server") or (None, None)
        return srv[1] == _state["port"]
    except Exception:
        return False


def local_cert_request(request):
    """On the built-in port with this server's own (not publicly trusted) certificate."""
    return on_builtin(request) and _state["source"] == "local"


def ca_pem():
    return CA_PEM.read_bytes() if CA_PEM.is_file() else None


def status():
    """Public facts for pinning (/api/tls/info). No secrets: certificates are sent to every client anyway."""
    x509 = _x()[0]
    out = {"enabled": enabled(), "env_off": env_off(), "running": _state["running"], "port": port(),
           "bind": bind_host(), "http_port": http_port(), "source": _state["source"], "error": _state["error"],
           "custom_error": _state["custom_error"], "since": _state["since"], "ca": None, "leaf": None,
           "pin": None}
    try:
        if CA_PEM.is_file():
            out["ca"] = cert_info(x509.load_pem_x509_certificate(CA_PEM.read_bytes()))
    except Exception as e:
        out["ca_error"] = str(e)
    cf = _state["cert_file"] if _state["running"] else (str(LEAF_PEM) if LEAF_PEM.is_file() else None)
    if cf:
        try:
            with open(cf, "rb") as f:
                out["leaf"] = cert_info(x509.load_pem_x509_certificates(f.read())[0])
        except Exception as e:
            out["leaf_error"] = str(e)
    if out["source"] == "local" or (out["source"] is None and out["ca"]):
        out["pin"] = {"type": "ca", "sha256": out["ca"]["sha256"] if out["ca"] else None,
                      "spki_sha256": out["ca"]["spki_sha256"] if out["ca"] else None,
                      "how": "Trust a certificate chain on this port only if it ends in the CA with this SHA-256 "
                             "(pin the CA, not the server certificate: the server certificate is re-made every "
                             "60 to 90 days and when the LAN addresses change)."}
    elif out["source"] == "custom" and out["leaf"]:
        out["pin"] = {"type": "leaf", "sha256": out["leaf"]["sha256"], "spki_sha256": out["leaf"]["spki_sha256"],
                      "how": "Own certificate: validate it normally; pin the server certificate only if it is not "
                             "publicly trusted."}
    return out
