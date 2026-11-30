"""2.6.10: stale transcode sessions do not block offline prepares; grant status
sets waiting_for_playback when a queued job is waiting on active playback; state stays preparing.

Run: python3 tests/test_v2610.py
"""
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault("MS_DATA_DIR", "/tmp/ms-test-data-2610")
os.environ.pop("MS_SESSION_BUSY_S", None)

from app.version import __version__
from app import preload, transcode, offline

failed = 0


def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


class FakeSession:
    def __init__(self, last_access, running=True, destroyed=False):
        self.last_access = last_access
        self.destroyed = destroyed
        self._running = running

    def running(self):
        return self._running


def _clear_sessions():
    transcode._sessions.clear()
    preload._direct_until = 0.0
    os.environ.pop("MS_SESSION_BUSY_S", None)


print("version")
check(tuple(int(x) for x in __version__.split(".")) >= (2, 6, 10), "version is 2.6.10 or later, got %s" % __version__)

print("session_busy_s is configurable")
_clear_sessions()
check(preload.session_busy_s() == 30.0, "default window is 30 s, got %s" % preload.session_busy_s())
os.environ["MS_SESSION_BUSY_S"] = "45"
check(preload.session_busy_s() == 45.0, "MS_SESSION_BUSY_S=45 is honored")
os.environ["MS_SESSION_BUSY_S"] = "0"
check(preload.session_busy_s() == 30.0, "out-of-range 0 falls back to 30")
os.environ["MS_SESSION_BUSY_S"] = "nope"
check(preload.session_busy_s() == 30.0, "invalid value falls back to 30")
os.environ.pop("MS_SESSION_BUSY_S", None)

print("preload.busy uses last_access, not a live ffmpeg process")
_clear_sessions()
check(preload.busy() is False, "busy is false with no sessions")

now = time.time()
# Ahead-paused or abandoned: ffmpeg still "running", last request 2 minutes ago.
transcode._sessions["stale"] = FakeSession(now - 120, running=True)
check(preload.busy() is False,
      "a running (or ahead-paused) ffmpeg with last_access 120 s ago is not busy")

transcode._sessions["stale"].last_access = now - 5
check(preload.busy() is True, "the same session is busy when last_access is 5 s ago")

# Even with no process, a recent last_access (playlist/segment poll) is busy.
transcode._sessions["stale"]._running = False
transcode._sessions["stale"].last_access = now - 5
check(preload.busy() is True, "a recent last_access is busy even if ffmpeg has exited")

transcode._sessions["stale"].destroyed = True
check(preload.busy() is False, "a destroyed session is ignored")

_clear_sessions()
transcode._sessions["fresh"] = FakeSession(now - 29, running=True)
check(preload.busy() is True, "last_access 29 s ago (just inside the 30 s window) is busy")
transcode._sessions["fresh"].last_access = now - 31
check(preload.busy() is False, "last_access 31 s ago is not busy")

os.environ["MS_SESSION_BUSY_S"] = "10"
transcode._sessions["fresh"].last_access = now - 15
check(preload.busy() is False, "MS_SESSION_BUSY_S=10: last_access 15 s ago is not busy")
transcode._sessions["fresh"].last_access = now - 5
check(preload.busy() is True, "MS_SESSION_BUSY_S=10: last_access 5 s ago is busy")
os.environ.pop("MS_SESSION_BUSY_S", None)

# Direct Play window is unchanged.
_clear_sessions()
preload.note_direct_play()
check(preload.busy() is True, "note_direct_play still makes busy() true")
preload._direct_until = time.time() - 1
check(preload.busy() is False, "busy is false after the direct-play window")

print("grant_out reports waiting_for_playback only for a queued job while busy")
_clear_sessions()
GRANT = {
    "id": 2, "user_id": 2, "item_id": 3674, "device_id": 2, "profile": "480p.hevc",
    "audio": 0, "bytes": 595835499, "sha256": None, "title": "The Mongoose",
    "state": "preparing", "job_id": 1, "issued_at": 1, "expires_at": 2,
    "renewed_at": None, "revoked_at": None, "revoke_reason": None, "done_at": None,
}

real_row = offline.db.row
real_busy = offline._busy


def fake_row(sql, args=()):
    sql = sql or ""
    if "COUNT" in sql:
        return {"n": 0}
    if "offline_jobs" in sql:
        return fake_row.job
    return None


fake_row.job = {"status": "queued", "progress": 0.0, "error": None}

offline.db.row = fake_row
offline._busy = lambda: True
try:
    o = offline.grant_out(GRANT)
    check(o["state"] == "preparing",
          "queued + busy keeps state preparing (2.4.9 would fail on any other state), got %s" % o.get("state"))
    check(o.get("waiting_for_playback") is True and o["job"].get("waiting_for_playback") is True,
          "waiting_for_playback is set on the grant and the job")
    check(o["job"]["status"] == "queued", "job status stays queued")
    check(GRANT["state"] == "preparing", "the DB row state is not mutated")

    # Not busy: stay preparing so the client knows the encode can start.
    offline._busy = lambda: False
    o = offline.grant_out(GRANT)
    check(o["state"] == "preparing" and not o.get("waiting_for_playback") and not o["job"].get("waiting_for_playback"),
          "queued + not busy -> preparing, no waiting flag")

    # Running encode: still preparing, not waiting_for_playback.
    fake_row.job = {"status": "running", "progress": 0.4, "error": None}
    offline._busy = lambda: True
    o = offline.grant_out(GRANT)
    check(o["state"] == "preparing" and o["job"]["status"] == "running" and not o.get("waiting_for_playback"),
          "a running job stays preparing even if someone is watching")

    # Ready grants are unchanged.
    ready = dict(GRANT, state="ready", sha256="abc")
    o = offline.grant_out(ready)
    check(o["state"] == "ready" and "job" not in o,
          "ready grants keep state ready")

    # Old Android 2.4.9 DownloadWorker: only preparing/ready/downloaded are accepted.
    check(o["state"] in ("preparing", "ready", "downloaded") or o.get("state") == "ready",
          "ready grant state is one the old app accepts")
finally:
    offline.db.row = real_row
    offline._busy = real_busy
    _clear_sessions()

print("docs mention 2.6.10 and the next minor")
ch = (ROOT / "CHANGELOG.md").read_text()
rd = (ROOT / "README.md").read_text()
src_pre = (ROOT / "app/preload.py").read_text()
src_off = (ROOT / "app/offline.py").read_text()
check("2.6.10" in ch and "waiting_for_playback" in ch,
      "CHANGELOG has 2.6.10 and waiting_for_playback")
check("state stays `preparing`" in ch or "state` stays `preparing`" in ch or "state: preparing" in ch or "keeps seeing `state: preparing`" in ch,
      "CHANGELOG says JSON state stays preparing for old apps")
check("2.6.10" in rd, "README mentions 2.6.10")
check("session_busy_s" in src_pre and "MS_SESSION_BUSY_S" in src_pre,
      "preload documents the MS_SESSION_BUSY_S knob")
check("waiting_for_playback" in src_off, "offline.grant_out can return waiting_for_playback")
js = (ROOT / "app/static/app.js").read_text()
check("Waiting until playback finishes" in js, "Downloads page shows Waiting until playback finishes")
check("waiting_for_playback" in js, "Downloads page handles waiting_for_playback")

if failed:
    print("FAILED", failed)
    sys.exit(1)
print("all passed")
