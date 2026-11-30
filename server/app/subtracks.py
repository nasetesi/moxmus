"""2.7.5: the subtitle track list of a title, in one place. The sharing server sends it with its play offer so the
viewing server can show the same Subtitles menu for a shared title that it shows for its own."""
import json
import re

IMAGE_CODECS = {"hdmv_pgs_subtitle": "PGS", "pgssub": "PGS", "dvd_subtitle": "VobSub", "dvdsub": "VobSub",
                "dvb_subtitle": "DVB", "dvbsub": "DVB", "xsub": "XSUB"}
KEY_RE = re.compile(r"^[es]\d+$")
MAX_TRACKS = 64


def tracks(it) -> list:
    """[{key, label, lang, kind: text|image, burn, codec?}] from the item's scan data (sidecar files first)."""
    try:
        subs = json.loads(it["subtitle_streams"] or "[]")
    except Exception:
        subs = []
    try:
        ext_subs = json.loads(it["external_subs"] or "[]")
    except Exception:
        ext_subs = []
    out = []
    for i, s in enumerate(ext_subs):
        out.append({"key": "e%d" % i, "label": s.get("label") or "External", "lang": None, "kind": "text", "burn": False})
    for s in subs:
        label = s.get("title") or s.get("lang") or "Track %d" % s["index"]
        if s.get("text"):
            out.append({"key": "s%d" % s["index"], "label": label, "lang": s.get("lang"), "kind": "text", "burn": False})
        else:
            kind = IMAGE_CODECS.get((s.get("codec") or "").lower(), "image")
            if kind not in label:
                label = "%s (%s)" % (label, kind)
            out.append({"key": "s%d" % s["index"], "label": label, "lang": s.get("lang"), "kind": "image", "burn": True,
                        "codec": s.get("codec")})
    return mark_preferred(out)


def clean(lst) -> list:
    """The other server's list, checked: only well-formed keys, short strings, known kinds. [] when absent."""
    out = []
    if not isinstance(lst, list):
        return out
    for s in lst[:MAX_TRACKS]:
        if not isinstance(s, dict) or not isinstance(s.get("key"), str) or not KEY_RE.match(s["key"]) or len(s["key"]) > 8:
            continue
        kind = "image" if s.get("kind") == "image" else "text"
        lang = s.get("lang") if isinstance(s.get("lang"), str) else None
        e = {"key": s["key"], "label": (str(s.get("label") or "Track")[:80]), "lang": lang[:8] if lang else None,
             "kind": kind, "burn": kind == "image"}
        if kind == "image":
            e["codec"] = str(s.get("codec") or "")[:24]
        out.append(e)
    return out


# 2.8.1: drop release-group ad/watermark cues, and shift cue times for a mid-title stream.
AD_RE = re.compile(
    r"YTS(?:\.LT|\.MX)?|YIFY|OpenSubtitles|"
    r"Download more movies|Advertise your product|Support us and become VIP|"
    r"Downloaded from\s+www\.",
    re.I,
)
_TS = re.compile(r"(?:(\d{2}):)?(\d{2}):(\d{2})[.,](\d{3})")
_ARROW = re.compile(
    r"^((?:\d{2}:)?\d{2}:\d{2}[.,]\d{3})(\s*-->\s*)((?:\d{2}:)?\d{2}:\d{2}[.,]\d{3})(.*)$"
)


def is_ad_text(text: str) -> bool:
    """True when a cue is a release-group ad or site watermark, not dialogue."""
    return bool(AD_RE.search(text or ""))


def _ts_ms(s: str) -> int:
    m = _TS.fullmatch((s or "").strip())
    if not m:
        return 0
    hh = int(m.group(1) or 0)
    return ((hh * 60 + int(m.group(2))) * 60 + int(m.group(3))) * 1000 + int(m.group(4))


def _fmt_ms(ms: int) -> str:
    if ms < 0:
        ms = 0
    hh, rem = divmod(ms, 3600000)
    mm, rem = divmod(rem, 60000)
    ss, milli = divmod(rem, 1000)
    return "%02d:%02d:%02d.%03d" % (hh, mm, ss, milli)


def _vtt_blocks(text: str):
    body = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    if body.startswith("\ufeff"):
        body = body[1:]
    parts = re.split(r"\n\n+", body.strip())
    return parts


def _cue_text(block: str) -> str:
    lines = block.split("\n")
    i = 0
    if lines and not _ARROW.match(lines[0].strip()) and "-->" not in lines[0]:
        i = 1
    if i < len(lines) and "-->" in lines[i]:
        return "\n".join(lines[i + 1:])
    return block


def scrub_vtt(text: str) -> str:
    """Drop ad/watermark cues from a WebVTT (or empty/pending) document. Other cues are unchanged."""
    if not text or "-->" not in text:
        return text
    out = []
    for block in _vtt_blocks(text):
        if "-->" in block and is_ad_text(_cue_text(block)):
            continue
        out.append(block)
    return "\n\n".join(out) + ("\n" if out else "")


def shift_vtt(text: str, offset_ms: int) -> str:
    """Rewrite cue times so they line up with a stream that starts at offset_ms into the title.
    Cues that end at or before the offset are dropped; a cue that starts earlier is clipped to 0."""
    if not text or not offset_ms:
        return text
    out = []
    for block in _vtt_blocks(text):
        lines = block.split("\n")
        idx = None
        for i, ln in enumerate(lines):
            if _ARROW.match(ln.strip()):
                idx = i
                break
        if idx is None:
            out.append(block)
            continue
        m = _ARROW.match(lines[idx].strip())
        start = _ts_ms(m.group(1)) - offset_ms
        end = _ts_ms(m.group(3)) - offset_ms
        if end <= 0:
            continue
        if start < 0:
            start = 0
        lines[idx] = _fmt_ms(start) + m.group(2) + _fmt_ms(end) + m.group(4)
        out.append("\n".join(lines))
    return "\n\n".join(out) + ("\n" if out else "")


def preferred_key(tracks_list) -> str:
    """Best text track to offer as a default: embedded English, then any embedded text, then a sidecar.
    Image/PGS tracks are not chosen (they have to be burned in). Empty when the title has no text track."""
    text = [t for t in (tracks_list or []) if isinstance(t, dict) and t.get("kind") == "text" and t.get("key")]
    def lang(t):
        return (t.get("lang") or "").lower()
    for t in text:
        if lang(t).startswith("en") and str(t["key"]).startswith("s"):
            return t["key"]
    for t in text:
        if lang(t).startswith("en"):
            return t["key"]
    for t in text:
        if str(t["key"]).startswith("s"):
            return t["key"]
    return text[0]["key"] if text else ""


def mark_preferred(tracks_list) -> list:
    """Copy of tracks() with preferred=True on the best text track, when there is one."""
    out = [dict(t) for t in (tracks_list or [])]
    key = preferred_key(out)
    for t in out:
        t["preferred"] = (t.get("key") == key) if key else False
    return out
