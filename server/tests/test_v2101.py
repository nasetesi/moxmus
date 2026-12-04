"""2.10.1: the cached opening clip (first audio track, stereo, no burned-in subtitles) is only given
to a play with the same audio; a surround play used to get stereo segments followed by 5.1 ones.
Also: skipping back many times in a row is not counted as a restart loop."""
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

print("2.10.1 rewinding many times is not a restart loop")


def sess(sid):
    transcode.clear_restart_guard(sid)
    x = transcode.Session(sid, item(TWO), "1080p", 0)
    shutil.rmtree(x.dir, ignore_errors=True)
    x.dir.mkdir(parents=True, exist_ok=True)
    return x


# what happened on 2026-12-04: starts at 2132, 2131, 2126 within 13 s, each replaced by the next
s = sess("v2101-rewind")
for seg in (2132, 2131, 2126, 2121, 2116, 2115):
    s.start_seg = seg
    transcode.note_empty_start(s, seek=True)
check(transcode.restart_blocked(s) is False, "six skips back in a row are not rate-limited")
check(transcode.is_runaway(s) is False, "a session that is only being rewound is not a runaway")
s = sess("v2101-same")
s.start_seg = 2126
for _ in range(transcode.EMPTY_RESTART_MAX):
    transcode.note_empty_start(s, seek=True)
check(transcode.restart_blocked(s) is True, "the same segment asked for three times is still a loop")
s = sess("v2101-noseek")
for seg in (2132, 2131, 2126):
    s.start_seg = seg
    transcode.note_empty_start(s)
check(transcode.restart_blocked(s) is True, "starts not caused by a seek back keep the old rule")
src = (ROOT / "app" / "transcode.py").read_text()
check("self.start(n, seek=True)" in src and "note_empty_start(self, seek=seek)" in src, "a segment request behind the run starts as a seek")
for x in ("v2101-rewind", "v2101-same", "v2101-noseek"):
    shutil.rmtree(transcode.config.TRANSCODE_DIR / x, ignore_errors=True)

print("2.10.1 film page after the native player closes")
js = (ROOT / "app" / "static" / "app.js").read_text()
check("NATIVE.id = it.id; NATIVE.at = Date.now(); return;" in js, "a native play is remembered")
check("window.__msNativeClosed = () =>" in js and "nativeReturned(true)" in js and 'document.addEventListener("visibilitychange", () => nativeReturned())' in js
      and 'window.addEventListener("focus", () => nativeReturned())' in js, "the page hears about the return three ways")
check("fromApp !== true && (document.hidden || Date.now() - NATIVE.at < 1500)" in js, "the app's call is taken even while the page is still hidden")
i = js.index("function nativeReturned(fromApp)"); body = js[i:js.index("document.addEventListener(\"visibilitychange\", () => nativeReturned", i)]
check("route()" in body and '"item/" + id' in body, "only the film page of that title is drawn again")
i = js.index('if ($("#resume")) $("#resume").onclick'); body = js[i:i + 700]
check("NATIVE.id === id" in body and 'api("/api/items/" + id)' in body and "f.position > 30 ? f.position : 0" in body,
      "Resume pressed before the redraw asks the server for the position")

print("2.10.1 TV home hero shows the file's length")
tvjs = (ROOT / "app" / "static" / "tv-plex.js").read_text()
check("runtimeLabel(it.duration > 0 ? Math.round(it.duration / 60) : it.runtime)" in tvjs, "file length first, catalogue running time only as a fallback")

shutil.rmtree(tmp, ignore_errors=True)
shutil.rmtree(DATA, ignore_errors=True)
print("FAILED %d" % failed if failed else "all ok")
sys.exit(1 if failed else 0)
