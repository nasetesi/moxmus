"""2.10.1: the cached opening clip (first audio track, stereo, no burned-in subtitles) is only given
to a play with the same audio; a surround play used to get stereo segments followed by 5.1 ones."""
import contextlib
import json
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import os
DATA = tempfile.mkdtemp(prefix="ms-v2101-data-")
os.environ["MS_DATA_DIR"] = DATA + "/data"
from app import db, preload, transcode, version  # noqa: E402
db.migrate()

failed = 0

def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


print("2.10.1 cached opening clip only for a matching play")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 10, 1), "version is 2.10.1 or later (%s)" % version.__version__)

tmp = Path(tempfile.mkdtemp(prefix="ms-v2101-"))
for n in (860, 861, 862):
    (tmp / ("seg%d.ts" % n)).write_bytes(b"x" * 4000)


class FakeConn:
    def execute(self, *a, **k):
        return None


@contextlib.contextmanager
def fake_tx():
    yield FakeConn()


preload.db.tx = fake_tx
preload._best_prefetch_row = lambda item_id, mtime, start_t: {
    "status": "ready", "dir": str(tmp), "item_id": item_id, "kind": "resume", "start_t": start_t}


def item(auds):
    return {"id": 7317, "title": "T", "path": "/tmp/ms-v2101-missing.mkv", "duration": 7200, "mtime": 1,
            "width": 3840, "height": 2160, "vcodec": "hevc", "media_type": "video",
            "audio_streams": json.dumps(auds)}


def run(name, auds, profile="1080p", audio_idx=0, **kw):
    s = transcode.Session("v2101-" + name, item(auds), profile, audio_idx, **kw)
    shutil.rmtree(s.dir, ignore_errors=True)
    s.dir.mkdir(parents=True, exist_ok=True)
    try:
        n = preload.apply_to_session(s, 860)
        return n, sorted(p.name for p in s.dir.glob("seg*.ts"))
    finally:
        shutil.rmtree(s.dir, ignore_errors=True)


SIX = [{"codec": "aac", "channels": 6}]
TWO = [{"codec": "aac", "channels": 2}]
BOTH = [{"codec": "aac", "channels": 2}, {"codec": "ac3", "channels": 6}]

n, files = run("stereo-client", SIX)
check(n == 3 and files == ["seg860.ts", "seg861.ts", "seg862.ts"], "5.1 source, stereo client: cache used (%s)" % n)
n, files = run("surround-client", SIX, surr=6)
check(n == 0 and files == [], "5.1 source, surround client: cache not used (%s %s)" % (n, files))
n, files = run("stereo-source-surr", TWO, surr=6)
check(n == 3, "stereo source, surround client: output is stereo anyway, cache used (%s)" % n)
n, files = run("second-track", BOTH, audio_idx=1)
check(n == 0 and files == [], "second audio track: cache not used (%s)" % n)
n, files = run("burn", TWO, burn=3)
check(n == 0 and files == [], "burned-in subtitles: cache not used (%s)" % n)
n, files = run("720p", TWO, profile="720p")
check(n == 0, "other quality: cache not used, as before (%s)" % n)

shutil.rmtree(tmp, ignore_errors=True)
shutil.rmtree(DATA, ignore_errors=True)
print("FAILED %d" % failed if failed else "all ok")
sys.exit(1 if failed else 0)
