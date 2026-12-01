"""2.8.10: the web player steps down to a lower quality by itself when the connection cannot keep up."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import transcode, version

failed = 0

def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


print("2.8.10 web player: automatic step down on a slow connection")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 8, 10), "version is 2.8.10 or later (%s)" % version.__version__)

js = (ROOT / "app/static/app.js").read_text()
a = js.index("const SLOW_RULE = ")
b = js.index("const SLOW = {")
c = js.index("// 2.8.8: a fatal network error used to call hls.startLoad() at once")
check(a < b < c, "SLOW_RULE, slowLadder and slowPick sit before the SLOW controller")
rule = js[a:b]
node = shutil.which("node")

# the bitrate table follows the server's profiles (video + audio, a little headroom)
import re
m = re.search(r"const SLOW_KBPS = (\{[^}]*\});", js)
kb = json.loads(re.sub(r'(\w+)":', r'\1":', m.group(1))) if m else {}
for p in ("1080p", "720p", "480p", "360p"):
    _h, vk, ak = transcode.PROFILES[p]
    check(vk + ak <= kb.get(p, 0) <= (vk + ak) * 1.1, "%s is counted as %s kbps (server: %d video + %d audio)" % (p, kb.get(p), vk, ak))

PB = {"hires": ["2160p", "1440p"], "profiles": ["1080p", "720p", "480p", "360p"],
      "hires_kbps": {"2160p": {"h264": 25000, "hevc": 16000}, "1440p": {"h264": 12000, "hevc": 8000}}}
T = 1000000
def st(**kw):
    d = {"now": T, "since": T - 120000, "lastSwitch": 0, "userPicked": False, "mode": "2160p", "kbps": 0, "pb": PB, "stalls": []}
    d.update(kw)
    return d
three = [{"t": T - 40000, "ms": 900}, {"t": T - 25000, "ms": 1200}, {"t": T - 5000, "ms": 700}]
cases = {
    "none": st(),
    "two_short": st(stalls=three[:2]),
    "three": st(stalls=three),
    "three_5mbps": st(stalls=three, kbps=4978),
    "three_20mbps": st(stalls=three, kbps=20000),
    "three_fast": st(stalls=three, kbps=90000),
    "three_tiny": st(stalls=three, kbps=300),
    "one_long": st(stalls=[{"t": T - 9000, "ms": 8500}]),
    "one_open": st(stalls=[{"t": T - 8300, "ms": None}]),
    "one_open_short": st(stalls=[{"t": T - 3000, "ms": None}]),
    "old": st(stalls=[{"t": T - 100000, "ms": 900}, {"t": T - 90000, "ms": 900}, {"t": T - 70000, "ms": 900}]),
    "after_seek": st(stalls=three, since=T - 6000),
    "settling": st(stalls=[{"t": T - 119000, "ms": 9000}], since=T - 120000),
    "picked": st(stalls=three, userPicked=True),
    "cooling": st(stalls=three, lastSwitch=T - 10000),
    "hevc": st(stalls=three, mode="2160p.hevc"),
    "from_1080": st(stalls=three, mode="1080p"),
    "lowest": st(stalls=three, mode="360p"),
    "direct": st(stalls=three, mode="direct"),
    "direct_5mbps": st(stalls=three, mode="remux", kbps=5000),
    "no_hires": st(stalls=three, mode="1080p", pb={"profiles": ["1080p", "720p"]}),
    "empty_pb": st(stalls=three, mode="direct", pb={}),
}
if not node:
    check(False, "node is on PATH (needed to run the rule)")
else:
    src = rule + "\nconst C = " + json.dumps(cases) + ";\nconst o = {};\nfor (const k in C) { const s = C[k]; s.ladder = slowLadder(s.pb); o[k] = slowPick(s); }\n" \
          "console.log(JSON.stringify({ o, ladder: slowLadder(C.none.pb).map(r => r.id), R: SLOW_RULE }));\n"
    r = subprocess.run([node, "-e", src], capture_output=True, text=True, timeout=30)
    check(r.returncode == 0, "slowPick runs under node" + ("" if r.returncode == 0 else ": " + r.stderr[-300:]))
    out = json.loads(r.stdout) if r.returncode == 0 else {"o": {}, "ladder": [], "R": {}}
    o = out["o"]
    check(out["ladder"] == ["2160p", "1440p", "1080p", "720p", "480p", "360p"], "the ladder runs from 4K down to 360p (%s)" % out["ladder"])
    want = [
        ("none", "", "no stalls: nothing happens"),
        ("two_short", "", "two short stalls: nothing happens"),
        ("three", "1440p", "three stalls in a minute, no speed measured: one step down"),
        ("three_5mbps", "480p", "three stalls at 5 Mbps (the 2026-12-01 case): straight to 480p, the best that fits in 70%"),
        ("three_20mbps", "1440p", "three stalls at 20 Mbps: 2K fits"),
        ("three_fast", "1440p", "stalling on a fast link: still one step down, never the same quality"),
        ("three_tiny", "360p", "nothing fits: the lowest quality"),
        ("one_long", "1440p", "one stall of 8 s or more counts"),
        ("one_open", "1440p", "a stall still going on after 8 s counts"),
        ("one_open_short", "", "a stall 3 s old does not"),
        ("old", "", "stalls more than a minute old do not count"),
        ("after_seek", "", "stalls from before a seek do not count"),
        ("settling", "", "a stall in the first 8 s after a start or seek does not count"),
        ("picked", "", "a quality picked by hand is left alone"),
        ("cooling", "", "no second switch within 20 s of the last one"),
        ("hevc", "1440p", "a 4K HEVC stream steps to 2K"),
        ("from_1080", "720p", "1080p steps to 720p"),
        ("lowest", "", "360p has nowhere to go"),
        ("direct", "1080p", "direct play moves to the best standard transcode"),
        ("direct_5mbps", "480p", "remux at 5 Mbps moves to 480p"),
        ("no_hires", "720p", "a title with no 2K / 4K works the same"),
        ("empty_pb", "", "no quality list: nothing happens, no error"),
    ]
    for k, v, msg in want:
        check(o.get(k) == v, "%s (%r)" % (msg, o.get(k)))

    # ---- the controller with a fake player: three stalls, a switch, nothing saved
    sim = r"""
let clock = 1000000; const realNow = Date.now; Date.now = () => clock;
const log = []; const timers = [];
const setTimeout = (f, ms) => { timers.push([f, ms]); return timers.length; }; const clearTimeout = () => {};
const localStorage = { setItem() { log.push("SAVED"); } };
const video = { currentTime: 300, seeking: false, paused: false };
const toast = (t) => log.push("toast:" + t), qualName = (m) => m, hiresMode = (p) => p + ".hevc";
const PST = { s: { frags: 12, fragMs: 12 * 4000, bytes: 12 * 4000 * 5000 / 8 } };     // 5000 kbps
let P = { mode: "2160p", start: 0, it: { playback: """ + json.dumps(PB) + r""" } };
function startStream(mode, at) { log.push("stream:" + mode + "@" + at); P.mode = mode; SLOW.stop(); SLOW.mark(); }
""" + js[a:c] + r"""
SLOW.mark(); clock += 60000;
const stall = (ms) => { SLOW.begin(); clock += ms; SLOW.end(); clock += 9000; };
stall(900); stall(1100); const two = log.slice();
stall(800);
const afterSwitch = { mode: P.mode, stalls: P.slowStalls.length, log: log.slice() };
stall(900); stall(900); stall(900);                       // inside the settle / cool-down of the new stream
const cooled = log.length;
clock += 30000; stall(900); stall(900); stall(900);       // slow again later: another step
const second = P.mode;
P.userPicked = true; clock += 30000; stall(900); stall(900); stall(900);
const picked = P.mode;
P = null; SLOW.begin(); SLOW.end(); SLOW.check(); SLOW.mark(); SLOW.stop();   // no player: no error
console.log(JSON.stringify({ two, afterSwitch, cooled, second, picked, log }));
"""
    r = subprocess.run([node, "-e", sim], capture_output=True, text=True, timeout=30)
    check(r.returncode == 0, "the controller runs under node" + ("" if r.returncode == 0 else ": " + r.stderr[-400:]))
    if r.returncode == 0:
        d = json.loads(r.stdout)
        check(d["two"] == [], "two stalls: no switch yet")
        check(d["afterSwitch"]["log"] == ["toast:Slow connection, switching to 480p", "stream:480p@300"],
              "the third stall at 5 Mbps switches once, to 480p, at the same position (%s)" % d["afterSwitch"]["log"])
        check(d["afterSwitch"]["stalls"] == 0, "the stall list starts again after a switch")
        check(d["second"] == "360p" and d["log"].count("stream:360p@300") == 1, "still stalling half a minute later: one more step (%s)" % d["second"])
        check(d["picked"] == "360p", "nothing changes once the user has picked")
        check("SAVED" not in d["log"], "an automatic step is never saved as the quality choice")

# ---- wiring
ctl = js[b:c]
check("SLOW.mark();" in js[js.index("function startStream(mode, at) {"):a], "every new stream starts the count again")
check('video.addEventListener("seeked", () => SLOW.mark());' in js, "a seek starts the count again")
check(js.index('video.addEventListener("seeked", () => SLOW.mark());') < js.index('video.addEventListener(ev, () => SLOW.end()));'),
      "the seek is marked before the stall that it ends is counted")
check("if (video.currentTime > 0.2) { PST.waitStart(); SLOW.begin(); }" in js, "a mid-play stall is counted (not the wait for the first picture)")
check("if (!P || video.seeking) return;" in js, "buffering caused by a seek is not a stall")
check("if (P) P.userPicked = true;" in js[js.index('$("#pl-quality").onchange = () => {'):], "choosing a quality by hand turns the automatic step off")
check("SLOW.stop();" in js[js.index("function teardownVideo(stopServer) {"):], "closing the player cancels the stall timer")
check("P.netDead || P.netWait" in ctl, "it stays out of the way while the 2.8.8 network recovery is waiting")
check("localStorage" not in ctl, "the controller never writes the saved quality")
if node:
    r = subprocess.run([node, "--check", str(ROOT / "app/static/app.js")], capture_output=True, text=True)
    check(r.returncode == 0, "app.js parses (node --check) " + r.stderr[:200])

print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
