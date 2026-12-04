#!/usr/bin/env python3
"""Offline check of the string handling that depends on the firmware index base.

A hand-port of the BrightScript functions that walk strings, under Roku OS 16
semantics: `ifStringOps.Mid()` and `.Instr()` are **0-based** and `.Instr()`
answers **-1** for no match. The channel has no on-device test harness and both
Rokus are in ECP Limited mode, so this is how index-base logic is checked before
a build goes to a live TV - the same method used to clear `parseVtt` /
`stripCueTags` for 1.0.10.

This is a *port*, not the shipped code: if you change `UrlHost`, `CookieValue`,
`FileExt`, `IsEnglishTrack`, `parseVttTime`, the `-->` split or `showPairCode`,
change the copy here too. Run it by hand: `python3 scripts/verify-stringops.py`.
"""
from __future__ import annotations

import sys


def Mid(s, start, ln=None):
    if start < 0:
        start = 0
    return s[start:] if ln is None else s[start:start + ln]


def Instr(s, sub):
    return s.find(sub)


def Left(s, n):
    return s[:max(0, n)]


def Tokenize(s, delims):
    out, cur = [], ""
    for ch in s:
        if ch in delims:
            if cur:
                out.append(cur)
                cur = ""
        else:
            cur += ch
    if cur:
        out.append(cur)
    return out


def AsInt(x):
    try:
        return int(float(x))
    except Exception:
        return 0


def Val(x):
    try:
        return float(x)
    except Exception:
        return 0.0


# --- ports of source/utils.brs ------------------------------------------------

def UrlHost(url):
    s = url
    i = Instr(s, "://")
    if i >= 0:
        s = Mid(s, i + 3)
    c, sl = Instr(s, ":"), Instr(s, "/")
    cut = c if (c >= 0 and (sl < 0 or c < sl)) else sl
    if cut >= 0:
        s = Left(s, cut)
    return s


def CookieValue(header, prefix):
    low, needle = header.lower(), prefix.lower()
    idx = Instr(low, needle)
    if idx < 0:
        return ""
    if idx > 0:
        prev = Mid(low, idx - 1, 1)
        if prev not in (" ", ",", ";", ":"):
            return ""
    rest = Mid(header, idx + len(prefix))
    cut = Instr(rest, ";")
    if cut >= 0:
        rest = Left(rest, cut)
    return rest.strip()


def FileExt(path):
    p, i, last = path, 0, -1
    while i < len(p):
        if Mid(p, i, 1) == ".":
            last = i
        i += 1
    if last < 0:
        return ""
    return Mid(p, last).lower()


def IsEnglishTrack(lang, label):
    lang = (lang or "").lower().strip()
    if lang in ("eng", "en", "english", "en-us", "en-gb"):
        return True
    label = (label or "").lower().strip()
    if label == "":
        return False
    for w in Tokenize(label, " -_()[]/,.;:+"):
        if w in ("eng", "en", "english"):
            return True
    return False


# --- ports of components/screens/PlayerScreen.brs -----------------------------

def parseVttTime(s):
    raw = s.strip().replace(",", ".")
    sp = Instr(raw, " ")
    if sp >= 0:
        raw = Left(raw, sp)
    parts = raw.split(":")
    if len(parts) == 3:
        return AsInt(parts[0]) * 3600 + AsInt(parts[1]) * 60 + Val(parts[2])
    if len(parts) == 2:
        return AsInt(parts[0]) * 60 + Val(parts[1])
    return 0


def splitCue(line):
    arrow = Instr(line, "-->")
    if arrow < 0:
        return None
    return parseVttTime(Left(line, arrow)), parseVttTime(Mid(line, arrow + 3))


# --- port of components/screens/LoginScreen.brs --------------------------------

def showPairCode(disp):
    if len(disp) == 6 and Instr(disp, "-") < 0:
        disp = Left(disp, 3) + "-" + Mid(disp, 3)
    return disp


CASES = [
    ("UrlHost bare host", lambda: UrlHost("https://movies.example.com"), "movies.example.com"),
    ("UrlHost trailing slash", lambda: UrlHost("https://movies.example.com/"), "movies.example.com"),
    ("UrlHost with path", lambda: UrlHost("https://movies.example.com/api/items"), "movies.example.com"),
    ("UrlHost with port", lambda: UrlHost("http://192.0.2.10:8099/x"), "192.0.2.10"),
    ("UrlHost port no path", lambda: UrlHost("http://host:8096"), "host"),
    ("UrlHost no scheme", lambda: UrlHost("movies.example.com"), "movies.example.com"),
    ("CookieValue only cookie", lambda: CookieValue("ms_session=abc123; Path=/; HttpOnly", "ms_session="), "abc123"),
    ("CookieValue second cookie", lambda: CookieValue("a=1; ms_session=abc123; Path=/", "ms_session="), "abc123"),
    ("CookieValue no trailing semi", lambda: CookieValue("ms_session=abc123", "ms_session="), "abc123"),
    ("CookieValue suffix rejected", lambda: CookieValue("x_ms_session=nope", "ms_session="), ""),
    ("CookieValue absent", lambda: CookieValue("other=1; Path=/", "ms_session="), ""),
    ("FileExt plain", lambda: FileExt("The Odyssey.mp4"), ".mp4"),
    ("FileExt full path", lambda: FileExt("/media/movies/The Odyssey (2026)/odyssey.MKV"), ".mkv"),
    ("FileExt no dot", lambda: FileExt("odyssey"), ""),
    ("FileExt m4v", lambda: FileExt("x.m4v"), ".m4v"),
    ("FileExt double ext", lambda: FileExt("a.en.srt"), ".srt"),
    ("IsEnglish lang eng", lambda: IsEnglishTrack("eng", ""), True),
    ("IsEnglish label English", lambda: IsEnglishTrack("", "English"), True),
    ("IsEnglish English (SDH)", lambda: IsEnglishTrack("", "English (SDH)"), True),
    ("IsEnglish eng-forced", lambda: IsEnglishTrack("", "eng-forced"), True),
    ("IsEnglish Bengali not eng", lambda: IsEnglishTrack("ben", "Bengali"), False),
    ("IsEnglish Bengali (Forced)", lambda: IsEnglishTrack("", "Bengali (Forced)"), False),
    ("IsEnglish Spanish", lambda: IsEnglishTrack("spa", "Spanish"), False),
    ("parseVttTime plain", lambda: parseVttTime("00:00:01.000"), 1.0),
    ("parseVttTime with setting", lambda: parseVttTime("00:00:01.234 position:50%"), 1.234),
    ("parseVttTime no millis + setting", lambda: parseVttTime("00:01:02 line:90%"), 62.0),
    ("parseVttTime comma decimal", lambda: parseVttTime("00:01:02,500"), 62.5),
    ("cue line", lambda: splitCue("00:00:01.000 --> 00:00:04.000"), (1.0, 4.0)),
    ("cue line + settings", lambda: splitCue("00:31:53.400 --> 00:31:55.900 align:start position:10%"), (1913.4, 1915.9)),
    ("showPairCode adds dash", lambda: showPairCode("ABC123"), "ABC-123"),
    ("showPairCode keeps dash", lambda: showPairCode("ABC-12"), "ABC-12"),
    ("showPairCode placeholder", lambda: showPairCode("------"), "------"),
]


def main() -> int:
    failed = 0
    for name, fn, want in CASES:
        got = fn()
        if got == want:
            print(f"ok   {name}: {got!r}")
        else:
            failed += 1
            print(f"FAIL {name}: {got!r} != {want!r}")
    print()
    if failed:
        print(f"{failed} of {len(CASES)} checks failed.", file=sys.stderr)
        return 1
    print(f"all {len(CASES)} string-ops checks passed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
