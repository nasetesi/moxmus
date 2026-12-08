"""2.13.0: Skip Intro / Credits markers reach movies.

Until 2.12.9 the background loop ran trickplay first and returned after one item, so with a trickplay
backlog the marker job never got a pass; it also always chose TV seasons before movies, capped the
season list at 80, and could stall on a block of recently-failed titles. 2.13.0:
  * trickplay and markers take turns (a marker turn is a time slice of several titles),
  * titles somebody opened or played lately go first, then movies and seasons alternate,
  * movies use chapters for intro / credits and key-frame black/silence for credits; without either
    the intro stays empty and the status becomes "none" (no longer "pending"),
  * opening an item (item page / player) with no markers asks for them, without blocking playback.

    PYTHONPATH=<site with fastapi/uvicorn/requests> python3 tests/test_v2130.py

Made-up logins only. Needs ffmpeg/ffprobe. No outside network.
"""
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v2130-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
os.environ["MS_HTTPS"] = "off"
import requests  # noqa: E402
import uvicorn  # noqa: E402
from app import auth, config, db, preload, skipintro, trickplay  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


check(tuple(int(x) for x in __version__.split(".")) >= (2, 13, 0), "version is 2.13.0 or later (%s)" % __version__)

# ---------------------------------------------------------------------------------------------
# 1. preload: trickplay and markers take turns
# ---------------------------------------------------------------------------------------------
preload.NAS_PAUSE_S = 0
calls = []
orig_tp, orig_slice, orig_has = trickplay._do_one, skipintro.run_slice, skipintro.has_wanted
skipintro.has_wanted = lambda: False


def _tp_busy():
    calls.append("T")
    return True


def _sl_busy(*a, **k):
    calls.append("I")
    return True


trickplay._do_one, skipintro.run_slice = _tp_busy, _sl_busy
for _ in range(10):
    preload._idle_media_work()
check(calls.count("T") == 5 and calls.count("I") == 5, "with work for both, they alternate 5/5 (%s)" % "".join(calls))
check("TT" not in "".join(calls), "trickplay never runs twice in a row (the 2.12.9 starvation)")

calls.clear()
trickplay._do_one = _tp_busy
skipintro.run_slice = lambda *a, **k: (calls.append("i"), False)[1]
for _ in range(4):
    preload._idle_media_work()
check(calls.count("T") == 4, "a marker turn with nothing to do hands over to trickplay in the same tick (%s)" % "".join(calls))

calls.clear()
trickplay._do_one = lambda: (calls.append("t"), False)[1]
skipintro.run_slice = _sl_busy
for _ in range(4):
    preload._idle_media_work()
check(calls.count("I") == 4, "a trickplay turn with nothing to do hands over to markers (%s)" % "".join(calls))

calls.clear()
trickplay._do_one, skipintro.run_slice = _tp_busy, _sl_busy
skipintro.has_wanted = lambda: True
preload._idle_turn[0] = 0
preload._idle_media_work()
check(calls[:1] == ["I"], "a requested title gets the marker turn first (%s)" % "".join(calls))
trickplay._do_one, skipintro.run_slice, skipintro.has_wanted = orig_tp, orig_slice, orig_has

# ---------------------------------------------------------------------------------------------
# 2. picking order (database only, analysis stubbed)
# ---------------------------------------------------------------------------------------------
db.migrate()
auth.create_user("admin", "TestPass14!", is_admin=True)
now = int(time.time())
done = []
skipintro._busy = lambda: False


def fake_one(it):
    done.append(("one", it["id"], it.get("kind")))
    skipintro._write_row(it, None, None, None, "none", "none")
    return True


def fake_season(eps):
    done.append(("season", eps[0]["show"], eps[0]["season"]))
    for e in eps:
        skipintro._write_row(e, None, None, None, "none", "none")
    return True


skipintro._analyze_one, skipintro._analyze_season = fake_one, fake_season


def mk_item(c, lib, n, kind="movie", show=None, season=None, episode=None, path=None):
    c.execute("INSERT INTO items(library_id, path, media_type, kind, title, sort_title, show, season, episode, duration, "
              "mtime, added_at, probed) VALUES(?,?, 'video',?,?,?,?,?,?,?,?,?,1)",
              (lib, path or "/x/%s-%s.mkv" % (kind, n), kind, "T%s" % n, "T%s" % n, show, season, episode, 3600.0, 1.0, now))
    return c.execute("SELECT id FROM items WHERE path=?", (path or "/x/%s-%s.mkv" % (kind, n),)).fetchone()[0]


with db.tx() as c:
    c.execute("INSERT INTO libraries(name, kind, path, scan_interval_h, created_at) VALUES('Movies','movies',?,0,?)", (TMP, now))
    c.execute("INSERT INTO libraries(name, kind, path, scan_interval_h, created_at) VALUES('Shows','tv',?,0,?)", (TMP, now))
    L1, L2 = [r[0] for r in c.execute("SELECT id FROM libraries ORDER BY id")]
    movies = [mk_item(c, L1, i) for i in range(1, 8)]
    # 85 seasons of two episodes each (S1..S85), the first 80 are already checked
    ep_ids = {}
    for s in range(1, 86):
        for e in (1, 2):
            ep_ids[(s, e)] = mk_item(c, L2, "%d-%d" % (s, e), "episode", "Show%03d" % s, 1, e)
    uid = c.execute("SELECT id FROM users WHERE username='admin'").fetchone()[0]

for s in range(1, 81):
    for e in (1, 2):
        skipintro._write_row({"id": ep_ids[(s, e)], "mtime": 1.0}, None, None, None, "none", "none")

# the 85th..81st seasons are NOT checked. Old code stopped after the 80 largest groups (all equal size here).
eps = skipintro._pick_season()
check(eps is not None and eps[0]["show"] in ["Show%03d" % i for i in range(81, 86)],
      "_pick_season finds a season past the first 80 (%s)" % (eps[0]["show"] if eps else None))

# retry rows still inside the wait must not block the list (old code: LIMIT 40 of them hid everything)
with db.tx() as c:
    c.execute("DELETE FROM items WHERE kind='movie'")
    c.execute("DELETE FROM intro_cache")
    blockers = [mk_item(c, L1, "b%d" % i) for i in range(45)]
    target = mk_item(c, L1, "target")
for b in blockers:
    skipintro._write_row({"id": b, "mtime": 1.0}, None, None, None, "none", "retry")
pick = skipintro._pick_standalone()
check(pick is not None and pick["id"] == target, "45 fresh 'retry' titles do not hide a pending movie (%s)" % (pick and pick["id"]))

# alternate movies / seasons
with db.tx() as c:
    c.execute("DELETE FROM intro_cache")
    c.execute("DELETE FROM items WHERE kind='movie'")
    c.execute("DELETE FROM progress")
    c.execute("DELETE FROM activity")
    mv = [mk_item(c, L1, "m%d" % i) for i in range(1, 7)]
done.clear()
for _ in range(6):
    skipintro._do_one()
kinds = [d[0] for d in done]
check(kinds == ["one", "season", "one", "season", "one", "season"] or kinds == ["season", "one", "season", "one", "season", "one"],
      "movies and seasons take turns (%s)" % kinds)

# recently played first
with db.tx() as c:
    c.execute("DELETE FROM intro_cache")
    c.execute("INSERT INTO progress(user_id, item_id, position, duration, watched, updated_at) VALUES(?,?,?,?,0,?)",
              (uid, mv[5], 30, 3600, now - 60))
    c.execute("INSERT INTO progress(user_id, item_id, position, duration, watched, updated_at) VALUES(?,?,?,?,0,?)",
              (uid, mv[3], 30, 3600, now - 3600))
    c.execute("INSERT INTO progress(user_id, item_id, position, duration, watched, updated_at) VALUES(?,?,?,?,0,?)",
              (uid, mv[1], 30, 3600, now - 30 * 86400))
    c.execute("INSERT INTO activity(ts, user_id, actor, kind, item_id, title) VALUES(?,?,?,?,?,?)",
              (now - 10, uid, "admin", "play_start", ep_ids[(83, 1)], "x"))
done.clear()
for _ in range(4):
    skipintro._do_one()
check(done[0][:2] == ("season", "Show083"), "the most recently started title (an episode) is done first, with its season (%s)" % (done[:1],))
check(done[1][:2] == ("one", mv[5]) and done[2][:2] == ("one", mv[3]),
      "then recently played movies, newest first (%s)" % (done[1:3],))
check(("one", mv[1]) not in [d[:2] for d in done[:3]], "a title played 30 days ago gets no priority")

# somebody opened a title: it jumps the line
with db.tx() as c:
    c.execute("DELETE FROM intro_cache")
    c.execute("DELETE FROM progress")
    c.execute("DELETE FROM activity")
skipintro.want(mv[4])
done.clear()
skipintro._do_one()
check(done and done[0][:2] == ("one", mv[4]), "a requested title is done first (%s)" % (done[:1],))
skipintro._do_one()
check(mv[4] not in skipintro._wanted, "request dropped once the title has markers")
skipintro.want(-5)
skipintro.want("x")
check(-5 not in skipintro._wanted, "ids that are not local items are ignored")
for i in range(1, 400):
    skipintro.want(i)
check(len(skipintro._wanted) <= skipintro.WANT_MAX, "request list is bounded (%d)" % len(skipintro._wanted))
skipintro._wanted.clear()

# slice stops when there is nothing left and honours its time limit
with db.tx() as c:
    c.execute("DELETE FROM intro_cache")
t0 = time.time()
n_before = len(done)
check(skipintro.run_slice(max_s=0.0) is False, "a zero-length slice does nothing")
check(skipintro.run_slice(max_s=30, pause=0) is True and time.time() - t0 < 25, "a slice drains the list and stops")
check(skipintro._pick_season() is None and skipintro._pick_standalone() is None and skipintro._pick_recent() is None,
      "nothing is left pending afterwards")

# ---------------------------------------------------------------------------------------------
# 3. real files: chapters, black ending, nothing
# ---------------------------------------------------------------------------------------------
skipintro._analyze_one, skipintro._analyze_season = (None, None)
import importlib  # noqa: E402
importlib.reload(skipintro)
skipintro._busy = lambda: False
movie_dir = Path(TMP) / "films"
movie_dir.mkdir()


def ff(*args):
    r = subprocess.run([config.FFMPEG, "-y", "-hide_banner", "-loglevel", "error"] + list(args), capture_output=True, text=True)
    if r.returncode:
        print(r.stderr[-400:])
    return r.returncode == 0


meta = movie_dir / "chapters.txt"
meta.write_text(""";FFMETADATA1
[CHAPTER]
TIMEBASE=1/1000
START=0
END=5000
title=Studio
[CHAPTER]
TIMEBASE=1/1000
START=5000
END=45000
title=Opening Credits
[CHAPTER]
TIMEBASE=1/1000
START=45000
END=150000
title=Chapter 1
[CHAPTER]
TIMEBASE=1/1000
START=150000
END=200000
title=End Credits
""")
src = ["-f", "lavfi", "-i", "testsrc=size=160x120:rate=25:duration=200", "-f", "lavfi", "-i", "sine=frequency=440:duration=200"]
enc = ["-c:v", "libx264", "-preset", "ultrafast", "-g", "50", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest"]
ok1 = ff(*src, "-i", str(meta), "-map", "0:v", "-map", "1:a", "-map_metadata", "2", *enc, str(movie_dir / "chapters.mp4"))
ok2 = ff("-f", "lavfi", "-i", "testsrc=size=160x120:rate=25:duration=130", "-f", "lavfi", "-i", "color=c=black:size=160x120:rate=25:duration=70",
         "-f", "lavfi", "-i", "sine=frequency=440:duration=130", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono:d=70",
         "-filter_complex", "[0:v][2:a][1:v][3:a]concat=n=2:v=1:a=1[v][a]", "-map", "[v]", "-map", "[a]", *enc[:-1],
         str(movie_dir / "black.mp4"))
ok3 = ff(*src, "-map", "0:v", "-map", "1:a", *enc, str(movie_dir / "plain.mp4"))
check(ok1 and ok2 and ok3, "test films made with ffmpeg")


def probe_dur(p):
    out = subprocess.run([config.FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True).stdout.strip()
    return float(out)


ids = {}
with db.tx() as c:
    c.execute("DELETE FROM intro_cache")
    c.execute("DELETE FROM items")
    for name in ("chapters", "black", "plain"):
        p = movie_dir / (name + ".mp4")
        c.execute("INSERT INTO items(library_id, path, media_type, kind, title, sort_title, duration, mtime, added_at, probed) "
                  "VALUES(?,?, 'video','movie',?,?,?,5.0,?,1)", (L1, str(p), name, name, probe_dur(p), now))
        ids[name] = c.execute("SELECT id FROM items WHERE path=?", (str(p),)).fetchone()[0]

m0 = skipintro.public_markers(ids["black"])
check(m0["status"] == "pending", "before any work the status is pending (%s)" % m0["status"])

# API: opening the item asks for markers, and the status is reported
def _port():
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        return k.getsockname()[1]


from app import server  # noqa: E402
PORT = _port()
BASE = "http://127.0.0.1:%d" % PORT
threading.Thread(target=lambda: uvicorn.run(server.app, host="127.0.0.1", port=PORT, log_level="warning", lifespan="off"),
                 daemon=True).start()
for _ in range(100):
    try:
        requests.get(BASE + "/api/health", timeout=0.3)
        break
    except Exception:
        time.sleep(0.1)
S = requests.Session()
r = S.post(BASE + "/api/login", json={"username": "admin", "password": "TestPass14!"}, timeout=8)
check(r.status_code == 200, "login -> %s" % r.status_code)
if r.json().get("token"):
    S.headers["Authorization"] = "Bearer " + r.json()["token"]
skipintro._wanted.clear()
r = S.get(BASE + "/api/items/%d/markers" % ids["black"], timeout=8)
check(r.status_code == 200 and r.json().get("status") == "pending", "GET /markers on an unprocessed film: pending (%s)" % r.text[:80])
check(ids["black"] in skipintro._wanted, "...and it asked for detection")
skipintro._wanted.clear()
r = S.get(BASE + "/api/items/%d" % ids["plain"], timeout=8)
check(r.status_code == 200 and (r.json().get("markers") or {}).get("status") == "pending", "item detail carries markers (pending)")
check(ids["plain"] in skipintro._wanted, "...and asks for detection too")
skipintro._wanted.clear()

t0 = time.time()
skipintro.want(ids["black"])
while skipintro._do_one():
    pass
print("   (real analysis of 3 films took %.1fs)" % (time.time() - t0))

mc = S.get(BASE + "/api/items/%d/markers" % ids["chapters"], timeout=8).json()
check(mc["status"] == "ready" and mc["intro_start"] == 5.0 and mc["intro_end"] == 45.0, "chapter film: intro 5-45 s (%s)" % mc)
check(mc["credits_start"] == 150.0 and mc["method"].startswith("chapter"), "chapter film: credits from the End Credits chapter")
mb = S.get(BASE + "/api/items/%d/markers" % ids["black"], timeout=8).json()
check(mb["status"] == "ready" and mb["intro_start"] is None and mb["intro_end"] is None,
      "no chapters: intro stays empty, status is ready for credits (%s)" % mb)
check(mb["credits_start"] is not None and 125 <= mb["credits_start"] <= 145 and mb["method"] == "blackdetect",
      "black ending found by key-frame black/silence detection (%s)" % mb.get("credits_start"))
mp = S.get(BASE + "/api/items/%d/markers" % ids["plain"], timeout=8).json()
check(mp["status"] == "none" and mp["intro_start"] is None and mp["credits_start"] is None,
      "nothing to find: status none (no longer pending), no guessed markers (%s)" % mp)
check(all(skipintro.public_markers(i)["status"] != "pending" for i in ids.values()), "no processed film is left pending")

# fast mode really is key-frame only, two threads, low priority
src_text = (ROOT / "app" / "skipintro.py").read_text()
check('"-skip_frame", "nokey"' in src_text and '"nice", "-n", "15"' in src_text and '"-threads", "2"' in src_text,
      "film black detection is key-frame only, 2 threads, nice 15")

print("\n%d fail(s)" % len(fails))
sys.exit(1 if fails else 0)
