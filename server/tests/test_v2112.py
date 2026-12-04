"""2.11.2: the 2.10.1 fixes carried onto 2.11: repeated skip back is not a restart loop, the film page
redraws after the native player, the TV hero shows the file's length. Behaviour is tested in test_v2101.py."""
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


print("2.11.2 carried-over fixes are present")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 11, 2), "version is 2.11.2 or later (%s)" % version.__version__)
tr = (ROOT / "app" / "transcode.py").read_text()
js = (ROOT / "app" / "static" / "app.js").read_text()
tv = (ROOT / "app" / "static" / "tv-plex.js").read_text()
pre = (ROOT / "app" / "preload.py").read_text()
check("self.start(n, seek=True)" in tr and "(seek and seg < last)" in tr, "a skip back begins a new restart count")
check("window.__msNativeClosed = () =>" in js and "nativeReturned(true)" in js, "the film page listens for the native player closing")
check("it.duration > 0 ? Math.round(it.duration / 60) : it.runtime" in tv, "TV hero uses the file's length")
check("session._audio_out_channels() != 2" in pre, "cached opening clip only for matching audio (from 2.11.0)")
check("photo" in js.lower(), "the photo pages of 2.11 are still there")
print("FAILED %d" % failed if failed else "all ok")
sys.exit(1 if failed else 0)
