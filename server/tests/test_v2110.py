"""2.11.0: photo libraries -- scan (EXIF, clips, HEIC), albums, timeline, thumbnails without EXIF,
admin-only visibility with per-user sharing, hidden GPS, clips without location, a fallback copy on a second share.
Runs a real uvicorn on 127.0.0.1 against a small synthetic library (tests/make_photomedia.py).

    python3 tests/test_v2110.py
"""
import calendar
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v2110-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
from app import auth, db, version  # noqa: E402
sys.path.insert(0, str(HERE))
import make_photomedia  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


try:
    from PIL import Image
except Exception:
    Image = None
try:
    import pillow_heif  # noqa: F401
    HEIF = True
except Exception:
    HEIF = False


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


PORT = free_port()
BASE = "http://127.0.0.1:%d" % PORT


def req(path, tok, method="GET", body=None, headers=None, raw=False):
    h = {"Cookie": "%s=%s" % (auth.COOKIE, tok)}
    h.update(headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    r = urllib.request.Request(BASE + path, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(r, timeout=120) as resp:
            b = resp.read()
            return resp.status, (b if raw else (json.loads(b) if b and resp.headers.get("content-type", "").startswith("application/json") else b)), resp.headers
    except urllib.error.HTTPError as e:
        b = e.read()
        try:
            b = json.loads(b)
        except Exception:
            pass
        return e.code, b, e.headers


def tags_of(data):
    f = Path(TMP) / "probe.bin"
    f.write_bytes(data)
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_entries", "format_tags:stream=codec_name", str(f)],
                       capture_output=True, text=True)
    j = json.loads(r.stdout or "{}")
    return {k.lower(): v for k, v in ((j.get("format") or {}).get("tags") or {}).items()}, [s.get("codec_name") for s in j.get("streams", [])]


def main():
    check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 11, 1), "version 2.11.1 or later (%s)" % version.__version__)
    check(db.SCHEMA_VERSION == 17, "schema 17")
    lib_dir = Path(TMP) / "primary" / "Photos"
    make_photomedia.main(lib_dir)
    fb_dir = Path(TMP) / "fallback" / "Photos"
    shutil.copytree(lib_dir, fb_dir)
    db.migrate()
    admin = auth.create_user("admin2110", "AdminPass2110!", role="admin", must_change=False)
    viewer = auth.create_user("viewer2110", "ViewPass2110!", role="view", must_change=False)
    limited = auth.create_user("limited2110", "LimPass2110!", role="view", all_libraries=False, libraries=[], must_change=False)
    ta, tv, tl = auth.new_session(admin), auth.new_session(viewer), auth.new_session(limited)
    env = dict(os.environ)
    env["MS_DATA_DIR"] = TMP + "/data"
    log = open(Path(TMP) / "server.log", "w")
    srv = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(PORT), "--log-level", "warning"],
                           cwd=str(ROOT), env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(BASE + "/api/health", timeout=2)
                break
            except Exception:
                time.sleep(0.2)
        run(ta, tv, tl, lib_dir, fb_dir, limited)
    finally:
        srv.terminate()
        try:
            srv.wait(10)
        except Exception:
            srv.kill()
        log.close()
    if fails:
        print(open(Path(TMP) / "server.log").read()[-4000:])
    print("\n%d failed" % len(fails))
    sys.exit(1 if fails else 0)


def run(ta, tv, tl, lib_dir, fb_dir, limited_id):
    s, caps, _ = req("/api/photos/capabilities", ta)
    print("  capabilities:", caps)
    s, lib, _ = req("/api/libraries", ta, "POST", {"name": "Photos", "kind": "photos", "source": {"type": "local", "path": str(lib_dir)},
                                                  "fallback_path": str(fb_dir), "scan_interval_h": 0})
    check(s == 200 and lib.get("kind") == "photos", "admin adds a photos library (%s)" % s)
    lid = lib["id"]
    check(lib.get("fallback_path") == os.path.realpath(fb_dir), "fallback folder saved")
    s, bad, _ = req("/api/libraries", ta, "POST", {"name": "M", "kind": "movies", "source": {"type": "local", "path": str(lib_dir)}, "fallback_path": str(fb_dir)})
    check(s == 400, "fallback folder refused for a movies library (%s)" % s)
    for _ in range(300):
        s, libs, _ = req("/api/libraries", ta)
        L = [l for l in libs if l["id"] == lid][0]
        if (L.get("scan") or {}).get("state") in ("done", "error"):
            break
        time.sleep(0.2)
    check((L.get("scan") or {}).get("state") == "done", "scan finished (%s)" % (L.get("scan") or {}).get("summary"))
    rows = db.rows("SELECT i.id, i.title, i.kind, i.media_type, i.width, i.height, i.duration, p.taken_at, p.taken_src, p.album, p.make, p.model, p.orientation, p.lat, p.lon, p.is_heic FROM items i JOIN photo_meta p ON p.item_id=i.id WHERE i.library_id=?", (lid,))
    by = {r["title"]: r for r in rows}
    want = {"IMG_0001", "IMG_0002", "IMG_0003", "screenshot", "scan", "VID_0001", "MVI_0001"} | ({"IMG_1001"} if HEIF else set())
    check(set(by) >= want and not ({"skip", "Thumbs", "IMG_1001.AAE"} & set(by)), "scanned stills + clips, skipped .aae / Thumbs.db / dot folders (%s)" % sorted(by))
    check(db.row("SELECT COUNT(*) n FROM items WHERE library_id=?", (lid,))["n"] == len(rows), "every item has photo_meta")
    i1 = by["IMG_0001"]
    check(i1["kind"] == "photo" and i1["media_type"] == "image", "stills are kind photo / media_type image")
    check(i1["taken_at"] == calendar.timegm((2019, 7, 4, 9, 15, 0)) and i1["taken_src"] == "exif", "EXIF date taken as wall clock")
    check(i1["lat"] is not None and abs(i1["lat"] - 40.5) < 0.01 and abs(i1["lon"] + 111.9) < 0.01, "GPS read into photo_meta (%s, %s)" % (i1["lat"], i1["lon"]))
    check(i1["album"] == "2019 Trip/Day 1" and i1["make"] == "TestCam", "album = folder, camera read")
    i2 = by["IMG_0002"]
    check((i2["width"], i2["height"]) == (800, 1200) and i2["orientation"] == 6, "rotated photo stored upright (%sx%s)" % (i2["width"], i2["height"]))
    check(by["scan"]["taken_src"] == "mtime" and by["scan"]["taken_at"] == calendar.timegm(time.localtime(1104537600)), "no EXIF: file time")
    v = by["VID_0001"]
    check(v["kind"] == "clip" and v["media_type"] == "video" and (v["duration"] or 0) > 2, "clip probed (%s s)" % v["duration"])
    check(v["taken_src"] == "video" and v["lat"] is not None, "clip creation time and location read")
    if HEIF:
        h = by["IMG_1001"]
        check(h["is_heic"] == 1 and h["taken_src"] == "exif" and h["width"] == 1008, "HEIC read (EXIF + size)")

    # ---- visibility: admin-only by default
    s, libs, _ = req("/api/libraries", tv)
    check(lid not in [l["id"] for l in libs], "viewer with All libraries does not see the photo library")
    for p in ("/api/photos/%d/items" % lid, "/api/photos/%d/albums" % lid, "/api/photos/%d/timeline" % lid,
              "/api/photos/item/%d" % i1["id"], "/api/photos/item/%d/thumb" % i1["id"], "/api/photos/item/%d/clip" % v["id"]):
        check(req(p, tv)[0] == 404, "viewer gets 404 for %s" % p.split("/api/photos/")[1])
    check(req("/api/photos/%d/access" % lid, tv)[0] == 403, "viewer cannot read the share list")
    # Grant and revoke through the Users API (same picker as movies and music), with All libraries still on
    s, users, _ = req("/api/users", ta)
    vid = [u["id"] for u in users if u["username"] == "viewer2110"][0]
    s, _, _ = req("/api/users/%d" % vid, ta, "PUT", {"all_libraries": True, "libraries": [lid]})
    s, users, _ = req("/api/users", ta)
    vrow = [u for u in users if u["id"] == vid][0]
    check(s == 200 and vrow.get("all_libraries") and lid in (vrow.get("libraries") or []),
          "Users API keeps All libraries and lists the photo share")
    s, libs, _ = req("/api/libraries", tv)
    check(lid in [l["id"] for l in libs], "viewer sees the photo library after a Users API share")
    req("/api/users/%d" % vid, ta, "PUT", {"all_libraries": True, "libraries": []})
    s, libs, _ = req("/api/libraries", tv)
    check(lid not in [l["id"] for l in libs], "clearing the photo share hides it again, All libraries still excludes it")
    # generic item endpoints never serve photos
    for p in ("/api/items/%d" % i1["id"], "/api/items/%d/file" % v["id"]):
        check(req(p, ta)[0] == 404, "generic %s is 404 for photo items (admin too)" % p)

    # ---- admin browsing
    s, al, _ = req("/api/photos/%d/albums" % lid, ta)
    check(s == 200 and [a["name"] for a in al["albums"]] == ["2019 Trip", "Old Camera", "Phone"], "top albums (%s)" % [a["name"] for a in al.get("albums", [])])
    trip = [a for a in al["albums"] if a["name"] == "2019 Trip"][0]
    check(trip["count"] == 4 and trip["clips"] == 1 and trip["cover_thumb"], "album counts include sub-folders")
    s, al2, _ = req("/api/photos/%d/albums?parent=%s" % (lid, urllib.request.quote("2019 Trip")), ta)
    check([a["name"] for a in al2["albums"]] == ["Day 1", "Day 2"] and al2["here"] == 0, "sub-albums")
    s, it, _ = req("/api/photos/%d/items?album=%s" % (lid, urllib.request.quote("2019 Trip/Day 1")), ta)
    check(it["total"] == 3 and [x["title"] for x in it["items"]] == ["IMG_0001", "IMG_0002", "VID_0001"], "album items in date order")
    s, itr, _ = req("/api/photos/%d/items?album=%s&recursive=1" % (lid, urllib.request.quote("2019 Trip")), ta)
    check(itr["total"] == 4, "recursive album items")
    s, tl_, _ = req("/api/photos/%d/timeline" % lid, ta)
    jul = [m for m in tl_["months"] if m["month"] == "2019-07"]
    check(jul and jul[0]["count"] == 4 and jul[0]["clips"] == 1, "timeline month 2019-07")
    check(tl_["months"][0]["month"] >= tl_["months"][-1]["month"], "timeline newest first")
    s, mon, _ = req("/api/photos/%d/items?month=2019-07" % lid, ta)
    check(mon["total"] == 4, "month filter")
    s, d, _ = req("/api/photos/item/%d" % i1["id"], ta)
    check(d.get("has_location") is True and "original" in d and d.get("camera") == "TestCam T1", "admin detail: has_location flag, original link, camera")

    # ---- GPS never in any response
    blobs = []
    for t in (ta,):
        for p in ("/api/photos/%d/items" % lid, "/api/photos/%d/albums" % lid, "/api/photos/%d/timeline" % lid,
                  "/api/photos/item/%d" % i1["id"], "/api/photos/item/%d" % v["id"], "/api/libraries"):
            blobs.append(json.dumps(req(p, t)[1]))
    joined = "\n".join(blobs)
    check('"lat"' not in joined and '"lon"' not in joined and "40.5" not in joined and "111.9" not in joined, "no API response carries coordinates")

    # ---- images: upright, no EXIF, sizes
    s, b, h = req("/api/photos/item/%d/thumb" % i2["id"], ta, raw=True)
    check(s == 200 and h.get("content-type") == "image/jpeg", "thumbnail served")
    if Image:
        im = Image.open(io.BytesIO(b))
        check(im.height > im.width and max(im.size) <= 480, "thumbnail turned upright (%s)" % (im.size,))
        check(not dict(im.getexif()), "thumbnail has no EXIF")
        s, b, _ = req("/api/photos/item/%d/preview" % i1["id"], ta, raw=True)
        im = Image.open(io.BytesIO(b))
        check(s == 200 and not dict(im.getexif()) and max(im.size) == 1200, "preview: no EXIF / GPS, never upscaled (%s)" % (im.size,))
        s, b, _ = req("/api/photos/item/%d/tv" % i1["id"], ta, raw=True)
        check(s == 200 and not dict(Image.open(io.BytesIO(b)).getexif()), "TV image without EXIF")
    s, b, _ = req("/api/photos/item/%d/thumb" % v["id"], ta, raw=True)
    check(s == 200 and b[:2] == b"\xff\xd8", "clip poster frame")
    if HEIF:
        s, b, _ = req("/api/photos/item/%d/preview" % by["IMG_1001"]["id"], ta, raw=True)
        check(s == 200 and b[:2] == b"\xff\xd8", "HEIC decoded to a JPEG preview")
    s, b, _ = req("/api/photos/item/%d/original" % i1["id"], ta, raw=True)
    check(s == 200 and b == (lib_dir / "2019 Trip/Day 1/IMG_0001.jpg").read_bytes(), "admin original is the file as-is")

    # ---- share with the viewer
    s, acc, _ = req("/api/photos/%d/access" % lid, ta)
    check(s == 200 and any(u["username"] == "viewer2110" and not u["granted"] for u in acc["users"]), "share list: viewer not shared")
    s, acc, _ = req("/api/photos/%d/access" % lid, ta, "PUT", {"user_ids": [u["id"] for u in acc["users"] if u["username"] == "viewer2110"]})
    check(s == 200 and any(u["username"] == "viewer2110" and u["granted"] for u in acc["users"]), "admin shares the library with the viewer")
    s, libs, _ = req("/api/libraries", tv)
    check(lid in [l["id"] for l in libs], "viewer now sees the photo library")
    check(req("/api/photos/%d/items" % lid, tl)[0] == 404, "the other viewer still does not")
    s, d, _ = req("/api/photos/item/%d" % i1["id"], tv)
    check(s == 200 and "has_location" not in d and "original" not in d and "path" not in d, "viewer detail: no location flag, no path, no original")
    check(req("/api/photos/item/%d/original" % i1["id"], tv)[0] == 403, "viewer cannot download the original")
    blob = json.dumps(req("/api/photos/%d/items" % lid, tv)[1])
    check("has_location" not in blob and '"lat"' not in blob, "viewer lists carry nothing about location")
    s, b, h = req("/api/photos/item/%d/clip" % v["id"], tv, raw=True)
    tg, codecs = tags_of(b)
    check(s == 200 and h.get("content-type") == "video/mp4" and not any("location" in k for k in tg) and "creation_time" not in tg,
          "viewer clip: MP4 with no location / creation tags (%s)" % sorted(tg))
    s, b, h = req("/api/photos/item/%d/clip" % v["id"], tv, raw=True, headers={"Range": "bytes=0-99"})
    check(s == 206 and len(b) == 100, "clip supports Range (seeking)")
    s, b, _ = req("/api/photos/item/%d/clip" % by["MVI_0001"]["id"], tv, raw=True)
    tg, codecs = tags_of(b)
    check(s == 200 and "h264" in codecs, "AVI clip converted to H.264 (%s)" % codecs)
    s, b, _ = req("/api/photos/item/%d/clip" % v["id"], ta, raw=True)
    tg, _ = tags_of(b)
    check(s == 200 and any("location" in k for k in tg), "admin clip is the original (keeps its tags)")
    req("/api/photos/%d/access" % lid, ta, "PUT", {"user_ids": []})
    check(req("/api/photos/%d/items" % lid, tv)[0] == 404, "unsharing hides it again at once")

    # ---- fallback copy (main folder offline -> fallback copy)
    src = lib_dir / "2019 Trip/Day 2/IMG_0003.JPG"
    moved = src.with_name("moved.bak")
    src.rename(moved)
    try:
        s, b, _ = req("/api/photos/item/%d/preview" % by["IMG_0003"]["id"], ta, raw=True)
        check(s == 200 and b[:2] == b"\xff\xd8", "missing main copy: preview made from the fallback copy")
    finally:
        moved.rename(src)

    # ---- not in search or home rows; rescan is stable
    s, sr, _ = req("/api/search?q=IMG", ta)
    check(s == 200 and not sr.get("items") and not sr.get("tracks"), "photos are not in search")
    n0 = db.row("SELECT COUNT(*) n FROM photo_meta")["n"]
    req("/api/libraries/%d/scan" % lid, ta, "POST", {})
    time.sleep(1.5)
    for _ in range(100):
        L = [l for l in req("/api/libraries", ta)[1] if l["id"] == lid][0]
        if (L.get("scan") or {}).get("state") == "done":
            break
        time.sleep(0.2)
    check(db.row("SELECT COUNT(*) n FROM photo_meta")["n"] == n0 and db.row("SELECT COUNT(*) n FROM items WHERE library_id=?", (lid,))["n"] == n0,
          "rescan keeps one row per photo")
    s, _, _ = req("/api/libraries/%d" % lid, ta, "DELETE")
    check(s == 200 and db.row("SELECT COUNT(*) n FROM photo_meta")["n"] == 0 and db.row("SELECT COUNT(*) n FROM photo_access")["n"] == 0,
          "deleting the library removes photo_meta and shares")
    check(lib_dir.exists() and (lib_dir / "2019 Trip/Day 1/IMG_0001.jpg").exists(), "library folder untouched")


if __name__ == "__main__":
    main()
