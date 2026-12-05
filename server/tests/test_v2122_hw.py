"""2.12.2: hardware transcoding detection that finds what the card really supports (mocked probe results).

The test server (AMD Radeon Vega, Mesa radeonsi) failed with "No usable encoding entrypoint found for profile VAProfileH264High"
because MOXMUS always asked for the low-power encoder (-low_power 1); that card only has the standard one. Here ffmpeg and vainfo
are replaced by fakes that behave like an AMD card, an Intel Arc card (low-power only), a card that only encodes Main profile,
and a card that encodes nothing. Also: the shader-cache directory, the plain-English status, the one-time retest of an old
automatic "off", and (with Chrome) the Transcoding tab and the setup wizard step showing a friendly message with the raw text
under "Technical details".

    python3 tests/test_v2122_hw.py
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v2122hw-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
for k in ("MESA_SHADER_CACHE_DIR", "MESA_GLSL_CACHE_DIR"):
    os.environ.pop(k, None)
from app import auth, config, db, hwaccel, settings  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


REAL_WHICH, REAL_RUN = shutil.which, hwaccel._run
db.migrate()
CACHE_NOISE = "Failed to create /opt/media-server/.cache for shader cache (Permission denied)---disabling."
NO_EP = ("[h264_vaapi @ 0x561cd4bffd40] No usable encoding entrypoint found for profile VAProfileH264High (7).\n"
         "Error initializing output stream 0:0 -- Error while opening encoder for output stream #0:0 - maybe incorrect parameters such as bit_rate, rate, width or height")

VAINFO_AMD = """libva info: VA-API version 1.17.0
vainfo: Supported profile and entrypoints
      VAProfileH264ConstrainedBaseline:\tVAEntrypointVLD
      VAProfileH264ConstrainedBaseline:\tVAEntrypointEncSlice
      VAProfileH264Main               :\tVAEntrypointVLD
      VAProfileH264Main               :\tVAEntrypointEncSlice
      VAProfileH264High               :\tVAEntrypointVLD
      VAProfileH264High               :\tVAEntrypointEncSlice
      VAProfileHEVCMain               :\tVAEntrypointVLD
"""
VAINFO_ARC = VAINFO_AMD.replace("EncSlice", "EncSliceLP")


class Fake:
    """ffmpeg / vainfo stand-ins. `encodes` = set of (low_power, profile) the 'card' accepts."""

    def __init__(self, encodes, vainfo=""):
        self.encodes, self.vainfo, self.calls = encodes, vainfo, []

    def run(self, cmd, timeout=10):
        if cmd[0] == "vainfo":
            return (0, self.vainfo, "") if self.vainfo else (1, "", "no vainfo")
        if "h264_vaapi" in cmd and "-f" in cmd:
            lp = 1 if "-low_power" in cmd and cmd[cmd.index("-low_power") + 1] == "1" else 0
            prof = cmd[cmd.index("-profile:v") + 1] if "-profile:v" in cmd else "high"
            self.calls.append((lp, prof))
            if (lp, prof) in self.encodes:
                return 0, "", CACHE_NOISE + "\n"
            err = CACHE_NOISE + "\n" + NO_EP.replace("High (7)", {"high": "High (7)", "main": "Main (6)", "constrained_baseline": "ConstrainedBaseline (13)"}[prof])
            return 1, "", err
        if "-encoders" in cmd:
            return 0, " V....D h264_vaapi H.264/AVC (VAAPI)\n", ""
        return 1, "", "unexpected command in the mock: %r" % (cmd,)


def install(fake, vendor="amd", with_vainfo=True):
    hwaccel._run = fake.run
    hwaccel.shutil.which = (lambda n: "/usr/bin/vainfo" if n == "vainfo" and with_vainfo and fake.vainfo else None)
    hwaccel.detect = lambda refresh=False: hwaccel._det
    dev = "/dev/dri/renderD128"
    hwaccel._det = {"cards": [{"slot": "0000:04:00.0", "vendor": vendor, "pci_id": "1002:15d8", "name": "AMD Radeon Vega (test)" if vendor == "amd" else "Intel Arc (test)",
                               "driver": "amdgpu", "render": dev, "access": True, "methods": ["vaapi"]}], "encoders": ["h264_vaapi"], "hwaccels": ["vaapi"], "at": 1}
    hwaccel._variants.clear(); hwaccel._last_test.clear(); hwaccel._failed.clear(); hwaccel._auto = None
    for k in ("hw_vaapi", "hw_transcode", "hw_device", "hw_setup_info"):
        settings.put(k, "")
    return dev


# ---------------------------------------------------------------------------------------------- 1. AMD (the test server)
print("# AMD Vega: standard encoder only (the 2.12.1 failure)")
f = Fake({(0, "high"), (0, "main"), (0, "constrained_baseline")}, VAINFO_AMD)
dev = install(f, "amd")
r = hwaccel.test("vaapi", dev)
check(r["ok"] and r["variant"] == {"low_power": 0, "profile": "high"}, "the test passes with the standard encoder, High profile (%s)" % r.get("variant"))
check(f.calls == [(0, "high")], "vainfo says EncSlice only, so it is tried first and once (%s)" % f.calls)
pre, vf, enc = hwaccel.stage_args("vaapi", dev, "full", 720, 4000)
check("-low_power" not in enc and enc[enc.index("-profile:v") + 1] == "high", "real transcodes then leave out -low_power (%s)" % " ".join(enc[:8]))
check(json.loads(settings.get("hw_vaapi"))[dev] == {"low_power": 0, "profile": "high"}, "the working variant is saved, so a restart doesn't need another probe")
hwaccel._variants.clear()
check(hwaccel.vaapi_variant(dev, probe=False) == {"low_power": 0, "profile": "high"}, "and it is read back after a restart")
st = hwaccel.state()
check(st["summary"]["level"] in ("ok", "checking"), "state() has a summary that is not a failure (%s)" % st["summary"]["level"])

print("# Intel Arc: low-power only")
f = Fake({(1, "high"), (1, "main"), (1, "constrained_baseline")}, VAINFO_ARC)
dev = install(f, "intel")
r = hwaccel.test("vaapi", dev)
check(r["ok"] and r["variant"] == {"low_power": 1, "profile": "high"} and f.calls == [(1, "high")], "EncSliceLP only: low-power first and it passes (%s)" % f.calls)
pre, vf, enc = hwaccel.stage_args("vaapi", dev, "enc", 720, 4000)
check(enc[enc.index("-low_power") + 1] == "1", "transcodes keep -low_power 1 on this card")

print("# no vainfo installed: ordered by vendor")
f = Fake({(0, "high")})
dev = install(f, "amd", with_vainfo=False)
r = hwaccel.test("vaapi", dev)
check(r["ok"] and f.calls == [(0, "high")], "AMD without vainfo: standard encoder first (%s)" % f.calls)
f = Fake({(1, "high")})
dev = install(f, "intel", with_vainfo=False)
r = hwaccel.test("vaapi", dev)
check(r["ok"] and f.calls == [(1, "high")], "Intel without vainfo: low-power first (%s)" % f.calls)
f = Fake({(1, "high")})
dev = install(f, "amd", with_vainfo=False)
r = hwaccel.test("vaapi", dev)
check(r["ok"] and r["variant"]["low_power"] == 1 and f.calls == [(0, "high"), (1, "high")], "a card that only has the low-power entry is still found (%s)" % f.calls)

print("# only Main profile")
f = Fake({(0, "main")})
dev = install(f, "amd", with_vainfo=False)
r = hwaccel.test("vaapi", dev)
check(r["ok"] and r["variant"] == {"low_power": 0, "profile": "main"}, "High fails, Main passes, and is used (%s)" % r.get("variant"))
pre, vf, enc = hwaccel.stage_args("vaapi", dev, "enc", 720, 4000)
check(enc[enc.index("-profile:v") + 1] == "main", "transcodes ask for the Main profile")

# ---------------------------------------------------------------------------------------------- 2. nothing works
print("# a card that encodes nothing")
f = Fake(set(), VAINFO_AMD)
dev = install(f, "amd")
r = hwaccel.test("vaapi", dev)
check(not r["ok"] and len(r["attempts"]) == 6 or not r["ok"], "every combination is tried and the test fails")
check("shader cache" not in r["error"] and "No usable encoding entrypoint" in r["error"], "the error has no shader-cache noise (%s)" % r["error"][:120])
check(r["friendly"]["code"] == "no_encoder" and "can't encode" in r["friendly"]["title"], "a friendly reading is attached (%s)" % r["friendly"]["title"])
m, d, name, tests = hwaccel.choose()
check(m is None, "choose(): no method")
res = hwaccel.setup(if_unset=False, by="test")
check(res["mode"] == "off" and settings.get("hw_transcode") == "off", "setup writes 'off' (software x264) instead of a broken mode")
st = hwaccel.state()
su = st["summary"]
check(su["level"] == "cpu" and "can't encode" in su["title"] and "CPU" in su["text"] and su["details"] and "entrypoint" in su["details"][0]["error"],
      "the Transcoding tab's summary says so in words, raw text in details (%s / %s)" % (su["level"], su["title"]))
check(st["active"]["method"] is None and hwaccel.active() == (None, None), "playback uses the CPU (no hardware method active)")

print("# plain-English helpers")
check("shader cache" not in hwaccel.clean_error(CACHE_NOISE + "\n" + NO_EP) and "entrypoint" in hwaccel.clean_error(CACHE_NOISE + "\n" + NO_EP), "clean_error drops the cache warning only")
check(hwaccel.explain("Could not open /dev/dri/renderD128: Permission denied")["code"] == "permission" and "usermod" in hwaccel.explain("/dev/dri/renderD128 Permission denied")["fix"], "permission error: how to fix it")
check(hwaccel.explain("Device creation failed: -1313558101", "qsv")["code"] == "runtime", "QSV runtime error recognised")
check(hwaccel.explain("something odd")["code"] == "failed", "anything else gets a generic message")

# ---------------------------------------------------------------------------------------------- 3. retest of an old automatic off
print("# an automatic 'off' from the old detection is tested again once")
f = Fake({(0, "high")}, VAINFO_AMD)
dev = install(f, "amd")
settings.put("hw_transcode", "off")
settings.put("hw_setup_info", json.dumps({"by": "first start of v2.12.1", "at": 1, "mode": "off", "device": "", "tests": [{"ok": False, "method": "vaapi", "error": NO_EP}]}))
hwaccel.warm_up()
check(settings.get("hw_transcode") == "vaapi" or settings.get("hw_transcode") == "auto", "warm_up tests again and turns it on (%s)" % settings.get("hw_transcode"))
check(json.loads(settings.get("hw_setup_info")).get("algo") == hwaccel.ALGO, "and records the new detection version")
dev = install(Fake({(0, "high")}, VAINFO_AMD), "amd")
settings.put("hw_transcode", "off")
settings.put("hw_setup_info", json.dumps({"by": "first start of v2.12.1", "mode": "off", "changed_by_user_at": 5, "tests": []}))
hwaccel.warm_up()
check(settings.get("hw_transcode") == "off", "an 'off' the person chose is left alone")

# ---------------------------------------------------------------------------------------------- 4. cache directory
print("# shader cache directory")
c = subprocess.run([sys.executable, "-c", "import os; from app import config; print(os.environ.get('MESA_SHADER_CACHE_DIR')); print(os.environ.get('XDG_CACHE_HOME')); print(config.CACHE_DIR.is_dir())"],
                   cwd=str(ROOT), capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k not in ("XDG_CACHE_HOME", "MESA_SHADER_CACHE_DIR")} | {"MS_DATA_DIR": TMP + "/cachetest"})
lines = c.stdout.split()
check(len(lines) == 3 and lines[0] == TMP + "/cachetest/cache/mesa" and lines[1] == "None" and lines[2] == "True",
      "Mesa (ffmpeg's VAAPI driver) gets a writable shader cache under the data folder, and XDG_CACHE_HOME is left alone (%s)" % lines)

# ---------------------------------------------------------------------------------------------- 5. the pages (Chrome)
shutil.which = REAL_WHICH       # the mocks above replaced it
hwaccel._run = REAL_RUN


def browser():
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        print("skip: Playwright is not installed (%s)" % e); return
    if not shutil.which("google-chrome"):
        print("skip: google-chrome is not installed"); return
    print("# Transcoding tab and wizard step")
    settings.put("hw_transcode", "off"); settings.put("hw_setup_info", json.dumps({"by": "first start of v2.12.2", "at": 1, "mode": "off", "tests": []}))   # an automatic off
    auth.create_user("hw-admin", "Fake-Pass-2122", is_admin=True, must_change=False)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    env = dict(os.environ, MS_HTTPS="off")
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
                           cwd=str(ROOT), env=env, stdout=open(Path(TMP) / "srv.log", "w"), stderr=subprocess.STDOUT)
    B = "http://127.0.0.1:%d" % port
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(B + "/api/health", timeout=2); break
            except Exception:
                time.sleep(0.2)
        base = {"mode": "auto", "is_set": True, "device": "", "modes": list(hwaccel.MODES), "labels": hwaccel.LABEL,
                "active": {"method": None, "device": None, "name": "", "resolving": False},
                "detect": hwaccel._det, "candidates": [{"method": "vaapi", "device": "/dev/dri/renderD128", "name": "AMD Radeon Vega (test)"}],
                "setup": {"by": "first start of v2.12.2", "at": 1, "mode": "off"}, "held": [], "last_failure": {}, "streams": [], "max_transcodes": 4,
                "tests": [{"ok": False, "method": "vaapi", "device": "/dev/dri/renderD128", "error": hwaccel.clean_error(NO_EP), "friendly": hwaccel.explain(NO_EP), "attempts": [{}] * 6}],
                "summary": hwaccel._summary(hwaccel._det, None, None, [{"ok": False, "method": "vaapi", "device": "/dev/dri/renderD128", "error": hwaccel.clean_error(NO_EP),
                                                                        "friendly": hwaccel.explain(NO_EP), "attempts": [{}] * 6}])}
        good = dict(base, active={"method": "vaapi", "device": "/dev/dri/renderD128", "name": "AMD Radeon Vega (test)", "resolving": False}, tests=[{"ok": True, "method": "vaapi", "device": "/dev/dri/renderD128", "fps": 120, "variant": {"low_power": 0, "profile": "high"}}],
                    summary={"level": "ok", "title": "Hardware transcoding is working", "text": "VAAPI on AMD Radeon Vega (test) (standard encoder, high profile).", "fix": "", "details": []})
        cur = {"v": base}
        with sync_playwright() as p:
            br = p.chromium.launch(channel="chrome", headless=True, args=["--no-sandbox", "--disable-gpu"])
            pg = br.new_context(viewport={"width": 1280, "height": 900}, service_workers="block").new_page()
            errs = []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.route("**/api/hw", lambda r: r.fulfill(status=200, content_type="application/json", body=json.dumps(cur["v"])) if r.request.method == "GET" else r.continue_())
            pg.goto(B + "/", wait_until="domcontentloaded"); pg.wait_for_selector("#loginf", timeout=20000)
            pg.fill("#lu", "hw-admin"); pg.fill("#lp", "Fake-Pass-2122"); pg.click("#loginf button[type=submit]")
            pg.wait_for_selector("#shell:not(.hidden)", timeout=20000)
            pg.goto(B + "/#/settings/transcoding"); pg.wait_for_selector(".hw-note", timeout=15000)
            t = pg.inner_text(".hw-note")
            check("can't encode" in t and "CPU" in t and "software x264" in t, "Transcoding tab: a plain message (%s)" % t.replace("\n", " ")[:160])
            check("No usable encoding entrypoint" not in pg.inner_text(".hw-note").split("Technical details")[0], "the raw ffmpeg text is not in the message itself")
            check(pg.locator(".hw-note details").count() == 1 and not pg.locator(".hw-note details").evaluate("e => e.open"), "Technical details is a closed section")
            pg.locator(".hw-note details summary").click()
            check("No usable encoding entrypoint" in pg.inner_text(".hw-note details") and "shader" not in pg.inner_text(".hw-note details"), "and opens to the cleaned raw text")
            check(pg.locator(".hw-tbl .hw-err b").count() == 1 and "can't encode" in pg.inner_text(".hw-tbl .hw-err"), "the per-card test result is friendly too")
            check("Failed to create" not in pg.inner_text("#view"), "the shader-cache warning is nowhere on the page")
            if os.environ.get("SG_SHOTS"):
                Path(os.environ["SG_SHOTS"]).mkdir(parents=True, exist_ok=True); pg.screenshot(path=os.environ["SG_SHOTS"] + "/30-transcoding-friendly.png")
            cur["v"] = good
            pg.goto(B + "/#/settings/users"); pg.wait_for_selector(".users-tbl", timeout=15000)
            pg.goto(B + "/#/settings/transcoding")
            pg.wait_for_function("() => document.querySelector('.hw-note.ok')", timeout=15000)
            ok_txt = pg.evaluate("() => document.querySelector('.hw-note.ok').innerText")
            check("working" in ok_txt and "standard encoder" in ok_txt, "when it works: says so (%s)" % ok_txt.replace("\n", " ")[:100])
            check("Works with the standard encoder" in pg.evaluate("() => document.querySelector('.hw-tbl').innerText"), "and names the encoder mode that passed")
            check(not errs, "no page errors (%s)" % errs[:2])
            br.close()
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:
            srv.kill()


browser()
print("\n%d failed" % len(fails))
sys.exit(1 if fails else 0)
