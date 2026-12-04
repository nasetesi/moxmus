"""2.11.3: an open page reloads itself when the server version changes, but only when idle and once per version."""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import version

failed = 0

def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


print("2.11.3 page picks up a new server version")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 11, 3), "version is 2.11.3 or later (%s)" % version.__version__)
js = (ROOT / "app" / "static" / "app.js").read_text()
i = js.index("const UPD = {"); j = js.index("window.__msUpd = UPD;", i)
block = js[i:j]
check("location.reload()" in block and '"/api/health"' in block, "the check is in app.js")

HARNESS = r'''
let waits = [], duringWait = null;
let serverVersion = "2.11.3", reloads = 0, fetches = 0, hidden = false, now = 1000000;
let P = null, ME = { username: "u" };
const PH = { el: null };
const audio = { src: "", paused: true };
const els = { "#player": { classList: { contains: () => true } }, "#modal": { classList: { contains: () => true } } };
const $ = (q) => els[q] || null;
const store = {};
const sessionStorage = { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } };
const location = { reload: () => { reloads++; } };
const listeners = {};
const document = {
  get hidden() { return hidden; }, activeElement: null,
  querySelector: () => ({ src: "https://x.test/static/app.js?v=2.11.3" }),
  addEventListener: (n, f) => { listeners[n] = f; }
};
const window = { addEventListener: (n, f) => { listeners[n] = f; } };
const fetch = async () => { fetches++; return { ok: true, json: async () => ({ status: "ok", version: serverVersion }) }; };
const RealDate = Date; Date.now = () => now;
const setTimeout = (f, ms) => { waits.push(ms); if (duringWait) duringWait(); f(); };
__BLOCK__
(async () => {
  const out = {};
  out.loaded = UPD.loaded;
  await updCheck(); out.same = [reloads, fetches];
  now += 5000; serverVersion = "2.11.4"; await updCheck(); out.throttled = [reloads, fetches];
  now += 61000; P = { it: 1 }; await updCheck(); out.playing = [reloads, fetches];
  now += 61000; P = null; audio.src = "x"; audio.paused = false; await updCheck(); out.music = reloads;
  now += 61000; audio.paused = true; PH.el = {}; await updCheck(); out.photo = reloads;
  now += 61000; PH.el = null; els["#modal"] = { classList: { contains: () => false } }; await updCheck(); out.dialog = reloads;
  now += 61000; els["#modal"] = { classList: { contains: () => true } }; document.activeElement = { tagName: "INPUT" }; await updCheck(); out.typing = reloads;
  now += 61000; document.activeElement = null; hidden = true; const f0 = fetches; await updCheck(); out.hidden = [reloads, fetches - f0];
  now += 61000; hidden = false; await updCheck(); out.idle = reloads;
  now += 61000; await updCheck(); out.again = reloads;
  now += 61000; serverVersion = "2.11.5"; await updCheck(); out.next = reloads;
  now += 61000; ME = null; serverVersion = "2.11.6"; const f1 = fetches; await updCheck(); out.signedOut = [reloads, fetches - f1];
  ME = { username: "u" };
  now += 61000; duringWait = () => { P = { it: 2 }; }; await updCheck(); out.startedInWait = reloads; duringWait = null; P = null;
  now += 61000; UPD.hold = now + 5000; await updCheck(); out.held = reloads;
  now += 61000; await updCheck(); out.afterHold = reloads;
  out.waits = waits.filter((w) => w === 3000).length > 0;
  out.events = Object.keys(listeners).sort();
  console.log(JSON.stringify(out));
})();
'''
with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
    f.write(HARNESS.replace("__BLOCK__", block))
    path = f.name
r = subprocess.run(["node", path], capture_output=True, text=True, timeout=60)
Path(path).unlink(missing_ok=True)
check(r.returncode == 0, "the check runs under node (%s)" % (r.stderr.strip()[-200:] or "ok"))
o = json.loads(r.stdout.strip() or "{}")
check(o.get("loaded") == "2.11.3", "the page reads its own version from the app.js stamp (%s)" % o.get("loaded"))
check(o.get("same") == [0, 1], "same version: asked once, no reload (%s)" % o.get("same"))
check(o.get("throttled") == [0, 1], "asks at most once a minute (%s)" % o.get("throttled"))
check(o.get("playing") == [0, 2], "new version while a film is open: no reload (%s)" % o.get("playing"))
check(o.get("music") == 0, "no reload while music plays")
check(o.get("photo") == 0, "no reload while a photo or slideshow is open")
check(o.get("dialog") == 0, "no reload while a dialog is open")
check(o.get("typing") == 0, "no reload while a text field has focus")
check(o.get("hidden") == [0, 0], "a hidden page does not ask (%s)" % o.get("hidden"))
check(o.get("idle") == 1, "idle page with a new version reloads (%s)" % o.get("idle"))
check(o.get("again") == 1, "the same version does not reload a second time (%s)" % o.get("again"))
check(o.get("next") == 2, "a later version reloads again (%s)" % o.get("next"))
check(o.get("signedOut") == [2, 0], "the sign-in page does not ask (%s)" % o.get("signedOut"))
check(o.get("startedInWait") == 2, "a film that starts during the 3 s wait stops the reload (%s)" % o.get("startedInWait"))
check(o.get("held") == 2 and o.get("afterHold") == 3, "no reload right after the app's hand-back or closed call, then it goes (%s %s)" % (o.get("held"), o.get("afterHold")))
check(o.get("waits") is True, "the page waits 3 s and looks again before reloading")
check("UPD.hold = Date.now() + 8000" in js and "UPD.hold = Date.now() + 5000; nativeReturned(true)" in js, "hand-back and closed calls hold the reload")
check(o.get("events") == ["focus", "hashchange", "visibilitychange"], "checked on front, focus and screen change (%s)" % o.get("events"))
print("FAILED %d" % failed if failed else "all ok")
sys.exit(1 if failed else 0)
