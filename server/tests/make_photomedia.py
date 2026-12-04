"""2.11: a small synthetic photo library for the photo tests (nothing real, no people, made locations).
    python3 tests/make_photomedia.py [dir]      needs Pillow, pillow-heif (optional) and ffmpeg
"""
import os
import subprocess
import sys
from pathlib import Path


def main(d):
    from PIL import Image, ImageDraw
    d = Path(d)
    for sub in ("2019 Trip/Day 1", "2019 Trip/Day 2", "Phone", "Old Camera"):
        (d / sub).mkdir(parents=True, exist_ok=True)

    def pic(path, size, color, exif=None, fmt="JPEG"):
        im = Image.new("RGB", size, color)
        dr = ImageDraw.Draw(im)
        dr.rectangle([0, 0, size[0] // 4, size[1] // 8], fill=(255, 255, 255))   # a marker in the top-left corner
        kw = {"exif": exif} if exif is not None else {}
        im.save(path, fmt, **kw)

    def exif(date=None, gps=None, orient=None, make=None, model=None):
        e = Image.Exif()
        if orient:
            e[274] = orient
        if make:
            e[271] = make
        if model:
            e[272] = model
        if date:
            e[306] = date
            e.get_ifd(0x8769)[36867] = date
        if gps:
            g = e.get_ifd(0x8825)
            (la, lo) = gps
            g[1] = "N" if la >= 0 else "S"
            g[2] = (abs(int(la)), int(abs(la) * 60) % 60, round(abs(la) * 3600 % 60, 2))
            g[3] = "E" if lo >= 0 else "W"
            g[4] = (abs(int(lo)), int(abs(lo) * 60) % 60, round(abs(lo) * 3600 % 60, 2))
        return e

    pic(d / "2019 Trip/Day 1/IMG_0001.jpg", (1200, 800), (40, 90, 160), exif("2019:07:04 09:15:00", (40.5, -111.9), 1, "TestCam", "T1"))
    pic(d / "2019 Trip/Day 1/IMG_0002.jpg", (1200, 800), (160, 90, 40), exif("2019:07:04 10:20:30", None, 6, "TestCam", "T1"))
    pic(d / "2019 Trip/Day 2/IMG_0003.JPG", (800, 600), (30, 140, 60), exif("2019:07:05 18:00:00"))
    pic(d / "Phone/screenshot.png", (540, 960), (200, 200, 30), fmt="PNG")
    pic(d / "Old Camera/scan.jpg", (640, 480), (90, 30, 90))          # no EXIF: file time
    os.utime(d / "Old Camera/scan.jpg", (1104537600, 1104537600))     # 2005-01-01 UTC
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
        pic(d / "Phone/IMG_1001.HEIC", (1008, 756), (10, 120, 200), exif("2023:12:25 08:00:00", (21.3, -157.8), 1, "Apple", "iPhone"), fmt="HEIF")
    except Exception as e:  # noqa
        print("no HEIC sample:", e)
    ff = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y"]
    subprocess.run(ff + ["-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24", "-f", "lavfi", "-i", "sine=frequency=440",
                         "-t", "3", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                         "-metadata", "creation_time=2019-07-04T16:30:00Z", "-metadata", "location=+40.5000-111.9000/",
                         str(d / "2019 Trip/Day 1/VID_0001.mp4")], check=True)
    subprocess.run(ff + ["-f", "lavfi", "-i", "testsrc=size=320x240:rate=15", "-t", "2", "-c:v", "mpeg4",
                         str(d / "Old Camera/MVI_0001.AVI")], check=True)
    (d / "Phone/IMG_1001.AAE").write_text("<plist/>")
    (d / "Old Camera/Thumbs.db").write_bytes(b"\0" * 64)
    (d / ".hidden").mkdir(exist_ok=True)
    pic(d / ".hidden/skip.jpg", (10, 10), (0, 0, 0))
    return d


if __name__ == "__main__":
    print(main(sys.argv[1] if len(sys.argv) > 1 else Path(__file__).resolve().parent / "photomedia"))
