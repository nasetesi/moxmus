"""2.8.6: the web player's Subtitles menu lists English tracks only, and Play from start ends a
stream that is still alive on the server before it asks for a new one at 0."""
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


print("2.8.6 web subtitles menu (English only) and Play from start")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 8, 6), "version is 2.8.6 or later (%s)" % version.__version__)

js = (ROOT / "app/static/app.js").read_text()

# ---- the menu rule, run for real under node
a = js.index("function subIsEnglish(s) {")
b = js.index("function subByKey(key) {")
check(a < b, "subIsEnglish and subMenuKeys sit before subByKey")
funcs = js[a:b]
check("function subMenuKeys(subs, currentKey) {" in funcs, "subMenuKeys is defined")

T = {
    "en":       {"key": "s2", "label": "English", "lang": "eng", "kind": "text"},
    "en_sdh":   {"key": "s3", "label": "SDH", "lang": "en", "kind": "text"},
    "en_us":    {"key": "s4", "label": "Forced", "lang": "en-US", "kind": "text"},
    "en_pgs":   {"key": "s5", "label": "English (PGS)", "lang": "eng", "kind": "image", "burn": True},
    "fr":       {"key": "s6", "label": "French", "lang": "fre", "kind": "text"},
    "es_label": {"key": "s7", "label": "English", "lang": "spa", "kind": "text"},      # the code wins over the label
    "nolang":   {"key": "s8", "label": "English SDH", "lang": None, "kind": "text"},
    "nolang2":  {"key": "s9", "label": "Movie.en", "lang": None, "kind": "text"},
    "nolang3":  {"key": "s10", "label": "Greek", "lang": None, "kind": "text"},        # "en" inside a word is not English
    "side":     {"key": "e0", "label": "External", "lang": None, "kind": "text"},
    "side_fr":  {"key": "e1", "label": "Movie.fr", "lang": None, "kind": "text"},
    "enm":      {"key": "s11", "label": "Middle English", "lang": "enm", "kind": "text"},
}
cases = {
    "mixed": [list(T.values()), ""],
    "mixed_current_fr": [list(T.values()), "s6"],
    "none_english": [[T["fr"], T["nolang3"], T["side_fr"]], ""],
    "empty": [[], ""],
    "missing": [None, ""],
}
node = shutil.which("node")
if not node:
    check(False, "node is on PATH (needed to run the menu rule)")
else:
    prog = funcs + "\nconst T=%s, C=%s;\nconst out={is:{},menu:{}};\nfor (const k in T) out.is[k]=subIsEnglish(T[k]);\nout.is.null=subIsEnglish(null);\nfor (const k in C) out.menu[k]=subMenuKeys(C[k][0], C[k][1]);\nconsole.log(JSON.stringify(out));\n" % (json.dumps(T), json.dumps(cases))
    r = subprocess.run([node, "-e", prog], capture_output=True, text=True)
    check(r.returncode == 0, "the menu rule runs under node " + r.stderr[:300])
    out = json.loads(r.stdout) if r.returncode == 0 else {"is": {}, "menu": {}}
    want = {"en": True, "en_sdh": True, "en_us": True, "en_pgs": True, "fr": False, "es_label": False, "nolang": True,
            "nolang2": True, "nolang3": False, "side": True, "side_fr": False, "enm": False, "null": False}
    for k, v in want.items():
        check(out["is"].get(k) is v, "subIsEnglish(%s) is %s" % (k, v))
    en_keys = ["s2", "s3", "s4", "s5", "s8", "s9", "e0"]
    check(out["menu"].get("mixed") == en_keys, "a mixed title lists the English tracks only, in file order (%s)" % out["menu"].get("mixed"))
    check(out["menu"].get("mixed_current_fr") == ["s2", "s3", "s4", "s5", "s6", "s8", "s9", "e0"],
          "the track that is on stays listed even when it is not English (%s)" % out["menu"].get("mixed_current_fr"))
    check(out["menu"].get("none_english") == ["s6", "s10", "e1"], "a title with no English track lists every track")
    check(out["menu"].get("empty") == [] and out["menu"].get("missing") == [], "no tracks (or a missing list) gives an empty list, no error")
    r = subprocess.run([node, "--check", str(ROOT / "app/static/app.js")], capture_output=True, text=True)
    check(r.returncode == 0, "app.js parses (node --check) " + r.stderr[:200])

# ---- wiring
check('const listed = subMenuKeys(P && P.it && P.it.playback && P.it.playback.subtitles, subs.value);' in js,
      "the Subtitles menu is built from subMenuKeys")
check('.filter(o => !o.value || listed.includes(o.value))' in js, "Off is always in the menu")
check('<option value="">Subtitles off</option>` + pb.subtitles.map(' in js,
      "the hidden select still holds every track (a saved non-English choice keeps working)")
check('listed.includes(s.key)).map(s => s.key));' in js, "only listed text tracks are prefetched")

# ---- Play from start
p0 = js.index("async function playItem(id, startAt, opts) {")
p1 = js.index("function hlsXhrSetup(xhr, url) {")
body = js[p0:p1]
i_stop = body.find("if (opts.fromStart && it.id > 0) {")
i_native = body.find("window.MSAndroid.playNative(")
i_state = body.find("P = { it, start: startAt || 0")
i_stream = body.find("startStream(mode, P.start);")
check(i_stop > 0, "playItem ends a live stream first when fromStart is set (local titles)")
check(0 < i_native < i_stop < i_state < i_stream, "the stop comes after the native hand-off and before the new stream")
seg = body[i_stop:i_state]
check("/stop?player=${encodeURIComponent(playerId())}" in seg and 'method: "POST"' in seg, "it posts /stop for this player only")
check("Promise.race([" in seg and "setTimeout(r, 1500)" in seg, "a slow or failed stop never blocks Play for more than 1.5 s")
check("fromStart: true" in js, "the Play from start button still passes fromStart")

# ---- the server rule this works around is unchanged (2.6.7): a late session keeps its playhead for start=0
class _S:
    sid = "t"; start_seg = 2484; last_req = 2490; nseg = 4000
    _should_ignore_backward = transcode.Session._should_ignore_backward
    _clamp_start = transcode.Session._clamp_start
try:
    s = _S()
    check(s._clamp_start(0) == 2490, "a live session at segment 2484 still answers start=0 with its own playhead")
    s2 = _S(); s2.start_seg = 0; s2.last_req = 0
    check(s2._clamp_start(0) == 0, "a new session starts at 0")
except Exception as e:
    check(False, "clamp rule could be exercised (%s)" % e)

print("FAILED: %d" % failed if failed else "all ok")
sys.exit(1 if failed else 0)
