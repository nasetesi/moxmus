"""2.8.2: auto-align a sidecar subtitle file to the title's soundtrack.

The result is a constant offset in milliseconds (positive = cues were late and
are pulled earlier), cached under data/subsync/. Nothing is written to the
media share. ffmpeg is used to read a short, downsampled mono envelope; the
offset itself is a cross-correlation, so tests can feed envelopes directly.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import struct
import subprocess
import threading
import time
from pathlib import Path

from . import config, subtracks

log = logging.getLogger("media-server.subsync")

HOP_S = 0.04
SR = 4000
WINDOW_S = 720          # first 12 minutes is enough for a constant offset
SEARCH_S = 180          # ±3 minutes
MIN_SCORE = 0.12        # below this we treat the file as unalignable
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


def _lock(key: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(key, threading.Lock())


def _dir() -> Path:
    d = config.SYNC_DIR
    d.mkdir(parents=True, exist_ok=True)
    return d


def cache_paths(item_id, key: str):
    stem = _dir() / ("%s_%s" % (item_id, key))
    return stem.with_suffix(".json"), stem.with_suffix(".vtt")


def vtt_sha(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def cue_starts_s(text: str) -> list[float]:
    starts = []
    for block in subtracks._vtt_blocks(text or ""):
        if "-->" not in block:
            continue
        if subtracks.is_ad_text(subtracks._cue_text(block)):
            continue
        for ln in block.split("\n"):
            m = subtracks._ARROW.match(ln.strip())
            if m:
                starts.append(subtracks._ts_ms(m.group(1)) / 1000.0)
                break
    return starts


def offset_from_envelopes(cue_starts, energy, hop_s=HOP_S, search_s=SEARCH_S):
    """Return (offset_ms, score).

    offset_ms is the amount to subtract from cue times so they line up with the
    energy envelope (same sign as subtracks.shift_vtt). Cues that are late
    produce a positive offset.
    """
    if not cue_starts or not energy or hop_s <= 0:
        return 0, 0.0
    n = len(energy)
    mx = max(energy) or 1.0
    env = [x / mx for x in energy]
    # Use onsets so a sustained sound does not smear the peak over many lags.
    onset = [0.0] * n
    for i in range(1, n):
        d = env[i] - env[i - 1]
        if d > 0:
            onset[i] = d
    if max(onset) <= 0:
        onset = env
    train = [0.0] * n
    pulses = 0
    for t in cue_starts:
        i = int(round(t / hop_s))
        if 0 <= i < n:
            train[i] += 1.0
            pulses += 1
    if pulses < 3:
        return 0, 0.0
    max_lag = min(n - 1, int(search_s / hop_s))
    scores = []
    best = 0.0
    for lag in range(-max_lag, max_lag + 1):
        s = 0.0
        if lag >= 0:
            for i in range(n - lag):
                s += onset[i] * train[i + lag]
        else:
            for i in range(-lag, n):
                s += onset[i] * train[i + lag]
        scores.append((lag, s))
        if s > best:
            best = s
    if best <= 0:
        return 0, 0.0
    # Midpoint of the plateau at (or very near) the peak, so a wide onset does not bias early.
    plateau = [lag for lag, s in scores if s >= best * 0.98]
    best_lag = plateau[len(plateau) // 2]
    score = best / pulses if pulses else 0.0
    return int(round(best_lag * hop_s * 1000)), float(score)


def _pcm_energy(pcm: bytes, hop_samples: int) -> list[float]:
    n = len(pcm) // 2
    if n < hop_samples:
        return []
    samples = struct.unpack("<%dh" % n, pcm[: n * 2])
    out = []
    for i in range(0, n - hop_samples + 1, hop_samples):
        acc = 0
        for x in samples[i:i + hop_samples]:
            acc += x * x
        out.append((acc / hop_samples) ** 0.5)
    return out


def audio_energy(path: str, window_s=WINDOW_S, sr=SR, hop_s=HOP_S) -> list[float]:
    if not path or not os.path.isfile(path):
        return []
    hop_samples = max(1, int(sr * hop_s))
    cmd = [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
        "-t", str(int(window_s)),
        "-i", path, "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "pipe:1",
    ]
    try:
        raw = subprocess.check_output(cmd, timeout=90)
    except Exception as e:
        log.info("subsync ffmpeg failed: %s", e)
        return []
    return _pcm_energy(raw, hop_samples)


def cached(item_id, key: str, text: str, src_mtime=None):
    meta_p, vtt_p = cache_paths(item_id, key)
    if not meta_p.is_file() or not vtt_p.is_file():
        return None
    try:
        meta = json.loads(meta_p.read_text())
    except Exception:
        return None
    if meta.get("vtt_sha") != vtt_sha(text):
        return None
    if src_mtime is not None and meta.get("src_mtime") not in (None, src_mtime):
        return None
    return meta, vtt_p.read_text(encoding="utf-8", errors="replace")


def save_cache(item_id, key: str, text: str, offset_ms: int, score: float, src_mtime=None, aligned: str = ""):
    meta_p, vtt_p = cache_paths(item_id, key)
    meta = {
        "offset_ms": int(offset_ms),
        "score": float(score),
        "vtt_sha": vtt_sha(text),
        "src_mtime": src_mtime,
        "ok": True,
        "ts": int(time.time()),
    }
    meta_p.write_text(json.dumps(meta))
    if aligned:
        vtt_p.write_text(aligned, encoding="utf-8")
    else:
        vtt_p.write_text(subtracks.shift_vtt(subtracks.scrub_vtt(text), int(offset_ms)), encoding="utf-8")
    return meta


def apply_cached(item_id, key: str, text: str) -> str:
    """Return cached aligned VTT, or the (scrubbed) original when there is no cache."""
    hit = cached(item_id, key, text)
    if hit:
        return hit[1]
    return subtracks.scrub_vtt(text)


def status_for(item_id, key: str):
    meta_p, _ = cache_paths(item_id, key)
    if not meta_p.is_file():
        return {}
    try:
        return json.loads(meta_p.read_text())
    except Exception:
        return {}


def annotate(tracks, item_id):
    out = []
    for t in tracks or []:
        d = dict(t)
        st = status_for(item_id, d.get("key"))
        if st.get("ok"):
            d["sync_offset_ms"] = int(st.get("offset_ms") or 0)
            d["synced"] = True
        out.append(d)
    return out


def align_text(text: str, energy, hop_s=HOP_S):
    scrubbed = subtracks.scrub_vtt(text)
    starts = cue_starts_s(scrubbed)
    offset, score = offset_from_envelopes(starts, energy, hop_s=hop_s)
    if score < MIN_SCORE:
        return 0, score, scrubbed, False
    aligned = subtracks.shift_vtt(scrubbed, offset) if offset else scrubbed
    return offset, score, aligned, True


def sync_item(it, key: str, text: str = None):
    """Align sidecar ``key`` for item ``it``. Returns a status dict."""
    item_id = it["id"] if isinstance(it, dict) else it
    path = (it.get("path") if isinstance(it, dict) else None) or ""
    lk = _lock("%s:%s" % (item_id, key))
    with lk:
        if text is None:
            return {"ok": False, "error": "no_text"}
        src_mtime = None
        try:
            if path and os.path.isfile(path):
                src_mtime = int(os.path.getmtime(path))
        except Exception:
            src_mtime = None
        hit = cached(item_id, key, text, src_mtime)
        if hit:
            meta, _ = hit
            return {"ok": True, "offset_ms": int(meta.get("offset_ms") or 0), "score": meta.get("score"), "cached": True}
        energy = audio_energy(path)
        if not energy:
            return {"ok": False, "error": "no_audio"}
        offset, score, aligned, ok = align_text(text, energy)
        if not ok:
            save_cache(item_id, key, text, 0, score, src_mtime, subtracks.scrub_vtt(text))
            return {"ok": False, "error": "low_confidence", "offset_ms": 0, "score": score}
        save_cache(item_id, key, text, offset, score, src_mtime, aligned)
        return {"ok": True, "offset_ms": offset, "score": score, "cached": False}
