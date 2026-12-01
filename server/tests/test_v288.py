"""2.8.8: the web player backs off and steps down after a fatal network error instead of retrying for
ever, and progress is saved (and the stream stopped) when the tab closes."""
import json
import shutil
import subprocess
import sys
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


print("2.8.8 web player: network recovery and saving on tab close")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 8, 8), "version is 2.8.8 or later (%s)" % version.__version__)

js = (ROOT / "app/static/app.js").read_text()

# ---- the recovery rule, run for real under node
a = js.index("const NET_RETRY_MS = ")
b = js.index("function netRecover(h) {")
check(a < b, "NET_RETRY_MS and netPlan sit before netRecover")
funcs = js[a:b]
L = ["1080p", "720p", "480p", "360p"]
cases = {
    "first":        {"online": True, "tries": 0, "dropped": False, "mode": "1080p", "profiles": L},
    "fourth":       {"online": True, "tries": 3, "dropped": False, "mode": "1080p", "profiles": L},
    "spent":        {"online": True, "tries": 4, "dropped": False, "mode": "1080p", "profiles": L},
    "spent_mid":    {"online": True, "tries": 4, "dropped": False, "mode": "720p", "profiles": L},
    "spent_lowest": {"online": True, "tries": 4, "dropped": False, "mode": "360p", "profiles": L},
    "spent_other":  {"online": True, "tries": 4, "dropped": False, "mode": "audio", "profiles": L},
    "spent_none":   {"online": True, "tries": 4, "dropped": False, "mode": "720p"},
    "after_drop":   {"online": True, "tries": 2, "dropped": True, "mode": "720p", "profiles": L},
    "spent_twice":  {"online": True, "tries": 4, "dropped": True, "mode": "720p", "profiles": L},
    "offline":      {"online": False, "tries": 0, "dropped": False, "mode": "1080p", "profiles": L},
    "offline_late": {"online": False, "tries": 9, "dropped": True, "mode": "1080p", "profiles": L},
}
node = shutil.which("node")
if not node:
    check(False, "node is on PATH (needed to run the recovery rule)")
else:
    src = funcs + "\nconst C = " + json.dumps(cases) + ";\nconst o = {};\nfor (const k in C) o[k] = netPlan(C[k]);\n" \
          "console.log(JSON.stringify({ o, ms: NET_RETRY_MS }));\n"
    r = subprocess.run([node, "-e", src], capture_output=True, text=True, timeout=30)
    check(r.returncode == 0, "netPlan runs under node" + ("" if r.returncode == 0 else ": " + r.stderr[-300:]))
    out = json.loads(r.stdout) if r.returncode == 0 else {"o": {}, "ms": []}
    o, ms = out["o"], out["ms"]
    check(len(ms) >= 3 and all(x < y for x, y in zip(ms, ms[1:])) and ms[0] >= 500, "retry waits grow (%s)" % ms)
    check(sum(ms) <= 30000, "all retries fit in 30 s")
    check(o.get("first") == {"act": "retry", "delay": ms[0] if ms else None}, "first error: retry after the shortest wait")
    check(o.get("fourth") == {"act": "retry", "delay": ms[3] if len(ms) > 3 else None}, "fourth error: retry after the longest wait")
    check(o.get("spent") == {"act": "lower", "mode": "720p"}, "retries used up at 1080p: go to 720p")
    check(o.get("spent_mid") == {"act": "lower", "mode": "480p"}, "retries used up at 720p: go to 480p")
    check(o.get("spent_lowest") == {"act": "restart", "mode": "360p"}, "lowest quality: one new stream at the same quality")
    check(o.get("spent_other") == {"act": "restart", "mode": "audio"}, "a mode outside the ladder: one new stream at the same mode")
    check(o.get("spent_none") == {"act": "restart", "mode": "720p"}, "no profile list: one new stream, no crash")
    check(o.get("after_drop", {}).get("act") == "retry", "the new stream gets its own retries")
    check(o.get("spent_twice") == {"act": "stop"}, "the new stream also fails: stop (no endless loop, no slide to 360p)")
    check(o.get("offline") == {"act": "offline"} and o.get("offline_late") == {"act": "offline"}, "no connection: wait, whatever the counters say")

# ---- the whole sequence, run under node with a fake player: 4 retries, a step down, 4 retries, stop, play again
if node:
    block = js[a:js.index("// 1.5.3: a 2K / 4K stream that fails")]
    sim = r"""
const log = []; const timers = [];
const setTimeout = (f, ms) => { timers.push([f, ms]); return timers.length; }; const clearTimeout = () => {};
const navigator = { onLine: true };
const ev = {}; const video = { currentTime: 600, pause() { log.push("pause"); }, addEventListener(n, f) { ev[n] = f; } };
const window = { addEventListener(n, f) { ev["w:" + n] = f; } };
const setStatus = (t) => log.push("status:" + t), toast = (t) => log.push("toast:" + t), hideWait = () => {};
const qualName = (m) => m, modeLabel = (m) => m;
const mk = () => ({ startLoad() { log.push("startLoad"); }, stopLoad() { log.push("stopLoad"); } });
let hls = mk();
let P = { mode: "1080p", start: 0, it: { playback: { profiles: ["1080p", "720p", "480p"] } } };
function startStream(mode, at) { log.push("stream:" + mode + "@" + at); P.mode = mode; P.netDead = false; P.netWait = false; hls = mk(); }
""" + block + r"""
const fire = () => { const t = timers.shift(); t[0](); return t[1]; };
const waits = [];
for (let i = 0; i < 4; i++) { netRecover(hls); waits.push(fire()); }
const old = hls; netRecover(hls);                      // 5th: step down
netRecover(old);                                       // a late error from the replaced instance: ignored
const afterDrop = log.slice();
for (let i = 0; i < 4; i++) { netRecover(hls); waits.push(fire()); }
netRecover(hls);                                       // gives up
const dead = P.netDead, deadAt = P.netAt; const n = log.length;
ev.play();                                             // user presses play
const resumed = log.slice(n);
navigator.onLine = false; netRecover(hls); const waiting = P.netWait; const m = log.length;
navigator.onLine = true; ev["w:online"]();
console.log(JSON.stringify({ waits, afterDrop, dead, deadAt, resumed, waiting, back: log.slice(m), tries: P.netTries, dropped: P.netDropped, mode: P.mode, pending: timers.length, log }));
"""
    r = subprocess.run([node, "-e", sim], capture_output=True, text=True, timeout=30)
    check(r.returncode == 0, "the recovery sequence runs under node" + ("" if r.returncode == 0 else ": " + r.stderr[-400:]))
    if r.returncode == 0:
        d = json.loads(r.stdout)
        check(d["waits"] == [1000, 2000, 4000, 8000] * 2, "waits are 1, 2, 4, 8 s, for the first stream and again for the lower one (%s)" % d["waits"])
        check(d["afterDrop"].count("startLoad") == 4, "four reloads before the step down, none of them immediate")
        check(d["afterDrop"][-2:] == ["toast:Connection trouble, switching to 720p", "stream:720p@600"], "the fifth failure moves to 720p at the same position, once (%s)" % d["afterDrop"][-2:])
        check(d["dead"] is True and d["deadAt"] == 600 and "stopLoad" in d["log"] and "pause" in d["log"], "after the lower stream fails too the player stops loading and pauses")
        check(d["log"].count("stream:480p@600") == 0, "it does not slide further down the ladder")
        check(d["resumed"] == ["stream:720p@600"], "pressing play starts a new stream where it stopped (%s)" % d["resumed"])
        check(d["waiting"] is True and d["back"] == ["status:720p", "startLoad"], "offline waits; back online reloads (%s)" % d["back"])
        check(d["pending"] == 0 and d["tries"] == 0, "no timer is left behind")

# ---- wiring
rec = js[b:js.index("// 1.5.3: a 2K / 4K stream that fails")]
check("if (data.type === Hls.ErrorTypes.NETWORK_ERROR) { netRecover(h); }" in js, "a fatal network error goes to netRecover")
check('setStatus("Network error, retrying..."); hls.startLoad(); }' not in js, "the unlimited immediate startLoad is gone")
check("if (!P || h !== hls) return;" in rec, "an error from a replaced hls instance is ignored")
check("setTimeout(() => { if (P && h === hls) { P.netTimer = 0; h.startLoad(); } }, plan.delay)" in rec, "the retry waits plan.delay and checks the instance again")
check("P.netTries = 0; tickLoadProgress();" in js, "a loaded segment resets the retry count")
check("if (P && P.netTimer) { clearTimeout(P.netTimer); P.netTimer = 0; }" in js, "closing the player cancels a pending retry")
check("P.netDropped = true; P.netTries = 0;" in rec and "startStream(plan.mode, at);" in rec, "stepping down starts a new stream at the same position")
check("h.stopLoad()" in rec and "P.netDead = true; P.netAt = at;" in rec and "Press play to try again" in rec, "giving up stops loading and says how to retry")
check('video.addEventListener("play", () => { if (P && P.netDead) netResume(); });' in js, "play after giving up starts again")
check('window.addEventListener("online", () => { netResume(); });' in js, "the connection coming back resumes")
check("P.netDead = false; P.netWait = false;" in js[js.index("function startStream(mode, at) {"):b], "every new stream clears the gave-up state")
check("localStorage.setItem" not in rec, "an automatic step down is not saved as the user's quality")

# ---- tab close
check("if (opts.keepalive) init.keepalive = true;" in js, "api() can send a keepalive request")
sp = js[js.index("function saveProgress(ended, leaving) {"):]
sp = sp[:sp.index("\n}") + 2]
check("keepalive: !!leaving" in sp, "saveProgress(…, leaving) uses keepalive")
check("if (!P.played && !ended) return;" in sp, "a stream that never started still does not wipe the resume point")
check('window.addEventListener("beforeunload", () => saveProgress(false, true));' in js, "beforeunload saves with keepalive")
check('window.addEventListener("beforeunload", () => saveProgress());' not in js, "the plain-fetch beforeunload save is gone")
ph = js[js.index('window.addEventListener("pagehide", (e) => {'):]
ph = ph[:ph.index("\n});") + 4]
check("saveProgress(false, true);" in ph, "pagehide saves")
check(ph.index("if (e.persisted) return;") < ph.index("/stop?player="), "pagehide stops the stream unless the page is kept in the back/forward cache")
check("keepalive: true" in ph and "encodeURIComponent(playerId())" in ph, "the stop is a keepalive request for this browser's player only")
check('if (document.visibilityState === "hidden") saveProgress(false, true);' in js, "a hidden page saves (phones)")
bu = js[js.index('window.addEventListener("beforeunload"'):js.index('window.addEventListener("pagehide"')]
check("/stop" not in bu, "beforeunload (which can be cancelled) does not stop the stream")

print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
