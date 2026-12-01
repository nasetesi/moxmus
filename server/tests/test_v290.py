"""2.9.0: forgiving search. "Isolated" finds "The Isolate Thief"; word order, word endings and small typos."""
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["MS_DATA_DIR"] = tempfile.mkdtemp(prefix="ms-v290-") + "/data"
os.environ.pop("MS_TMDB_KEY", None)
from app import auth, db, fuzzy, server, version  # noqa: E402

failed = 0

def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


print("2.9.0 forgiving search: the scoring")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 9, 0), "version is 2.9.0 or later (%s)" % version.__version__)

T = ["The Isolate Thief", "Thief", "The Thief of Bagdad", "Isolation", "Insulate", "The Matrix", "The Matrix Reloaded", "Amélie",
     "Spider-Man: No Way Home", "Schindler's List", "WALL·E", "Iron Man", "The Iron Giant", "Island", "Related", "Them", "Then Came You"]

def found(q):
    return [t for t in sorted(T, key=lambda t: -fuzzy.score(q, t)) if fuzzy.score(q, t) > 0]

check(found("Isolated")[:1] == ["The Isolate Thief"], "Isolated -> The Isolate Thief first (%s)" % found("Isolated")[:2])
check(found("isolating thieves") == ["The Isolate Thief"], "isolating thieves -> The Isolate Thief")
check(found("thief isolate") == ["The Isolate Thief"], "words in another order")
check(found("Isolated Theif") == ["The Isolate Thief"], "an ending and a typo together")
check(found("theif")[:1] == ["Thief"] and set(found("theif")) == {"Thief", "The Isolate Thief", "The Thief of Bagdad"},
      "theif -> the three Thief titles, the shortest first, and nothing else (%s)" % found("theif"))
check(found("matrx") == ["The Matrix", "The Matrix Reloaded"], "a missing letter")
check(found("amelie") == ["Amélie"], "accents do not matter")
check(found("spiderman") == ["Spider-Man: No Way Home"] and found("spider man") == ["Spider-Man: No Way Home"], "spiderman / spider man / Spider-Man")
check(found("schindlers") == ["Schindler's List"], "apostrophes do not matter")
check(found("walle") == ["WALL·E"], "punctuation inside a title")
check(found("them") == ["Them"], "a short word is not a typo of 'the' (%s)" % found("them"))
check(found("the isolate")[:1] == ["The Isolate Thief"] and "The Matrix" not in found("the isolate"), "'the' in the query is not what decides a match")
check(fuzzy.score("the isolation", "Isolation") > 0, "'the' in the query does not have to be in the title")
check(len(found("the")) >= 5, "'the' alone is still a search")
check(found("xyzzy") == [] and found("") == [] and found("   ") == [], "nonsense and nothing find nothing")
check(found("is")[:2] == ["Isolation", "Island"] or set(found("is")) == {"Isolation", "Island", "The Isolate Thief"}, "two letters match the start of a word only")
check("Related" in found("ted"), "three letters inside a word still match, as the exact search does")
check(fuzzy.word_score("ted", "related") == 0.85, "a piece of a word scores as a substring")
check(fuzzy.word_score("isolate", "insulate") == 0, "isolate is not insulate")
check(fuzzy.word_score("iron", "icon") == 0, "one letter changed in a four-letter word is not a match")
check(fuzzy.score("matrix", "The Matrix") > fuzzy.score("matrix", "The Matrix Reloaded"), "shorter titles first on a tie")
rows = [{"k": i, "t": t} for i, t in enumerate(T)]
r = fuzzy.rank("isolated", rows, lambda r: (r["t"], None), limit=1)
check([x["t"] for x in r] == ["The Isolate Thief"], "rank() gives the best rows, limited")
check(fuzzy.rank("", rows, lambda r: (r["t"],)) == [], "rank() with an empty query is empty")

print("2.9.0 forgiving search: /api/search")
db.migrate()
auth.create_user("admin", "TestPass14!", is_admin=True)
U = {"id": 1, "is_admin": 1}
now = int(time.time())
with db.tx() as c:
    for lid, name, kind in [(1, "Movies", "movies"), (3, "TV", "tv"), (5, "Music", "music")]:
        c.execute("INSERT INTO libraries(id,name,kind,path,scan_interval_h,created_at,sort_order) VALUES(?,?,?,?,0,?,?)",
                  (lid, name, kind, "/srv/x/%d" % lid, now, lid))
NEXT = {"id": 100}

def add(lib, title, kind="movie", media="video", show=None, season=None, episode=None, album=None, artist=None, w=1920, h=1080):
    NEXT["id"] += 1
    i = NEXT["id"]
    with db.tx() as c:
        c.execute("INSERT INTO items(id,library_id,path,media_type,kind,title,sort_title,year,width,height,bitrate,size,mtime,added_at,"
                  "show,season,episode,album,artist,duration) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?,?,?,?,?)",
                  (i, lib, "/srv/x/%d/%s.%d.mkv" % (lib, title, i), media, kind, title, title.lower(), 2020, w, h, 8000000, 1,
                   now - i, show, season, episode, album, artist, 7200))
    return i

thief4k = add(1, "The Isolate Thief", w=3840, h=2160)
add(1, "The Isolate Thief")                       # a 1080p copy of the same film
for t in ("The Matrix", "The Matrix Reloaded", "Iron Man", "Island", "Them", "Amélie"):
    add(1, t)
for n in range(1, 7):
    add(1, "Star Trek %d" % n)
for e in (1, 2):
    add(3, "Episode %d" % e, kind="episode", show="Breaking Bad", season=1, episode=e)
    add(3, "Episode %d" % e, kind="episode", show="The Mandalorian", season=1, episode=e)
for n in (1, 2):
    add(5, "Track %d" % n, kind="track", media="audio", album="Abbey Road", artist="The Beatles")

res = server.search("Isolated", u=U)
tl = [i["title"] for i in res["items"]]
check(tl == ["The Isolate Thief"], "Isolated finds The Isolate Thief, once for its two copies (%s)" % tl)
check(res["closest"] is True, "the answer says these are the closest titles")
check(res["items"][0]["id"] == thief4k, "and it is the 4K copy, as in the exact search")
res = server.search("Isolate", u=U)
check([i["title"] for i in res["items"]] == ["The Isolate Thief"] and res["closest"] is False, "an exact match is not marked as closest and is not repeated")
res = server.search("thief isolate", u=U)
check([i["title"] for i in res["items"]] == ["The Isolate Thief"], "words in another order")
res = server.search("matrx", u=U)
check([i["title"] for i in res["items"]] == ["The Matrix", "The Matrix Reloaded"], "matrx finds both Matrix films")
res = server.search("star trek", u=U)
check(len(res["items"]) == 6 and res["closest"] is False, "plenty of exact results: no closest pass, no extra titles (%d)" % len(res["items"]))
res = server.search("matrix", u=U)
check([i["title"] for i in res["items"]] == ["The Matrix", "The Matrix Reloaded"], "few exact results: nothing is listed twice (%s)" % [i["title"] for i in res["items"]])
res = server.search("braking bad", u=U)
check([s["show"] for s in res["shows"]] == ["Breaking Bad"] and res["closest"] is True, "a show with a typo (%s)" % [s["show"] for s in res["shows"]])
check(res["shows"][0].get("episodes") == 2, "the show keeps its episode count")
res = server.search("mandalorians", u=U)
check([s["show"] for s in res["shows"]] == ["The Mandalorian"], "a show with another ending")
res = server.search("abby road", u=U)
check([(a["artist"], a["album"]) for a in res["albums"]] == [("The Beatles", "Abbey Road")], "an album with a typo (%s)" % res["albums"])
res = server.search("beetles", u=U)
check([a["album"] for a in res["albums"]] == ["Abbey Road"], "an artist with a typo")
res = server.search("xyzzy", u=U)
check(not res["items"] and not res["shows"] and not res["albums"] and res["closest"] is False, "nonsense still finds nothing")
res = server.search("is", u=U)
check(res["closest"] is False, "one or two letters: exact search only")
check(set(res) >= {"items", "episodes", "shows", "albums", "tracks", "closest"}, "the answer keeps every section")
js = (ROOT / "app/static/app.js").read_text()
check("if (d.closest) html +=" in js, "the search page says when closest titles are included")

print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
