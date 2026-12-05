"""2.12.2: fixes found on the first real install of 2.12.1.

1. Test email (setup wizard Email step and Settings > Email): the button was disabled until the address had been saved and
   nothing saved it first, so it did nothing and said nothing. Now: always enabled, saves what is typed, shows Sending...,
   then success or the mail server's own error; before and after saving; no re-render wipes the message. Fake SMTP server.
2. Getting started is closed by default (also after the wizard) and re-openable; it lives in the top bar, so a scan adding
   titles never replaces it: the same DOM nodes, the menu stays open, ticks update in place.
3. install.sh unpacked in a home folder copies itself to /opt/media-server (the destination is overridden here) instead
   of failing; reset-firstrun.sh gives the setup wizard back (all with shims, nothing real is installed or stopped).

Synthetic media (ffmpeg test patterns) and fake logins only. Skips the browser parts when Playwright, Chrome or ffmpeg is missing.

    python3 tests/test_v2122.py
"""
import json
import os
import re
import shutil
import socket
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
sys.path.insert(0, str(HERE))
TMP = tempfile.mkdtemp(prefix="ms-v2122-")
os.environ["MS_DATA_DIR"] = TMP + "/unit"
os.environ.pop("MS_HTTPS", None)
os.environ.pop("MS_ADMIN_PASSWORD", None)
import mock_smtp  # noqa: E402
from app import auth, db  # noqa: E402

SMTP = mock_smtp.start("starttls")          # "localhost:<port>" with STARTTLS and a throwaway certificate
os.environ["MS_SMTP_CAFILE"] = mock_smtp.CAFILE
fails = []
SHOTS = Path(os.environ["SG_SHOTS"]) if os.environ.get("SG_SHOTS") else None
if SHOTS:
    SHOTS.mkdir(parents=True, exist_ok=True)


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def shot(pg, name):
    if SHOTS:
        pg.screenshot(path=str(SHOTS / name))


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


PROCS = []


def start(name):
    port = free_port()
    env = dict(os.environ)
    env.update({"MS_DATA_DIR": str(Path(TMP) / name), "MS_HTTPS": "off", "MS_HTTPS_PORT": str(free_port())})
    log = Path(TMP) / (name + ".log")
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
                         cwd=str(ROOT), env=env, stdout=open(log, "w"), stderr=subprocess.STDOUT)
    PROCS.append(p)
    for _ in range(150):
        try:
            urllib.request.urlopen("http://127.0.0.1:%d/api/health" % port, timeout=2); break
        except Exception:
            time.sleep(0.2)
    return p, port, log


def stop(p):
    p.terminate()
    try:
        p.wait(10)
    except Exception:
        p.kill()


def http(base, path, tok=None, method="GET", body=None, cookie=None):
    h = {}
    if tok:
        h["Cookie"] = "%s=%s" % (auth.COOKIE, tok)
    if cookie:
        h["Cookie"] = cookie
    data = None
    if body is not None:
        data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    try:
        with urllib.request.urlopen(urllib.request.Request(base + path, data=data, method=method, headers=h), timeout=60) as r:
            raw, st, hd = r.read(), r.status, r.headers
    except urllib.error.HTTPError as e:
        raw, st, hd = e.read(), e.code, e.headers
    try:
        return st, json.loads(raw), hd
    except ValueError:
        return st, raw.decode("utf-8", "replace"), hd


def make_media(root, names, secs=3):
    F = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    for name in names:
        d = Path(root) / name
        d.mkdir(parents=True, exist_ok=True)
        subprocess.run(F + ["-f", "lavfi", "-i", "testsrc2=size=320x180:rate=12", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", str(secs),
                            "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac", str(d / (name + ".mp4"))], check=True)


# ------------------------------------------------------------------------------------------------ 3. shell scripts
def shims(d):
    """A PATH of fakes: sudo (runs the command), id (root, no service user), systemctl (logs the call)."""
    b = Path(d) / "bin"
    b.mkdir(parents=True, exist_ok=True)
    (b / "sudo").write_text('#!/bin/sh\nwhile [ "${1#-}" != "$1" ]; do shift; done\nexec "$@"\n')
    (b / "id").write_text('#!/bin/sh\n[ "$1" = "-u" ] && { echo 0; exit 0; }\nexit 1\n')
    (b / "systemctl").write_text('#!/bin/sh\necho "systemctl $*" >> "$SHIM_LOG"\nexit 0\n')
    for f in b.iterdir():
        f.chmod(0o755)
    return b


def fake_tree(dst):
    dst = Path(dst)
    (dst / "app").mkdir(parents=True)
    for f in ("main.py", "requirements.txt", ".env.example", "install.sh", "update.sh", "reset-firstrun.sh", "setup-code.sh"):
        shutil.copy(ROOT / f, dst / f)
    (dst / "app" / "version.py").write_text('__version__ = "9.9.9"\n')
    (dst / "app" / "code.py").write_text("x = 1\n")


def scripts():
    print("# install.sh from a home folder, reset-firstrun.sh")
    ins = (ROOT / "install.sh").read_text()
    check("service user cannot read it.\n       Move it" not in ins and "Copying MOXMUS to $DEST" in ins, "install.sh no longer stops with 'move it yourself' for /home and /root")
    for f in ("install.sh", "update.sh", "reset-firstrun.sh", "setup-code.sh"):
        check(subprocess.run(["bash", "-n", str(ROOT / f)]).returncode == 0, "%s parses" % f)
    check(os.access(ROOT / "reset-firstrun.sh", os.X_OK), "reset-firstrun.sh is executable")
    check('rm -f "$PROJECT_DIR/SETUP_CODE"' in (ROOT / "update.sh").read_text() and 'rm -f "$CODE_FILE"' in ins, "install.sh and update.sh delete a SETUP_CODE left over from before the administrator existed")

    home = Path.home()
    if str(home).startswith(("/home/", "/root")):
        src = Path(tempfile.mkdtemp(prefix="ms-v2122-home-", dir=str(home))) / "media-server"
        try:
            fake_tree(src)
            (src / ".env").write_text("MS_FAKE=1\n")
            (src / "data").mkdir()
            (src / "data" / "keep.db").write_text("x")
            dest = Path(TMP) / "opt" / "media-server"
            (dest / "data").mkdir(parents=True)
            (dest / "main.py").write_text("old")
            (dest / "data" / "old.db").write_text("old")
            (dest / ".env").write_text("MS_KEEP=1\n")
            env = dict(os.environ, PATH=str(shims(TMP)) + os.pathsep + os.environ["PATH"], MS_INSTALL_DEST=str(dest), MS_INSTALL_COPY_ONLY="1", SHIM_LOG=str(Path(TMP) / "shim.log"))
            r = subprocess.run(["bash", str(src / "install.sh"), "--skip-apt"], capture_output=True, text=True, env=env, timeout=120)
            out = r.stdout + r.stderr
            check(r.returncode == 0 and "inside a home folder" in out and "Copying MOXMUS to" in out, "run from a home folder: says so and copies (rc=%s)" % r.returncode)
            check("FAILED" not in out, "and does not fail")
            check((dest / "main.py").is_file() and (dest / "app" / "version.py").is_file() and (dest / "install.sh").is_file(), "the code is copied to the destination")
            check((dest / ".env").read_text() == "MS_KEEP=1\n" and (dest / "data" / "old.db").is_file() and not (dest / "data" / "keep.db").exists(), "an existing .env and data folder there are kept, the source's are not copied over them")
            check((src / "main.py").is_file() and (src / ".env").is_file(), "the original folder is left as it was")
            check("already holds an install" in out, "it tells you an existing install there was refreshed")
        finally:
            shutil.rmtree(src.parent, ignore_errors=True)
    else:
        print("  skip - HOME is not under /home or /root here")

    # reset-firstrun.sh
    t = Path(TMP) / "reset-tree"
    fake_tree(t)
    (t / ".venv" / "bin").mkdir(parents=True)
    py = t / ".venv" / "bin" / "python"
    py.write_text('#!/bin/sh\n# fake: python -m app.cli init\nmkdir -p data\necho "database: data/media-server.db"\necho ADMIN_STATUS=none\necho SETUP_CODE=ABCDE-23456\n')
    py.chmod(0o755)
    (t / "data" / "secrets" / "tls").mkdir(parents=True)
    (t / "data" / "secrets" / "tls" / "ca.pem").write_text("CA")
    (t / "data" / "media-server.db").write_text("accounts and libraries")
    (t / "data" / "secrets" / "smtp.sealed").write_text("sealed")
    (t / "SETUP_CODE").write_text("old")
    (t / "ADMIN_PASSWORD").write_text("old")
    (t / ".env").write_text("MS_KEEP=1\n")
    log = Path(TMP) / "reset-shim.log"
    env = dict(os.environ, PATH=str(shims(Path(TMP) / "rs")) + os.pathsep + os.environ["PATH"], SHIM_LOG=str(log))
    r = subprocess.run(["bash", str(t / "reset-firstrun.sh")], input="no\n", capture_output=True, text=True, env=env, timeout=60, cwd=str(t))
    check(r.returncode != 0 and (t / "data" / "media-server.db").is_file() and not list(t.glob("data.before-reset-*")), "without typing YES nothing changes")
    r = subprocess.run(["bash", str(t / "reset-firstrun.sh"), "--yes"], capture_output=True, text=True, env=env, timeout=60, cwd=str(t))
    kept = list(t.glob("data.before-reset-*"))
    check(r.returncode == 0 and len(kept) == 1, "--yes resets (rc=%s) %s" % (r.returncode, (r.stdout + r.stderr)[-300:]))
    if kept:
        check((kept[0] / "media-server.db").read_text() == "accounts and libraries" and (kept[0] / "secrets" / "smtp.sealed").is_file(), "the old data is moved aside, not deleted")
    check(not (t / "data" / "media-server.db").exists() and not (t / "data" / "secrets" / "smtp.sealed").exists(), "the new data folder has no old accounts, settings or saved email password")
    check((t / "data" / "secrets" / "tls" / "ca.pem").read_text() == "CA", "the HTTPS certificate authority is carried over")
    check((t / ".env").read_text() == "MS_KEEP=1\n" and not (t / "ADMIN_PASSWORD").exists(), ".env is kept; ADMIN_PASSWORD is removed")
    check("ABCDE-23456" in (t / "SETUP_CODE").read_text() and oct((t / "SETUP_CODE").stat().st_mode & 0o777) == "0o600", "a new SETUP_CODE is written, mode 600")
    check("Setup code: ABCDE-23456" in r.stdout, "and printed")
    calls = log.read_text().splitlines() if log.exists() else []
    stops = [i for i, c in enumerate(calls) if c.startswith("systemctl stop")]
    starts = [i for i, c in enumerate(calls) if c.startswith("systemctl start")]
    check(stops and starts and stops[0] < starts[0], "the service is stopped before the move and started after (%s)" % calls)


# ------------------------------------------------------------------------------------------------ 1 + 2. browser
def run_browser():
    print("# browser")
    from playwright.sync_api import sync_playwright
    mov = Path(TMP) / "media" / "movies"
    make_media(mov, ["Harbor Days (2019)", "Ember Road (2021)", "North Light (2022)"])
    db.migrate()
    auth.create_user("setup-admin", "Fake-Pass-2122", is_admin=True, must_change=False)
    pa, PA, loga = start("unit")           # the same data dir the admin was just created in
    BA = "http://127.0.0.1:%d" % PA
    pb, PB, logb = start("wiz")            # a brand-new server: the setup wizard
    BB = "http://127.0.0.1:%d" % PB
    try:
        with sync_playwright() as p:
            br = p.chromium.launch(channel="chrome", headless=True, args=["--no-sandbox", "--disable-gpu"])
            browser_part(br, BA, BB, mov)
            br.close()
    finally:
        for x in (pa, pb):
            stop(x)
    for n, lg in (("server A", loga), ("server B", logb)):
        t = lg.read_text()
        # two servers on one machine make the second's mDNS name clash: that logged traceback is expected here
        bad = [m for m in re.finditer(r"(.*)\nTraceback", t) if "LAN discovery" not in m.group(1)]
        check(not bad, "no traceback in the %s log" % n)
        if bad:
            print(t[-3000:])
    check(PW not in loga.read_text() + logb.read_text(), "the app password is in no server log")


PW = mock_smtp.PASSWORD


def fill_custom(pg, pre, pw=PW, user=mock_smtp.USER):
    pg.select_option("#%s-prov" % pre if pre == "sm" else "#fr-mprov", "custom")
    if pre == "sm":
        pg.fill("#sm-user", user); pg.fill("#sm-pw", pw); pg.fill("#sm-host", "localhost"); pg.fill("#sm-port", str(SMTP.port)); pg.select_option("#sm-sec", "starttls"); pg.fill("#sm-from", user)
    else:
        pg.fill("#fr-muser", user); pg.fill("#fr-mpw", pw); pg.fill("#fr-mhost", "localhost"); pg.fill("#fr-mport", str(SMTP.port)); pg.select_option("#fr-msec", "starttls"); pg.fill("#fr-mfrom", user)


WATCH = """(ids) => { window.__seen = []; const [b, o] = ids.map(i => document.querySelector(i)); const rec = () => window.__seen.push([o.className, b.textContent, b.disabled]);
  window.__mo = [new MutationObserver(rec), new MutationObserver(rec)];
  window.__mo[0].observe(o, { attributes: true, childList: true, characterData: true, subtree: true }); window.__mo[1].observe(b, { attributes: true, childList: true, characterData: true, subtree: true }); }"""


def browser_part(br, BA, BB, mov):
    ctx = br.new_context(viewport={"width": 1280, "height": 900})
    pg = ctx.new_page()
    errs = []
    posts = []
    pg.on("pageerror", lambda e: errs.append(str(e)))
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" and "Failed to load resource" not in m.text else None)
    pg.on("request", lambda r: posts.append(r.url) if r.method == "POST" and "/api/smtp/test" in r.url else None)
    pg.goto(BA + "/", wait_until="domcontentloaded")
    pg.wait_for_selector("#loginf", timeout=20000)
    pg.fill("#lu", "setup-admin"); pg.fill("#lp", "Fake-Pass-2122")
    pg.click("#loginf button[type=submit]")
    pg.wait_for_selector("#addlib0", timeout=20000)

    # ------------------------------------------------ 1a. Settings > Email
    print("# test email: Settings")
    pg.goto(BA + "/#/settings/email"); pg.wait_for_selector("#sm-test", timeout=15000)
    check(pg.is_enabled("#sm-test"), "the test button is enabled before anything is saved")
    pg.click("#sm-test")
    pg.wait_for_selector("#sm-res.bad", timeout=5000)
    check("Type your Gmail address" in pg.inner_text("#sm-res") and not posts, "nothing typed: it says what is missing and sends nothing (%s)" % pg.inner_text("#sm-res"))
    fill_custom(pg, "sm")
    pg.evaluate(WATCH, ["#sm-test", "#sm-res"])
    pg.click("#sm-test")
    pg.wait_for_selector("#sm-res.ok", timeout=30000)
    seen = pg.evaluate("window.__seen")
    check(any("busy" in s[0] for s in seen) and any("Sending" in s[1] and s[2] for s in seen), "it shows 'Sending...' (the button is disabled meanwhile) and a busy line")
    check("Test email sent to %s" % mock_smtp.USER in pg.inner_text("#sm-res"), "then success, naming the address (%s)" % pg.inner_text("#sm-res"))
    check(len(SMTP.received) == 1 and SMTP.received[0]["to"] == [mock_smtp.USER] if isinstance(SMTP.received[0]["to"], list) else mock_smtp.USER in str(SMTP.received[0]["to"]),
          "the test mail reached the (fake) SMTP server without pressing Save first")
    pg.wait_for_timeout(1800)
    check(pg.is_enabled("#sm-test") and "Test email sent" in pg.inner_text("#sm-res") and pg.input_value("#sm-user") == mock_smtp.USER, "the message stays: nothing re-renders the page and wipes it")
    shot(pg, "10-settings-test-email-ok.png")
    # now saved: a second test works with the password field empty
    pg.reload(); pg.wait_for_selector("#sm-test", timeout=15000)
    check(pg.input_value("#sm-user") == mock_smtp.USER and pg.input_value("#sm-pw") == "", "reload: the address was saved by the test, the password box is empty")
    n0 = len(SMTP.received)
    pg.click("#sm-test"); pg.wait_for_selector("#sm-res.ok", timeout=30000)
    check(len(SMTP.received) == n0 + 1, "after saving, the test works with the saved password")
    # failure: the mail server's own words
    SMTP.fail = {"auth": "535 5.7.8 Username and Password not accepted. Learn more at https://support.example.com/mail/bad-credentials"}
    pg.fill("#sm-pw", "wrongwrongwrong1")
    t0 = time.time()
    pg.click("#sm-test"); pg.wait_for_selector("#sm-res.bad", timeout=30000)
    msg = pg.inner_text("#sm-res")
    check("did not send" in msg and "535" in msg and "Username and Password not accepted" in msg, "a failure shows the mail server's reply (%s)" % msg[:200])
    check("wrongwrongwrong1" not in msg and PW not in msg, "the error never shows a password")
    check(time.time() - t0 < 15, "and arrives quickly (%.1fs)" % (time.time() - t0))
    check(pg.is_enabled("#sm-test"), "the button is usable again")
    shot(pg, "11-settings-test-email-error.png")
    SMTP.fail = {}
    pg.fill("#sm-pw", PW)
    pg.click("#sm-test"); pg.wait_for_selector("#sm-res.ok", timeout=30000)
    check(True, "fix the password and the same button succeeds")

    # API level: not configured -> a plain 409; transient failure -> immediate error, no 21 s of retries
    tok = auth.new_session(auth.get_user_by_name("setup-admin")["id"]) if hasattr(auth, "get_user_by_name") else None
    cookies = ctx.cookies()
    ck = "; ".join("%s=%s" % (c["name"], c["value"]) for c in cookies)
    SMTP.fail = {"mail": ["421 4.7.0 Try again later"] * 6}
    t0 = time.time()
    st, r, _ = http(BA, "/api/smtp/test", method="POST", body={}, cookie=ck)
    d = r.get("detail") if isinstance(r, dict) else r
    check(st == 400 and "421" in str(d) and time.time() - t0 < 6, "a temporary server error is reported at once (%s, %.1fs): %s" % (st, time.time() - t0, str(d)[:120]))
    SMTP.fail = {}
    st, r, _ = http(BA, "/api/settings/smtp", method="DELETE", cookie=ck)
    st, r, _ = http(BA, "/api/smtp/test", method="POST", body={}, cookie=ck)
    check(st == 409 and "Type your email address" in str(r), "not configured: a clear 409 (%s)" % str(r)[:100])

    # ------------------------------------------------ 1b. the wizard's Email step
    print("# test email: setup wizard")
    code = subprocess.run([sys.executable, "-m", "app.cli", "setup-code"], cwd=str(ROOT), capture_output=True, text=True,
                          env=dict(os.environ, MS_DATA_DIR=str(Path(TMP) / "wiz"))).stdout
    code = re.search(r"SETUP_CODE=(\S+)", code).group(1)
    st, r, hd = http(BB, "/api/firstrun/claim", method="POST", body={"code": code})
    claim = re.search(r"ms_setup_claim=[^;]+", hd["Set-Cookie"]).group(0)
    st, r, hd = http(BB, "/api/firstrun/admin", method="POST", body={"username": "fake-wiz-admin", "password": "Fake-Pass-2122w", "email": "w@example.com"}, cookie=claim)
    check(st == 200, "wizard server: claimed and administrator made (%s)" % st)
    sess = re.search(r"%s=([^;]+)" % auth.COOKIE, hd["Set-Cookie"]).group(1)
    st, r, _ = http(BB, "/api/firstrun/step", tok=sess, method="PUT", body={"at": "email"})
    wc = br.new_context(viewport={"width": 1280, "height": 900})
    wc.add_cookies([{"name": auth.COOKIE, "value": sess, "url": BB}])
    wp = wc.new_page()
    wp.on("pageerror", lambda e: errs.append(str(e)))
    wp.goto(BB + "/", wait_until="domcontentloaded")
    wp.wait_for_selector("#fr-mtest", timeout=20000)
    check(wp.is_enabled("#fr-mtest"), "the wizard's test button is enabled before anything is saved")
    wp.click("#fr-mtest"); wp.wait_for_selector("#fr-mres.bad", timeout=5000)
    check("Type your Gmail address" in wp.inner_text("#fr-mres"), "nothing typed: it says what is missing")
    fill_custom(wp, "fr")
    n0 = len(SMTP.received)
    wp.evaluate(WATCH, ["#fr-mtest", "#fr-mres"])
    wp.click("#fr-mtest"); wp.wait_for_selector("#fr-mres.ok", timeout=30000)
    seen = wp.evaluate("window.__seen")
    check(any("busy" in s[0] for s in seen) and any("Sending" in s[1] for s in seen), "wizard: Sending... then success")
    check(len(SMTP.received) == n0 + 1 and "Test email sent to" in wp.inner_text("#fr-mres"), "wizard: the test mail arrived (%s)" % wp.inner_text("#fr-mres"))
    shot(wp, "12-wizard-test-email-ok.png")
    SMTP.fail = {"auth": "535 5.7.8 Username and Password not accepted"}
    wp.fill("#fr-mpw", "wrongwrongwrong1")
    wp.click("#fr-mtest"); wp.wait_for_selector("#fr-mres.bad", timeout=30000)
    check("535" in wp.inner_text("#fr-mres") and "did not send" in wp.inner_text("#fr-mres"), "wizard: the mail server's error is shown")
    shot(wp, "13-wizard-test-email-error.png")
    SMTP.fail = {}
    wp.fill("#fr-mpw", PW)
    wp.click("#fr-mtest"); wp.wait_for_selector("#fr-mres.ok", timeout=30000)
    wp.click("#fr-next")
    wp.wait_for_function("() => document.querySelector('#fr') && document.querySelector('#fr').dataset.step !== 'email'", timeout=15000)
    check(True, "Save and continue still moves on after testing")
    wc.close()

    # ------------------------------------------------ 2. closed by default, no re-render during a scan
    print("# Getting started: closed, steady during a scan")
    pg.goto(BA + "/#/home"); pg.wait_for_selector("#gs-btn", timeout=15000)
    check(pg.is_hidden("#gs-menu"), "closed by default")
    pg.click("#addlib0") if pg.locator("#addlib0").count() else None
    pg.wait_for_selector("#al-path", timeout=10000)
    pg.fill("#al-name", "Movies"); pg.fill("#al-path", str(mov)); pg.click("#al-save")
    pg.wait_for_function("() => location.hash.startsWith('#/library/')", timeout=20000)
    pg.wait_for_function("() => document.querySelector('#gs-n').textContent.startsWith('3 of 8')", timeout=90000)
    pg.goto(BA + "/#/home"); pg.wait_for_selector("#gs-btn", timeout=15000)
    check(pg.is_hidden("#gs-menu"), "a reload / another page: still closed")
    # watch the top bar while more titles are added by a real scan
    make_media(mov, ["Silver Coast (2018)", "Paper Moon (2020)", "Quiet Hills (2017)", "Blue Harbor (2023)", "Last Train (2016)", "Open Fields (2015)", "Glass Tower (2014)", "Red Lantern (2013)"])
    pg.click("#gs-btn"); pg.wait_for_selector("#gs-menu:not(.hidden)")
    pg.evaluate("""() => {
      const w = document.querySelector('#gs-wrap'); window.__gs = { btn: document.querySelector('#gs-btn'), menu: document.querySelector('#gs-menu'), removed: 0, added: 0, texts: new Set(), rect0: document.querySelector('#gs-btn').getBoundingClientRect().left };
      new MutationObserver(ms => { for (const m of ms) { m.removedNodes.forEach(n => { if (n.nodeType === 1) window.__gs.removed++; }); m.addedNodes.forEach(n => { if (n.nodeType === 1) window.__gs.added++; }); } })
        .observe(w, { childList: true, subtree: true });
      new MutationObserver(() => window.__gs.texts.add(document.querySelector('#gs-n').textContent)).observe(document.querySelector('#gs-n'), { childList: true, characterData: true, subtree: true });
      window.__gs.texts.add(document.querySelector('#gs-n').textContent);
    }""")
    lib = http(BA, "/api/libraries", cookie=ck)[1]
    lid = [l for l in lib if not l.get("is_remote")][0]["id"]
    n_before = [l for l in http(BA, "/api/libraries", cookie=ck)[1] if l["id"] == lid][0]["item_count"]
    st, _, _ = http(BA, "/api/libraries/%d/scan" % lid, method="POST", body={}, cookie=ck)
    check(st in (200, 202), "a scan of more titles starts (%s)" % st)
    grew = False
    t_end = time.time() + 60
    overlap = []
    shot_act = False
    while time.time() < t_end:
        pg.wait_for_timeout(1000)
        ov = pg.evaluate("""() => { const a = document.querySelector('#activity'), b = document.querySelector('#gs-btn'); if (!a || a.classList.contains('hidden')) return null;
          const r = a.getBoundingClientRect(), q = b.getBoundingClientRect(); return [Math.max(0, Math.min(r.right, q.right) - Math.max(r.left, q.left)) * Math.max(0, Math.min(r.bottom, q.bottom) - Math.max(r.top, q.top)), r.left, r.right, q.left, q.right]; }""")
        if ov is not None:
            overlap.append(ov)
            if not shot_act:
                shot_act = True
                shot(pg, "21-top-bar-scan-activity.png")
        n = [l for l in http(BA, "/api/libraries", cookie=ck)[1] if l["id"] == lid][0]
        if n["item_count"] > n_before and not (n.get("scan") and n["scan"].get("state") in ("scanning", "queued")):
            grew = True
            break
    pg.wait_for_timeout(8000)       # let the 5 s Home refresh and the guide's own timer run over the new titles
    st = pg.evaluate("() => ({ same: window.__gs.btn === document.querySelector('#gs-btn') && window.__gs.menu === document.querySelector('#gs-menu'), removed: window.__gs.removed, added: window.__gs.added, open: !document.querySelector('#gs-menu').classList.contains('hidden'), left: document.querySelector('#gs-btn').getBoundingClientRect().left, left0: window.__gs.rect0, n: document.querySelector('#gs-n').textContent })")
    check(grew, "titles were added to the library during the observation (%s -> more)" % n_before)
    check(st["same"], "the button and the menu are the same DOM nodes after the scan (never replaced)")
    check(st["removed"] == 0 and st["added"] == 0, "no element was added or removed in the Getting started area (removed %s, added %s)" % (st["removed"], st["added"]))
    check(not any(o[0] > 0 for o in overlap), "the scan Activity pill never overlaps the button (%d samples, e.g. %s)" % (len(overlap), overlap[:1]))
    check(st["open"], "the menu stayed open the whole time")
    check(abs(st["left"] - st["left0"]) < 1, "and the button did not move")
    shot(pg, "20-menu-open-during-scan.png")
    pg.keyboard.press("Escape")
    # the scan Activity pill (shown here with a long made-up message) never covers the button, at several window widths
    for w in (1100, 1280, 1440, 1920):
        pg.set_viewport_size({"width": w, "height": 900}); pg.wait_for_timeout(300)
        ov = pg.evaluate("""() => { const a = document.querySelector('#activity'), b = document.querySelector('#gs-btn');
          a.classList.remove('hidden'); a.innerHTML = '<span class="spin"></span><span class="act-main">Scanning Movies: 1,234 of 5,000 titles, matching posters, 24%</span><span class="act-sub">ETA 12 min</span>';
          const r = a.getBoundingClientRect(), q = b.getBoundingClientRect(), shown = getComputedStyle(a).display !== 'none';
          const o = shown ? Math.max(0, Math.min(r.right, q.right + 8) - Math.max(r.left, q.left - 8)) : 0; a.classList.add('hidden'); return [o, shown, r.left, r.right, q.left, q.right]; }""")
        check(ov[0] == 0, "window %dpx: the Activity pill does not touch the Getting started button (%s)" % (w, ov))
        if w == 1280:
            pg.evaluate("() => { const a = document.querySelector('#activity'); a.classList.remove('hidden'); a.innerHTML = '<span class=\"spin\"></span><span class=\"act-main\">Scanning Movies: 1,234 of 5,000 titles</span>'; }")
            shot(pg, "21-top-bar-scan-activity.png")
            pg.evaluate("() => document.querySelector('#activity').classList.add('hidden')")
    pg.set_viewport_size({"width": 1280, "height": 900})
    # the same on Home with the menu closed: scan again, the button's node is not replaced
    pg.evaluate("() => { window.__btn0 = document.querySelector('#gs-btn'); window.__wrap = document.querySelector('#gs-wrap'); }")
    make_media(mov, ["Night Market (2012)", "Iron Bridge (2011)"])
    http(BA, "/api/libraries/%d/scan" % lid, method="POST", body={}, cookie=ck)
    pg.wait_for_timeout(12000)
    check(pg.evaluate("() => window.__btn0 === document.querySelector('#gs-btn') && window.__wrap === document.querySelector('#gs-wrap')") and pg.is_hidden("#gs-menu"), "closed: still the same nodes, still closed, after another scan on Home")
    check(not errs, "no page errors (%s)" % errs[:3])
    ctx.close()


def main():
    scripts()
    if not shutil.which("google-chrome") or not shutil.which("ffmpeg"):
        print("skip: google-chrome or ffmpeg is not installed (browser parts)")
    else:
        try:
            import playwright  # noqa: F401
            run_browser()
        except ImportError as e:
            print("skip: Playwright is not installed (%s)" % e)
    for p in PROCS:
        if p.poll() is None:
            stop(p)
    print("\n%d failed" % len(fails))
    sys.exit(1 if fails else 0)


main()
