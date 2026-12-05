"""2.12.1: the first-run setup wizard (MS-118).

1. Unit checks (in-process, own data dir): the setup code (format, file mode, rotation), the wrong-code limits per
   address and for the whole server, the code stopping once a user exists, `app.cli init` / `setup-code`, certificate
   upload checks, and the installer / updater pieces.
2. The whole wizard in a real headless Chrome over the built-in HTTPS port on a brand-new server: plain-HTTP warning,
   a wrong code, an expired (rotated) code, claim, resume after reload before and after the administrator exists,
   every step (skipping the optional TMDB and Email steps), the HTTP->HTTPS redirect, more than one library with the
   first scan in the background, people (by hand and an invite), Finish (summary, scan progress, QR, download link),
   Home with the Getting started guide, and the wizard gone for good.
3. Upgrade: a data dir made by the 2.11.7 code (git history; simulated when that is not available) shows no wizard.

Synthetic media (ffmpeg test patterns) and fake logins only. Set FR_SHOTS=/some/dir to save a screenshot of each step.
Skips the browser parts when Playwright, Chrome or ffmpeg is missing.

    python3 tests/test_v2121.py
"""
import json
import os
import re
import shutil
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
TMP = tempfile.mkdtemp(prefix="ms-v2121-")
os.environ["MS_DATA_DIR"] = TMP + "/unit"
os.environ.pop("MS_HTTPS", None)
os.environ.pop("MS_ADMIN_PASSWORD", None)
from app import auth, db, firstrun, settings, tls  # noqa: E402

fails = []
SHOTS = Path(os.environ["FR_SHOTS"]) if os.environ.get("FR_SHOTS") else None
if SHOTS:
    SHOTS.mkdir(parents=True, exist_ok=True)
UNVERIFIED = ssl.create_default_context()
UNVERIFIED.check_hostname = False
UNVERIFIED.verify_mode = ssl.CERT_NONE


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


_opener = urllib.request.build_opener(_NoRedirect, urllib.request.HTTPSHandler(context=UNVERIFIED))


def http(url, method="GET", body=None, headers=None, tok=None):
    h = dict(headers or {})
    if tok:
        h["Cookie"] = "%s=%s" % (auth.COOKIE, tok)
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    rq = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with _opener.open(rq, timeout=60) as r:
            raw, st, hd = r.read(), r.status, dict(r.headers)
    except urllib.error.HTTPError as e:
        raw, st, hd = e.read(), e.code, dict(e.headers)
    try:
        return st, json.loads(raw), hd
    except ValueError:
        return st, raw.decode("utf-8", "replace"), hd


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


def self_signed(cn="media.example.com"):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    import datetime
    k = ec.generate_private_key(ec.SECP256R1())
    n = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])
    now = datetime.datetime.now(datetime.timezone.utc)
    c = (x509.CertificateBuilder().subject_name(n).issuer_name(n).public_key(k.public_key()).serial_number(x509.random_serial_number())
         .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
         .add_extension(x509.SubjectAlternativeName([x509.DNSName(cn)]), critical=False).sign(k, hashes.SHA256()))
    return (c.public_bytes(serialization.Encoding.PEM).decode(),
            k.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode())


# ----------------------------------------------------------------------------------------------------------- 1. unit
def unit():
    print("# unit")
    db.migrate()
    c1 = firstrun.ensure_code()
    check(bool(c1) and len(c1) == 10 and all(ch in firstrun.ALPHABET for ch in c1), "a 10-character setup code without look-alike characters")
    check(re.match(r"^[A-Z2-9]{5}-[A-Z2-9]{5}$", firstrun.fmt(c1)) is not None, "shown as XXXXX-XXXXX")
    mode = stat.S_IMODE(os.stat(firstrun.CODE_FILE).st_mode)
    check(mode == 0o600 and stat.S_IMODE(os.stat(firstrun.CODE_FILE.parent).st_mode) == 0o700, "data/secrets/setup-code is 0600 in a 0700 folder")
    check(firstrun.ensure_code() == c1, "the code stays the same across restarts")
    check(firstrun.active(), "no users: the wizard is active")
    ip = "198.51.100.7"
    check(firstrun.check_code(firstrun.fmt(c1).lower(), ip) == "ok", "the code is accepted in lower case with the dash")
    for i in range(firstrun.FAILS_PER_IP):
        r = firstrun.check_code("AAAAA-BBBBB", ip)
    check(r == "wrong" and firstrun.check_code(c1, ip) == "locked", "after %d wrong codes even the right one is refused for that address" % firstrun.FAILS_PER_IP)
    check(firstrun.locked_for(ip) > 800, "for about 15 minutes (%ss)" % firstrun.locked_for(ip))
    check(firstrun.check_code(c1, "198.51.100.8") == "ok", "another address is not locked")
    for i in range(firstrun.FAILS_GLOBAL):
        firstrun.check_code("AAAAA-BBBBB", "203.0.113.%d" % (i + 1))
    check(firstrun.check_code(c1, "198.51.100.9") == "locked", "%d wrong codes in an hour lock the whole server" % firstrun.FAILS_GLOBAL)
    firstrun.reset_limits()
    c2 = firstrun.ensure_code(new=True)
    check(c2 != c1 and firstrun.check_code(c1, ip) == "wrong" and firstrun.check_code(c2, ip) == "ok", "a new code (setup-code.sh --new) ends the old one")
    tok = firstrun.new_claim()
    check(firstrun.claim_ok(tok) and not firstrun.claim_ok("x" + tok) and not firstrun.claim_ok(""), "the claim cookie is checked against its hash")
    firstrun.ensure_code(new=True)
    check(not firstrun.claim_ok(tok), "a new code ends a half-finished claim")
    firstrun.reset_limits()
    # an account made outside the wizard (2.11.x, install.sh --create-admin, reset-admin.sh): never a wizard
    auth.create_user("fake-old-admin", "Fake-Pass-0ld", is_admin=True)
    check(not firstrun.active(), "a user and no firstrun_state: not active")
    check(firstrun.ensure_code() is None and not firstrun.CODE_FILE.exists(), "the code file is removed once a user exists")
    check(firstrun.check_code(c2, ip) == "used", "and the code reports 'used'")

    # app.cli init: no admin by default, the old way with MS_ADMIN_PASSWORD
    def cli(data, *args, env=None):
        e = dict(os.environ, MS_DATA_DIR=str(data))
        e.pop("MS_ADMIN_PASSWORD", None)
        e.update(env or {})
        return subprocess.run([sys.executable, "-m", "app.cli"] + list(args), cwd=str(ROOT), env=e, capture_output=True, text=True, timeout=120).stdout
    out = cli(Path(TMP) / "cli1", "init")
    m = re.search(r"^SETUP_CODE=([A-Z2-9]{5}-[A-Z2-9]{5})$", out, re.M)
    check("ADMIN_STATUS=none" in out and m is not None and "password" not in out, "cli init on a new server: no account, prints SETUP_CODE")
    out2 = cli(Path(TMP) / "cli1", "setup-code")
    check(m is not None and ("SETUP_CODE=" + m.group(1)) in out2, "cli setup-code prints the same code")
    out3 = cli(Path(TMP) / "cli1", "setup-code", "--new")
    check("SETUP_CODE=" in out3 and m is not None and m.group(1) not in out3, "cli setup-code --new prints a new code")
    out4 = cli(Path(TMP) / "cli2", "init", env={"MS_ADMIN_PASSWORD": "Fake-Init-Pass"})
    check("ADMIN_STATUS=created" in out4 and "Fake-Init-Pass" not in out4 and not (Path(TMP) / "cli2" / "secrets" / "setup-code").exists(),
          "MS_ADMIN_PASSWORD (install.sh --create-admin): the old admin account, no setup code")
    check("ADMIN_STATUS=exists" in cli(Path(TMP) / "cli2", "init"), "cli init again: the admin is kept")

    # uploads
    cp, kp = self_signed()
    _, kp_other = self_signed("other.example.com")
    try:
        tls.save_upload(cp, kp_other); bad = False
    except ValueError:
        bad = True
    check(bad and not tls.CUSTOM_PEM.exists(), "a certificate with the wrong key is refused and nothing is kept")
    try:
        tls.save_upload("not a cert", "nope"); bad = False
    except ValueError:
        bad = True
    check(bad, "text that isn't PEM is refused")
    c, k = tls.save_upload(cp, kp)
    check(Path(c).is_file() and stat.S_IMODE(os.stat(k).st_mode) == 0o600, "a matching pair is kept in data/secrets/tls (key 0600)")

    # installer / updater
    ins = (ROOT / "install.sh").read_text()
    upd = (ROOT / "update.sh").read_text()
    sc = ROOT / "setup-code.sh"
    check("--create-admin" in ins and "SETUP_CODE" in ins and "setup-code.sh" in ins and "app.cli init" in ins, "install.sh prints the setup code and keeps --create-admin")
    check("chmod 600 \"$CODE_FILE\"" in ins and "chown root:root \"$CODE_FILE\"" in ins, "install.sh saves SETUP_CODE root-only (600)")
    check("--exclude '/SETUP_CODE'" in upd and "ADMIN_STATUS=none" in upd, "update.sh keeps SETUP_CODE and says when setup is unfinished")
    check(sc.is_file() and os.access(sc, os.X_OK) and subprocess.run(["bash", "-n", str(sc)]).returncode == 0, "setup-code.sh exists, is executable and parses")
    for f in ("install.sh", "update.sh"):
        check(subprocess.run(["bash", "-n", str(ROOT / f)]).returncode == 0, "%s parses" % f)


# ----------------------------------------------------------------------------------------------------------- servers
PROCS = []


def start(name, data_dir=None, cwd=ROOT):
    port, hport = free_port(), free_port()
    env = dict(os.environ)
    env.update({"MS_DATA_DIR": str(data_dir or Path(TMP) / name), "MS_HTTPS_PORT": str(hport), "MS_HTTPS_CHECK_S": "2", "MS_HTTPS_RETRY_S": "2"})
    env.pop("MS_ADMIN_PASSWORD", None)
    log = Path(TMP) / (name + ".log")
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
                         cwd=str(cwd), env=env, stdout=open(log, "w"), stderr=subprocess.STDOUT)
    PROCS.append(p)
    for _ in range(150):
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/api/health" % port, timeout=2)
            urllib.request.urlopen(urllib.request.Request("https://127.0.0.1:%d/api/health" % hport), timeout=2, context=UNVERIFIED)
            break
        except Exception:
            time.sleep(0.2)
    return p, port, hport, log


def stop(p):
    p.terminate()
    try:
        p.wait(10)
    except Exception:
        p.kill()


def make_media(root, names):
    F = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    for name in names:
        d = Path(root) / name
        d.mkdir(parents=True, exist_ok=True)
        subprocess.run(F + ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "3",
                            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(d / (name + ".mp4"))], check=True)


SANITIZE = """([host]) => {
  // screenshots only: this machine's name and private addresses become documentation values (192.0.2.x, moxmus-test)
  const priv = /\\b(10\\.\\d{1,3}\\.\\d{1,3}\\.\\d{1,3}|192\\.168\\.\\d{1,3}\\.\\d{1,3}|172\\.(1[6-9]|2\\d|3[01])\\.\\d{1,3}\\.\\d{1,3})\\b/g;
  const hre = new RegExp(host.replace(/[.*+?^${}()|[\\]\\\\]/g, "\\\\$&"), "gi");
  let n = 0;
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const seen = new Map();
  while (w.nextNode()) {
    const t = w.currentNode;
    const v = t.nodeValue.replace(priv, (m) => { if (!seen.has(m)) seen.set(m, "192.0.2." + (11 + seen.size)); return seen.get(m); }).replace(hre, "moxmus-test");
    if (v !== t.nodeValue) { t.nodeValue = v; n++; }
  }
  return n;
}"""


def shot(pg, name):
    if SHOTS:
        pg.evaluate(SANITIZE, [socket.gethostname().split(".")[0]])
        pg.wait_for_timeout(250)
        pg.screenshot(path=str(SHOTS / name), full_page=True)


def step_is(pg, sid, timeout=20000):
    try:
        pg.wait_for_selector('#fr[data-step="%s"]' % sid, timeout=timeout)
    except Exception:
        at = pg.evaluate("(() => { const f = document.querySelector('#fr'); const e = document.querySelector('#fr-err'); return [f ? f.dataset.step : null, e ? e.textContent : null, document.querySelector('#modal') && !document.querySelector('#modal').classList.contains('hidden')]; })()")
        print("  waiting for step %s; the page is at %s" % (sid, at))
        if SHOTS:
            pg.screenshot(path=str(SHOTS / ("fail-" + sid + ".png")), full_page=True)
        raise
    return True


# ----------------------------------------------------------------------------------------------------------- 2. wizard
def wizard(sync_playwright):
    print("# the wizard in Chrome over HTTPS")
    movies, clips = Path(TMP) / "media" / "movies", Path(TMP) / "media" / "clips"
    make_media(movies, ["Harbor Days (2019)", "Ember Road (2021)", "North Light (2022)"])
    make_media(clips, ["Test Pattern One", "Test Pattern Two"])
    p, port, hport, log = start("srv")
    H, B = "http://127.0.0.1:%d" % port, "https://127.0.0.1:%d" % hport
    data = Path(TMP) / "srv"
    code = (data / "secrets" / "setup-code").read_text().strip()
    check(code in log.read_text(), "the service log shows the setup code")
    st, fr, _ = http(B + "/api/firstrun")
    check(st == 200 and fr["active"] and fr["step"] == "claim" and not fr["admin_exists"] and fr["this_request_https"], "/api/firstrun: active, step claim, over https")
    st, r, _ = http(B + "/api/setup", "POST", {"username": "fake-sneaky", "password": "Fake-Pass-xx"})
    check(st == 403 and r["detail"]["code"] == "setup_code_wrong", "the old /api/setup needs the setup code now (%s)" % st)
    st, r, _ = http(B + "/api/firstrun/admin", "POST", {"username": "fake-sneaky", "password": "Fake-Pass-xx"})
    check(st == 403 and r["detail"]["code"] == "setup_claim_needed", "creating the admin without a claim is refused")
    st, r, _ = http(B + "/api/me")
    check(st == 401, "no account exists yet")

    with sync_playwright() as pw:
        br = pw.chromium.launch(channel="chrome", headless=True, args=["--no-sandbox", "--disable-gpu"])
        ctx = br.new_context(viewport={"width": 1280, "height": 900}, ignore_https_errors=True)
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)

        # plain HTTP: the wizard says so and links to HTTPS
        pg.goto(H + "/", wait_until="domcontentloaded")
        step_is(pg, "claim")
        check(pg.is_visible("#fr-http") and ("https://127.0.0.1:%d" % hport) in pg.inner_text("#fr-http"), "on plain HTTP the claim step links to the HTTPS address")
        shot(pg, "00-claim-over-plain-http.png")

        # step 1: claim, over HTTPS
        pg.goto(B + "/", wait_until="domcontentloaded")
        step_is(pg, "claim")
        check(pg.locator("#fr-http").count() == 0, "over HTTPS there is no plain-HTTP warning")
        check(pg.locator(".fr-ri").count() == 11, "eleven steps in the list")
        shot(pg, "01-claim.png")
        pg.fill("#fr-code", "AAAAA-BBBBB"); pg.click("#fr-next")
        pg.wait_for_function("document.querySelector('#fr-err').textContent.includes('not right')", timeout=10000)
        check("tries left" in pg.inner_text("#fr-err"), "a wrong code: 'not right' and the tries left (%s)" % pg.inner_text("#fr-err"))
        shot(pg, "01b-claim-wrong-code.png")
        # an expired code: a new one was made on the server (setup-code.sh --new)
        out = subprocess.run([sys.executable, "-m", "app.cli", "setup-code", "--new"], cwd=str(ROOT), env=dict(os.environ, MS_DATA_DIR=str(data)),
                             capture_output=True, text=True, timeout=60).stdout
        new_code = re.search(r"SETUP_CODE=(\S+)", out).group(1)
        pg.fill("#fr-code", code); pg.click("#fr-next")
        pg.wait_for_timeout(800)
        check(pg.locator('#fr[data-step="claim"]').count() == 1 and "not right" in pg.inner_text("#fr-err"), "the old (expired) code no longer works")
        pg.fill("#fr-code", new_code.lower().replace("-", "")); pg.click("#fr-next")
        step_is(pg, "admin")
        check(True, "the new code claims the server")
        pg.reload(wait_until="domcontentloaded")
        step_is(pg, "admin")
        check(True, "reload after the claim: back at Create the administrator")
        shot(pg, "02-admin.png")

        # step 2: the administrator
        pg.fill("#fr-u", "fake-admin"); pg.fill("#fr-p", "Fake-Pass-2121"); pg.fill("#fr-p2", "Fake-Pass-2121x")
        pg.click("#fr-next"); pg.wait_for_timeout(300)
        check("match" in pg.inner_text("#fr-err"), "passwords that differ are caught")
        pg.fill("#fr-p2", "Fake-Pass-2121"); pg.fill("#fr-e", "admin@example.com"); pg.click("#fr-next")
        step_is(pg, "https")
        check(not (data / "secrets" / "setup-code").exists(), "the setup code file is gone once the administrator exists")
        tok = [c["value"] for c in ctx.cookies() if c["name"] == auth.COOKIE][0]
        st, me, _ = http(B + "/api/me", tok=tok)
        check(st == 200 and me["username"] == "fake-admin" and me["is_admin"], "signed in as the new administrator")
        st, r, _ = http(B + "/api/firstrun/claim", "POST", {"code": new_code})
        check(st == 410, "the code is used up once the administrator exists (%s)" % st)

        # step 3: secure connection
        ti = http(B + "/api/tls/info")[1]
        check(ti["ca"]["sha256_colon"] in pg.inner_text("#fr"), "the certificate authority fingerprint is shown")
        shot(pg, "03-secure-connection.png")
        pg.check('input[name=fr-tls][value=own]')
        pg.click("#fr-next"); pg.wait_for_timeout(400)
        check("Choose both" in pg.inner_text("#fr-err"), "uploading needs both files")
        pg.check('input[name=fr-tls][value=domain]')
        pg.fill("#fr-names", "media.example.com")
        pg.locator("#fr-redir").check(force=True)
        shot(pg, "03b-secure-connection-domain.png")
        pg.click("#fr-next")
        step_is(pg, "server")
        hs = http(B + "/api/settings/https", tok=tok)[1]
        check(hs["names"] == "media.example.com" and hs["redirect"], "own domain and the redirect are saved")
        st, _, hd = http(H + "/", headers={"Accept": "text/html"})
        check(st == 307 and hd.get("location", hd.get("Location", "")).startswith("https://127.0.0.1:%d/" % hport), "plain-HTTP web page -> HTTPS (%s)" % st)
        check(http(H + "/api/health")[0] == 200, "the API on plain HTTP is not redirected")
        check(http(H + "/", headers={"X-Forwarded-For": "192.0.2.10"})[0] == 200, "a reverse-proxied request is not redirected")
        check(http(H + "/", headers={"User-Agent": "Roku/DVP-14.0"})[0] == 200, "the Roku channel is not redirected")
        for _ in range(40):
            leaf = http(B + "/api/tls/info")[1].get("leaf") or {}
            if "media.example.com" in (leaf.get("names") or []):
                break
            time.sleep(0.5)
        check("media.example.com" in (leaf.get("names") or []), "the server's own certificate now covers media.example.com")

        # step 4: name, language and region
        shot(pg, "04-name-language-region.png")
        pg.fill("#fr-name", "Test Server"); pg.select_option("#fr-lang", "fr"); pg.select_option("#fr-reg", "CA")
        pg.click("#fr-next")
        step_is(pg, "libraries")
        cfg = http(B + "/api/settings", tok=tok)[1]
        em = http(B + "/api/settings/email", tok=tok)[1]
        check(cfg["tmdb_language"] == "fr-CA" and em["server_name"] == "Test Server", "name and fr-CA saved")

        # step 5: libraries (required: Continue waits for one)
        check(pg.is_disabled("#fr-next"), "Continue is off until there is a library")
        shot(pg, "05-libraries-empty.png")
        st, r, _ = http(B + "/api/firstrun/step", "PUT", {"step": "libraries", "done": True, "at": "tmdb"}, tok=tok)
        check(st == 400, "the server also refuses to pass the libraries step without one")
        pg.click("#fr-addlib")
        pg.wait_for_selector("#al-path", timeout=10000)
        pg.fill("#al-path", str(movies))
        shot(pg, "05b-add-library.png")
        pg.click("#al-save")
        pg.wait_for_selector(".fr-libs", timeout=20000)
        check(pg.locator('#fr[data-step="libraries"]').count() == 1, "adding a library keeps the wizard open")
        pg.click("#fr-addlib")
        pg.wait_for_selector("#al-path", timeout=10000)
        pg.click('#al-kind button[data-k="other"]')
        pg.fill("#al-name", "Test Clips"); pg.fill("#al-path", str(clips))
        pg.click("#al-save")
        pg.wait_for_function("document.querySelectorAll('.fr-libs tr').length === 3", timeout=20000)
        check(True, "a second library")
        pg.wait_for_function("[...document.querySelectorAll('.fr-libs tr td:last-child')].every(td => /title/.test(td.textContent))", timeout=60000)
        check("3 titles" in pg.inner_text(".fr-libs"), "the first scan ran in the background and the table updated (%s)" % pg.inner_text(".fr-libs").replace("\n", " "))
        shot(pg, "05c-libraries-scanned.png")
        pg.reload(wait_until="domcontentloaded")
        step_is(pg, "libraries")
        check(True, "reload: back at Add libraries")
        # closing the page: a new browser signs in and lands on the same step
        ctx2 = br.new_context(viewport={"width": 1280, "height": 900}, ignore_https_errors=True)
        pg2 = ctx2.new_page()
        pg2.goto(B + "/", wait_until="domcontentloaded")
        pg2.wait_for_selector("#loginf", timeout=20000)
        check(pg2.locator("#fr").count() == 0, "signed out: the sign-in page, not the wizard")
        pg2.fill("#lu", "fake-admin"); pg2.fill("#lp", "Fake-Pass-2121"); pg2.click("#loginf button[type=submit]")
        step_is(pg2, "libraries")
        check(True, "another browser: sign in and the wizard resumes at Add libraries")
        ctx2.close()
        pg.click("#fr-next")
        step_is(pg, "tmdb")

        # step 6: TMDB (skipped)
        shot(pg, "06-tmdb.png")
        pg.click("#fr-skip")
        step_is(pg, "transcoding", 60000)

        # step 7: hardware transcoding
        pg.wait_for_selector("#fr-hw", timeout=60000)
        shot(pg, "07-hardware-transcoding.png")
        if pg.is_checked("#fr-hw"):
            pg.locator("#fr-hw").uncheck(force=True)
        pg.click("#fr-next")
        step_is(pg, "email", 60000)
        check(http(B + "/api/hw", tok=tok)[1]["mode"] == "off", "hardware transcoding turned off")

        # step 8: email (skipped)
        shot(pg, "08-email.png")
        pg.click("#fr-skip")
        step_is(pg, "remote")

        # step 9: away from home
        shot(pg, "09-away-from-home.png")
        pg.fill("#fr-pub", "https://movies.example.com"); pg.fill("#fr-tp", "192.0.2.10")
        pg.click("#fr-next")
        step_is(pg, "people")
        check(http(B + "/api/settings/network", tok=tok)[1]["trusted_proxies"] == "192.0.2.10", "trusted proxies saved")

        # step 10: people
        check("does not include Photos" in pg.inner_text("#fr").replace("<b>", "") or "not</b> include Photos" in pg.inner_html("#fr") or "not include Photos" in pg.inner_text("#fr"),
              "the people step says All libraries leaves out Photos")
        pg.click("#fr-adduser")
        pg.wait_for_selector("#fu-u", timeout=10000)
        pg.fill("#fu-u", "fake-viewer"); pg.fill("#fu-p", "Fake-Pass-viewer")
        pg.click("#fu-save")
        pg.wait_for_function("document.querySelector('.fr-people') && document.querySelector('.fr-people').textContent.includes('fake-viewer')", timeout=10000)
        check(True, "a user added by hand shows in the list")
        pg.click("#fr-inv")
        pg.wait_for_selector("#iv-email", timeout=10000)
        pg.fill("#iv-email", "friend@example.com")
        pg.check('input[name=ivk][value=account]')
        pg.click("#iv-go")
        pg.wait_for_selector("#inv-done", timeout=20000)
        pg.click("#inv-done")
        pg.wait_for_function("document.querySelector('.fr-people') && document.querySelector('.fr-people').textContent.includes('friend@example.com')", timeout=10000)
        check(pg.locator('#fr[data-step="people"]').count() == 1, "an invite: its Done button returns to the wizard, which lists it")
        shot(pg, "10-invite-people.png")
        pg.click("#fr-next")
        step_is(pg, "finish")

        # step 11: finish
        pg.wait_for_selector(".fr-qr svg", timeout=10000)
        txt = pg.inner_text("#fr")
        check("Test Server" in txt and "fr-CA" in txt and "Harbor" not in txt, "the summary shows the choices")
        check("Skipped" in txt and "movies.example.com" in txt, "skipped TMDB and the public address in the summary")
        check(pg.get_attribute("#fr-dl", "href") == "https://moxmus.com/download/", "a moxmus.com/download link")
        check(pg.inner_text("#fr-addr") == "https://movies.example.com", "the address for the apps (and in the QR code)")
        check(pg.locator(".fr-scan").count() == 2, "scan progress for both libraries")
        shot(pg, "11-finish.png")
        fs = http(B + "/api/firstrun", tok=tok)[1]
        check(set(fs["skipped"]) == {"tmdb", "email"} and {"claim", "admin", "https", "server", "libraries", "transcoding", "remote", "people"} <= set(fs["done"]),
              "done / skipped saved on the server (%s / %s)" % (fs["done"], fs["skipped"]))
        pg.click("#fr-done")
        pg.wait_for_selector("#gs-btn", timeout=20000)
        where = pg.evaluate("[location.hash, document.querySelector('#view') && document.querySelector('#view').dataset.view, document.querySelector('#shell').className, !!document.querySelector('#fr')]")
        check(where[1] == "home" and "hidden" not in where[2] and not where[3], "Finish lands on Home (%s)" % where)
        check(pg.locator(".top #gs-btn").count() == 1 and pg.locator("#setup-guide, #sg-home-anchor").count() == 0, "with the Getting started button in the top bar (no panel on Home)")
        check(pg.is_hidden("#gs-menu"), "the Getting started menu is CLOSED after the wizard (2.12.2)")
        pg.wait_for_function("() => /\\d of 8/.test(document.querySelector('#gs-n').textContent)", timeout=15000)
        pg.click("#gs-btn"); pg.wait_for_selector("#gs-menu:not(.hidden)")
        check(pg.locator(".gs-row.done").count() >= 4, "the steps the wizard covered are ticked (%d)" % pg.locator(".gs-row.done").count())
        pg.keyboard.press("Escape")
        shot(pg, "12-home-getting-started.png")
        fs = http(B + "/api/firstrun", tok=tok)[1]
        check(fs == {"active": False, "version": fs["version"]}, "/api/firstrun: not active any more")
        check(http(B + "/api/firstrun/step", "PUT", {"at": "https"}, tok=tok)[0] == 409, "the wizard's step API refuses after Finish")
        check(http(B + "/api/firstrun/finish", "POST", {}, tok=tok)[0] == 409, "and Finish can't run twice")
        pg.reload(wait_until="domcontentloaded")
        pg.wait_for_selector("#shell:not(.hidden)", timeout=20000)
        check(pg.locator("#fr").count() == 0, "reload after Finish: no wizard")
        pg.click("#gs-btn"); pg.wait_for_selector("#gs-menu:not(.hidden)")
        pg.click("#gs-hide")
        check(pg.locator("#gs-wrap:visible").count() == 0, "Hide guide takes the button off the top bar")
        errs = [e for e in errs if "ServiceWorker" not in e and "fetching the script" not in e]   # sw.js can't load over an untrusted certificate
        check(not errs, "no page errors (%s)" % errs[:3])
        br.close()
    stop(p)
    t = log.read_text()
    check("Traceback" not in t, "no traceback in the server log")
    if "Traceback" in t:
        print(t[-4000:])


# ----------------------------------------------------------------------------------------------------------- 3. upgrade
def old_tree():
    """The server tree of the 2.11.7 release, from git history; None when that isn't available."""
    try:
        top = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--show-toplevel"], capture_output=True, text=True, timeout=30).stdout.strip()
        sha = subprocess.run(["git", "-C", top, "log", "--full-history", "--format=%H", "-n", "1", "-S", '__version__ = "2.11.7"', "--", "server/app/version.py"],
                             capture_output=True, text=True, timeout=60).stdout.strip()
        if not sha:
            return None
        d = Path(TMP) / "old"
        d.mkdir()
        a = subprocess.run(["git", "-C", top, "archive", sha + ":server"], capture_output=True, timeout=120).stdout
        subprocess.run(["tar", "-x", "-C", str(d)], input=a, check=True)
        return d if (d / "app" / "version.py").read_text().count("2.11.7") else None
    except Exception:
        return None


def upgrade(sync_playwright):
    print("# upgrade from a 2.11.7 data dir")
    data = Path(TMP) / "olddata"
    old = old_tree()
    if old:
        e = dict(os.environ, MS_DATA_DIR=str(data), MS_ADMIN_PASSWORD="Fake-Old-2117")
        out = subprocess.run([sys.executable, "-m", "app.cli", "init"], cwd=str(old), env=e, capture_output=True, text=True, timeout=120).stdout
        check("ADMIN_STATUS=created" in out, "the 2.11.7 code made its admin the 2.11.7 way")
    else:
        print("  (no git history: simulating a 2.11.7 data dir)")
        e = dict(os.environ, MS_DATA_DIR=str(data))
        subprocess.run([sys.executable, "-c", "from app import auth, db; db.migrate(); auth.create_user('admin', 'Fake-Old-2117', is_admin=True, must_change=True)"],
                       cwd=str(ROOT), env=e, check=True, timeout=120)
    p, port, hport, log = start("upg", data_dir=data)
    B = "https://127.0.0.1:%d" % hport
    st, fr, _ = http(B + "/api/firstrun")
    check(st == 200 and fr == {"active": False, "version": fr["version"]} and fr["version"] != "2.11.7", "upgraded server: /api/firstrun active=false")
    st, ss, _ = http(B + "/api/setup-status")
    check(ss["firstrun"] is False and ss["needs_setup"] is False, "setup-status: no first run")
    check(not (data / "secrets" / "setup-code").exists(), "no setup code is made on an upgraded server")
    check(http(B + "/api/firstrun/claim", "POST", {"code": "AAAAA-BBBBB"})[0] == 410, "claiming an upgraded server is refused")
    check("FIRST-RUN" not in log.read_text(), "nothing about first-run setup in its log")
    with sync_playwright() as pw:
        br = pw.chromium.launch(channel="chrome", headless=True, args=["--no-sandbox", "--disable-gpu"])
        pg = br.new_context(viewport={"width": 1280, "height": 900}, ignore_https_errors=True).new_page()
        pg.goto(B + "/", wait_until="domcontentloaded")
        pg.wait_for_selector("#loginf", timeout=20000)
        check(pg.locator("#fr").count() == 0, "the browser shows the sign-in page, no wizard")
        pg.fill("#lu", "admin"); pg.fill("#lp", "Fake-Old-2117"); pg.click("#loginf button[type=submit]")
        pg.wait_for_selector("#pc", timeout=20000)
        check(pg.locator("#fr").count() == 0, "signing in works as before (choose a new password), still no wizard")
        shot(pg, "13-upgraded-server-no-wizard.png")
        br.close()
    stop(p)
    check("Traceback" not in log.read_text(), "no traceback in the upgraded server's log")


def main():
    try:
        unit()
        try:
            from playwright.sync_api import sync_playwright
        except ImportError as e:
            print("skip browser parts: Playwright is not installed (%s)" % e)
            sync_playwright = None
        if sync_playwright and (not shutil.which("google-chrome") or not shutil.which("ffmpeg")):
            print("skip browser parts: google-chrome or ffmpeg is not installed")
            sync_playwright = None
        if sync_playwright:
            wizard(sync_playwright)
            upgrade(sync_playwright)
    finally:
        for p in PROCS:
            if p.poll() is None:
                stop(p)
    print("\n%d failed" % len(fails))
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
