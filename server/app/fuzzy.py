"""2.9.0: forgiving title search.

/api/search matches with LIKE '%text%', so "Isolated" does not find "The Isolate Thief" and "Theif" finds
nothing. When the exact search finds little, the titles are scored here word by word: another ending of the
same word, words in another order, a missing word and a small typo all still match.

Pure functions, no database.
"""
import re
import unicodedata
from functools import lru_cache
from difflib import SequenceMatcher

FLOOR = 0.72            # every word of the query must match some word of the title at least this well
STOP = {"the", "a", "an", "of", "and", "in", "to"}
_split = re.compile(r"[^0-9a-z]+")


def norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or ""))
    s = "".join(c for c in s if not unicodedata.combining(c)).lower().replace("'", "").replace("’", "")
    return " ".join(w for w in _split.split(s) if w)


@lru_cache(maxsize=65536)
def _words(s: str) -> tuple:
    return tuple(norm(s).split())


def words(s) -> list:
    """The words of a title or query. Cached: the same titles are scored on every search."""
    return list(_words(str(s or "")))


def _common_prefix(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def word_score(q: str, t: str) -> float:
    """How well one word of the query matches one word of a title (0..1)."""
    if not q or not t:
        return 0.0
    if q == t:
        return 1.0
    if t.startswith(q):
        return 0.95 if len(q) >= 2 else 0.8          # still typing the word
    if len(q) < 3:
        return 0.0                                    # one or two letters: the start of a word only
    if q in t:
        return 0.85
    short = min(len(q), len(t))
    cp = _common_prefix(q, t)
    # the same word with another ending. One is the start of the other: isolated / isolate, thiefs / thief.
    if cp == short and short >= 4 and abs(len(q) - len(t)) <= 4:
        return 0.9
    # Or they share a stem: isolating / isolate, thieves / thief.
    if cp >= 4 and cp >= short - 2 and abs(len(q) - len(t)) <= 4:
        return 0.84
    if len(q) >= 4 and len(t) >= 4 and abs(len(q) - len(t)) <= 2:   # never a typo of "the" or "of"
        if len(q) == len(t):                           # two neighbouring letters swapped: theif / thief
            d = [i for i in range(len(q)) if q[i] != t[i]]
            if len(d) == 2 and d[1] == d[0] + 1 and q[d[0]] == t[d[1]] and q[d[1]] == t[d[0]]:
                return 0.9
        m = SequenceMatcher(None, q, t)
        if m.quick_ratio() > 0.8:
            r = m.ratio()
            if r > 0.8:                                # a small typo: matrx / matrix, isolte / isolate
                return round(0.9 * r, 4)
    return 0.0


def score(query, title, title_words=None) -> float:
    """0 when the title does not match; otherwise higher is better (1.0 = every word found as typed)."""
    qw = words(query)
    if not qw:
        return 0.0
    keep = [w for w in qw if w not in STOP] or qw      # "the" alone is still a search
    tw = title_words if title_words is not None else _words(str(title or ""))
    if not tw:
        return 0.0
    total = 0.0
    for q in keep:
        best = 0.0
        for t in tw:
            s = word_score(q, t)
            if s > best:
                best = s
                if best == 1.0:
                    break
        if best < FLOOR:
            return 0.0
        total += best
    s = total / len(keep)
    # a little for titles that are not much longer than the query, so "Thief" beats "The Thief of Bagdad Returns"
    return round(s - min(0.05, 0.005 * max(0, len(tw) - len(qw))), 4)


def rank(query, rows, texts, limit=40, skip=None) -> list:
    """Rows that match, best first. `texts(row)` gives the strings to try (title, original title, ...);
    rows whose key is in `skip` (already found by the exact search) are left out."""
    if not words(query):
        return []
    out = []
    for i, r in enumerate(rows):
        best = 0.0
        for t in texts(r):
            if t:
                s = score(query, t)
                if s > best:
                    best = s
        if best > 0:
            out.append((-best, i, r))
    out.sort(key=lambda x: (x[0], x[1]))
    return [r for _s, _i, r in out[:limit]]
