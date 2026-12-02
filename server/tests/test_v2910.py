"""2.9.10: "Play on TV" (MS-103) -- a signed-in device asks another device of the same account to play a title."""
import asyncio
import inspect
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v2910-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
os.environ.pop("MS_TMDB_KEY", None)
from fastapi import HTTPException  # noqa: E402
from app import auth, db, playon, server, version  # noqa: E402

failed = 0


def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


class Req:
    """Stands in for the request of a long poll; `gone` = the client dropped the connection."""
    def __init__(self, gone=False):
        self.gone = gone

    async def is_disconnected(self):
        return self.gone


def body_of(resp):
    return (resp.status_code, json.loads(resp.body)) if hasattr(resp, "status_code") else (200, resp)


print("2.9.10 Play on TV")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 9, 10), "version is 2.9.10 or later (%s)" % version.__version__)
db.migrate()
now = int(time.time())
with db.tx() as c:
    for lid in (1, 2):
        c.execute("INSERT INTO libraries(id,name,kind,path,share_id,scan_interval_h,created_at,sort_order) VALUES(?,?,'movies',?,NULL,0,?,?)",
                  (lid, "Lib %d" % lid, "/m/%d" % lid, now, lid))
    for iid, lid in ((10, 1), (20, 2)):
        c.execute("INSERT INTO items(id,library_id,path,media_type,kind,title,sort_title,year,width,height,bitrate,size,mtime,added_at,vcodec,acodec,duration) "
                  "VALUES(?,?,?,'video','video',?,?,2020,1920,1080,5000000,1000,?,?,'h264','aac',6000)",
                  (iid, lid, "/m/%d/f%d.mkv" % (lid, iid), "Film %d" % iid, "film %d" % iid, now, now))
auth.create_user("alice", "pw-alice-123456", is_admin=True)
auth.create_user("bob", "pw-bob-12345678", all_libraries=False, libraries=[1])
A = auth.user_from_token(auth.new_session(db.row("SELECT id FROM users WHERE username='alice'")["id"]))
B = auth.user_from_token(auth.new_session(db.row("SELECT id FROM users WHERE username='bob'")["id"]))
check(A["libs"] is None and B["libs"] == frozenset([1]), "two accounts: alice sees everything, bob only library 1")

TV, TV2, PHONE = "tv-0001", "tv-0002", "phone-01"


def listen_body(dev=TV, name="Test TV", wait=25, playing=None):
    return {"device": dev, "name": name, "kind": "tv", "app_version": "2.9.11", "wait_s": wait, "playing": playing}


async def main():
    playon._reset()
    # ---- nothing listening
    check((await server.play_on_targets(self=PHONE, u=A)) == {"targets": []}, "no TV open: targets is empty")
    st, b = body_of(await server.play_on_send(body={"target": TV, "action": "play", "item_id": 10}, u=A))
    check(st == 404 and "not listening" in b["detail"], "send to a TV that is not listening: 404 with a reason for the phone")

    # ---- the long poll
    t0 = time.time()
    r = await server.play_on_listen(Req(), body=listen_body(wait=0.3), u=A)
    dt = time.time() - t0
    check(r == {"command": None} and 0.25 <= dt < 2, "a poll with nothing to do answers {command: null} after wait_s (%.2fs)" % dt)
    tg = (await server.play_on_targets(self=PHONE, u=A))["targets"]
    check(len(tg) == 1 and tg[0]["device"] == TV and tg[0]["name"] == "Test TV" and tg[0]["kind"] == "tv" and tg[0]["online"] is True
          and tg[0]["playing"] is None, "the TV is listed for its own account just after a poll ended")
    check((await server.play_on_targets(self=TV, u=A)) == {"targets": []}, "a device is never offered itself")
    check((await server.play_on_targets(self=PHONE, u=B)) == {"targets": []}, "another account does not see it")
    st, b = body_of(await server.play_on_send(body={"target": TV, "action": "play", "item_id": 10}, u=B))
    check(st == 404, "another account cannot send to it (404, same answer as a TV that is not there)")

    # ---- send wakes a waiting poll at once
    poll = asyncio.ensure_future(server.play_on_listen(Req(), body=listen_body(playing={"item_id": 20, "position_s": 12.5, "paused": False}), u=A))
    await asyncio.sleep(0.05)
    check(playon.open_listeners() == 1, "one poll is open")
    tg = (await server.play_on_targets(self=PHONE, u=A))["targets"]
    check(tg[0]["playing"] == {"item_id": 20, "position_s": 12.5, "paused": False}, "what the TV says it is playing is passed on")
    t0 = time.time()
    sent = await server.play_on_send(body={"target": TV, "action": "play", "item_id": 10, "start_s": 3605.2, "from_start": False,
                                           "audio": 1, "sub": "en", "from": "Pixel"}, u=A)
    check(sent.get("ok") is True and isinstance(sent.get("id"), str) and len(sent["id"]) >= 12, "send answers {ok, id}")
    got = await asyncio.wait_for(poll, 2)
    check(time.time() - t0 < 1, "the waiting poll answers at once")
    cmd = got["command"]
    check(cmd == {"id": sent["id"], "action": "play", "item_id": 10, "start_s": 3605.2, "from_start": False, "audio": 1, "sub": "en",
                  "from": "Pixel"}, "the command has the agreed shape: %s" % sorted(cmd))
    check(playon.open_listeners() == 0, "the poll is closed again")
    check((await server.play_on_status(id=sent["id"], u=A))["state"] == "delivered", "status: delivered")
    r = await server.play_on_listen(Req(), body=listen_body(wait=0.1), u=A)
    check(r == {"command": None}, "a command is handed out once")
    st, b = body_of(await server.play_on_status(id=sent["id"], u=B))
    check(st == 404, "another account cannot read the status")
    st, b = body_of(await server.play_on_ack(body={"id": sent["id"], "state": "playing"}, u=B))
    check(st == 404, "another account cannot answer for the TV")
    st, b = body_of(await server.play_on_ack(body={"id": sent["id"], "state": "exploded"}, u=A))
    check(st == 400, "ack takes only playing or failed")
    await server.play_on_ack(body={"id": sent["id"], "state": "playing", "detail": ""}, u=A)
    check((await server.play_on_status(id=sent["id"], u=A)) == {"state": "playing", "detail": ""}, "after the TV's ack: playing")

    # ---- a failure text reaches the phone
    s2 = await server.play_on_send(body={"target": TV, "item_id": 10, "from_start": True, "start_s": 500}, u=A)
    check((await server.play_on_status(id=s2["id"], u=A))["state"] == "queued", "status before the TV asks: queued")
    c2 = (await server.play_on_listen(Req(), body=listen_body(wait=1), u=A))["command"]
    check(c2["id"] == s2["id"] and c2["action"] == "play" and c2["from_start"] is True and c2["start_s"] == 0.0 and c2["from"] == "alice",
          "queued while no poll was open: the next poll gets it straight away; from_start means 0; `from` falls back to the user name")
    await server.play_on_ack(body={"id": s2["id"], "state": "failed", "detail": "File not found\x07" + "x" * 400}, u=A)
    stt = await server.play_on_status(id=s2["id"], u=A)
    check(stt["state"] == "failed" and stt["detail"].startswith("File not found") and len(stt["detail"]) <= 200 and "\x07" not in stt["detail"],
          "failed + a short, cleaned detail")

    # ---- item access
    st = None
    try:
        await server.play_on_send(body={"target": TV, "action": "play", "item_id": 999}, u=A)
    except HTTPException as e:
        st = e.status_code
    check(st == 404, "a title that does not exist: 404")
    await server.play_on_listen(Req(), body=listen_body(dev="bob-tv", name="Bob TV", wait=0), u=B)
    st = None
    try:
        await server.play_on_send(body={"target": "bob-tv", "action": "play", "item_id": 20}, u=B)
    except HTTPException as e:
        st = e.status_code
    check(st == 404, "a title in a library the account cannot see: 404")
    ok = await server.play_on_send(body={"target": "bob-tv", "action": "play", "item_id": 10}, u=B)
    check(ok.get("ok") is True, "... and one it can see goes through")
    tg = (await server.play_on_targets(self=PHONE, u=A))["targets"]
    check([t["device"] for t in tg] == [TV], "alice still only sees her own TV")
    st = None
    try:
        await server.play_on_send(body={"target": TV, "action": "play", "item_id": "abc"}, u=A)
    except HTTPException as e:
        st = e.status_code
    check(st == 400, "a bad item id: 400")
    st, b = body_of(await server.play_on_send(body={"target": TV, "action": "selfdestruct", "item_id": 10}, u=A))
    check(st == 400, "an unknown action is refused")
    st, b = body_of(await server.play_on_listen(Req(), body={"device": "bad id with spaces", "wait_s": 0}, u=A))
    check(st == 400, "a device id with odd characters is refused")
    pa = await server.play_on_send(body={"target": TV, "action": "pause"}, u=A)
    cp = (await server.play_on_listen(Req(), body=listen_body(wait=1), u=A))["command"]
    check(pa.get("ok") and cp["action"] == "pause" and cp["item_id"] is None, "the action field is carried, so pause / seek / stop can come later")

    # ---- a newer play replaces a waiting one
    o1 = await server.play_on_send(body={"target": TV, "item_id": 10}, u=A)
    o2 = await server.play_on_send(body={"target": TV, "item_id": 20}, u=A)
    c3 = (await server.play_on_listen(Req(), body=listen_body(wait=1), u=A))["command"]
    check(c3["id"] == o2["id"] and c3["item_id"] == 20 and (await server.play_on_status(id=o1["id"], u=A))["state"] == "expired",
          "two plays in a row: the TV gets the newer one, the older is expired")

    # ---- a poll whose client is gone does not swallow the command
    o3 = await server.play_on_send(body={"target": TV, "item_id": 10}, u=A)
    await server.play_on_listen(Req(gone=True), body=listen_body(wait=1), u=A)
    c4 = (await server.play_on_listen(Req(), body=listen_body(wait=1), u=A))["command"]
    check(c4 is not None and c4["id"] == o3["id"], "a command taken by a dropped connection is handed to the next poll")

    # ---- clocks: online window, expiry
    real = playon._now
    base = real()
    try:
        o4 = await server.play_on_send(body={"target": TV, "item_id": 10}, u=A)
        playon._now = lambda: base + 31
        check((await server.play_on_status(id=o4["id"], u=A))["state"] == "expired", "not picked up in 30 s: expired")
        check((await server.play_on_listen(Req(), body=listen_body(wait=0), u=A)) == {"command": None}, "an expired command is not handed out late")
        playon._now = lambda: base + 31 + 39
        check(len((await server.play_on_targets(self=PHONE, u=A))["targets"]) == 1, "39 s after its last poll the TV is still listed")
        playon._now = lambda: base + 31 + 41
        check((await server.play_on_targets(self=PHONE, u=A)) == {"targets": []}, "41 s after: it is gone from the list")
        st, b = body_of(await server.play_on_send(body={"target": TV, "item_id": 10}, u=A))
        check(st == 404, "... and a send to it is refused")
    finally:
        playon._now = real

    # ---- wait_s is capped, many polls cost no threads
    playon._reset()
    polls = [asyncio.ensure_future(server.play_on_listen(Req(), body=listen_body(dev="tv-%04d" % i, name="TV %d" % i, wait=9999), u=A))
             for i in range(playon.MAX_DEVICES)]
    await asyncio.sleep(0.05)
    check(playon.open_listeners() == playon.MAX_DEVICES, "%d polls wait at the same time on the event loop" % playon.MAX_DEVICES)
    st, b = body_of(await server.play_on_listen(Req(), body=listen_body(dev="tv-extra", wait=0), u=A))
    check(st == 429, "one account cannot register an unlimited number of devices")
    check(len((await server.play_on_targets(self="", u=A))["targets"]) == playon.MAX_DEVICES, "all of them are listed")
    for p in polls:
        p.cancel()
    await asyncio.gather(*polls, return_exceptions=True)
    check(playon.open_listeners() == 0, "cancelled polls are counted out again")
    # ---- a restart does not wait for open polls
    playon._reset()
    poll = asyncio.ensure_future(server.play_on_listen(Req(), body=listen_body(wait=25), u=A))
    await asyncio.sleep(0.05)
    t0 = time.time()
    playon.stop()
    r = await asyncio.wait_for(poll, 2)
    check(r == {"command": None} and time.time() - t0 < 1, "when the server is told to stop, an open poll answers at once")
    check((await server.play_on_listen(Req(), body=listen_body(wait=25), u=A)) == {"command": None}, "... and a new one does not wait")
    playon._reset()
    check(playon.WAIT_MAX_S == 25 and playon.ONLINE_S == 40 and playon.EXPIRE_S == 30, "25 s poll cap, 40 s online window, 30 s expiry")


asyncio.run(main())

# ---- how it is wired
src = (ROOT / "app/server.py").read_text()
for fn in (server.play_on_listen, server.play_on_ack, server.play_on_targets, server.play_on_send, server.play_on_status):
    check(inspect.iscoroutinefunction(fn), "%s is async (a waiting TV holds no worker thread)" % fn.__name__)
routes = {(r.path, m) for r in server.app.routes if hasattr(r, "methods") for m in r.methods}
check({("/api/play-on/listen", "POST"), ("/api/play-on/ack", "POST"), ("/api/play-on/targets", "GET"), ("/api/play-on/send", "POST"),
       ("/api/play-on/status", "GET")} <= routes, "the five calls are on the agreed paths and methods")
blk = src[src.index('# ---- 2.9.10: "Play on TV"'):src.index('@app.get("/api/me")') if '@app.get("/api/me")' in src else None]
check(blk.count("Depends(auth.require_user)") == 5, "all five need a signed-in user")
check("useractivity" not in blk and "preload" not in blk and "direct_begin" not in blk,
      "none of them touches Activity or the Direct Play hold (background work is not paused)")
from app import guard  # noqa: E402
check(guard.RE_ITEM.match("/api/play-on/listen") is None and guard.RE_PROGRESS.match("/api/play-on/listen") is None,
      "the Activity guard does not see a poll as a viewer")
pl = (ROOT / "app/playon.py").read_text()
check("hook_shutdown(asyncio.get_running_loop())" in src, "the stop signal is hooked at startup")
check("threading" not in pl and "db." not in pl, "listeners and commands live in memory only, on the event loop")

# ---- the film page button
js = (ROOT / "app/static/app.js").read_text()
css = (ROOT / "app/static/style.css").read_text()
i = js.index('<span class="more-wrap playon-wrap">')
line = js[js.rfind("\n", 0, i) + 1:js.index("\n", i)].strip()
check(line.startswith('${!isTvMode() && it.media_type === "video" ?'), "the Play on TV button is written for video, outside TV mode only")
check('bindWaysMenu(); bindPlayOn(it);' in js, "it is wired on every film page")
check('except !== "playon"' in js, "opening another menu closes it")
check('"/api/play-on/targets?self="' in js and '"/api/play-on/send"' in js and '"/api/play-on/status?id="' in js, "the page uses the three phone-side calls")
check(".playon-menu{" in css and ".playon-note{" in css, "styles for the list and the hint")
node = shutil.which("node")
if not node:
    check(False, "node is on PATH")
else:
    a = js.index("function playOnRows(it, targets) {")
    b = js.index("async function playOnWatch(")
    prog = "\n".join([
        'const esc = (s) => String(s == null ? "" : s).replace(/[&<>"\']/g, c => "&#" + c.charCodeAt(0) + ";");',
        'const fmtDur = (s) => Math.floor(s / 60) + " min";',
        js[a:b],
        'const T = [{device: "tv-1", name: "Office <TV>", kind: "tv", online: true, playing: null},',
        '           {device: "tv-2", name: "Den", kind: "tv", online: true, playing: {item_id: 5, position_s: 1, paused: false}}];',
        'console.log(JSON.stringify({none: playOnRows({position: 0}, []), fresh: playOnRows({position: 0}, T), resume: playOnRows({position: 3600}, T)}));',
        "",
    ])
    r = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=30)
    check(r.returncode == 0, "the list renders under node" + ("" if r.returncode == 0 else ": " + r.stderr[-300:]))
    if r.returncode == 0:
        o = json.loads(r.stdout)
        check("Open MOXMUS on the TV first" in o["none"] and "data-playon" not in o["none"], "no TV: the hint, nothing to click")
        check(o["fresh"].count("data-playon=") == 2 and 'data-start="0"' not in o["fresh"], "a title not started: one row per TV, from the start")
        check(o["resume"].count("data-playon=") == 4 and o["resume"].count('data-start="0"') == 2 and "resume from 60 min" in o["resume"],
              "a title part-watched: resume and from-the-start for each TV")
        check("<TV>" not in o["fresh"] and "Playing something now" in o["fresh"], "names are escaped; a TV that is busy says so")

shutil.rmtree(TMP, ignore_errors=True)
print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
