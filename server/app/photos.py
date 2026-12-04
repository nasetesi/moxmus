"""2.11: photo libraries (kind 'photos').

Stills (JPEG / PNG / HEIC / WebP / GIF / BMP) and the short clips that sit next to them in the same folders.
Folders are the albums; EXIF DateTimeOriginal (or the clip's creation time, or the file time) drives the
timeline. Thumbnails and previews are made on first view, turned upright, and saved without EXIF, so they
never carry a location. Originals (which may) are admin-only.

Location: GPS read from EXIF / the clip's location tag goes into photo_meta.lat/lon and is never sent by any
API (admins only get has_location). See PHOTOS-PLAN.md.

Times: taken_at is "wall-clock seconds" -- calendar.timegm() of the local date and time the photo was taken,
with no zone. Clients format it as UTC to get back what the camera showed.
"""
import calendar
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

from . import config, db, media

log = logging.getLogger("media-server.photos")

STILL_EXT = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".gif", ".bmp"}
HEIC_EXT = {".heic", ".heif"}
CLIP_EXT = set(media.VIDEO_EXT)
PHOTO_LIB_EXT = STILL_EXT | CLIP_EXT
THUMB_PX = 480
PREVIEW_PX = 2048
TV_PX = 1920
CLIP_CACHE_MAX = 5 * 1024 ** 3          # remuxed / converted clips kept for seeking (LRU by access time)
BROWSER_CLIP_V = {"h264", "hevc"}
BROWSER_CLIP_A = {"aac", "mp3", None, ""}

_gen = threading.BoundedSemaphore(3)    # at most 3 image / clip jobs at a time (a NAS share can be a slow link)
_locks = {}
_locks_guard = threading.Lock()

_pil = None
_heif = None


def pil():
    """PIL.Image (with HEIC registered when pillow-heif is there) or None."""
    global _pil, _heif
    if _pil is None:
        try:
            from PIL import Image, ImageOps  # noqa: F401
            _pil = Image
            try:
                import pillow_heif
                pillow_heif.register_heif_opener()
                _heif = True
            except Exception:
                _heif = False
        except Exception:
            _pil = False
    return _pil or None


def heic_supported():
    pil()
    return bool(_heif)


def capabilities():
    return {"pillow": bool(pil()), "heic": heic_supported(), "ffmpeg": bool(shutil.which(config.FFMPEG) or os.path.exists(config.FFMPEG))}


def cache_dir():
    d = config.THUMB_DIR / "photos"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------- reading metadata
def _wall(dt):
    return calendar.timegm(dt.timetuple())


def parse_exif_date(s):
    if not s:
        return None
    s = str(s).strip().replace("\x00", "")
    for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
        try:
            dt = datetime.strptime(s[:19] if "S" in fmt else s[:16], fmt)
        except ValueError:
            continue
        if 1900 < dt.year < 2100:
            return _wall(dt)
    return None


def _ratio(v):
    try:
        return float(v[0]) / float(v[1]) if isinstance(v, tuple) else float(v)
    except (TypeError, ValueError, ZeroDivisionError):
        return None


def _gps(gps):
    """EXIF GPS IFD -> (lat, lon) or (None, None)."""
    try:
        lat, lat_ref, lon, lon_ref = gps.get(2), gps.get(1), gps.get(4), gps.get(3)
        if not lat or not lon:
            return None, None

        def dms(v):
            d, m, s = (_ratio(x) for x in v)
            return d + m / 60.0 + s / 3600.0
        a, b = dms(lat), dms(lon)
        if str(lat_ref).upper().startswith("S"):
            a = -a
        if str(lon_ref).upper().startswith("W"):
            b = -b
        if not (-90 <= a <= 90 and -180 <= b <= 180) or (a == 0 and b == 0):
            return None, None
        return round(a, 6), round(b, 6)
    except Exception:
        return None, None


def read_still(path):
    """Dimensions (upright), EXIF date, camera, orientation and GPS of a still. {} when unreadable."""
    Image = pil()
    out = {}
    if not Image:
        return out
    try:
        with Image.open(path) as im:
            w, h = im.size
            ex = im.getexif()
            orient = int(ex.get(274) or 1) if ex else 1
            if orient in (5, 6, 7, 8):
                w, h = h, w
            out.update(width=w, height=h, orientation=orient)
            if ex:
                sub = {}
                try:
                    sub = ex.get_ifd(0x8769) or {}
                except Exception:
                    pass
                t = parse_exif_date(sub.get(36867) or sub.get(36868) or ex.get(306))
                if t:
                    out["taken_at"] = t
                mk, md = (ex.get(271) or "").strip("\x00 ") or None, (ex.get(272) or "").strip("\x00 ") or None
                out["make"], out["model"] = mk, md
                try:
                    lat, lon = _gps(ex.get_ifd(0x8825) or {})
                except Exception:
                    lat = lon = None
                out["lat"], out["lon"] = lat, lon
    except Exception as e:
        log.debug("cannot read %s: %s", path, e)
        return {}
    return out


ISO6709 = re.compile(r"^([+-]\d+(?:\.\d+)?)([+-]\d+(?:\.\d+)?)")


def parse_iso6709(s):
    m = ISO6709.match((s or "").strip())
    if not m:
        return None, None
    a, b = float(m.group(1)), float(m.group(2))
    if not (-90 <= a <= 90 and -180 <= b <= 180) or (a == 0 and b == 0):
        return None, None
    return round(a, 6), round(b, 6)


def clip_tags(path):
    """creation time (wall clock, server zone) and location from the container tags."""
    out = {}
    try:
        r = subprocess.run([config.FFPROBE, "-v", "error", "-print_format", "json", "-show_entries", "format_tags", str(path)],
                           capture_output=True, text=True, timeout=60)
        tags = {k.lower(): v for k, v in ((json.loads(r.stdout or "{}").get("format") or {}).get("tags") or {}).items()}
    except Exception:
        return out
    apple = tags.get("com.apple.quicktime.creationdate")     # local time with its own offset: keep the wall clock
    ct = apple or tags.get("creation_time")
    if ct:
        try:
            dt = datetime.fromisoformat(ct.replace("Z", "+00:00"))
            if dt.tzinfo is not None:
                dt = dt.replace(tzinfo=None) if apple else dt.astimezone()   # UTC creation_time -> the server's zone
            if 1971 < dt.year < 2100:
                out["taken_at"] = _wall(dt)
        except ValueError:
            pass
    loc = tags.get("com.apple.quicktime.location.iso6709") or tags.get("location") or tags.get("location-eng")
    if loc:
        out["lat"], out["lon"] = parse_iso6709(loc)
    return out


def mtime_wall(mtime):
    try:
        return calendar.timegm(time.localtime(mtime))
    except (OverflowError, ValueError, OSError):
        return None


def album_of(root, path):
    try:
        rel = Path(path).parent.relative_to(root)
    except ValueError:
        return ""
    s = rel.as_posix()
    return "" if s == "." else s


def build_item(lib, root, path, size, mtime):
    """Item row for one file in a photos library (plus '_photo' for photo_meta)."""
    ext = path.suffix.lower()
    meta = {"album": album_of(root, path), "is_heic": 1 if ext in HEIC_EXT else 0}
    info = {"title": path.stem, "sort_title": media.sort_key(path.stem), "size": size, "mtime": mtime,
            "container": ext.lstrip(".")}
    if ext in STILL_EXT:
        info.update(media_type="image", kind="photo")
        d = read_still(str(path))
        info["probed"] = 1 if d else (1 if ext in HEIC_EXT and not heic_supported() else -1)
        info["width"], info["height"] = d.get("width"), d.get("height")
        for k in ("taken_at", "make", "model", "orientation", "lat", "lon"):
            if d.get(k) is not None:
                meta[k] = d[k]
        meta["taken_src"] = "exif" if d.get("taken_at") else "mtime"
    else:
        info.update(media_type="video", kind="clip")
        probe = media.summarize_probe(media.ffprobe(str(path)))
        if probe:
            probe.pop("tags", None)
            probe.pop("has_cover", None)
            for k in ("duration", "vcodec", "acodec", "width", "height", "bitrate", "pix_fmt", "audio_streams", "rotation"):
                if k in probe:
                    info[k] = probe[k]
            if probe.get("rotation") in (90, 270, -90, -270) and info.get("width") and info.get("height"):
                info["width"], info["height"] = info["height"], info["width"]
        info["probed"] = 1 if probe else -1
        t = clip_tags(path)
        meta.update({k: v for k, v in t.items() if v is not None})
        meta["taken_src"] = "video" if t.get("taken_at") else "mtime"
    if not meta.get("taken_at"):
        meta["taken_at"] = mtime_wall(mtime)
    info["year"] = datetime.fromtimestamp(meta["taken_at"], timezone.utc).year if meta.get("taken_at") else None
    info["_photo"] = meta
    return info


PHOTO_COLS = ("taken_at", "taken_src", "album", "make", "model", "orientation", "lat", "lon", "is_heic")


def save_meta(c, item_id, meta):
    vals = [meta.get(k) for k in PHOTO_COLS]
    vals[-1] = int(meta.get("is_heic") or 0)
    c.execute("INSERT OR REPLACE INTO photo_meta(item_id,%s) VALUES(?,%s)" % (",".join(PHOTO_COLS), ",".join("?" * len(PHOTO_COLS))),
              [item_id] + vals)


# ---------------------------------------------------------------- library access
_kinds = {"t": 0, "ids": frozenset()}


def photo_library_ids(fresh=False):
    now = time.time()
    if fresh or now - _kinds["t"] > 10:
        try:
            _kinds["ids"] = frozenset(r["id"] for r in db.rows("SELECT id FROM libraries WHERE kind='photos'"))
        except Exception:
            _kinds["ids"] = frozenset()
        _kinds["t"] = now
    return _kinds["ids"]


def forget_kinds():
    _kinds["t"] = 0


def _granted_photo_ids(user_id, photo):
    """Photo libraries this user may see. Same user_libraries rows as movies and music.
    all_libraries does not include photos; they have to be listed. Leftover photo_access
    rows (2.11.0) still count until they are copied into user_libraries.
    """
    granted = frozenset(r["library_id"] for r in db.rows(
        "SELECT library_id FROM user_libraries WHERE user_id=?", (user_id,))) & photo
    try:
        granted |= frozenset(r["library_id"] for r in db.rows(
            "SELECT library_id FROM photo_access WHERE user_id=?", (user_id,))) & photo
    except Exception:
        pass
    return granted


def apply_photo_rule(user_id, is_admin, libs, all_ids=None):
    """Narrow a user's library set: photo libraries need an explicit share (admins see all)."""
    if is_admin:
        return libs
    photo = photo_library_ids(fresh=True)
    if not photo:
        return libs
    granted = _granted_photo_ids(user_id, photo)
    if libs is None:
        hidden = photo - granted
        if not hidden:
            return None
        if all_ids is None:
            all_ids = frozenset(r["id"] for r in db.rows("SELECT id FROM libraries"))
        return frozenset(all_ids - hidden)
    return frozenset((set(libs) - photo) | granted)


def access_list(lib_id):
    granted = {r["user_id"] for r in db.rows("SELECT user_id FROM user_libraries WHERE library_id=?", (lib_id,))}
    try:
        granted |= {r["user_id"] for r in db.rows("SELECT user_id FROM photo_access WHERE library_id=?", (lib_id,))}
    except Exception:
        pass
    out = []
    for u in db.rows("SELECT id, username, role, is_admin, disabled_at FROM users ORDER BY username"):
        admin = (u.get("role") == "admin") or bool(u.get("is_admin"))
        out.append({"id": u["id"], "username": u["username"], "role": u.get("role") or ("admin" if admin else "view"),
                    "admin": admin, "granted": admin or u["id"] in granted, "disabled": bool(u.get("disabled_at"))})
    return out


def set_access(lib_id, user_ids):
    keep = sorted({int(x) for x in user_ids if str(x).lstrip("-").isdigit()})
    ok = {r["id"] for r in db.rows("SELECT id FROM users WHERE COALESCE(role,'')<>'admin' AND COALESCE(is_admin,0)=0")}
    keep = [x for x in keep if x in ok]
    with db.tx() as c:
        c.execute("DELETE FROM user_libraries WHERE library_id=?", (lib_id,))
        c.executemany("INSERT OR IGNORE INTO user_libraries(user_id, library_id) VALUES(?,?)", [(x, lib_id) for x in keep])
        try:
            c.execute("DELETE FROM photo_access WHERE library_id=?", (lib_id,))
            c.executemany("INSERT OR IGNORE INTO photo_access(user_id, library_id) VALUES(?,?)", [(x, lib_id) for x in keep])
        except Exception:
            pass
    return keep


# ---------------------------------------------------------------- files
def resolve(lib, path):
    """The file to read: the main copy, else the same relative path under the library's fallback folder."""
    if os.path.isfile(path):
        return path
    fb = (lib or {}).get("fallback_path")
    if fb:
        try:
            rel = os.path.relpath(path, lib["path"])
        except ValueError:
            return None
        if not rel.startswith(".."):
            alt = os.path.join(fb, rel)
            if os.path.isfile(alt):
                return alt
    return None


def _key(it, tag):
    return hashlib.sha1(("%s|%s|%s|%s" % (it["path"], it.get("size"), it.get("mtime"), tag)).encode("utf-8", "surrogateescape")).hexdigest()


def _lock(k):
    with _locks_guard:
        lk = _locks.get(k)
        if lk is None:
            if len(_locks) > 500:
                _locks.clear()
            lk = _locks[k] = threading.Lock()
        return lk


def _pil_render(src, out, px):
    Image = pil()
    from PIL import ImageOps
    with Image.open(src) as im:
        try:
            im.seek(0)
        except Exception:
            pass
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "L"):
            bg = Image.new("RGB", im.size, (0, 0, 0))
            try:
                bg.paste(im.convert("RGBA"), mask=im.convert("RGBA").split()[-1])
            except Exception:
                bg = im.convert("RGB")
            im = bg
        im.thumbnail((px, px), Image.Resampling.LANCZOS if hasattr(Image, "Resampling") else Image.LANCZOS)
        tmp = out.with_suffix(".tmp")
        im.save(tmp, "JPEG", quality=84 if px > THUMB_PX else 80, optimize=True, progressive=px > THUMB_PX)   # no exif= -> no EXIF/GPS
        os.replace(tmp, out)


def _ffmpeg_still(src, out, px):
    tmp = out.with_suffix(".tmp.jpg")
    cmd = [config.FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", src, "-map_metadata", "-1",
           "-frames:v", "1", "-vf", "scale='min(%d,iw)':'min(%d,ih)':force_original_aspect_ratio=decrease" % (px, px),
           "-q:v", "3", str(tmp)]
    subprocess.run(cmd, capture_output=True, timeout=120, check=False)
    if tmp.exists() and tmp.stat().st_size > 0:
        os.replace(tmp, out)


def _clip_frame(src, out, px, duration):
    at = min(max((duration or 2) * 0.1, 0.5), 5.0)
    tmp = out.with_suffix(".tmp.jpg")
    for extra in (["-ss", "%.2f" % at], []):
        cmd = [config.FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y"] + extra + ["-i", src, "-map_metadata", "-1",
               "-frames:v", "1", "-vf", "scale='min(%d,iw)':'min(%d,ih)':force_original_aspect_ratio=decrease" % (px, px),
               "-q:v", "4", str(tmp)]
        subprocess.run(cmd, capture_output=True, timeout=120, check=False)
        if tmp.exists() and tmp.stat().st_size > 0:
            os.replace(tmp, out)
            return


def image(it, lib, size):
    """Path of a cached upright JPEG (thumb / preview / tv) without EXIF, made on first use. None if impossible."""
    px = {"thumb": THUMB_PX, "preview": PREVIEW_PX, "tv": TV_PX}[size]
    out = cache_dir() / (_key(it, size) + ".jpg")
    if out.exists() and out.stat().st_size > 0:
        return out
    src = resolve(lib, it["path"])
    if not src:
        return None
    with _lock(str(out)):
        if out.exists() and out.stat().st_size > 0:
            return out
        with _gen:
            try:
                if it["kind"] == "clip":
                    _clip_frame(src, out, px, it.get("duration"))
                elif pil() and (Path(src).suffix.lower() not in HEIC_EXT or heic_supported()):
                    _pil_render(src, out, px)
                elif Path(src).suffix.lower() not in HEIC_EXT:
                    _ffmpeg_still(src, out, px)
            except Exception as e:
                log.warning("photo %s %s: %s", size, it["id"], e)
    return out if out.exists() and out.stat().st_size > 0 else None


def clip_needs_convert(it):
    ext = Path(it["path"]).suffix.lower()
    return not (ext in (".mp4", ".m4v", ".mov") and (it.get("vcodec") or "") in BROWSER_CLIP_V
                and (it.get("acodec") or "") in BROWSER_CLIP_A)


def clean_clip(it, lib):
    """A cached MP4 of the clip with every metadata tag (and so any location) removed. Video is copied
    when it is H.264 / HEVC, otherwise converted to H.264 (720p at most); audio becomes AAC."""
    out = cache_dir() / (_key(it, "clip") + ".mp4")
    if out.exists() and out.stat().st_size > 0:
        try:
            os.utime(out)
        except OSError:
            pass
        return out
    src = resolve(lib, it["path"])
    if not src:
        return None
    with _lock(str(out)):
        if out.exists() and out.stat().st_size > 0:
            return out
        tmp = out.with_suffix(".tmp.mp4")
        copy_v = (it.get("vcodec") or "") in BROWSER_CLIP_V
        copy_a = (it.get("acodec") or "") == "aac"
        cmd = [config.FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", src,
               "-map", "0:v:0", "-map", "0:a:0?", "-map_metadata", "-1", "-map_chapters", "-1", "-sn", "-dn"]
        if copy_v:
            cmd += ["-c:v", "copy"] + (["-tag:v", "hvc1"] if it.get("vcodec") == "hevc" else [])
        else:
            cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                    "-vf", "scale='min(1280,iw)':-2"]
        cmd += ["-c:a", "copy"] if copy_a else ["-c:a", "aac", "-b:a", "160k", "-ac", "2"]
        cmd += ["-movflags", "+faststart", str(tmp)]
        with _gen:
            try:
                r = subprocess.run(cmd, capture_output=True, timeout=900, check=False)
                if r.returncode != 0 and copy_v:     # odd streams: convert instead
                    i = cmd.index("-c:v")
                    j = cmd.index("-c:a")
                    cmd = cmd[:i] + ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                                     "-vf", "scale='min(1280,iw)':-2"] + cmd[j:]
                    subprocess.run(cmd, capture_output=True, timeout=900, check=False)
            except (subprocess.TimeoutExpired, OSError) as e:
                log.warning("clip %s: %s", it["id"], e)
        if tmp.exists() and tmp.stat().st_size > 0:
            os.replace(tmp, out)
        else:
            tmp.unlink(missing_ok=True)
            return None
    _trim_clip_cache()
    return out


def _trim_clip_cache():
    try:
        files = [(p.stat().st_atime, p.stat().st_size, p) for p in cache_dir().glob("*.mp4")]
    except OSError:
        return
    total = sum(f[1] for f in files)
    for _, sz, p in sorted(files, key=lambda f: f[0]):
        if total <= CLIP_CACHE_MAX:
            break
        try:
            p.unlink()
            total -= sz
        except OSError:
            pass


# ---------------------------------------------------------------- listing
def item_out(r, admin=False):
    o = {"id": r["id"], "kind": r["kind"], "title": r["title"], "taken_at": r.get("taken_at"), "album": r.get("album") or "",
         "width": r.get("width"), "height": r.get("height"), "duration": r.get("duration") if r["kind"] == "clip" else None,
         "heic": bool(r.get("is_heic")),
         "thumb": "/api/photos/item/%d/thumb" % r["id"], "preview": "/api/photos/item/%d/preview" % r["id"]}
    if r["kind"] == "clip":
        o["clip"] = "/api/photos/item/%d/clip" % r["id"]
    if admin:
        o["has_location"] = r.get("lat") is not None
    return o


SEL = ("SELECT i.id, i.kind, i.title, i.width, i.height, i.duration, i.size, i.mtime, i.path, i.library_id, i.vcodec, i.acodec, "
       "p.taken_at, p.album, p.is_heic, p.lat, p.make, p.model FROM items i LEFT JOIN photo_meta p ON p.item_id=i.id ")


def list_items(lib_id, album=None, month=None, year=None, recursive=False, order="taken", offset=0, limit=200, admin=False):
    where, args = ["i.library_id=?"], [lib_id]
    if album is not None:
        if recursive and album:
            where.append("(p.album=? OR p.album LIKE ? ESCAPE '\\')")
            args += [album, _like_prefix(album)]
        elif not recursive:
            where.append("COALESCE(p.album,'')=?")
            args.append(album)
    if month:
        m = re.match(r"^(\d{4})-(\d{2})$", month)
        if m:
            y, mo = int(m.group(1)), int(m.group(2))
            a = calendar.timegm((y, mo, 1, 0, 0, 0))
            b = calendar.timegm((y + (mo == 12), 1 if mo == 12 else mo + 1, 1, 0, 0, 0))
            where.append("p.taken_at>=? AND p.taken_at<?")
            args += [a, b]
    elif year:
        a, b = calendar.timegm((int(year), 1, 1, 0, 0, 0)), calendar.timegm((int(year) + 1, 1, 1, 0, 0, 0))
        where.append("p.taken_at>=? AND p.taken_at<?")
        args += [a, b]
    ob = {"taken": "p.taken_at ASC, i.title", "taken_desc": "p.taken_at DESC, i.title", "name": "i.sort_title, i.title"}.get(order, "p.taken_at ASC, i.title")
    total = db.row("SELECT COUNT(*) n FROM items i LEFT JOIN photo_meta p ON p.item_id=i.id WHERE " + " AND ".join(where), args)["n"]
    limit = max(1, min(int(limit or 200), 1000))
    rows = db.rows(SEL + "WHERE " + " AND ".join(where) + " ORDER BY " + ob + " LIMIT ? OFFSET ?", args + [limit, max(0, int(offset or 0))])
    return {"total": total, "offset": int(offset or 0), "items": [item_out(r, admin) for r in rows]}


def _like_prefix(album):
    return album.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%"


def albums(lib_id, parent=""):
    """Sub-folders of `parent` with photo / clip counts (whole sub-tree) and a cover item."""
    parent = (parent or "").strip("/")
    rows = db.rows("SELECT COALESCE(p.album,'') album, COUNT(*) n, SUM(i.kind='clip') clips, MIN(p.taken_at) t0, MAX(p.taken_at) t1, "
                   "MIN(CASE WHEN i.kind='photo' THEN i.id END) cover FROM items i JOIN photo_meta p ON p.item_id=i.id "
                   "WHERE i.library_id=? GROUP BY 1", (lib_id,))
    pre = parent + "/" if parent else ""
    out, here = {}, 0
    for r in rows:
        a = r["album"]
        if a == parent:
            here += r["n"]
            continue
        if pre and not a.startswith(pre):
            continue
        name = a[len(pre):].split("/")[0]
        if not name:
            continue
        o = out.setdefault(name, {"name": name, "path": pre + name, "count": 0, "clips": 0, "t0": None, "t1": None, "cover": None})
        o["count"] += r["n"]
        o["clips"] += r["clips"] or 0
        o["t0"] = r["t0"] if o["t0"] is None or (r["t0"] is not None and r["t0"] < o["t0"]) else o["t0"]
        o["t1"] = r["t1"] if o["t1"] is None or (r["t1"] is not None and r["t1"] > o["t1"]) else o["t1"]
        if o["cover"] is None and r["cover"]:
            o["cover"] = r["cover"]
    lst = sorted(out.values(), key=lambda o: o["name"].lower())
    for o in lst:
        o["cover_thumb"] = "/api/photos/item/%d/thumb" % o["cover"] if o["cover"] else None
    return {"parent": parent, "here": here, "albums": lst}


def timeline(lib_id):
    rows = db.rows("SELECT p.taken_at t, i.id, i.kind FROM items i JOIN photo_meta p ON p.item_id=i.id WHERE i.library_id=? "
                   "AND p.taken_at IS NOT NULL ORDER BY p.taken_at DESC", (lib_id,))
    months = {}
    for r in rows:
        d = datetime.fromtimestamp(r["t"], timezone.utc)
        k = "%04d-%02d" % (d.year, d.month)
        m = months.get(k)
        if m is None:
            m = months[k] = {"month": k, "year": d.year, "count": 0, "clips": 0, "cover": None}
        m["count"] += 1
        if r["kind"] == "clip":
            m["clips"] += 1
        elif m["cover"] is None:
            m["cover"] = r["id"]
    out = list(months.values())
    for m in out:
        m["cover_thumb"] = "/api/photos/item/%d/thumb" % m["cover"] if m["cover"] else None
    return {"months": out, "undated": db.row("SELECT COUNT(*) n FROM items i LEFT JOIN photo_meta p ON p.item_id=i.id "
                                             "WHERE i.library_id=? AND p.taken_at IS NULL", (lib_id,))["n"]}


def detail(it, admin=False):
    r = db.row(SEL + "WHERE i.id=?", (it["id"],))
    o = item_out(r, admin)
    o.update({"size": r.get("size"), "camera": " ".join(x for x in (r.get("make"), r.get("model")) if x) or None,
              "library_id": r["library_id"], "file": os.path.basename(r["path"])})
    if admin:
        o["original"] = "/api/photos/item/%d/original" % r["id"]
        o["path"] = r["path"]
    return o
