"""2.12.5: feedback when an admin accepts a shared server in the web UI.

Accept used to sit on POST /api/sharing/accept until the first catalog sync finished,
with no busy state and only a brief "Libraries added" toast. On a public address the
sync can take a long time (or stall), so the click looked like it did nothing.

    python3 tests/test_v2125.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v2125-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
from app.version import __version__  # noqa: E402
import _private  # private-name list lives outside the repo (tests/_private.py)

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def section(t):
    print("\n" + t, flush=True)


section("version")
check(tuple(int(x) for x in __version__.split(".")) >= tuple(int(x) for x in "2.12.5".split(".")), "version is 2.12.5 or later (%s)" % __version__)

js = (ROOT / "app" / "static" / "app.js").read_text()
fed = (ROOT / "app" / "fed.py").read_text()

section("Settings > Sharing: Add a shared server")
# the form Nase used: Share > Add a shared server > Continue > Accept
check('id="share-confirm"' in js and 'id="share-add"' in js, "Add a shared server still uses the Accept button")
check('id="share-add-err"' in js, "the add-server dialog has an inline error box")
check('go.textContent = "Adding…"' in js or 'go.textContent = "Adding..."' in js, "Accept shows a busy Adding label")
check("go.disabled = true" in js, "Accept is disabled while the request runs")
check('prevBtn.textContent = "Checking…"' in js or 'prevBtn.textContent = "Checking..."' in js,
      "Continue shows a busy Checking label")
check('"Added " + name + ", syncing titles..."' in js,
      "success names the server and says titles are syncing")
check('name + " was already added, syncing titles..."' in js,
      "a server that was already connected gets its own confirmation")
check("This server is already connected; accepting updates its libraries." in js,
      "the preview says so when the server is already connected")
check("await refreshLibs()" in js and "redraw();" in js,
      "success refreshes the library list and redraws Sharing")
# errors stay in the dialog, not only a toast that is easy to miss
accept_handler = js.split("$(\"#share-confirm\").onclick")[1].split("$(\"#share-preview\")")[0] if "$(\"#share-confirm\").onclick" in js else ""
# there may be only one share-confirm handler; take the block after the first assignment in bindSharing
idx = js.find('$("#share-confirm").onclick = async () => {')
check(idx > 0, "Accept has a click handler")
chunk = js[idx:idx + 1800]
check("errBox.textContent = err.message" in chunk, "a failed Accept shows the server error in the dialog")
check("go.disabled = false" in chunk and "oldLabel" in chunk, "a failed Accept re-enables the button and keeps the dialog open")
check('toast("Libraries added")' not in js, "the short 'Libraries added' toast is gone")
check("toast(err.message || \"Could not accept\", true)" not in chunk,
      "Accept failures are not toast-only in the Settings dialog")

section("link-based Add to my server (viewAddShare)")
idx2 = js.find('id="as-go"')
chunk2 = js[idx2:idx2 + 2200] if idx2 > 0 else ""
check('go.textContent = "Adding…"' in chunk2 or 'go.textContent = "Adding..."' in chunk2,
      "Add to my server also shows a busy Adding label")
check('"Added " + name + ", syncing titles..."' in chunk2,
      "the link path uses the same success wording")
check('$("#as-err").textContent = e.message' in chunk2, "the link path still shows errors inline")
check("go.textContent = oldLabel" in chunk2, "the link path re-enables the button after an error")

section("Accept returns after pairing, not after a long catalog sync")
check('name="fed-sync-accept-%s"' in fed or "fed-sync-accept-%s" in fed,
      "the first catalog sync runs in a background thread")
check("t.join(3)" in fed, "Accept waits at most 3 seconds for a fast local sync")
check("catalog sync continues in the background" in fed,
      "a slower sync is left running after Accept returns")
check('"already": already' in fed, "the confirm response tells the UI when the server was already added")
# the old blocking call is gone
blocking = """try:
        log.info("accept: syncing catalog for peer %s", pid)
        sync_peer(pid)
        log.info("accept: sync done")
    except Exception:
        log.exception("catalog sync after pair")
    return {"ok": True, "peer_id": pid, "name": name, "shared_by": shared_by, "fingerprint": data.get("fingerprint"),
            "older_server": older, "libraries": list_remote_libraries(pid)}"""
check(blocking not in fed, "Accept no longer waits for sync_peer to finish before returning")

section("catalog sync commits a page at a time, posters after")
check("item_count stays 0 until the first page commits" in fed or "item_count stays 0 until the first page" in fed,
      "a new remote library does not advertise the pair-time item_count over an empty grid")
check("def _sync_items(peer, rlid, remote_lib_id, since):" in fed,
      "_sync_items no longer takes the outer write connection")
check("with db.tx() as c:" in fed[fed.find("def _sync_items"):fed.find("def _sync_items")+1800],
      "each item page is committed in its own transaction")
# posters must be fetched after the page transaction, not inside the INSERT loop
sync_fn = fed[fed.find("def _sync_items"):fed.find("def fed_thumb")]
# the _cache_art call in _sync_items should be after the while loop
idx_while = sync_fn.find("while True:")
idx_break = sync_fn.find("break")
idx_art = sync_fn.rfind("_cache_art(")
check(idx_art > idx_break > idx_while, "poster fetches run after the page loop, not inside the write")
check("never hold a write lock during the fetches" in fed, "the comment records that posters are outside the write")

section("empty shared library says it is syncing, not 'No videos found'")
check("Syncing titles from the other server…" in js, "the empty grid explains that titles are still arriving")
check("function libSyncing(l)" in js, "a helper detects a remote library that has not finished its first sync")
check("libSyncing(lib) ? \"Syncing titles from the other server…\"" in js or
      'libSyncing(lib) ? "Syncing titles from the other server…"' in js,
      "No videos found is not shown while last_sync is still empty")
check("so far, syncing" in js, "the header does not treat the pair-time count as a finished grid")
check("route._poll = setInterval" in js[js.find("if (libSyncing(lib))"):js.find("if (libSyncing(lib))")+900],
      "the library page polls while the first sync is still running")

section("public docs stay on example addresses")
# new comments and UI strings in this change must not mention private names
new_bits = js[idx:idx + 2500] + fed[fed.find("already = False"):fed.find("already = False") + 2500]
check(not any(n.lower() in new_bits.lower() for n in _private.names()) and "192.168." not in new_bits,
      "new code does not include private host names or private LAN IPs")
check("example.com" in js[js.find("share-in-link"):js.find("share-in-link") + 400],
      "the paste-link placeholder still uses example.com")

print()
if fails:
    print("FAILED: %d" % len(fails))
    for f in fails:
        print("  -", f)
    sys.exit(1)
print("ALL PASSED")
