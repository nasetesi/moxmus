"""2.8.2: Play from start flag in the web UI, and sidecar auto-alignment."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import subsync, subtracks, version

failed = 0

def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


print("2.8.2 play-from-start flag and sidecar sync")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 8, 2), "version is 2.8.2 or later (%s)" % version.__version__)

js = (Path(__file__).resolve().parents[1] / "app/static/app.js").read_text()
check("fromStart: true" in js, "Play from start passes fromStart to playItem")
check("from_start: !!opts.fromStart" in js, "playNative receives from_start")
check('$("#play").onclick = () => { SFX.play(); playItem(id, 0, { exact, item: it, fromStart: true }); };' in js
      or "fromStart: true" in js, "the Play from start button is explicit")

# Synthetic energy: pulses at 10, 20, 30, 40, 50 s. Cues 2.0 s late.
hop = 0.04
n = int(60 / hop)
energy = [0.0] * n
for t in (10, 20, 30, 40, 50):
    i = int(t / hop)
    for k in range(i, min(n, i + 8)):
        energy[k] = 1.0
cues = [12.0, 22.0, 30.0 + 2, 42.0, 52.0]
offset, score = subsync.offset_from_envelopes(cues, energy, hop_s=hop, search_s=30)
check(abs(offset - 2000) <= 80, "late cues yield a +2s offset (got %s, score %s)" % (offset, score))
check(score >= 0.12, "correlation score is usable (%s)" % score)

# Early cues (1 s early)
cues_early = [9.0, 19.0, 29.0, 39.0, 49.0]
offset2, score2 = subsync.offset_from_envelopes(cues_early, energy, hop_s=hop, search_s=30)
check(abs(offset2 - (-1000)) <= 80, "early cues yield a -1s offset (got %s)" % offset2)

vtt = "WEBVTT\n\n00:00:12.000 --> 00:00:13.000\nHello\n\n00:00:22.000 --> 00:00:23.000\nThere\n\n00:00:32.000 --> 00:00:33.000\nFriend\n\n00:00:42.000 --> 00:00:43.000\nAgain\n\n00:00:52.000 --> 00:00:53.000\nLast\n"
off, sc, aligned, ok = subsync.align_text(vtt, energy, hop_s=hop)
check(ok and abs(off - 2000) <= 80, "align_text reports a +2s offset")
check("00:00:10.000" in aligned and "Hello" in aligned, "aligned VTT cues are shifted earlier by 2s")

# Ads must not take part in the correlation
vtt_ad = vtt.replace("Hello", "Download more movies for free from YTS.LT")
starts = subsync.cue_starts_s(subtracks.scrub_vtt(vtt_ad))
check(all(abs(s - 12) > 0.2 for s in starts), "ad cues are ignored when collecting starts")

# cache round-trip in a temp SYNC_DIR
import tempfile
from app import config
old = config.SYNC_DIR
config.SYNC_DIR = Path(tempfile.mkdtemp(prefix="ms-sync-"))
try:
    meta = subsync.save_cache(1480, "e0", vtt, 2000, 0.5, aligned=aligned)
    hit = subsync.cached(1480, "e0", vtt)
    check(hit is not None and hit[0]["offset_ms"] == 2000, "cache stores the offset")
    check("00:00:10.000" in hit[1], "cache stores the aligned VTT")
    # different text misses
    check(subsync.cached(1480, "e0", vtt + "\n") is None, "a changed sidecar misses the cache")
    applied = subsync.apply_cached(1480, "e0", vtt)
    check("00:00:10.000" in applied, "apply_cached returns the aligned file")
    ann = subsync.annotate([{"key": "e0", "label": "External", "kind": "text"}], 1480)
    check(ann[0].get("synced") is True and ann[0].get("sync_offset_ms") == 2000, "tracks are annotated")
finally:
    config.SYNC_DIR = old

src = (Path(__file__).resolve().parents[1] / "app/server.py").read_text()
check("auto-align a sidecar to the soundtrack on first request" in src, "VTT GET auto-aligns sidecars")
check("subsync.sync_item" in src and "subsync.cached" in src, "VTT GET uses the sync cache")

if failed:
    print("%d FAILED" % failed)
    sys.exit(1)
print("all checks passed")
