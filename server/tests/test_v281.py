"""2.8.2: drop release-group ad cues, and shift VTT to a mid-title stream start."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import subtracks, version

SAMPLE = """WEBVTT

1
00:00:10.140 --> 00:00:12.057
>> Downloaded from www.YTS.LT <<

2
00:00:12.225 --> 00:00:15.000
The worst part of having a mental illness

3
00:03:42.474 --> 00:03:51.933
Download more movies for free
from YTS.LT

4
00:26:32.000 --> 00:26:36.000
A later line

5
00:00:00.000 --> 00:00:04.000
Support us and become VIP member
to remove all ads from www.OpenSubtitles.org
"""

failed = 0

def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


print("2.8.2 caption cleanup and mid-title shift")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 8, 2), "version is 2.8.2 or later (%s)" % version.__version__)

scrubbed = subtracks.scrub_vtt(SAMPLE)
check("YTS" not in scrubbed, "YTS watermark cues are dropped")
check("OpenSubtitles" not in scrubbed, "OpenSubtitles / VIP ad cues are dropped")
check("mental illness" in scrubbed, "dialogue cues are kept")
check("A later line" in scrubbed, "a later dialogue cue is kept")
check("WEBVTT" in scrubbed, "the WebVTT header stays")
check(subtracks.scrub_vtt("") == "", "an empty body is unchanged")
check(subtracks.scrub_vtt("WEBVTT\n\n") == "WEBVTT\n\n" or "WEBVTT" in subtracks.scrub_vtt("WEBVTT\n\n"),
      "a header-only file is kept")

# Advertise / YIFY
yify = "WEBVTT\n\n00:00:01.000 --> 00:00:03.000\nAdvertise your product or brand here\ncontact www.YIFY.com\n"
check("Advertise" not in subtracks.scrub_vtt(yify), "YIFY advertise cues are dropped")

shifted = subtracks.shift_vtt(scrubbed, 1_370_000)  # 22:50 mid-title resume
check("mental illness" not in shifted, "cues that end before the stream start are dropped")
check("A later line" in shifted, "a cue after the stream start is kept")
check("00:03:42.000" in shifted and "00:03:46.000" in shifted,
      "00:26:32-00:26:36 minus 22:50 is 00:03:42-00:03:46")
check(subtracks.shift_vtt(scrubbed, 0) == scrubbed, "offset 0 is a no-op")

# clip a cue that starts before the offset but ends after it
clip = "WEBVTT\n\n00:22:49.000 --> 00:22:52.000\nClipped line\n"
clipped = subtracks.shift_vtt(clip, 1_370_000)
check("Clipped line" in clipped and "00:00:00.000" in clipped and "00:00:02.000" in clipped,
      "a cue that straddles the offset is clipped to 0")

check(subtracks.is_ad_text("Download more movies for free from YTS.LT"), "a release-group ad cue is detected")
check(not subtracks.is_ad_text("The worst part of having a mental illness is people expect you to behave as if you don't."),
      "dialogue is not treated as an ad")

tr = [
    {"key": "e0", "kind": "text", "lang": None, "label": "External"},
    {"key": "s2", "kind": "text", "lang": "eng", "label": "English"},
    {"key": "s3", "kind": "image", "lang": "en", "label": "English (PGS)", "burn": True},
]
check(subtracks.preferred_key(tr) == "s2", "embedded English text beats a sidecar and PGS")
marked = subtracks.mark_preferred(tr)
check(marked[1]["preferred"] is True and marked[0]["preferred"] is False,
      "preferred=True is set only on the embedded English text track")
only_side = [{"key": "e0", "kind": "text", "lang": None}]
check(subtracks.preferred_key(only_side) == "e0", "a title with only a sidecar still has a preferred text track")
check(subtracks.preferred_key([{"key": "s2", "kind": "image", "lang": "en"}]) == "",
      "PGS-only titles have no preferred text track")

print("failed:" , failed)
sys.exit(1 if failed else 0)
