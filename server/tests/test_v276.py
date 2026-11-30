"""2.7.6: what the Movinite Settings phone app needs. Hand-off sign-in, long-lived revocable device token, the combined
dashboard, self-hosted alerts (register / poll / SSE), and the guard now applying to Bearer tokens.

    PYTHONPATH=<site with fastapi/uvicorn/requests> python3 tests/test_v276.py

Made-up logins only. The server runs in this process on 127.0.0.1 (no ffmpeg, no outside network).
"""
import json
import os
import socket
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v276-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
import requests  # noqa: E402
import uvicorn  # noqa: E402
from app import auth, config, db, handoff, push, server, settings, useractivity  # noqa: E402
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


check(tuple(int(x) for x in __version__.split(".")) >= (2, 7, 6), "version is 2.7.6 or later (%s)" % __version__)
db.migrate()
now = int(time.time())
auth.create_user("admin", "TestPass14!", is_admin=True)
auth.create_user("viewer", "TestView14!", is_admin=False)
with db.tx() as c:
    for name in ("Movies", "Secret"):
        c.execute("INSERT INTO libraries(name, kind, path, scan_interval_h, created_at) VALUES(?,?,?,?,?)", (name, "movies", TMP, 0, now))
    lib1, lib2 = [r["id"] for r in db.rows("SELECT id FROM libraries ORDER BY id")]
    for lid, t in ((lib1, "Open"), (lib2, "Hidden")):
        c.execute("INSERT INTO items(library_id, path, media_type, kind, title, sort_title, year, duration, added_at, probed) "
                  "VALUES(?,?, 'video','movie',?,?,?,8,?,0)", (lid, "/x/%s.mp4" % t, t, t, 2000, now))
auth.create_user("limited", "TestLimit14!", is_admin=False, all_libraries=False, libraries=[lib1])


def _port():
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0))
        return k.getsockname()[1]


PORT = _port()
BASE = "http://127.0.0.1:%d" % PORT
threading.Thread(target=lambda: uvicorn.run(server.app, host="127.0.0.1", port=PORT, log_level="warning"), daemon=True).start()
for _ in range(100):
    try:
        requests.get(BASE + "/api/health", timeout=0.3)
        break
    except Exception:
        time.sleep(0.1)


def login(u, p):
    r = requests.post(BASE + "/api/login", json={"username": u, "password": p})
    assert r.status_code == 200, r.text
    return r.json()["token"]


def H(tok):
    return {"Authorization": "Bearer " + tok}


admin, viewer, limited = login("admin", "TestPass14!"), login("viewer", "TestView14!"), login("limited", "TestLimit14!")
DEV = "settings-phone-0001"

print("hand-off: start")
check(requests.post(BASE + "/api/handoff/start", json={"device_id": DEV}).status_code == 401, "start needs a signed-in session")
check(requests.post(BASE + "/api/handoff/start", json={"device_id": DEV}, headers=H(viewer)).status_code == 403, "start is admin only (403 for a viewer)")
check(requests.post(BASE + "/api/handoff/start", json={"device_id": "x"}, headers=H(admin)).status_code == 400, "start rejects a short device_id")
r = requests.post(BASE + "/api/handoff/start", json={"device_id": DEV}, headers=H(admin))
j = r.json()
check(r.status_code == 200 and j["expires_in"] == 120 and len(j["code"]) == 12 and r.headers.get("cache-control") == "no-store", "start -> {code, expires_in: 120}, not cached (%s)" % j)
code = j["code"]

print("hand-off: redeem rejects")
check(requests.post(BASE + "/api/handoff/redeem", json={"code": code, "device_id": "another-phone-9999", "device_name": "X"}).status_code == 400,
      "a code redeemed from a different device_id is refused")
check(requests.post(BASE + "/api/handoff/redeem", json={"code": code, "device_id": DEV, "device_name": "X"}).status_code == 400,
      "...and that attempt burned the code")
code = requests.post(BASE + "/api/handoff/start", json={"device_id": DEV}, headers=H(admin)).json()["code"]
with handoff._lock:
    for e in handoff._codes.values():
        e["exp"] = time.time() - 1
check(requests.post(BASE + "/api/handoff/redeem", json={"code": code, "device_id": DEV, "device_name": "X"}).status_code == 400, "an expired code is refused")
check(requests.post(BASE + "/api/handoff/redeem", json={"code": "", "device_id": DEV}).status_code == 400, "an empty code is refused")
check(requests.post(BASE + "/api/handoff/redeem", json={}).status_code == 400, "an empty body is refused")
# a code whose user was demoted before it was used
code = requests.post(BASE + "/api/handoff/start", json={"device_id": DEV}, headers=H(admin)).json()["code"]
with handoff._lock:
    for e in handoff._codes.values():
        e["user_id"] = db.row("SELECT id FROM users WHERE username='viewer'")["id"]
check(requests.post(BASE + "/api/handoff/redeem", json={"code": code, "device_id": DEV, "device_name": "X"}).status_code == 403, "a code for a non-admin is 403")

print("hand-off: redeem works")
code = requests.post(BASE + "/api/handoff/start", json={"device_id": DEV}, headers=H(admin)).json()["code"]
r = requests.post(BASE + "/api/handoff/redeem", json={"code": code.lower(), "device_id": DEV, "device_name": "Galaxy S24 Ultra"})
j = r.json()
check(r.status_code == 200 and j.get("token") and j["user"]["username"] == "admin" and j["user"]["is_admin"] is True, "redeem -> token + user (%s)" % sorted(j))
check(j.get("server_version") == __version__ and j.get("server_name"), "redeem returns server_name and server_version")
check(requests.post(BASE + "/api/handoff/redeem", json={"code": code, "device_id": DEV, "device_name": "X"}).status_code == 400, "a used code cannot be used again")
dtok = j["token"]
me = requests.get(BASE + "/api/me", headers=H(dtok))
check(me.status_code == 200 and me.json()["is_admin"], "the device token works as Authorization: Bearer on /api/me")
check(requests.get(BASE + "/api/me", headers={"X-Movinite-Session": dtok}).status_code == 200, "...and as X-Movinite-Session")
sess = requests.get(BASE + "/api/me/sessions", headers=H(dtok)).json()
sess = sess if isinstance(sess, list) else sess.get("sessions", [])
mine = [s for s in sess if s["device"].startswith("Movinite Settings")]
check(len(mine) == 1 and mine[0]["device"] == "Movinite Settings \u00b7 Galaxy S24 Ultra" and mine[0].get("kind") == "settings_app" and mine[0].get("current"),
      "it is listed under the user's devices as 'Movinite Settings . Galaxy S24 Ultra' (%s)" % mine)
exp = db.row("SELECT expires_at e FROM sessions WHERE device LIKE 'Movinite Settings%'")["e"]
check(abs(exp - (time.time() + config.DEVICE_TOKEN_DAYS * 86400)) < 120 and config.DEVICE_TOKEN_DAYS == 180, "the token lasts 180 days (not 30)")
db.row  # noqa
with db.tx() as c:
    c.execute("UPDATE sessions SET expires_at=?, last_seen=? WHERE device LIKE 'Movinite Settings%'", (int(time.time()) + 10 * 86400, 0))
auth._cache.clear() if hasattr(auth, "_cache") else None
requests.get(BASE + "/api/me", headers=H(dtok))
exp2 = db.row("SELECT expires_at e FROM sessions WHERE device LIKE 'Movinite Settings%'")["e"]
check(exp2 > time.time() + 170 * 86400, "using it slides the expiry forward by 180 days")
check(requests.post(BASE + "/api/handoff/start", json={"device_id": "second-device-0002"}, headers=H(dtok)).status_code == 200, "a device token can itself start a hand-off")

print("dashboard")
check(requests.get(BASE + "/api/settings/dashboard").status_code == 401, "dashboard needs a sign-in")
check(requests.get(BASE + "/api/settings/dashboard", headers=H(viewer)).status_code == 403, "dashboard is admin only")
with db.tx() as c:
    c.execute("INSERT INTO invites(token_hash, email, role, created_at, expires_at) VALUES('h1','new@example.com','view',?,?)", (now, now + 86400))
    c.execute("INSERT INTO invites(token_hash, email, role, created_at, expires_at, revoked_at) VALUES('h2','old@example.com','view',?,?,?)", (now, now + 86400, now))
    c.execute("INSERT INTO share_codes(code_hash, libraries, perms, created_at, expires_at) VALUES('c1','[1]','stream',?,?)", (now, now + 86400))
    c.execute("INSERT INTO peers(server_id, name, url, pubkey, direction, status, created_at, remote_state) VALUES('AAAABBBBCCCCDDDD','Harbor','http://192.0.2.10:8000','k','both','active',?, 'unreachable')", (now,))
r = requests.get(BASE + "/api/settings/dashboard", headers=H(dtok))
d = r.json()
check(r.status_code == 200 and set(d) >= {"server", "now_playing", "libraries", "recent_activity", "pending", "peers", "problems", "push", "generated_at"},
      "dashboard has every section (%s)" % sorted(d))
s = d["server"]
check(s["version"] == __version__ and s["uptime_s"] >= 0 and "cpu_percent" in s and s["disks"] and s["data_disk_free_gb"] >= 0 and "hw_mode" in s["transcode"], "server: version, uptime, cpu, disks, transcode hardware")
check(d["libraries"]["count"] == 2 and d["libraries"]["items"] == 2 and {l["name"] for l in d["libraries"]["list"]} == {"Movies", "Secret"}, "library counts")
check(d["pending"]["invites"] == 1 and d["pending"]["share_codes"] == 1, "pending: 1 invite (the revoked one is not counted), 1 share code")
check(len(d["peers"]) == 1 and d["peers"][0]["name"] == "Harbor" and d["peers"][0]["ok"] is False and d["peers"][0]["state"] == "unreachable" and "url" not in d["peers"][0], "peers: status without the address")
check(isinstance(d["now_playing"], list) and isinstance(d["recent_activity"], list), "now playing and recent activity are lists")
check(json.dumps(d).find("pw_hash") < 0 and json.dumps(d).find(dtok) < 0, "no secrets in the dashboard")

print("alerts: register")
check(requests.post(BASE + "/api/push/register", json={"device_id": DEV, "kinds": []}).status_code == 401, "register needs a sign-in")
check(requests.post(BASE + "/api/push/register", json={"device_id": DEV}, headers=H(viewer)).status_code == 403, "register is admin only")
check(requests.post(BASE + "/api/push/register", json={"device_id": "no"}, headers=H(dtok)).status_code == 400, "bad device_id")
check(requests.post(BASE + "/api/push/register", json={"device_id": DEV, "kinds": ["nope"]}, headers=H(dtok)).status_code == 400, "unknown kind")
check(requests.post(BASE + "/api/push/register", json={"device_id": DEV, "kinds": ["x"], "transport": "unifiedpush", "endpoint": "ftp://x"}, headers=H(dtok)).status_code == 400, "bad kind first")
check(requests.post(BASE + "/api/push/register", json={"device_id": DEV, "kinds": [], "transport": "unifiedpush", "endpoint": "ftp://x"}, headers=H(dtok)).status_code == 400, "a UnifiedPush endpoint must be https")
r = requests.post(BASE + "/api/push/register", json={"device_id": DEV, "kinds": ["peer_down", "disk_low", "playback_problem", "transcode_failed", "user_signup", "share_request"], "name": "S24"}, headers=H(dtok))
check(r.status_code == 200 and r.json()["device_id"] == DEV and "peer_down" in r.json()["kinds"], "register ok (%s)" % r.text[:120])
check("sid" not in requests.get(BASE + "/api/push/devices", headers=H(dtok)).json()["devices"][0], "the device list does not expose the session id")

print("alerts: events")
r = requests.get(BASE + "/api/push/events", headers=H(dtok)).json()
base_cur = r["cursor"]
check(r["events"] == [] and isinstance(base_cur, int), "no `since`: no events, the newest cursor (start from now)")
check(requests.get(BASE + "/api/push/events?since=0", headers=H(viewer)).status_code == 403, "events are admin only")
a = push.emit("disk_low", "Low disk space", "3.1 GB free", {"free_gb": 3.1}, key="t")
b = push.emit("peer_down", "Harbor can't be reached", "", {"peer_id": 1}, key="zz")
check(push.emit("peer_down", "Harbor can't be reached", "", {"peer_id": 1}, key="zz") is None, "the same condition is not alerted twice in a row")
check(push.emit("not_a_kind", "x") is None, "an unknown kind is ignored")
r = requests.get(BASE + "/api/push/events?since=%d&device_id=%s" % (base_cur, DEV), headers=H(dtok)).json()
check([e["kind"] for e in r["events"]] == ["disk_low", "peer_down"] and r["cursor"] == b["id"] and r["events"][0]["severity"] == "critical", "events since the cursor, oldest first")
check(r["events"][0]["id"] < r["events"][1]["id"] and r["more"] is False, "ids rise")
r = requests.get(BASE + "/api/push/events?since=%d&kinds=peer_down" % base_cur, headers=H(dtok)).json()
check([e["kind"] for e in r["events"]] == ["peer_down"], "a kinds filter works")
r = requests.get(BASE + "/api/push/events?since=%d&limit=1" % base_cur, headers=H(dtok)).json()
check(len(r["events"]) == 1 and r["more"] is True and r["cursor"] == r["events"][0]["id"], "limit pages with a cursor that does not skip")
check(requests.get(BASE + "/api/push/events?since=%d" % b["id"], headers=H(dtok)).json()["events"] == [], "nothing new -> empty")
push._loaded[0] = False
check(push.latest_cursor() == b["id"] and len(push.since(0)[0]) >= 2, "events and the cursor survive a restart (stored in data/)")
check(oct(os.stat(str(config.DATA_DIR / "push-devices.json")).st_mode & 0o777) == "0o600", "the device list file is private (0600)")

print("alerts: producers")
cur = push.latest_cursor()
useractivity.record("invite_accepted", user={"id": 9, "username": "newbie"}, detail={"email": "n@example.com", "role": "view"})
useractivity.record("share_pair", actor="Harbor", detail={"event": "connected", "peer": "Harbor"})
from app import fed, playstats  # noqa: E402
pid = db.row("SELECT id FROM peers")["id"]
fed._note_remote_state(pid, "unreachable", "timeout")
n_after_one = len(push.since(cur)[0])
fed._note_remote_state(pid, "unreachable", "timeout")
kinds = [e["kind"] for e in push.since(cur)[0]]
check("user_signup" in kinds and "share_request" in kinds, "invite accepted -> user_signup; incoming pairing -> share_request (%s)" % kinds)
check(kinds.count("peer_down") == 1 and n_after_one == 2, "one missed check is a blip; the second in a row alerts once")
playstats._last.clear() if hasattr(playstats, "_last") else None
ok = playstats.record({"id": 5, "username": "viewer"}, {"item": 7, "title": "Open", "stalls": 6, "stall_s": 14, "play_s": 90, "mode": "hls"})
check(ok and push.since(cur)[0][-1]["kind"] == "playback_problem" and "Open" in push.since(cur)[0][-1]["body"], "a bad playback report -> playback_problem")
import shutil  # noqa: E402
real = shutil.disk_usage
shutil.disk_usage = lambda p: shutil._ntuple_diskusage(100 * 10 ** 9, 98 * 10 ** 9, 2 * 10 ** 9)
try:
    push._dedupe.clear()
    push.check_disk()
    push.check_disk()
finally:
    shutil.disk_usage = real
check([e["kind"] for e in push.since(cur)[0]].count("disk_low") == 1, "disk below 5 GB / 5% -> one disk_low")
check(all("path" not in e["data"] and "token" not in json.dumps(e) for e in push.since(0)[0]), "event data carries no paths or tokens")

print("alerts: stream (SSE)")
r = requests.get(BASE + "/api/push/stream?since=%d" % cur, headers=H(dtok), stream=True, timeout=15)
check(r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream"), "stream is text/event-stream")
got = []
it = r.iter_lines(decode_unicode=True)
t0 = time.time()
for line in it:
    got.append(line)
    if line.startswith("data:") and sum(1 for g in got if g.startswith("data:")) >= 4:
        break
    if time.time() - t0 > 10:
        break
check(any(g.startswith("event: alert") for g in got) and any(g.startswith("id: ") for g in got), "past events replay from the cursor (%d lines)" % len(got))
threading.Timer(0.5, lambda: push.emit("update_available", "Movinite 9.9.9 is available", "", {"version": "9.9.9"}, key="9.9.9")).start()
live = None
t0 = time.time()
for line in it:
    if line.startswith("data:") and "9.9.9" in line:
        live = json.loads(line[5:])
        break
    if time.time() - t0 > 10:
        break
check(live and live["kind"] == "update_available", "a new alert arrives on the open stream")
old = push.MAX_SSE
push.MAX_SSE = push._sse_open[0]
r2 = requests.get(BASE + "/api/push/stream", headers=H(dtok), stream=True, timeout=5)
check(r2.status_code == 429, "too many open streams -> 429")
push.MAX_SSE = old
r.close()
check(requests.get(BASE + "/api/push/stream", headers=H(viewer)).status_code == 403, "stream is admin only")

print("alerts: unregister")
check(requests.delete(BASE + "/api/push/register?device_id=" + DEV, headers=H(dtok)).status_code == 200, "unregister")
check(requests.delete(BASE + "/api/push/register", json={"device_id": DEV}, headers=H(dtok)).status_code == 404, "unregister again -> 404")

print("revoking the device")
sid = [s for s in requests.get(BASE + "/api/me/sessions", headers=H(admin)).json() if s["device"].startswith("Movinite Settings")][0]["id"]
requests.post(BASE + "/api/push/register", json={"device_id": DEV, "kinds": ["disk_low"]}, headers=H(dtok))
check(requests.delete(BASE + "/api/me/sessions/" + sid, headers=H(admin)).status_code == 200, "the admin revokes it from the player app's devices list")
check(requests.get(BASE + "/api/me", headers=H(dtok)).status_code == 401 and requests.get(BASE + "/api/settings/dashboard", headers=H(dtok)).status_code == 401, "the token stops working at once")
requests.post(BASE + "/api/push/register", json={"device_id": "other-phone-00001", "kinds": []}, headers=H(admin))
check(DEV not in [d["device_id"] for d in push.list_devices(None)], "its alert registration is dropped with it")

print("guard: a Bearer token gets the same per-library rule as a cookie")
for how, hdr in (("cookie", {"Cookie": "ms_session=" + limited}), ("Bearer", H(limited)), ("X-Movinite-Session", {"X-Movinite-Session": limited})):
    a = requests.get(BASE + "/api/libraries/%d/items" % lib2, headers=hdr)
    b = requests.get(BASE + "/api/libraries/%d/items" % lib1, headers=hdr)
    check(a.status_code == 404 and b.status_code == 200, "restricted user, %s: other library 404, own library 200 (%d/%d)" % (how, a.status_code, b.status_code))
    libs = requests.get(BASE + "/api/libraries", headers=hdr).json()
    check([l["name"] for l in libs if l.get("name")] == ["Movies"], "restricted user, %s: /api/libraries lists only theirs" % how)
check(requests.get(BASE + "/api/libraries/%d/items" % lib2, headers=H(admin)).status_code == 200, "an admin Bearer is not restricted")

print("every settings endpoint answers a Bearer token exactly as it answers the cookie")
dev2 = requests.post(BASE + "/api/handoff/redeem", json={"code": requests.post(BASE + "/api/handoff/start", json={"device_id": DEV}, headers=H(admin)).json()["code"],
                                                          "device_id": DEV, "device_name": "Audit"}).json()["token"]
skip = ("/api/push/stream", "/api/fed/", "/api/pair/poll", "/api/logout")
paths = sorted({r.path for r in server.app.routes if "GET" in (getattr(r, "methods", None) or ()) and r.path.startswith("/api/")
                and "{" not in r.path and not r.path.startswith(skip)})
bad = []
for pth in paths:
    codes = [requests.get(BASE + pth, headers=h, timeout=20).status_code
             for h in ({"Cookie": "ms_session=" + dev2}, H(dev2), {"X-Movinite-Session": dev2})]
    if len(set(codes)) != 1:
        bad.append((pth, codes))
check(len(paths) >= 40 and not bad, "%d GET routes: cookie, Bearer and X-Movinite-Session give the same status (%s)" % (len(paths), bad))
check(all(requests.get(BASE + x, headers=H(dev2)).status_code == 200 for x in ("/api/settings", "/api/users", "/api/invites", "/api/sharing", "/api/system", "/api/system/status",
      "/api/admin/activity/now", "/api/playback/reports", "/api/settings/email", "/api/settings/network", "/api/settings/offline", "/api/libraries", "/api/scan-status", "/api/activity")),
      "the admin pages the app needs return 200 with the device token")

print("rate limit")
auth._fails.clear()
codes = 0
for i in range(12):
    r = requests.post(BASE + "/api/handoff/redeem", json={"code": "WRONGCODE%02d" % i, "device_id": DEV, "device_name": "X"})
    codes = r.status_code
    if codes == 429:
        break
check(codes == 429 and i == 10, "after 10 wrong codes from one address the next try is 429 (stopped at try %d)" % (i + 1))

print()
if fails:
    print("FAILED: %d" % len(fails), flush=True)
    for f in fails:
        print(" -", f)
    sys.exit(1)
print("all v2.7.6 checks passed", flush=True)
os._exit(0)
