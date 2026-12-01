"""2.8.7: the phone music mini player uses three rows so the title stays readable,
and desktop / TV / now-playing layouts stay as they were."""
import json
import re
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


print("2.8.7 phone music mini-player layout")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 8, 7),
      "version is 2.8.7 or later (%s)" % version.__version__)

css = (ROOT / "app/static/style.css").read_text()
js = (ROOT / "app/static/app.js").read_text()
html = (ROOT / "app/static/index.html").read_text()

# ---- desktop / TV base bar is still a single 78px flex row
base = re.search(r"^\.audiobar\{[^}]+\}", css, re.M)
check(base is not None, "base .audiobar rule is present")
if base:
    check("height:78px" in base.group(0) and "display:flex" in base.group(0),
          "desktop/TV mini bar stays a 78px flex row")
    check("grid-template-rows" not in base.group(0),
          "desktop/TV mini bar is not a grid")

# ---- phone (max-width 820px) collapsed mini player is three rows
start = css.find("/* 2.8.7: three-row phone mini player")
end = css.find("/* 1.7.3: full now-playing view", start)
block = css[start:end] if start >= 0 and end > start else ""
check(start >= 0 and end > start, "phone mini-player block is in the 820px query")
check("grid-template-rows:auto auto auto" in block, "phone mini player has three rows")
check("grid-template-columns:48px minmax(0,1fr) 40px" in block,
      "row 1 is art, a flexible title column, and close")
check(".ab-meta{" in block and "grid-column:2" in block and "grid-row:1" in block,
      "title and artist sit in row 1 with the art and close")
check(".ab-seek{" in block and "grid-row:2" in block, "seek bar is on row 2")
check(".ab-transport{" in block and "grid-row:3" in block,
      "prev / play / next are on row 3, not beside the title")
check("grid-template-columns:1fr auto 1fr" in block and "justify-content:center" in block,
      "transport is centred with even space on both sides")
check("width:auto" in block and "box-sizing:border-box" in block,
      "phone bar uses width:auto and border-box so left/right insets don't overflow")
am = re.search(r"\.audiobar\{[^}]+\}", block)
has_full_width = am is not None and re.search(r"(?<![\w-])width:100%", am.group(0))
check(am is not None and has_full_width is None and "width:auto" in am.group(0),
      "phone .audiobar does not use width:100% with side insets")
check("#ab-vol,#ab-mute{display:none}" in block,
      "mute and the inline volume slider are hidden on the phone mini bar")
check("#ab-vol-open{display:inline-flex" in block,
      "the volume popover button stays on the phone mini bar (row 3)")
check("env(safe-area-inset-left" in block and "env(safe-area-inset-right" in block
      and "env(safe-area-inset-bottom" in block,
      "phone mini bar respects safe-area insets")
check("html.ab-open{--abar-space:156px}" in css,
      "list padding accounts for the taller three-row bar")

# ---- full now-playing on a phone still resets the transport to a column flex
idx = css.find("/* 1.7.3: full now-playing view (EQ lives here on phones) */")
chunk = css[idx:idx+2500] if idx >= 0 else ""
check("html.af-open .ab-transport{display:flex;" in chunk,
      "phone now-playing resets .ab-transport to display:flex")
check("html.af-open #ab-mute{display:inline-flex}" in chunk,
      "phone now-playing shows the mute button next to the volume slider")
check("html.af-open #ab-vol-open{display:none}" in chunk,
      "phone now-playing hides the volume popover button in favour of the slider")

# ---- desktop now-playing (min-width 821px) is still the 1.7.3 grid, unchanged
didx = css.find("/* 1.7.3: desktop now-playing + equalizer */")
dchunk = css[didx:didx+1800] if didx >= 0 else ""
check("grid-template-columns:44px 1fr 44px 44px 44px 44px" in dchunk
      and "padding:24px 32px 36px" in dchunk,
      "desktop now-playing layout is unchanged")

# ---- markup: the volume popover button is the fader / I-beam icon (#ab-vol-open)
check('id="ab-vol-open"' in html and 'title="Volume"' in html,
      "index.html still has the volume popover button")
check('id="ab-mute"' in html and 'id="ab-close"' in html and 'id="ab-play"' in html,
      "mute, close and play/pause buttons are still in the markup")
vol_open = html[html.find('id="ab-vol-open"'):html.find('id="ab-vol-pop"')]
check("M12 4.75v14.5" in vol_open and "M8.75 4.75h6.5M8.75 19.25h6.5" in vol_open,
      "the mystery I-beam icon is #ab-vol-open (volume popover / vertical fader)")

# ---- next is enabled when the queue has a following track
check("function syncAbButtons()" in js, "syncAbButtons is defined")
check('$("#ab-next").disabled = n === 0 || i >= n - 1;' in js,
      "next is disabled only when the queue is empty or this is the last track")

node = shutil.which("node")
if not node:
    check(False, "node is on PATH (needed to run syncAbButtons cases)")
else:
    prog = (
        "function sync(n, i, currentTime) {"
        "  const prev = n === 0 || (i <= 0 && currentTime <= 4);"
        "  const next = n === 0 || i >= n - 1;"
        "  return {prev, next};"
        "}"
        "const out = {"
        "  mid: sync(8, 2, 10),"
        "  first: sync(8, 0, 0),"
        "  last: sync(8, 7, 10),"
        "  single: sync(1, 0, 10),"
        "  empty: sync(0, -1, 0)"
        "};"
        "console.log(JSON.stringify(out));"
    )
    r = subprocess.run([node, "-e", prog], capture_output=True, text=True)
    check(r.returncode == 0, "skip-enable rule runs under node " + r.stderr[:200])
    out = json.loads(r.stdout) if r.returncode == 0 else {}
    check(out.get("mid") == {"prev": False, "next": False},
          "a mid-queue track enables previous and next")
    check(out.get("first") == {"prev": True, "next": False},
          "the first track at 0s disables previous and enables next")
    check(out.get("last") == {"prev": False, "next": True},
          "the last track disables next")
    check(out.get("single") == {"prev": False, "next": True},
          "a one-track queue disables next (no following track)")
    check(out.get("empty") == {"prev": True, "next": True},
          "an empty queue disables both")
    r = subprocess.run([node, "--check", str(ROOT / "app/static/app.js")],
                       capture_output=True, text=True)
    check(r.returncode == 0, "app.js parses (node --check) " + r.stderr[:200])

if failed:
    print("%d check(s) failed" % failed)
    sys.exit(1)
print("all checks passed")
