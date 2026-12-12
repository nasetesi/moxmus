"""On-demand HLS transcoding with ffmpeg.

The playlist for an item is generated up-front as a VOD playlist (fixed SEG-second segments covering the
whole duration), so the browser can seek anywhere. One ffmpeg process per session produces segments
from a start segment onward; a request for a segment far from what is being produced restarts ffmpeg at
that segment (that is how seeking works). Keyframes are forced every SEG seconds and timestamps are
offset to the segment start, so segments from different ffmpeg runs line up.
"""
import logging
import math
import os
import shutil
import signal
import subprocess
import threading
import time
import hashlib
import json

from . import config, db, hwaccel

log = logging.getLogger("media-server.transcode")

SEG = 2.0                 # 1.7.9: short segments so the first picture can appear sooner
# 2.8.3: input -ss snaps to the previous keyframe (often 8-10 s early on a 4K
# film). A short preroll plus an accurate output -ss lands the first frame on
# t0. -output_ts_offset still stamps the HLS timeline in title time so Android
# and the web player stay in sync. Remux does not use this (copy cuts only at
# probed keyframes).
SEEK_PREROLL = 20.0


def accurate_seek_args(t0):
    """Return (input_args, output_args) so the first encoded frame is at t0 seconds."""
    t0 = float(t0 or 0)
    if t0 <= 0:
        return [], []
    in_ss = max(0.0, t0 - SEEK_PREROLL)
    out_ss = t0 - in_ss
    in_args = ["-ss", "%.3f" % in_ss] if in_ss > 0 else []
    out_args = ["-ss", "%.3f" % out_ss] if out_ss > 0 else []
    return in_args, out_args

IDLE_KILL_S = 90          # no segment requests for this long -> kill + delete session
AHEAD_PAUSE_S = 150.0     # pause ffmpeg when it is this far (seconds) ahead of the player
AHEAD_RESUME_S = 72.0
AHEAD_PAUSE = AHEAD_PAUSE_S   # name kept; value is seconds (was a 6s-segment count)
AHEAD_RESUME = AHEAD_RESUME_S
RESTART_AHEAD_S = 60.0    # restart ffmpeg only if the request is this far past the produced tip
# 2.6.7: the HLS playlist is a VOD from segment 0, so a client mid-watch can
# still request start=0 or seg0. Restarting there wipes the playhead encode.
BACKWARD_SLACK = 10       # segments (~20s). Requests this far behind the playhead are stray.
HW_STALL_S = 20          # 1.5.2: a GPU run that makes no segment in this long falls back
# 2.12.4 (MS-120): slow is not failed. A 4K-source start, or any start while other GPU sessions run, may
# take longer than 20 s for its first segment on a small GPU (AMD Vega 8: two 4K seeks landing together
# both missed 20 s and were pushed onto the CPU for good). Such a run gets this long before anything moves.
HW_STALL_BUSY_S = 45
# 2.12.4: never move a stream onto a CPU that is already busy. 1-minute load per CPU thread at or above
# this is "busy" (the 3500U sat at 0.7-0.86 while one CPU-decoded 4K stream ran at 410-610 %).
CPU_BUSY_LOAD = float(os.environ.get("MS_CPU_BUSY_LOAD") or 0.5)
# 2.12.4: a 4K "full" start waits (at most this long) until the previous 4K start has its first segment.
FOURK_GATE_S = 8.0
# 2.12.4: what a new viewer is told when the transcode limit is full (Nase, 2026-12-05: refuse the
# newcomer right away; never step them down first and never stop someone else's film).
BUSY_MESSAGE = "Server busy, try again shortly"
BUSY_RETRY_S = 30
HW_RETRY_MAX = 1          # 1.7.7: one extra hardware launch after an unexpected VAAPI/NVENC exit
HW_RETRY_BACKOFF_S = 1.5  # wait before that retry so we never tight-loop
LOG_TAIL_N = 50           # ffmpeg stderr lines to copy into the journal on a non-zero exit
# 2.6.5: stop a teardown/restart loop when a GPU run produces no output and the
# CPU fallback (or a later retry of the same file) is killed and relaunched.
EMPTY_RESTART_MAX = 3
EMPTY_RESTART_WINDOW_S = 60.0
EMPTY_RESTART_COOLDOWN_S = 45.0
# 2.8.9: the guard is for a loop on one spot. A start more than this many segments away from the last one
# is a seek (or Resume after Play from start) and begins a new count.
EMPTY_RESTART_SAME_SEGS = 5

PROFILES = {
    # name: (max height, video kbps, audio kbps)
    "2160p": (2160, 25000, 192),     # 1.5.3: 4K and 2K, GPU only (see HIRES)
    "1440p": (1440, 12000, 192),
    "1080p": (1080, 8000, 192),
    "720p": (720, 4000, 160),
    "480p": (480, 1500, 128),
    "360p": (360, 800, 96),
    "audio": (0, 0, 192),
}
# 1.5.3: 2K / 4K. Offered only while hardware transcoding is on and never above the source. The picture is fitted
# into the box (a 3840x1600 scope film stays 3840x1600 at "4K", 2560x1066 at "2K"). "<name>.hevc" is the same
# quality as HEVC in fMP4 segments (hls.js / Safari can't take HEVC in MPEG-TS), for players that decode HEVC.
# Bitrates: H.264 4K 25 Mbps, 2K 12 Mbps; HEVC 4K 16 Mbps, 2K 8 Mbps (HEVC needs about 35 % less);
# never more than 1.2x the source's own bitrate (min 6 Mbps).
HIRES = {"2160p": (3840, 2160), "1440p": (2560, 1440)}
HEVC_KBPS = {"2160p": 16000, "1440p": 8000}
# 1.5.4: H.264 needs roughly 1.5-2x the bitrate of HEVC / AV1 / VP9 for the same picture, so 1.2x such a source was too
# little (a 6.7 Mbps HEVC 4K film became a smeary 6.4 Mbps H.264 stream).  For those sources the H.264 average is now
# 1.8x the source, at least the floor below, and never more than the profile's own ceiling.  H.264 sources and HEVC
# output keep the 1.5.3 rule.  Values are the average (-b:v) in kbps; maxrate is 1.25x that and bufsize 2x maxrate.
MODERN_CODECS = ("hevc", "h265", "av1", "vp9")
MODERN_FACTOR = 1.8
NONHIRES_FLOOR_KBPS = {"1080p": 3000, "720p": 1800, "480p": 900, "360p": 500}   # 2.7.3: lowest cap for a small source
H264_FLOOR_KBPS = {"2160p": 12000, "1440p": 8000}   # 1080p and below already get the full profile rate
CPU_FALLBACK_BOX = (1920, 1080)   # a 2K/4K H.264 stream that loses the GPU carries on at 1080p on the CPU


def split_profile(profile):
    base, _, vc = (profile or "").partition(".")
    return base, vc


class ServerBusy(Exception):
    """2.12.4: the transcode limit is full. Not a ValueError on purpose: callers that swallow ValueError
    (remux not possible, 2K/4K without a GPU) must not swallow this one; it becomes HTTP 503."""

    def __init__(self, message=None):
        super().__init__(message or BUSY_MESSAGE)


def is_4k_source(item):
    """2.12.4: a 4K-class source (3840x2160, scope 3840x1600, ...). Its decode is what fills a small GPU."""
    try:
        w = int((item or {}).get("width") or 0)
        h = int((item or {}).get("height") or 0)
    except (TypeError, ValueError):
        return False
    return h > 1600 or w > 2600


COST_4K = 1.0        # 2.12.4 (MS-120 ask 7): the transcode limit counts GPU cost; one 4K-source transcode = 1
COST_HD = 0.5        # a 1440p-or-smaller source (decode is a quarter of the pixels; encode still costs)
COST_COPY = 0.0      # remux / audio only: no video decode or encode


def stream_cost(item, profile, hw_on=True):
    """What one stream costs against max_transcodes(). Without a GPU every video transcode counts 1."""
    if profile in ("remux", "audio") or not (item or {}).get("vcodec") or (item or {}).get("media_type") not in (None, "video"):
        return COST_COPY
    if not hw_on:
        return COST_4K
    return COST_4K if is_4k_source(item) else COST_HD


def session_cost(x):
    """Cost of a live session. Objects without an item (tests, peers' stubs) count 1."""
    item = getattr(x, "item", None)
    if item is None:
        return 1.0
    hw_on = getattr(x, "encoder", "cpu") != "cpu" if getattr(x, "profile", "") not in ("remux", "audio") else True
    return stream_cost(item, getattr(x, "profile", ""), hw_on)


def valid_profile(profile):
    base, vc = split_profile(profile)
    return base in PROFILES and (vc == "" or (vc == "hevc" and base in HIRES))


def video_kbps(item, base, hevc_out=False, cpu=False):
    """Maxrate (kbps) for a video transcode.  stage_args / libx264 use it as -maxrate (GPU: -b:v is 0.8x of it)."""
    maxh, vk, _ak = PROFILES.get(base, PROFILES["720p"])
    src_kbps = int((item.get("bitrate") or 0) / 1000)
    modern = (item.get("vcodec") or "").lower() in MODERN_CODECS
    if base in HIRES:
        if hevc_out:
            vk = HEVC_KBPS[base]
        if src_kbps > 0:
            if modern and not hevc_out:
                avg = max(H264_FLOOR_KBPS[base], int(src_kbps * MODERN_FACTOR))
                vk = min(vk, int(avg * 1.25))
            else:
                vk = min(vk, max(6000, int(src_kbps * 1.2)))
        if cpu:
            vk = min(vk, PROFILES["1080p"][1])
    return vk


def source_cap_kbps(item, base):
    """2.7.3: the most video kbps a (non-2K/4K) transcode needs: never much more than the file's own rate.
    A 2 Mbit/s 1080p film used to be re-encoded at about 4 Mbit/s for "1080p" (nominal 8 Mbit/s scaled by the picture
    height): twice the original for no visible gain, and more to send over a shared link. A GPU encoder needs about
    1.5x an x264 rate for the same look, and an H.265 / AV1 / VP9 source about 1.8x as H.264; the floor keeps
    small files watchable. None when the source rate is unknown."""
    src_kbps = int((item.get("bitrate") or 0) / 1000)
    if src_kbps <= 0 or base in HIRES:
        return None
    modern = (item.get("vcodec") or "").lower() in MODERN_CODECS
    return max(NONHIRES_FLOOR_KBPS.get(base, 800), int(src_kbps * (MODERN_FACTOR if modern else 1.5)))


def is_hires(profile):
    return split_profile(profile)[0] in HIRES


def fit_box(w, h, bw, bh):
    """Output size inside bw x bh keeping the aspect ratio, never larger than the source, even numbers."""
    if not w or not h:
        return None
    sc = min(1.0, bw / float(w), bh / float(h))
    return max(2, int(w * sc) // 2 * 2), max(2, int(h * sc) // 2 * 2)



# 1.7.8: cap quality to the device's screen (and decoder, when the player reports one).
# Longer side of each profile's 16:9 box. A 1920x1200 tablet caps at 1080p (1920), not 1440p (2560).
PROFILE_LONG = {"360p": 640, "480p": 854, "720p": 1280, "1080p": 1920, "1440p": 2560, "2160p": 3840}
QUALITY_LADDER = ("360p", "480p", "720p", "1080p", "1440p", "2160p")


def profile_rank(base):
    try:
        return QUALITY_LADDER.index(base)
    except ValueError:
        return -1


# 2.6.5: a report below this is treated as a client bug, not a 360p screen.
# 360p's box is 640; 88 (a Roku channel bug: disp=88 dec=88) is far below any real panel.
MIN_PLAUSIBLE_PX = 480
# When the client sent a size but every value was bogus, cap at 1080p instead of 360p.
BOGUS_DISPLAY_CAP = "1080p"


# 2.7.4: a phone's panel is a soft limit. A 2340x1080 "FHD+" setting on a 3120x1440 phone (S24 Ultra class) with a
# decoder that does 2K smoothly may still have 2K (the picture is scaled to the screen); 4K needs a 3000+ px panel.
SOFT_PANEL_MIN = 1920          # a touch device whose panel is at least this long is "high-resolution"
SOFT_DECODER_MIN = 2560        # ... and whose decoder is smooth at 1440p
SOFT_LIMIT = 2560
# 2.7.10: soft level 2 (the native player sends soft=2 when it knows the phone can do it): a touch device whose panel is
# at least 3000 px long (S24 Ultra class: 3120x1440) and whose decoder reports 4K may use the 2160p tier too. Level 1
# (older players, the web player) stays at 2K, as in 2.7.4 - 2.7.9.
SOFT4K_PANEL_MIN = 3000
SOFT4K_DECODER_MIN = 3840
SOFT_LIMIT_4K = 3840
MAX_4K_DEFAULT = 2             # simultaneous 2160p transcodes (an Arc A310 does ~4.6x real time for one, ~2.8x each for three)


def soft_level(v):
    """0 (hard limit), 1 (soft, up to 2K) or 2 (soft, up to 4K) from a query value, bool or int."""
    if v is True:
        return 1
    try:
        n = int(v or 0)
    except (TypeError, ValueError):
        return 0
    return 2 if n >= 2 else 1 if n == 1 else 0


def device_cap_base(disp_px=0, dec_px=0, soft=False):
    """Highest profile whose box longer side fits the tightest of the display and decoder limits.

    disp_px / dec_px are 0 or missing when unknown (no cap from that source).
    A few pixels of slack cover odd sizes like 1918.
    2.6.5: values below MIN_PLAUSIBLE_PX are ignored. If the client reported
    only bogus sizes, return BOGUS_DISPLAY_CAP (1080p) rather than 360p.
    """
    reported = False
    limit = 0
    for v in (disp_px, dec_px):
        try:
            v = int(v or 0)
        except (TypeError, ValueError):
            v = 0
        if v > 0:
            reported = True
            if v < MIN_PLAUSIBLE_PX:
                continue
            limit = v if limit <= 0 else min(limit, v)
    if limit <= 0:
        return BOGUS_DISPLAY_CAP if reported else None
    if soft:
        try:
            d, k = int(disp_px or 0), int(dec_px or 0)
        except (TypeError, ValueError):
            d = k = 0
        if d >= SOFT_PANEL_MIN and k >= SOFT_DECODER_MIN and limit < SOFT_LIMIT:
            limit = SOFT_LIMIT
        if soft_level(soft) >= 2 and d >= SOFT4K_PANEL_MIN and k >= SOFT4K_DECODER_MIN and limit < SOFT_LIMIT_4K:
            limit = SOFT_LIMIT_4K
    cap = "360p"
    for p in QUALITY_LADDER:
        if PROFILE_LONG[p] <= limit + 16:
            cap = p
        else:
            break
    return cap


def source_long_px(item):
    return max(int(item.get("width") or 0), int(item.get("height") or 0))


def source_fits_cap(item, cap_base):
    """True when the file's longer side fits the cap profile's box (or there is no cap)."""
    if not cap_base or cap_base not in PROFILE_LONG:
        return True
    long = source_long_px(item)
    if long <= 0:
        return True
    return long <= PROFILE_LONG[cap_base] + 16



# 2.4: decoder / display / audio caps advertised by the native Android player (and ignored by 2.0.2).
PASS_AUDIO = {"ac3", "eac3", "dts", "dca", "truehd", "mlp"}
NATIVE_VIDEO = {"h264", "hevc", "h265", "vp8", "vp9", "av1"}


def _flag(v):
    if v is True or v == 1:
        return True
    s = str(v or "").strip().lower()
    return s in ("1", "true", "yes", "on")


def _is_10bit(item):
    pf = (item.get("pix_fmt") or "").lower()
    return "10" in pf or "12" in pf


def client_caps_from_params(params):
    """Build a client-caps dict from query parameters (item detail, HLS, versions).

    A missing or empty `native` keeps the 2.0.2 / browser rules. The native TV
    app sends native=1 plus real MediaCodec, AudioCapabilities and display flags.
    """
    if params is None:
        return None
    get = params.get if hasattr(params, "get") else lambda k, d="": params.get(k, d) if isinstance(params, dict) else d
    if not _flag(get("native", "") or get("exo", "") or get("app_native", "")):
        return None
    def g(*keys):
        for k in keys:
            v = get(k, "")
            if v not in (None, ""):
                return v
        return ""
    maxh = 0
    try:
        maxh = int(g("maxh") or 0)
    except (TypeError, ValueError):
        maxh = 0
    return {
        "native": True,
        "hevc": _flag(g("hevc", "hevc_mse", "hevc_el")),
        "hevc10": _flag(g("hevc10")) or _flag(g("hevc_main10")),
        "av1": _flag(g("av1")),
        "vp9": _flag(g("vp9")),
        "ac3": _flag(g("ac3")),
        "eac3": _flag(g("eac3")),
        "dts": _flag(g("dts")),
        "truehd": _flag(g("truehd")),
        "hdr10": _flag(g("hdr10")) or _flag(g("hdr")),
        "hlg": _flag(g("hlg")),
        "dv": _flag(g("dv")) or _flag(g("dolby_vision")),
        # 2.6.3: default True (Android ExoPlayer) but honor an explicit mkv=0 (Roku cannot Direct Play Matroska).
        "mkv": _flag(g("mkv")) if g("mkv") not in (None, "") else True,
        "surr": int(g("surr") or 0) >= 6 or _flag(g("ac3")) or _flag(g("eac3")) or _flag(g("dts")) or _flag(g("truehd")),
        "maxh": maxh,
        "acopy": _flag(g("acopy")) or _flag(g("ac3")) or _flag(g("eac3")) or _flag(g("dts")) or _flag(g("truehd")),
    }


def audio_passthrough_ok(codec, client):
    """True when the native player reported bitstream support for this audio codec."""
    c = (codec or "").lower()
    if not client or not client.get("native"):
        return False
    if c in ("ac3",):
        return bool(client.get("ac3"))
    if c in ("eac3",):
        return bool(client.get("eac3"))
    if c in ("dts", "dca"):
        return bool(client.get("dts"))
    if c in ("truehd", "mlp"):
        return bool(client.get("truehd"))
    return False


def native_video_ok(item, client):
    """Whether the native player can decode this video bitstream (container aside)."""
    if not client or not client.get("native"):
        return False
    v = (item.get("vcodec") or "").lower()
    if v in ("hevc", "h265"):
        if not client.get("hevc"):
            return False
        if _is_10bit(item) and not client.get("hevc10"):
            return False
        return True
    if v == "av1":
        return bool(client.get("av1"))
    if v == "h264":
        return not _is_10bit(item)
    if v == "vp9":
        return bool(client.get("vp9"))
    if v == "vp8":
        return True
    return False


def native_audio_ok(codec, client):
    """True when audio can be played as-is (soft decode or bitstream passthrough)."""
    c = (codec or "").lower()
    if not c:
        return True
    if c in ("aac", "mp3", "opus", "vorbis", "flac", "alac", "pcm_s16le", "pcm_s24le"):
        return True
    return audio_passthrough_ok(c, client)


def native_hdr_ok(item, client):
    """HDR passthrough: allow Direct Play when the panel reported the matching mode.

    Unknown HDR (empty hdr_info) is treated as SDR. If the panel did not report the
    type, Direct Play is still offered as a maybe — the TV OS may tone-map.
    """
    if not client or not client.get("native"):
        return True
    hdr = hdr_info(item)
    if not hdr:
        return True
    if hdr == "HDR10":
        return bool(client.get("hdr10") or client.get("dv"))
    if hdr == "HLG":
        return bool(client.get("hlg") or client.get("hdr10"))
    if "Dolby" in str(hdr) or hdr in ("DV", "DoVi", "DV5"):
        return bool(client.get("dv"))
    return True


def flag_on(v):
    """A query flag: 1 / true / yes / on."""
    return str(v or "").strip().lower() in ("1", "true", "yes", "on")


def parse_cap_args(disp=0, dec=0, nocap=0):
    def n(v):
        try:
            return int(v or 0)
        except (TypeError, ValueError):
            return 0
    return n(disp), n(dec), bool(n(nocap))


def clamp_profile(profile, item, disp_px=0, dec_px=0, nocap=False, soft=False, hevc_ok=True):
    """Return (effective_profile, cap_base or None, changed).

    remux/direct are refused (effective_profile is None) when the source is larger than the cap.
    2.7.4: `soft` treats a high-resolution phone panel as a soft limit (see SOFT_PANEL_MIN); `hevc_ok=False` means the
    device is not known to play HEVC smoothly (an Android WebView), so a 2K / 4K HEVC request becomes H.264 (MPEG-TS).
    """
    cap = None if nocap else device_cap_base(disp_px, dec_px, soft)
    if not hevc_ok and profile and str(profile).endswith(".hevc") and valid_profile(profile):
        profile = split_profile(profile)[0]
        hevc_changed = True
    else:
        hevc_changed = False
    if not cap:
        return profile, None, hevc_changed
    if profile in ("remux", "direct"):
        if source_fits_cap(item, cap):
            return profile, cap, False
        return None, cap, True
    if profile == "audio" or not valid_profile(profile):
        return profile, cap, hevc_changed
    base, vc = split_profile(profile)
    if profile_rank(base) <= profile_rank(cap):
        return profile, cap, hevc_changed
    new = cap + (".hevc" if vc == "hevc" and cap in HIRES else "")
    return new, cap, True


def hires_ok(item, base):
    """Is the source at least this big (by width or height)?  A 3840x1600 film counts as 4K."""
    w, h = item.get("width") or 0, item.get("height") or 0
    bw, bh = HIRES[base]
    return w >= bw * 0.94 or h >= bh * 0.94


_hdr_cache = {}


def _hdr_from_transfer(t):
    from . import hdr as hdrmod
    t = (t or "").strip().rstrip(",")
    k = hdrmod.HDR_TRANSFERS.get(t, "")
    return _hdr_label(k)


def _hdr_label(kind):
    """2.2-compatible label for caps and older tests: HDR10 / HLG / DV5 / ''."""
    from . import hdr as hdrmod
    if not kind or kind == hdrmod.KIND_SDR:
        return ""
    if kind == hdrmod.KIND_HLG:
        return "HLG"
    if kind == hdrmod.KIND_DV5:
        return "DV5"
    if kind in hdrmod.PQ_KINDS:
        return "HDR10"
    return ""


def hdr_kind(item, probe=True):
    """2.6 kind (hdr10/hlg/dv5/dv7/dv8/hdr10-mistagged) or ''."""
    from . import hdr as hdrmod
    key = (item.get("path"), item.get("mtime"), item.get("hdr_type"))
    if key in _hdr_cache and item.get("hdr_type"):
        return _hdr_cache[key]
    k = hdrmod.hdr_info(item, probe=probe)
    if len(_hdr_cache) > 2000:
        _hdr_cache.clear()
    _hdr_cache[key] = k
    return k


def hdr_info(item):
    """'HDR10' / 'HLG' / 'DV5' / '' for a video item (10-bit sources only).

    1.7.9 / 2.6: prefer hdr_type and color_transfer saved at scan/backfill time so
    play does not ffprobe the NAS.
    """
    return _hdr_label(hdr_kind(item))


class Session:
    def __init__(self, sid, item, profile, audio_idx, bounds=None, surr=0, burn=0, acopy=0):
        self.sid = sid
        self.bounds = bounds            # remux: segment start times (keyframes)
        self.surr = 6 if int(surr or 0) >= 6 else 0  # 2.2: 6 = client can play surround AAC
        self.burn = int(burn or 0)      # 2.3: image-subtitle stream index to burn in (0 = none)
        self.acopy = 1 if int(acopy or 0) else 0  # 2.4: copy AC3/EAC3 when the client can passthrough
        self.item = item
        self.profile = profile
        self.audio_idx = audio_idx
        self.dir = config.TRANSCODE_DIR / sid
        self.dir.mkdir(parents=True, exist_ok=True)
        self.proc = None
        self.start_seg = 0
        self.last_req = 0
        self.last_access = time.time()
        self.paused = False
        self.lock = threading.Lock()
        # 1.5.2: hardware encoding -- try full GPU, then CPU decode + GPU encode, then the CPU (libx264)
        self.hw = (None, None)
        self.base, self.vc = split_profile(profile)
        src_hevc = (item.get("vcodec") or "").lower() in ("hevc", "h265")
        self.hevc = self.vc == "hevc" or (profile == "remux" and src_hevc)
        self.ext = "m4s" if self.hevc else "ts"
        self.failed = None
        self.player_id = ""
        self.hw_retries = {}      # stage -> number of unexpected hardware retries already used
        self.last_rc = None
        self._planned_stop = False
        if profile not in ("remux", "audio") and item.get("vcodec") and item.get("media_type") == "video":
            self.hw = hwaccel.active()
        if self.base in HIRES and not self.hw[0]:
            raise ValueError("2K / 4K need hardware transcoding")
        self.rot = 0
        self.stages = ["full", "enc", "cpu"] if self.hw[0] else ["cpu"]
        if self.hw[0]:
            self.rot = hwaccel.rotation(item)
            if self.rot and self.hw[0] == "nvenc":
                self.stages = ["enc", "cpu"]     # no GPU rotate filter for CUDA frames in ffmpeg 6.1
        # 2.6.1: VAAPI burn-in no longer needs overlay_vaapi (GPU decode -> hwdownload -> CPU
        # overlay -> hwupload), so the "full" stage is kept for every VAAPI server.
        if self.burn and self.hw[0] == "nvenc":
            self.stages = [x for x in self.stages if x != "full"] or ["enc", "cpu"]
        # Remux is stream copy, not a CPU HEVC encode, so it must keep a stage
        # (otherwise stages becomes [] and Session.start() IndexErrors on self.stage).
        if self.hevc and self.profile != "remux":
            self.stages = [x for x in self.stages if x != "cpu"]   # no CPU HEVC: the player steps down instead
        if not self.stages:
            self.stages = ["cpu"]
        self.stage_i = 0
        # 2.6.1: DV 8.1 / 7 and true mistagged HDR need a software tonemap.
        # A GPU-decode hop then software map was only ~1.0x; CPU decode + 1080
        # libplacebo + VAAPI encode is ~1.8x. Start at "enc" (keep "full" in
        # the list so a later sticky/retry can still use it). Heart of the
        # Beast is now classified as SDR, so it stays on the fast full path.
        if self.hw[0] == "vaapi" and "enc" in self.stages:
            from . import hdr as hdrmod
            kind = hdrmod.hdr_info(item, probe=True)
            if hdrmod.needs_software_tonemap(kind):
                self.stage_i = self.stages.index("enc")
        # 2.11.4 (MS-113): burning a caption track in means download -> CPU overlay -> upload
        # whatever the stage, so GPU decode buys nothing: measured on the Arc, "full" ran at
        # 0.97x at 4K (enc 1.56x) and 2.4x at 1080p (enc 2.9x). Start at "enc".
        if self.burn and self.hw[0] == "vaapi" and "enc" in self.stages:
            self.stage_i = max(self.stage_i, self.stages.index("enc"))
        self.fallbacks = []
        self.started_at = 0
        self.src_4k = is_4k_source(item) and item.get("media_type") == "video"
        self.busy = False          # 2.12.4: failed because the CPU was busy (HTTP 503 "server busy", not 500)
        self._slow_hold = 0        # 2.12.4: started_at of a slow run we decided to keep waiting on
        if bounds and not self.hevc:
            self.nseg = len(bounds)
        else:
            # An HEVC remux is cut by the hls muxer at -hls_time SEG, not at `bounds`,
            # so its segment count is the duration-based one even though bounds exist.
            self.nseg = max(1, math.ceil((item.get("duration") or SEG) / SEG))

    # --- ffmpeg -----------------------------------------------------------
    def _audio_track(self):
        auds = json.loads(self.item.get("audio_streams") or "[]")
        if self.audio_idx < len(auds):
            return auds[self.audio_idx] or {}
        return (auds[0] if auds else {}) or {}

    def _audio_out_channels(self):
        """2.2: keep 5.1/7.1 when the client asked for surround; otherwise stereo. Stereo sources stay stereo."""
        src = int((self._audio_track().get("channels") or 2) or 2)
        if src <= 2:
            return 2
        if int(getattr(self, "surr", 0) or 0) >= 6:
            return 8 if src >= 7 else 6
        return 2

    def _aac_audio_args(self, kbps=None):
        ch = self._audio_out_channels()
        if kbps is None:
            kbps = 640 if ch >= 7 else (384 if ch >= 6 else 192)
        return ["-c:a", "aac", "-ac", str(ch), "-b:a", "%dk" % kbps, "-ar", "48000"]

    def _audio_copy_or_aac(self, cmd):
        a = self._audio_track()
        src = int((a.get("channels") or 2) or 2)
        want = self._audio_out_channels()
        codec = (a.get("codec") or "").lower()
        if codec in ("aac", "mp3"):
            if src <= 2:
                cmd += ["-c:a", "copy"]
                return cmd
            if want >= 6 and src >= 6:
                cmd += ["-c:a", "copy"]
                return cmd
        # 2.4: bitstream-copy AC3/EAC3 into the HLS remux when the native player can passthrough.
        # DTS / TrueHD stay AAC here — those are played by Direct Play of the original file.
        if int(getattr(self, "acopy", 0) or 0) and codec in ("ac3", "eac3"):
            cmd += ["-c:a", "copy"]
            return cmd
        cmd += self._aac_audio_args()
        return cmd

    def _remux_cmd(self, start):
        """Copy the video, convert only the audio if needed; cut exactly at the probed keyframes.

        H.264 is remuxed to MPEG-TS. HEVC is remuxed to fMP4 (hls.js cannot play HEVC in MPEG-TS).
        """
        it = self.item
        b = self.bounds
        cmd = [config.FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "warning"]
        seek = 0.0
        # 2.8.4: start may still be a SEG count (HEVC remux playlist path used to skip
        # bounds_index). Never index past the keyframe list.
        if b:
            if start < 0:
                start = 0
            elif start >= len(b):
                start = bounds_index(b, start * SEG)
            start = max(0, min(int(start), len(b) - 1))
        if start > 0 and b:
            # ffmpeg seeks a little before -ss for formats with B-frames; +0.2 s lands exactly on keyframe b[start]
            seek = b[start] + 0.2
            cmd += ["-ss", "%.3f" % seek]
        cmd += ["-i", it["path"], "-map", "0:v:0", "-map", "0:a:%d?" % self.audio_idx, "-sn", "-dn", "-c:v", "copy"]
        if self.hevc:
            cmd += ["-tag:v", "hvc1"]
        cmd = self._audio_copy_or_aac(cmd)
        if self.hevc:
            # HLS fMP4, split on keyframes near SEG; init + m4s, same layout as a HEVC transcode.
            cmd += ["-max_muxing_queue_size", "4096", "-f", "hls", "-hls_time", str(int(SEG)),
                    "-hls_list_size", "0", "-hls_segment_type", "fmp4",
                    "-hls_fmp4_init_filename", "init%d.mp4" % start,
                    "-hls_segment_options", "movflags=+frag_discont",
                    "-hls_flags", "temp_file+independent_segments",
                    "-start_number", str(start), "-output_ts_offset", "%.3f" % seek,
                    "-hls_segment_filename", str(self.dir / "seg%d.m4s"),
                    str(self.dir / "ffmpeg.m3u8")]
            return cmd
        # split points relative to the first packet; -0.25 s so float rounding can never skip a keyframe
        times = ["%.3f" % max(0.05, t - b[start] - 0.25) for t in b[start + 1:]]
        cmd += ["-max_muxing_queue_size", "4096", "-f", "segment", "-segment_format", "mpegts"]
        if times:
            cmd += ["-segment_times", ",".join(times)]
        else:
            cmd += ["-segment_time", "100000"]
        cmd += ["-segment_start_number", str(start), "-segment_list", str(self.dir / ("list%d.csv" % start)),
                "-segment_list_type", "csv", "-output_ts_offset", "%.3f" % seek,
                str(self.dir / "seg%d.ts")]
        return cmd

    @property
    def stage(self):
        if not self.stages:
            return "cpu"
        i = min(max(0, self.stage_i), len(self.stages) - 1)
        return self.stages[i]

    @property
    def encoder(self):
        """'cpu' or the hardware method this run uses."""
        return "cpu" if self.profile == "remux" or self.stage == "cpu" else self.hw[0]

    def _fallback(self, seg, reason, hard=True):
        """The GPU run failed: log it, move to the next stage and restart at `seg`.

        2.12.4 (MS-120): `hard` = ffmpeg errored or exited non-zero (a real hardware failure, sticky as before).
        A slow start (hard=False) is only sticky when the same stream's previous start on this stage was slow
        too. And a stream never moves onto a busy CPU: it fails with "server busy" instead.
        """
        method, dev = self.hw
        old = self.stage
        nxt_stage = self.stages[self.stage_i + 1] if self.stage_i + 1 < len(self.stages) else None
        if nxt_stage in ("enc", "cpu") and cpu_busy(exclude=self):
            self.fallbacks.append({"stage": old, "reason": reason[:300], "at": int(time.time()), "busy": True})
            self.failed = BUSY_MESSAGE
            self.busy = True
            log.warning("transcode %s: %s stage %s failed (%s); not moving to %s: the CPU is busy (load %.2f per thread) -> server busy",
                        self.sid, method, old, reason[:200], nxt_stage, cpu_load())
            self.stop()
            return
        if not self.hevc:      # an HEVC-only problem must not take the card away from H.264 streams
            hwaccel.note_failure(method, dev, old, reason)
        self.fallbacks.append({"stage": old, "reason": reason[:300], "at": int(time.time())})
        if self.stage_i + 1 >= len(self.stages):
            # 1.5.3: HEVC 2K/4K has no CPU stage -- the session fails and the player switches to H.264
            self.failed = reason[:300]
            log.warning("transcode %s: %s stage %s failed (%s), no more stages", self.sid, method, old, reason[:200])
            try:                                                       # 2.7.6: an admin alert on the phone
                from . import push
                push.emit("transcode_failed", "A video could not be converted",
                          "%s: %s" % ((self.item.get("title") or "")[:80], reason[:160]),
                          {"item": self.item.get("id"), "method": str(method)[:20], "stage": str(old)[:20]},
                          key=self.item.get("id"))
            except Exception:
                pass
            self.stop()
            return
        self.stage_i += 1
        nxt = "CPU" if self.stage == "cpu" else "CPU decode + %s encode" % method
        sticky = hard or note_slow(self.sid, old) >= 2
        log.warning("transcode %s: %s stage %s failed (%s) -> %s (%s)",
                    self.sid, method, old, reason[:200], nxt,
                    "sticky for this stream" if sticky else "this run only; the next start tries %s again" % old)
        if sticky:
            remember_stage(self.sid, self.stage, reason, failed=old, hard=hard)
        back = None if sticky else self.stage_i - 1
        self._soft_back = None
        self.start(seg)
        self._soft_back = back       # 2.12.4: not sticky -> this stream's next start (a seek) tries `old` again

    def stall_limit(self):
        """2.12.4: seconds a GPU run may go without its first segment before it counts as slow."""
        if self.stage != "cpu" and (getattr(self, "src_4k", False) or other_hw_live(self) > 0):
            return HW_STALL_BUSY_S
        return HW_STALL_S

    def _slow_start(self, n):
        """2.12.4 (MS-120 ask 1-3): ffmpeg is alive but has no segment after stall_limit(). Slow is not failed.

        - `full`: move to CPU decode only when the CPU is idle, and only for this run (sticky only if the
          stream's previous full start was slow as well). With a busy CPU, keep the GPU run going.
        - `enc` (or anything whose next stage is libx264): never software-decode a 4K source because of a
          timeout, and never onto a busy CPU; keep waiting (the player steps down if it must).
        """
        limit = self.stall_limit()
        reason = "no output after %ds" % limit
        nxt = self.stages[self.stage_i + 1] if self.stage_i + 1 < len(self.stages) else None
        hold = None
        if nxt is None:
            hold = "no other stage"
        elif cpu_busy(exclude=self):
            hold = "the CPU is busy (load %.2f per thread)" % cpu_load()
        elif nxt == "cpu" and self.src_4k:
            hold = "a 4K source is never decoded in software because of a slow start"
        if hold:
            if self._slow_hold != self.started_at:
                self._slow_hold = self.started_at
                note_slow(self.sid, self.stage)
                log.warning("transcode %s: %s stage %s slow (%s), ffmpeg still running: staying on %s because %s",
                            self.sid, self.encoder, self.stage, reason, self.stage, hold)
            return False
        self._fallback(n, reason, hard=False)
        return True

    def _log_tail(self, n=3, joiner=" | "):
        try:
            lines = [l for l in (self.dir / "ffmpeg.log").read_text(errors="replace").splitlines() if l.strip()]
            return joiner.join(lines[-n:]) or "ffmpeg exited"
        except OSError:
            return "ffmpeg exited"

    def _start_with_backoff(self, n):
        if self.last_rc not in (None, 0) and time.time() - (self.started_at or 0) < 8:
            time.sleep(HW_RETRY_BACKOFF_S)
        if getattr(self, "destroyed", False):
            return
        self.start(n)

    def _handle_not_running(self, n):
        """ffmpeg is not running and segment n is not ready: seek, one hardware retry, or sticky fallback."""
        rc = self._reap(planned=False)
        if self.failed or getattr(self, "destroyed", False):
            return
        # 2.6.5: a CPU fallback that is rate-limited must not be killed and relaunched.
        if restart_blocked(self):
            return
        died_empty = (self.started_at and self.profile != "remux" and not self._has_output())
        unexpected = (self.started_at and not self._planned_stop
                      and (died_empty or (rc not in (None, 0) and rc is not True)))
        if self.profile == "remux" or self.stage == "cpu" or not self.hw[0]:
            self._start_with_backoff(n)
            return
        if unexpected:
            reason = self._log_tail(8) or "ffmpeg exited"
            used = self.hw_retries.get(self.stage, 0)
            if used < HW_RETRY_MAX:
                self.hw_retries[self.stage] = used + 1
                log.warning("transcode %s: %s stage %s exited (%s), retrying hardware once after %.1fs",
                            self.sid, self.encoder, self.stage, reason[:200], HW_RETRY_BACKOFF_S)
                time.sleep(HW_RETRY_BACKOFF_S)
                if getattr(self, "destroyed", False) or self.failed:
                    return
                self.start(n)
                return
            self._fallback(n, reason)
            return
        self.start(n)

    def _cmd(self, start):
        if self.profile == "remux":
            return self._remux_cmd(start)
        it = self.item
        maxh, vk, ak = PROFILES.get(self.base, PROFILES["720p"])
        audio_only = self.profile == "audio" or not it.get("vcodec")
        box = None          # 1.5.3: 2K / 4K -- explicit output size fitted into the box
        if self.base in HIRES and not audio_only:
            vk = video_kbps(it, self.base, self.hevc, self.stage == "cpu")
            sw, sh = it.get("width") or 0, it.get("height") or 0
            if self.rot in (90, 270):
                sw, sh = sh, sw
            bw, bh = HIRES[self.base] if self.stage != "cpu" else CPU_FALLBACK_BOX
            box = fit_box(sw, sh, bw, bh)
        t0 = start * SEG
        in_ss, out_ss = accurate_seek_args(t0)
        cmd = [config.FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "warning"]
        hw = None
        if not audio_only and self.stage != "cpu":
            src_h = it.get("height") or maxh
            h = min(maxh, src_h) if src_h else maxh
            hk = vk
            if src_h and src_h < maxh:
                hk = max(600, int(vk * (src_h / maxh) ** 1.5))
            if box:
                h, hk = box[1], vk
            else:
                cap_k = source_cap_kbps(it, self.base)      # 2.7.3: near the source's own bitrate, never double it
                if cap_k:
                    hk = min(hk, cap_k)
            hw = hwaccel.stage_args(self.hw[0], self.hw[1], self.stage, h, hk, self.rot,
                                    width=box[0] if box else None, codec="hevc" if self.hevc else "h264",
                                    hdr=hdr_kind(it), item=it)
            cmd += hw[0]
        elif config.HWACCEL and not audio_only:
            cmd += ["-hwaccel", config.HWACCEL]
        burn = int(getattr(self, "burn", 0) or 0) if not audio_only else 0
        # 2.6.1: the burn chain hwuploads after a CPU overlay. Decoder and filters must share
        # ONE VAAPI device (two devices = solid green picture on the Arc).
        if burn and hw and self.hw[0] == "vaapi" and self.stage == "full":
            n_pre = len(hw[0])
            cmd = cmd[:len(cmd) - n_pre] + hwaccel.vaapi_one_device(hw[0], self.hw[1])
        cmd += in_ss + ["-i", it["path"]] + out_ss
        if audio_only:
            cmd += ["-map", "0:a:%d?" % self.audio_idx, "-vn", "-sn", "-dn"]
        elif burn:
            # 2.3: burn a PGS / VobSub (or other image) subtitle. Text subs stay soft and still use -sn.
            src_h = it.get("height") or maxh
            h = min(maxh, src_h) if src_h else maxh
            if src_h and src_h < maxh and not box:
                vk = max(600, int(vk * (src_h / maxh) ** 1.5))
            if not box:
                _ck = source_cap_kbps(it, self.base)      # 2.7.3: near the source's own rate
                if _ck:
                    vk = min(vk, _ck)
            ow, oh = hwaccel.output_size(it, h, box, getattr(self, "rot", 0))
            if hw:
                base_vf = hw[1]
            else:
                # 2.6.1: CPU burn keeps the HDR tone-map (and the fitted 2K/4K box)
                base_vf = (hwaccel.software_scale(box[1], box[0], hdr=hdr_kind(it), item=it) if box
                           else hwaccel.software_scale(h, hdr=hdr_kind(it), item=it))
            method = self.hw[0] if (hw and self.stage != "cpu") else "cpu"
            fc = hwaccel.burn_filter_complex(self.stage if hw else "cpu", method or "cpu",
                                             ow, oh, burn, base_video_f=base_vf,
                                             lead_s=float(out_ss[1]) if out_ss else 0)
            cmd += ["-filter_complex", fc, "-map", "[vout]", "-map", "0:a:%d?" % self.audio_idx, "-dn"]
            if hw:
                cmd += hw[2] + ["-force_key_frames", "expr:gte(t,n_forced*%g)" % SEG, "-g", "%d" % int(SEG * 30)]
            else:
                cmd += ["-c:v", "libx264", "-preset", config.X264_PRESET, "-profile:v", "high",
                        "-level:v", "4.1", "-crf", "21", "-maxrate", "%dk" % vk, "-bufsize", "%dk" % (vk * 2),
                        "-force_key_frames", "expr:gte(t,n_forced*%g)" % SEG, "-sc_threshold", "0",
                        "-g", "%d" % int(SEG * 30)]
        else:
            cmd += ["-map", "0:v:0", "-map", "0:a:%d?" % self.audio_idx, "-sn", "-dn"]
            src_h = it.get("height") or maxh
            h = min(maxh, src_h) if src_h else maxh
            # scale bitrate down for small sources
            if src_h and src_h < maxh and not box:      # 1.5.4: 2K/4K already sized for the fitted box
                vk = max(600, int(vk * (src_h / maxh) ** 1.5))
            if not box:
                _ck = source_cap_kbps(it, self.base)      # 2.7.3: near the source's own rate
                if _ck:
                    vk = min(vk, _ck)
            if box:
                vf = hwaccel.software_scale(box[1], box[0], hdr=hdr_kind(it), item=it)
            else:
                vf = hwaccel.software_scale(h, hdr=hdr_kind(it), item=it)
            if hw:
                cmd += ["-vf", hw[1]] + hw[2] + ["-force_key_frames", "expr:gte(t,n_forced*%g)" % SEG, "-g", "%d" % int(SEG * 30)]
            else:
                cmd += ["-vf", vf, "-c:v", "libx264", "-preset", config.X264_PRESET, "-profile:v", "high",
                        "-level:v", "4.1", "-crf", "21", "-maxrate", "%dk" % vk, "-bufsize", "%dk" % (vk * 2),
                        "-force_key_frames", "expr:gte(t,n_forced*%g)" % SEG, "-sc_threshold", "0",
                        "-g", "%d" % int(SEG * 30)]
        cmd += self._aac_audio_args(ak if self._audio_out_channels() <= 2 else None)
        cmd += ["-max_muxing_queue_size", "2048",
                "-f", "hls", "-hls_time", "%g" % SEG, "-hls_list_size", "0"]
        if self.hevc:
            # frag_discont: tfdt carries the real time (with -output_ts_offset); without it every run starts at 0
            # and a seek lands at the wrong place in hls.js.  The init segments of all runs are then identical.
            cmd += ["-hls_segment_type", "fmp4", "-hls_fmp4_init_filename", "init%d.mp4" % start,
                    "-hls_segment_options", "movflags=+frag_discont"]
        else:
            # 1.5.4: -muxdelay/-muxpreload 0 -- the MPEG-TS muxer otherwise starts every run ~1.4 s late (seg88 began at
            # 529.4 instead of 528.0).  Now each segment starts on its playlist time (first DTS = t0 - one B-frame).
            cmd += ["-hls_segment_type", "mpegts", "-muxdelay", "0", "-muxpreload", "0"]
        cmd += ["-hls_flags", "temp_file+independent_segments", "-start_number", str(start),
                "-output_ts_offset", "%.3f" % t0,
                "-hls_segment_filename", str(self.dir / ("seg%d." + self.ext)), str(self.dir / "ffmpeg.m3u8")]
        return cmd

    def start(self, seg, seek=False):
        # 2.6.5: do not kill a running encode only to find we are backing off.
        if getattr(self, "destroyed", False):
            return
        # 2.6.7: do not tear down a live mid-watch encode to honor start=0 / seg0.
        # If ffmpeg already exited, restart at the playhead, not at the opening.
        if self._should_ignore_backward(seg):
            if self.running() or (self.proc is not None and self.proc.poll() is None):
                log.info("transcode %s: ignoring backward start at %d (start %d last_req %d)",
                         self.sid, max(0, int(seg or 0)), self.start_seg, self.last_req)
                return
            seg = self._clamp_start(seg)
        if restart_blocked(self):
            remain = max(0.0, restart_blocked_until(self) - time.time())
            log.warning("transcode %s: backing off restart for %.0fs (too many empty starts)",
                        self.sid, remain)
            return
        self.stop()
        if getattr(self, "destroyed", False):
            return
        if getattr(self, "_soft_back", None) is not None:
            log.info("transcode %s: back to %s after a one-off slow start on it", self.sid, self.stages[self._soft_back])
            self.stage_i = self._soft_back
            self._soft_back = None
        try:
            from . import preload
            preload.yield_to_playback(item_id=self.item.get("id"), keep_sid=self.sid)
        except Exception:
            pass
        if self.profile == "remux":
            # a partly written segment from the killed run must not be served
            for f in self.dir.glob("seg*.ts"):
                if not self._ready(int(f.stem[3:])):
                    f.unlink(missing_ok=True)
            (self.dir / ("list%d.csv" % seg)).unlink(missing_ok=True)
        self.start_seg = seg
        if self.stage == "full" and getattr(self, "src_4k", False) and self.hw[0]:
            wait_4k_turn(self)        # 2.12.4 (MS-120 ask 4): one 4K GPU start at a time
            if getattr(self, "destroyed", False):
                return
        self.started_at = time.time()
        self._out_seen = False
        self._slow_hold = 0
        self._slow_n = None
        cmd = self._cmd(seg)
        log.info("transcode %s start seg %d [%s/%s]: %s", self.sid, seg, self.encoder, self.stage, " ".join(cmd))
        # 2.6.5: destroy() may have removed the session dir between stop() and here.
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            errf = open(self.dir / "ffmpeg.log", "ab")
        except OSError as e:
            log.warning("transcode %s: cannot open ffmpeg.log (%s)", self.sid, e)
            return
        self._planned_stop = False
        self.last_rc = None
        self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=errf, start_new_session=True)
        errf.close()
        self.paused = False
        note_empty_start(self, seek=seek)

    def stop(self):
        p = self.proc
        self._planned_stop = True
        if p and p.poll() is None:
            try:
                if self.paused:
                    os.killpg(p.pid, signal.SIGCONT)
                p.terminate()
                p.wait(timeout=5)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass
        self.proc = None
        self.paused = False
        for f in self.dir.glob("*.tmp"):
            f.unlink(missing_ok=True)

    def _journal_ffmpeg(self, rc):
        """Copy the last lines of ffmpeg.log into the journal, then leave the file in place."""
        tail = self._log_tail(LOG_TAIL_N, joiner="\n")
        log.warning("transcode %s: ffmpeg exited rc=%s [%s/%s]\n%s",
                    self.sid, rc, self.encoder, self.stage, tail or "(ffmpeg.log empty)")

    def _reap(self, planned=False):
        """If ffmpeg has exited, journal its stderr on an unexpected non-zero exit. Returns rc or None if running/absent."""
        p = self.proc
        if p is None:
            return self.last_rc
        rc = p.poll()
        if rc is None:
            return None
        self.proc = None
        self.paused = False
        self.last_rc = rc
        if not planned and not self._planned_stop and rc != 0:
            self._journal_ffmpeg(rc)
        return rc

    def _should_ignore_backward(self, seg):
        """True when `seg` would rewind a mid-watch session to an earlier start.

        The generated HLS playlist always lists segments from 0, so ExoPlayer
        (and other VOD clients) can request seg0 or a playlist with start=0
        while the viewer is an hour in. Restarting there kills the playhead
        encode and the player falls over.
        """
        # 2.9.1: the web player's playlist lists the whole film (full=1), so an earlier segment is the viewer
        # seeking back, not a stray request for the first URI. It was refused, the player showed a network
        # error, and it only got its picture back by starting a new stream at a lower quality.
        if getattr(self, "full_list", False):
            return False
        seg = max(0, int(seg or 0))
        # Compare to start_seg, not last_req: a playlist reload with the
        # original start=2021 must not look like a rewind just because the
        # player has since requested later segments.
        return seg + BACKWARD_SLACK < int(self.start_seg or 0)

    def _clamp_start(self, seg):
        """Keep a late playhead when a playlist reload arrives with start=0."""
        seg = max(0, min(int(seg or 0), max(0, self.nseg - 1)))
        if self._should_ignore_backward(seg):
            keep = max(int(self.start_seg or 0), int(self.last_req or 0))
            keep = max(0, min(keep, max(0, self.nseg - 1)))
            log.info("transcode %s: keeping start at %d instead of %d (last_req %d)",
                     self.sid, keep, seg, self.last_req)
            return keep
        return seg

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def highest_done(self):
        """Highest contiguous finished segment of the current run.

        housekeep deletes segments older than last_req-40, so a walk from
        start_seg would stop immediately and return -1. That both disabled
        AHEAD_PAUSE (ffmpeg kept running far ahead) and could restart ffmpeg
        (live 4K test, 2026-11-25 ~8:50 AM MST).
        """
        nums = []
        for f in self.dir.glob("seg*." + self.ext):
            try:
                nums.append(int(f.stem[3:]))
            except ValueError:
                continue
        if not nums:
            return -1
        cand = [n for n in nums if n >= self.start_seg]
        if not cand:
            return -1
        n = min(cand)
        # 2.6.7: leftovers from a previous run (segs 2021+ after a restart at 0)
        # must not count as this run's output, or housekeep pauses the new
        # encode as "ahead" before seg 0 is written.
        if n > self.start_seg:
            prune_floor = self.start_seg
            if self.last_req:
                prune_floor = max(self.start_seg, self.last_req - 40)
            if n > prune_floor:
                return -1
        hi = -1
        while (self.dir / ("seg%d.%s" % (n, self.ext))).exists():
            hi = n
            n += 1
        return hi

    def _has_output(self):
        """2.10.0: True once this ffmpeg run has written a segment, and it stays True for the run.

        The stall checks used to ask "is the run's first segment on disk?". housekeep() deletes segments more
        than 40 behind the playhead, so twenty minutes into a film the answer was "no" for a healthy run, and
        one request for a segment that was not there got the video card blamed and the film restarted.
        """
        if getattr(self, "_out_seen", False):
            return True
        if self._ready(self.start_seg) or self.highest_done() >= 0:
            self._out_seen = True
            return True
        return False

    def _pruned(self, n):
        """2.10.0: segment n was made by this run and has since been deleted by housekeep()."""
        return (int(self.start_seg or 0) <= n < int(self.last_req or 0) - 40
                and not self.seg_path(n).exists() and self._has_output())

    def seg_path(self, n):
        return self.dir / ("seg%d.%s" % (n, self.ext))

    def _ready(self, n):
        if self.profile != "remux" or self.hevc:
            # with hls temp_file the .ts/.m4s appears only once complete (HEVC remux uses the same muxer)
            return self.seg_path(n).exists()
        # segment muxer: a segment is complete once it is listed in the csv of the run that made it
        name = "seg%d.ts," % n
        if not self.seg_path(n).exists():
            return False
        for lf in self.dir.glob("list*.csv"):
            try:
                if any(line.startswith(name) for line in lf.read_text().splitlines()):
                    return True
            except OSError:
                pass
        return False

    def get_segment(self, n, timeout=60):
        self.last_access = time.time()
        # 2.6.7: a stray seg0 from the VOD playlist must not move last_req
        # back to 0 or restart ffmpeg at the opening.
        if self._should_ignore_backward(n):
            if self._ready(n):
                return self.seg_path(n)
            if self.running() or (self.proc is not None and self.proc.poll() is None):
                log.info("transcode %s: ignoring backward segment %d (start %d last_req %d)",
                         self.sid, n, self.start_seg, self.last_req)
                return None
            n = self._clamp_start(n)
        # 2.10.0: a segment far behind the playhead that housekeep() already deleted. That is the viewer seeking
        # back inside the list: restart there, on the same stage. One exception: on the short list, the list's
        # first entry is what players ask for by mistake long after the start (see _should_ignore_backward, which
        # does not cover a session that began at 0): refuse that and leave the running encode and last_req alone.
        pruned = self.running() and self._pruned(n)
        if pruned and not getattr(self, "full_list", False) and n <= int(self.start_seg or 0) + 1:
            log.info("transcode %s: ignoring request for deleted segment %d (start %d last_req %d)",
                     self.sid, n, self.start_seg, self.last_req)
            return None
        self.last_req = n
        with self.lock:
            if self._ready(n):
                # A ready segment must not SIGCONT a paused ffmpeg: players re-request
                # already-buffered segments often enough to cancel AHEAD_PAUSE.
                return self.seg_path(n)
            hi = self.highest_done()
            if not self.running():
                # Do not relaunch the same failing GPU stage in a loop (that flipped the badge).
                # 2.6.7: if ffmpeg died mid-watch, restart at the playhead, not at a stray 0.
                self._handle_not_running(self._clamp_start(n))
            elif pruned or (n < self.start_seg and getattr(self, "full_list", False)):
                self.start(n, seek=True)  # 2.9.1: a real seek back (see _should_ignore_backward); 2.10.0: also to a deleted segment
            elif n < self.start_seg:
                # A live encode already started later; do not rewind for seg0.
                pass
            elif (n - max(hi, self.start_seg)) * SEG > RESTART_AHEAD_S:
                self.start(n)
            self._resume_if_needed()
        deadline = time.time() + timeout
        while time.time() < deadline:
            if self._ready(n):
                if self.stage != "cpu" and getattr(self, "_slow_n", None) is None:
                    self._slow_n = 0
                    clear_slow(self.sid, self.stage)   # 2.12.4: this stage made output; a later slow start is a first again
                return self.seg_path(n)
            if self.failed or getattr(self, "destroyed", False):
                return None
            if not self.running():
                if self._ready(n):
                    return self.seg_path(n)
                if self.failed or getattr(self, "destroyed", False) or restart_blocked(self):
                    return None
                with self.lock:
                    if not self.running() and not self._ready(n) and not self.failed and not getattr(self, "destroyed", False):
                        self._handle_not_running(n)
                # 2.6.5: only extend the wait when a new process actually started.
                # A backoff/no-op must not loop forever by pushing the deadline out.
                if self.running():
                    deadline = max(deadline, time.time() + timeout)
                continue
            # 2.8.9: not while restarts are rate-limited. _fallback() restarts ffmpeg, a blocked restart leaves
            # started_at as it was, and the next pass blamed the next stage too: full -> enc -> CPU in a millisecond.
            # 2.12.4: the limit is stall_limit() (45 s for a 4K source or a busy GPU) and a slow run is handled by
            # _slow_start(), which may keep it going instead of moving the stream onto the CPU.
            if (self.stage != "cpu" and self.profile != "remux" and self._slow_hold != self.started_at
                    and time.time() - self.started_at > self.stall_limit()
                    and not self._has_output() and not restart_blocked(self)):
                moved = False
                with self.lock:
                    if (self.stage != "cpu" and not self._has_output() and self._slow_hold != self.started_at
                            and time.time() - self.started_at > self.stall_limit() and not restart_blocked(self)):
                        moved = self._slow_start(n)
                if moved:
                    deadline = max(deadline, time.time() + timeout)
                continue
            time.sleep(0.1)
        return None

    def get_init(self, hint=0, timeout=60):
        """1.5.3 (HEVC, fMP4): the init segment.  Each ffmpeg run writes its own init<start>.mp4 (same encoder
        settings, so any of them fits every segment); serve one whose first segment is done, else start a run at
        the player's start segment and wait for it."""
        self.last_access = time.time()
        with self.lock:
            done = [f for f in self.dir.glob("init*.mp4") if f.stem[4:].isdigit() and self._ready(int(f.stem[4:]))]
            if done:
                return max(done, key=lambda f: f.stat().st_mtime)
            # 2.13.1: a long-running encode has had its first segment deleted by housekeep(), but its init file
            # is still there and fits every segment. Serve it. Going through get_segment(start_seg) instead
            # failed the init reload of any seek outside the buffer (500), or restarted the encode at its old start.
            cur = self.dir / ("init%d.mp4" % int(self.start_seg or 0))
            try:
                alive = self.proc is not None and self.proc.poll() is None
                if alive and self._has_output() and cur.stat().st_size > 0:
                    return cur
            except OSError:
                pass
            if not self.running() and not self.failed and not getattr(self, "destroyed", False):
                self._handle_not_running(self._clamp_start(max(0, min(hint, self.nseg - 1))))
            first = self.start_seg
        if not self.get_segment(first, timeout):
            return None
        f = self.dir / ("init%d.mp4" % first)
        return f if f.exists() else None

    def _resume_if_needed(self):
        if self.paused and self.proc and self.proc.poll() is None:
            try:
                os.killpg(self.proc.pid, signal.SIGCONT)
            except Exception:
                pass
            self.paused = False

    def housekeep(self):
        """Throttle ffmpeg when far ahead; delete old segments."""
        if not self.running():
            return
        self._has_output()         # 2.10.0: note the run's output before old segments are deleted below
        hi = self.highest_done()
        try:
            ahead_s = (hi - self.last_req) * SEG if hi >= 0 else 0
            if not self.paused and ahead_s > AHEAD_PAUSE_S:
                os.killpg(self.proc.pid, signal.SIGSTOP)
                self.paused = True
                log.info("transcode %s pause (ahead %.0fs, last_req %d)", self.sid, ahead_s, self.last_req)
            elif self.paused and ahead_s < AHEAD_RESUME_S:
                os.killpg(self.proc.pid, signal.SIGCONT)
                self.paused = False
                log.info("transcode %s resume (ahead %.0fs, last_req %d)", self.sid, ahead_s, self.last_req)
        except Exception:
            pass
        for f in self.dir.glob("seg*." + self.ext):
            try:
                n = int(f.stem[3:])
            except ValueError:
                continue
            if n < self.last_req - 40:
                f.unlink(missing_ok=True)

    def destroy(self, reason=""):
        self.destroyed = True      # 1.5.3: a request still waiting on this session must not restart ffmpeg
        log.info("transcode %s destroy (%s)", self.sid, reason or "unspecified")
        self.stop()
        # ffmpeg.log has already been copied into the journal on an unexpected exit; now the dir can go
        shutil.rmtree(self.dir, ignore_errors=True)


_sessions = {}
_slock = threading.Lock()
# Per-stream fallback, keyed by session id (item + quality + audio + user). Survives a
# destroy/recreate (seek, idle retry, playlist reload) so the stream does not hop back to
# a GPU stage that just failed. Expires so a later, quieter playback can try full GPU again.
STICKY_S = 1800
_sticky = {}
_sticky_lock = threading.Lock()


def remember_stage(sid, stage, reason, failed="", hard=True):
    with _sticky_lock:
        _sticky[sid] = {"stage": stage, "failed": failed, "reason": (reason or "")[:300], "at": time.time(),
                        "hard": bool(hard)}
    log.info("transcode %s: sticky stage %s after %s failed (%s%s)", sid, stage, failed or "?", (reason or "")[:200],
             "" if hard else ", slow twice")


# 2.12.4 (MS-120): slow starts per stream and stage. A slow start makes the stage sticky only when the
# previous start of the same stream on that stage was slow too; output on the stage clears the count.
_slow = {}
SLOW_WINDOW_S = 600


def note_slow(sid, stage):
    """Count one slow start; returns how many in a row (within SLOW_WINDOW_S) this stream has had on `stage`."""
    now = time.time()
    with _sticky_lock:
        rec = _slow.get((sid, stage))
        n = (rec[0] + 1) if rec and now - rec[1] < SLOW_WINDOW_S else 1
        _slow[(sid, stage)] = (n, now)
    return n


def clear_slow(sid, stage=None):
    with _sticky_lock:
        for k in [k for k in _slow if k[0] == sid and (stage is None or k[1] == stage)]:
            _slow.pop(k, None)


def apply_sticky(session, fresh=False):
    """Start a recreated stream on the stage it last fell back to.

    2.12.4 (MS-120 ask 3): `fresh` = this session replaced the same player's previous stream (a quality step,
    another title). A slow-start stage is not carried into it: the new job starts on the GPU again. A hard
    failure (ffmpeg error) still is, except that a <=480p output from a 4K source never starts on libx264
    while the GPU's full stage is there to try."""
    with _sticky_lock:
        st = _sticky.get(session.sid)
    if not st:
        return
    if time.time() - st["at"] > STICKY_S:
        with _sticky_lock:
            _sticky.pop(session.sid, None)
        return
    if fresh and not st.get("hard", True):
        with _sticky_lock:
            _sticky.pop(session.sid, None)
        clear_slow(session.sid)
        log.info("transcode %s: new quality or title, starting on %s again (was %s after a slow start)",
                 session.sid, session.stage, st["stage"])
        return
    if (st["stage"] == "cpu" and getattr(session, "src_4k", False) and "full" in session.stages
            and PROFILES.get(session.base, (9999,))[0] <= 480 and st.get("failed") != "full"):
        log.info("transcode %s: not starting a 4K source on the CPU for %s; trying the GPU first", session.sid, session.base)
        return
    if st["stage"] in session.stages:
        session.stage_i = session.stages.index(st["stage"])
        if st.get("reason"):
            session.fallbacks.append({"stage": st.get("failed") or "full", "reason": st["reason"],
                                      "at": int(st["at"]), "sticky": True})
        log.info("transcode %s: staying on %s (%s)", session.sid, session.stage, st["reason"][:200])


def normalize_player(player_id):
    s = "".join(c for c in (player_id or "") if c.isalnum() or c in "-_")
    return s[:64]


def session_id(item_id, profile, audio_idx, user_id, player_id="", surr=0, burn=0, acopy=0):
    surr = 6 if int(surr or 0) >= 6 else 0
    burn = int(burn or 0)
    acopy = 1 if int(acopy or 0) else 0
    return hashlib.sha1(("%s|%s|%s|%s|%s|%s|%s|%s" % (item_id, profile, audio_idx, user_id, normalize_player(player_id), surr, burn, acopy)).encode()).hexdigest()[:16]


PEER_PLAYER_PREFIX = "fedpeer-"        # 2.7: player ids of streams for another MOXMUS server's people
PEER_LIVE_S = 45


def peers_blocked():
    """2.7: True when a new shared-server stream must wait so local viewers keep a free transcode slot.
    Live streams are never killed by this; it only refuses to start another one for a peer."""
    now = time.time()
    cap = max_transcodes()
    live = [x for x in list(_sessions.values())
            if not getattr(x, "destroyed", False) and now - (x.last_access or 0) < PEER_LIVE_S]
    reserve = 1 if cap > 1 else 0
    return sum(session_cost(x) for x in live) >= cap - reserve      # 2.12.4: in cost units


def max_transcodes():
    """Server-wide transcode limit, in GPU cost units (2.12.4: a 4K-source transcode is 1, a 1440p-or-smaller
    one 1/2, remux 0; without a GPU each transcode is 1). Setting max_transcodes wins, then MS_MAX_TRANSCODES,
    then suggested_max_transcodes() for the detected video card."""
    try:
        from . import settings
        raw = settings.get("max_transcodes")
        if raw not in (None, ""):
            n = int(raw)
            if 1 <= n <= 32:
                return n
    except (ValueError, TypeError, Exception):
        pass
    if os.environ.get("MS_MAX_TRANSCODES"):
        return config.MAX_TRANSCODES
    try:
        return suggested_max_transcodes()[0]
    except Exception:
        return config.MAX_TRANSCODES


def suggested_max_transcodes():
    """2.12.4 (MS-120 ask 7): (limit, why) for the detected video card. Only measured cases differ from the
    old default 4: an AMD iGPU with <= 4 GB of video memory (Ryzen 5 3500U / Vega 8, 3 GB) holds two 4K
    transcodes at real time; the third ran every stream at 0.67x with VRAM 96 % full."""
    try:
        m, d = hwaccel.active()
    except Exception:
        m, d = None, None
    if not m:
        return config.MAX_TRANSCODES, "no video card in use (CPU transcoding)"
    vram = hwaccel.vram_total(d) if m == "vaapi" else 0
    if m == "vaapi" and hwaccel.small_vram(d):
        return 2, "%s with %.0f GB of video memory: two 4K transcodes at once" % (hwaccel.card_name(d) or "AMD GPU", vram / 1073741824.0)
    return config.MAX_TRANSCODES, "%s" % (hwaccel.card_name(d) or m)


def gpu_load(exclude=None):
    """2.12.4: cost units used by live sessions (see session_cost)."""
    used = 0.0
    for x in list(_sessions.values()):
        if x is exclude or getattr(x, "destroyed", False) or getattr(x, "failed", False):
            continue
        used += session_cost(x)
    return used


def other_hw_live(sess):
    """2.12.4: other running GPU sessions (they slow a new GPU start down)."""
    n = 0
    for x in list(_sessions.values()):
        if x is sess or getattr(x, "destroyed", False) or getattr(x, "failed", False):
            continue
        try:
            if x.encoder != "cpu" and x.running():
                n += 1
        except Exception:
            continue
    return n


def cpu_load():
    """1-minute load average per CPU thread."""
    try:
        return os.getloadavg()[0] / float(os.cpu_count() or 1)
    except (OSError, AttributeError):
        return 0.0


def cpu_busy(exclude=None):
    """2.12.4 (MS-120 ask 2): True when moving a stream's video onto the CPU would starve the host:
    the load is high, or another stream is already decoding a 4K source on the CPU."""
    if cpu_load() >= CPU_BUSY_LOAD:
        return True
    for x in list(_sessions.values()):
        if x is exclude or getattr(x, "destroyed", False) or getattr(x, "failed", False):
            continue
        try:
            if getattr(x, "src_4k", False) and x.stage in ("enc", "cpu") and x.profile != "remux" and x.running():
                return True
        except Exception:
            continue
    return False


def bottleneck():
    """2.12.4 (MS-120 ask 6): what limits transcoding right now: "gpu", "cpu" or "" (neither)."""
    cpu = cpu_load() >= 0.85 or any(getattr(x, "src_4k", False) and getattr(x, "stage", "") in ("enc", "cpu")
                                     and not getattr(x, "destroyed", False) and getattr(x, "profile", "") != "remux"
                                     for x in list(_sessions.values()))
    gpu = False
    try:
        m, d = hwaccel.active()
        if m:
            gpu = gpu_load() >= max_transcodes() or (hwaccel.vram_used_pct(d) or 0) >= 90
    except Exception:
        pass
    return "cpu" if cpu else ("gpu" if gpu else "")


def admit(item, profile, player_id=""):
    """2.12.4 (MS-120 ask 7, Nase 2026-12-05): THE at-cap rule. A new stream that would take the server past
    max_transcodes() (in cost units) is refused with ServerBusy right away: the newcomer is not stepped down
    and nobody else's film is stopped. Sessions already past IDLE_KILL_S are cleaned up first. Call with
    _slock held."""
    now = time.time()
    for k, x in list(_sessions.items()):
        if now - (x.last_access or 0) > IDLE_KILL_S:
            x.destroy("idle")
            _sessions.pop(k, None)
    live = [x for x in _sessions.values() if not getattr(x, "destroyed", False) and not getattr(x, "failed", False)]
    if not live:
        return
    try:
        hw_on = bool(hwaccel.active()[0])
    except Exception:
        hw_on = False
    need = stream_cost(item, profile, hw_on)
    used = gpu_load()
    cap = max_transcodes()
    if used + need > cap + 1e-6:
        log.warning("transcode limit reached (%.1f of %d used, %s %s needs %.1f): server busy for player %s",
                    used, cap, (item.get("title") or "?")[:60], profile, need, normalize_player(player_id) or "-")
        raise ServerBusy()


def max_4k_transcodes():
    """2.7.10: how many 2160p transcodes may run at once on this server (setting max_4k_transcodes, default 2, 1 to 8)."""
    try:
        from . import settings
        raw = settings.get("max_4k_transcodes")
        if raw not in (None, ""):
            n = int(raw)
            if 1 <= n <= 8:
                return n
    except (ValueError, TypeError, Exception):
        pass
    return MAX_4K_DEFAULT


def count_4k(exclude_user=None, exclude_player="", exclude_prefix=""):
    """Live 2160p transcode sessions, not counting the viewer's own (a quality switch replaces it)."""
    n = 0
    with _slock:
        for x in list(_sessions.values()):
            if getattr(x, "base", "") != "2160p" or getattr(x, "destroyed", False) or getattr(x, "failed", False):
                continue
            pid = getattr(x, "player_id", "") or ""
            if exclude_prefix and pid.startswith(exclude_prefix):
                continue
            if exclude_user is not None and x.user_id == exclude_user and pid == exclude_player:
                continue
            n += 1
    return n


def limit_4k(profile, user_id=None, player_id="", exclude_prefix=""):
    """2.7.10: a 2160p request beyond this server's 4K limit steps down to 1440p (HEVC kept), so a busy card is shared
    instead of every 4K stream dropping below real time. Anything else is returned untouched."""
    base, vc = split_profile(profile)
    if base != "2160p":
        return profile
    if count_4k(user_id, normalize_player(player_id), exclude_prefix) < max_4k_transcodes():
        return profile
    log.info("4K transcodes at the limit (%d): %s steps down to 1440p", max_4k_transcodes(), profile)
    return "1440p" + (".hevc" if vc == "hevc" else "")


# 2.6.5: empty-start bookkeeping survives destroy/recreate (same session id)
# so a client that closes and re-requests cannot tight-loop ffmpeg on one file.
_sid_empty_starts = {}
_sid_backoff_until = {}
_sid_empty_seg = {}          # 2.8.9: where the last counted start was
_restart_guard_lock = threading.Lock()


def _trim_times(times, now, window):
    return [t for t in (times or []) if now - t < window]


def restart_blocked_until(session):
    """Epoch seconds until this session (or its sid) may start ffmpeg again."""
    now_sid = getattr(session, "sid", "") or ""
    sess_until = getattr(session, "_backoff_until", 0) or 0
    with _restart_guard_lock:
        sid_until = _sid_backoff_until.get(now_sid, 0) or 0
    return max(sess_until, sid_until)


def restart_blocked(session, now=None):
    now = time.time() if now is None else now
    return restart_blocked_until(session) > now


def note_empty_start(session, now=None, seek=False):
    """Record a start that has no segment yet. After EMPTY_RESTART_MAX in
    EMPTY_RESTART_WINDOW_S, further starts for this session id back off."""
    now = time.time() if now is None else now
    try:
        has_out = session._has_output() or session.highest_done() >= session.start_seg
    except OSError:
        has_out = False
    if has_out:
        return
    sid = getattr(session, "sid", "") or ""
    seg = int(getattr(session, "start_seg", 0) or 0)
    rec = _trim_times(getattr(session, "_empty_starts", []) or [], now, EMPTY_RESTART_WINDOW_S)
    with _restart_guard_lock:
        times = _trim_times(_sid_empty_starts.get(sid, []), now, EMPTY_RESTART_WINDOW_S)
        # 2.8.9: every start is "empty" at the moment it is made, so three seeks in a minute (or a seek, a
        # close and a Resume) used to block the stream for 45 s. Only starts on the same spot are a loop.
        last = _sid_empty_seg.get(sid)
        # 2.10.1: a viewer pressing -10s again and again restarts 5 segments (or fewer) further back each
        # time, every start replaced by the next before it has output. That is not a loop on one spot:
        # a start asked for by a segment request behind the run, at an earlier place than the last one, is a seek.
        if last is not None and (abs(seg - last) > EMPTY_RESTART_SAME_SEGS or (seek and seg < last)):
            rec, times = [], []
        _sid_empty_seg[sid] = seg
        rec.append(now)
        session._empty_starts = rec
        times.append(now)
        _sid_empty_starts[sid] = times
        if len(times) >= EMPTY_RESTART_MAX or len(rec) >= EMPTY_RESTART_MAX:
            until = now + EMPTY_RESTART_COOLDOWN_S
            _sid_backoff_until[sid] = until
            session._backoff_until = until
            log.warning("transcode %s: rate-limiting restarts until +%.0fs (%d empty starts in %.0fs)",
                        sid, EMPTY_RESTART_COOLDOWN_S, len(times), EMPTY_RESTART_WINDOW_S)


def clear_restart_guard(sid=None):
    """Tests (and a successful later playback) can reset the sid counters."""
    with _restart_guard_lock:
        if sid is None:
            _sid_empty_starts.clear()
            _sid_backoff_until.clear()
            _sid_empty_seg.clear()
        else:
            _sid_empty_starts.pop(sid, None)
            _sid_backoff_until.pop(sid, None)
            _sid_empty_seg.pop(sid, None)


def is_runaway(session, now=None, item_id=None):
    """True when a session has produced no output and is stalled or looping.

    A first attempt that has been running for less than HW_STALL_S is not
    runaway: it may still be warming up. Same-file yield uses this to pause
    the looping transcode without touching a healthy new stream.
    """
    now = time.time() if now is None else now
    if getattr(session, "destroyed", False) or session.failed:
        return False
    if item_id is not None and session.item.get("id") != item_id:
        return False
    try:
        has_out = session._has_output()
    except OSError:
        has_out = False
    if has_out:
        return False
    looping = len(getattr(session, "_empty_starts", []) or []) >= 2 or restart_blocked(session, now)
    lim = session.stall_limit() if hasattr(session, "stall_limit") else HW_STALL_S    # 2.12.4: 45 s for a 4K / busy start
    stalled = bool(session.started_at and (now - session.started_at) > lim)
    return looping or stalled


def yield_runaway(item_id=None, keep_sid=None):
    """Stop transcodes that are looping with no output so a new stream can use the disk.

    When item_id is set, only sessions for that file are considered. The
    current session (keep_sid) is left alone so a new playback is not stopped.
    """
    now = time.time()
    with _slock:
        sessions = list(_sessions.values())
    stopped = 0
    for s in sessions:
        if keep_sid and s.sid == keep_sid:
            continue
        if item_id is not None and s.item.get("id") != item_id:
            continue
        if not is_runaway(s, now=now):
            continue
        log.warning("transcode %s: yielding runaway session (no output) for item %s",
                    s.sid, s.item.get("id"))
        try:
            s.stop()
        except Exception:
            log.exception("transcode %s: failed to stop runaway session", s.sid)
        until = now + EMPTY_RESTART_COOLDOWN_S
        s._backoff_until = max(getattr(s, "_backoff_until", 0) or 0, until)
        with _restart_guard_lock:
            _sid_backoff_until[s.sid] = max(_sid_backoff_until.get(s.sid, 0) or 0, until)
        stopped += 1
    return stopped


_gate = {"sid": None, "at": 0.0}
_gate_lock = threading.Lock()


def wait_4k_turn(sess):
    """2.12.4 (MS-120 ask 4): hold a 4K `full` start while the previous 4K start (another stream) has no
    segment yet, for at most FOURK_GATE_S. Two seeks landing in the same 3 s used to both miss the deadline."""
    t0 = time.time()
    deadline = t0 + FOURK_GATE_S
    while True:
        with _gate_lock:
            now = time.time()
            h = _sessions.get(_gate["sid"]) if _gate["sid"] and _gate["sid"] != sess.sid else None
            busy = False
            if h is not None and not getattr(h, "destroyed", False) and not h.failed and now - _gate["at"] < FOURK_GATE_S:
                try:
                    busy = (h.running() or now - _gate["at"] < 1.0) and not h._has_output()
                except OSError:
                    busy = False
            if not busy or now >= deadline or getattr(sess, "destroyed", False):
                _gate["sid"], _gate["at"] = sess.sid, now
                if now - t0 > 0.05:
                    log.info("transcode %s: 4K GPU start waited %.1fs for %s", sess.sid, now - t0, h.sid if h else "-")
                return now - t0
        time.sleep(0.1)


def get_session(item, profile, audio_idx, user_id, player_id="", surr=0, burn=0, acopy=0):
    pid = normalize_player(player_id)
    surr = 6 if int(surr or 0) >= 6 else 0
    burn = int(burn or 0)
    acopy = 1 if int(acopy or 0) else 0
    sid = session_id(item["id"], profile, audio_idx, user_id, pid, surr, burn, acopy)
    bounds = None
    if profile == "remux":
        bounds = remux_bounds(item)
        if not bounds:
            raise ValueError("not remuxable")
    with _slock:
        s = _sessions.get(sid)
        if s is None:
            # One transcode per player-session: the same login on two devices can stream at once.
            # Switching title or quality on one device replaces only that device's session.
            replaced = False
            for k, other in list(_sessions.items()):
                if other.user_id == user_id and getattr(other, "player_id", "") == pid:
                    other.destroy("replaced")
                    _sessions.pop(k, None)
                    replaced = True
            # 2.12.4 (MS-120 ask 7): at the limit the NEW viewer gets "server busy" (HTTP 503). Up to 2.12.3 the
            # least recently used viewer was stopped (destroy "cap") to make room. A quality step or title change
            # on the same device has already freed its own slot above, so it is never refused for itself.
            admit(item, profile, pid)
            s = Session(sid, item, profile, audio_idx, bounds, surr=surr, burn=burn, acopy=acopy)
            s.user_id = user_id
            s.player_id = pid
            apply_sticky(s, fresh=replaced)
            _sessions[sid] = s
        return s


def kickoff(session, start_seg=0):
    """1.7.9: start ffmpeg at start_seg (after copying any opening-clip cache) without waiting for output."""
    if session is None or session.failed or getattr(session, "destroyed", False):
        return
    try:
        from . import preload
        preload.yield_to_playback(item_id=session.item.get("id"), keep_sid=session.sid)
    except Exception:
        pass
    start_seg = max(0, min(int(start_seg or 0), max(0, session.nseg - 1)))
    # 2.6.7: a playlist reload often arrives without start= (defaults to 0).
    start_seg = session._clamp_start(start_seg)
    try:
        from . import preload
        preload.apply_to_session(session, start_seg)
    except Exception:
        log.exception("prefetch apply")
    if session.running() or session.failed or getattr(session, "destroyed", False):
        return
    first = start_seg
    while session._ready(first) and first < session.nseg - 1:
        first += 1
    if not session._ready(start_seg) or (first < session.nseg and not session._ready(first)):
        session.start(first)


def stop_session(sid, reason="client_close"):
    with _slock:
        s = _sessions.pop(sid, None)
    if s:
        s.destroy(reason)


def note_client(player_id, user, request=None, caps=""):
    """Log what this player advertised (once per playlist load)."""
    ua = ""
    if request is not None:
        ua = request.headers.get("user-agent") or ""
    uname = (user or {}).get("username") or (user or {}).get("id") or "?"
    log.info("transcode client player=%s user=%s caps=%s ua=%s",
             normalize_player(player_id) or "-", uname, caps or "-", ua[:400])


def bounds_index(bounds, seconds):
    """2.8.0: index of the keyframe cut that holds `seconds`.

    Clients send `start=` in SEG-sized units (floor(position / SEG)). An H.264 remux
    is cut at probed keyframes (3 s or more apart), so that number is not an index
    into `bounds`: reading it as one resumed hundreds of seconds too far on.
    """
    if not bounds or seconds <= 0:
        return 0
    lo, hi = 0, len(bounds)
    while lo < hi:
        mid = (lo + hi) // 2
        if bounds[mid] <= seconds:
            lo = mid + 1
        else:
            hi = mid
    return max(0, lo - 1)


def playlist(item, query="", bounds=None, fmp4_init=None, start=0):
    """Build a VOD HLS playlist.

    `start` is the first segment the current ffmpeg run will produce. A mid-watch
    resume starts ffmpeg at that index, so the playlist must not list earlier
    segments: ExoPlayer always requests the first URI in a VOD list, and serving
    a 500 for the advertised seg0 (2.6.7 ignored it and returned None) is what
    failed a 1080p resume at 1:34 on 2026-11-27.
    """
    dur = item.get("duration") or SEG
    start = max(0, int(start or 0))
    if bounds:
        durs = [(bounds[i + 1] if i + 1 < len(bounds) else dur) - bounds[i] for i in range(len(bounds))]
        start = min(start, max(0, len(durs) - 1))
        lines = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:%d" % math.ceil(max(durs) + 0.5),
                 "#EXT-X-MEDIA-SEQUENCE:%d" % start, "#EXT-X-PLAYLIST-TYPE:VOD", "#EXT-X-INDEPENDENT-SEGMENTS"]
        for i, d in enumerate(durs):
            if i < start:
                continue
            lines.append("#EXTINF:%.3f," % max(d, 0.001))
            lines.append("seg%d.ts%s" % (i, query))
        lines.append("#EXT-X-ENDLIST")
        return "\n".join(lines) + "\n"
    n = max(1, math.ceil(dur / SEG))
    start = min(start, max(0, n - 1))
    lines = ["#EXTM3U", "#EXT-X-VERSION:%d" % (7 if fmp4_init else 3), "#EXT-X-TARGETDURATION:%d" % math.ceil(SEG),
             "#EXT-X-MEDIA-SEQUENCE:%d" % start, "#EXT-X-PLAYLIST-TYPE:VOD", "#EXT-X-INDEPENDENT-SEGMENTS"]
    if fmp4_init:
        lines.append('#EXT-X-MAP:URI="%s"' % fmp4_init)
    for i in range(start, n):
        d = min(SEG, dur - i * SEG)
        if d <= 0.05:
            break
        lines.append("#EXTINF:%.3f," % d)
        lines.append("seg%d.%s%s" % (i, "m4s" if fmp4_init else "ts", query))
    lines.append("#EXT-X-ENDLIST")
    return "\n".join(lines) + "\n"


def segment_missing_status(session, n):
    """HTTP status when get_segment returned None.

    A mid-watch run that ignores a stray seg0 is not a transcode failure; 404
    tells the client the URI is not in this run. A real encode failure stays 500.
    """
    if session is not None and not session.failed and session._should_ignore_backward(n):
        return 404
    return 500


def list_sessions():
    return [{"sid": s.sid, "item_id": s.item["id"], "title": s.item.get("title"), "profile": s.profile,
             "running": s.running(), "paused": s.paused, "start_seg": s.start_seg, "last_req": s.last_req,
             "idle_s": int(time.time() - s.last_access), "encoder": s.encoder, "stage": s.stage if s.profile != "remux" else "copy",
             "hw_device": s.hw[1] if s.encoder != "cpu" else None,
             "fallback": s.fallbacks[-1]["reason"] if s.fallbacks else None} for s in list(_sessions.values())]


# 2.6.6: how far a viewer's transcode/remux is toward the first picture (honest, not estimated).
START_SEGS_NEEDED = 1


def start_progress(item_id, user_id, player_id=""):
    """Segments ready at the current run versus the one segment needed to start.

    Returns ready=0 and running=False when this user has no session yet. Does
    not create or start a session.
    """
    pid = normalize_player(player_id)
    ready = 0
    running = False
    failed = None
    found = False
    with _slock:
        sessions = list(_sessions.values())
    for s in sessions:
        if s.item.get("id") != item_id:
            continue
        if getattr(s, "user_id", None) != user_id:
            continue
        if pid and getattr(s, "player_id", "") and getattr(s, "player_id", "") != pid:
            continue
        found = True
        try:
            hi = s.highest_done()
        except OSError:
            hi = -1
        start = getattr(s, "start_seg", 0) or 0
        n = 0 if hi < start else (hi - start + 1)
        if n > ready:
            ready = n
        running = running or s.running()
        if s.failed:
            failed = s.failed
    return {"ready": ready, "need": START_SEGS_NEEDED, "running": running,
            "found": found, "failed": failed}


def janitor_loop(stop_flag):
    # wipe leftovers from a previous run
    for d in config.TRANSCODE_DIR.glob("*"):
        shutil.rmtree(d, ignore_errors=True) if d.is_dir() else d.unlink(missing_ok=True)
    while not stop_flag():
        now = time.time()
        with _slock:
            for sid, s in list(_sessions.items()):
                if now - s.last_access > IDLE_KILL_S:
                    s.destroy("idle")
                    _sessions.pop(sid, None)
                else:
                    s.housekeep()
        time.sleep(2)


def shutdown():
    with _slock:
        for s in _sessions.values():
            s.destroy("shutdown")
        _sessions.clear()


# ---------------------------------------------------------------------------
# remux support (v1.1)
# ---------------------------------------------------------------------------
REMUX_CONTAINERS = ("matroska", "mp4", "mov")   # demuxers with a keyframe index -> exact seeking


def remux_codec(item):
    """'h264' / 'hevc' if this file can be remuxed (video copied, no re-encode), else ''."""
    if item.get("media_type") != "video" or (item.get("duration") or 0) <= 1:
        return ""
    c = item.get("container") or ""
    if not any(x in c for x in REMUX_CONTAINERS):
        return ""
    v = (item.get("vcodec") or "").lower()
    if v == "h264" and (item.get("pix_fmt") or "yuv420p") in ("yuv420p", "yuvj420p"):
        return "h264"
    if v in ("hevc", "h265"):
        return "hevc"   # 10-bit is fine: we copy the bitstream into fMP4 (hls.js cannot play HEVC in MPEG-TS)
    return ""


def remux_eligible(item):
    """H.264 8-bit or HEVC (any bit depth) in a container we can seek precisely -> copy video instead of re-encoding."""
    return bool(remux_codec(item))


def remux_ready(item):
    """True only when a keyframe plan is already cached — the play path must not probe."""
    return bool(remux_eligible(item) and remux_bounds(item, probe=False))


def probe_bounds(path, duration, start_time=0.0):
    """Segment start times at real keyframes, about every SEG seconds.

    Asks ffprobe to seek to 0, SEG, 2*SEG, ... and report the first video packet after each seek.
    1.7.9: seeks are issued in chunks with a short pause so a long film does not hammer the NAS;
    a non-keyframe at one seek is skipped so irregular GOPs can still get a partial plan.
    """
    import subprocess
    n = max(1, int(math.ceil((duration or 0) / SEG)))
    pts = []
    chunk = 40
    for off in range(0, n, chunk):
        intervals = ",".join("%.3f%%+#1" % ((off + i) * SEG) for i in range(min(chunk, n - off)))
        try:
            from . import preload
            if preload.busy():
                break
            code, stdout, _err = preload.run_cmd(
                [config.FFPROBE, "-v", "error", "-select_streams", "v:0",
                 "-read_intervals", intervals, "-show_entries", "packet=pts_time,flags",
                 "-of", "csv=p=0", path],
                timeout=60, kind="remux")
        except (subprocess.TimeoutExpired, OSError, Exception):
            break
        if code != 0:
            break
        for line in (stdout or b"").decode(errors="replace").splitlines():
            parts = line.strip().split(",")
            if len(parts) < 2 or parts[0] in ("", "N/A"):
                continue
            if not parts[1].startswith("K"):
                continue
            try:
                pts.append(float(parts[0]) - (start_time or 0.0))
            except ValueError:
                continue
        if off + chunk < n:
            time.sleep(0.25)
    if not pts:
        return None
    ks = sorted({round(max(0.0, p), 3) for p in pts})
    bounds = [0.0]
    for k in ks:
        if k - bounds[-1] >= 3.0 and k < (duration or 0) - 0.5:
            bounds.append(k)
    if len(bounds) < 2:
        return None
    return bounds


def remux_bounds(item, probe=False):
    """Cached per item (+mtime). Returns list or None.

    The play path must pass probe=False (the default): a missing or stale cache is a
    miss, not a 180s ffprobe on the NAS. The idle preload job fills the cache with probe=True.
    Failures are stored as status=retry, never as a permanent empty row.
    """
    row = db.row("SELECT mtime, data, status, checked_at, attempts FROM keyframes WHERE item_id=?", (item["id"],))
    if row and row["mtime"] == item.get("mtime"):
        if row.get("data") and row["data"] != "null":
            try:
                b = json.loads(row["data"])
                if isinstance(b, list) and len(b) >= 2:
                    return b
            except (TypeError, ValueError):
                pass
        if not probe:
            return None
        # retry backoff: 15 min, then 1 h, then 6 h
        delay = {0: 0, 1: 900, 2: 3600}.get(int(row.get("attempts") or 0), 21600)
        if row.get("checked_at") and time.time() - float(row["checked_at"] or 0) < delay:
            return None
    if not remux_eligible(item):
        return None
    if not probe:
        return None
    start_time = 0.0
    try:
        from . import preload
        if preload.busy():
            return None
        code, stdout, _err = preload.run_cmd(
            [config.FFPROBE, "-v", "error", "-show_entries", "format=start_time", "-of", "csv=p=0",
             item["path"]], timeout=30, kind="remux")
        start_time = float((stdout or b"").decode().strip() or 0) if code == 0 else 0.0
    except (ValueError, OSError, Exception):
        start_time = 0.0
    bounds = probe_bounds(item["path"], item["duration"] or 0, start_time)
    now = int(time.time())
    attempts = int((row or {}).get("attempts") or 0) + 1
    if bounds:
        status = "ok" if len(bounds) >= max(2, int(((item.get("duration") or 0) / max(SEG, 1)) * 0.5)) else "partial"
        payload = json.dumps(bounds)
    else:
        status, payload = "retry", None
    with db.tx() as c:
        c.execute("INSERT OR REPLACE INTO keyframes(item_id, mtime, data, status, checked_at, attempts) "
                  "VALUES(?,?,?,?,?,?)",
                  (item["id"], item.get("mtime"), payload, status, now, attempts if not bounds else 0))
    return bounds
