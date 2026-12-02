"""2.9.5: a viewer on the server's own network who came in through the public name is offered the LAN address."""
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TMP = tempfile.mkdtemp(prefix="ms-v295-")
os.environ["MS_DATA_DIR"] = TMP + "/data"
os.environ.pop("MS_TMDB_KEY", None)
os.environ.pop("MS_TRUSTED_PROXIES", None)
from app import db, discover, netutil, samenet, server, settings, version  # noqa: E402

failed = 0

def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


print("2.9.5 same-network hint")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 9, 5), "version is 2.9.5 or later (%s)" % version.__version__)
db.migrate()
settings.put("trusted_proxies", "192.0.2.20")
netutil.invalidate()
discover._addresses = lambda: ["192.0.2.10"]
discover.listen_port = lambda: 8099
PROXY = "192.0.2.20"
HOME4, HOME6 = "93.184.216.34", "2606:4700:aa:bb:1:2:3:4"

def reset():
    samenet._state.update({"nonce": "", "ips": [], "last_try": 0.0})
    settings.put(samenet.KEY, "[]")

reset()
check(samenet.public_ips() == [] and samenet.same_network(HOME4) is False, "before the self check nothing matches")
check(samenet.hint(PROXY, {"cf-connecting-ip": HOME4}) == {"same": False}, "... so nobody gets a hint")

# ---- the self check
settings.put("public_url", "")
check(samenet.probe(fetch=lambda u: json.dumps({"ip": HOME4})) is None, "no public address set: no self check")
settings.put("public_url", "http://media.example.com")
check(samenet.probe(fetch=lambda u: json.dumps({"ip": HOME4})) is None, "a plain-http public address: no self check")
settings.put("public_url", "https://media.example.com/")
seen = {}
def fake(url):
    seen["url"] = url
    seen["nonce_live"] = samenet.nonce_ok(url.split("n=")[1])
    return json.dumps({"ip": HOME4})
got = samenet.probe(fetch=fake)
check(got == HOME4 and samenet.public_ips() == [HOME4], "the self check records the address the public name saw")
check(seen["url"].startswith("https://media.example.com/api/whoami-ip?n=") and len(seen["url"].split("n=")[1]) >= 20, "it asks its own public address, with a one-time code")
check(seen["nonce_live"] is True and samenet.nonce_ok(seen["url"].split("n=")[1]) is False, "the code works during the check and not afterwards")
check(samenet.nonce_ok("") is False and samenet.nonce_ok("guess") is False, "no code or a guessed code is refused")
samenet._state["ips"] = None
check(samenet.public_ips() == [HOME4], "the address is kept across a restart (settings table)")
for bad in ("192.168.1.5", "10.0.0.1", "127.0.0.1", "not-an-ip", "", "::1", "fe80::1"):
    check(samenet.probe(fetch=lambda u, b=bad: json.dumps({"ip": b})) is None, "an answer of %r is not recorded" % bad)
check(samenet.probe(fetch=lambda u: "<html>error</html>") is None and samenet.probe(fetch=lambda u: (_ for _ in ()).throw(OSError("down"))) is None,
      "a broken answer or no answer is not an error")
check(samenet.public_ips() == [HOME4], "none of that changed what is known")
samenet.probe(fetch=lambda u: json.dumps({"ip": HOME6}))
check(set(samenet.public_ips()) == {HOME4, HOME6}, "an IPv6 answer is kept next to the IPv4 one")

# ---- who is on the same network
check(samenet.same_network(HOME4) is True and samenet.same_network("93.184.216.35") is False, "IPv4: the same address only")
check(samenet.same_network("2606:4700:aa:bb:ffff::9") is True and samenet.same_network("2606:4700:ab:bb::9") is False, "IPv6: the same prefix (a /64 in 2.9.5, the /56 since 2.9.6)")
check(samenet.same_network("192.0.2.30") is False and samenet.same_network("?") is False, "a private or unreadable address never matches")
check(samenet.same_network(HOME4, now=time.time() + samenet.MAX_AGE_S + 5) is False, "an answer older than a week no longer counts")

# ---- the hint
H = lambda **kw: {k.replace("_", "-"): v for k, v in kw.items()}
check(samenet.hint(PROXY, H(cf_connecting_ip=HOME4)) == {"same": True, "url": "http://192.0.2.10:8099"},
      "through the proxy from the home address: the LAN address is offered")
check(samenet.hint(PROXY, H(x_forwarded_for="2606:4700:aa:bb::77")) == {"same": True, "url": "http://192.0.2.10:8099"}, "the same over IPv6")
check(samenet.hint(PROXY, H(cf_connecting_ip="151.101.1.1")) == {"same": False}, "through the proxy from somewhere else: nothing")
check(samenet.hint("192.0.2.30", {}) == {"same": False}, "connected straight to the server: nothing (already on the short path)")
check(samenet.hint("192.0.2.30", H(cf_connecting_ip=HOME4)) == {"same": False}, "forwarded headers from an address that is not the trusted proxy are not believed")
check(samenet.hint(PROXY, {}) == {"same": False} and samenet.hint("", H(cf_connecting_ip=HOME4)) == {"same": False}, "no forwarded address, or no peer: nothing")
discover._addresses = lambda: []
check(samenet.hint(PROXY, H(cf_connecting_ip=HOME4)) == {"same": False}, "no LAN address to offer: nothing")
discover._addresses = lambda: ["192.0.2.10"]
settings.put("same_network_hint", "0")
check(samenet.hint(PROXY, H(cf_connecting_ip=HOME4)) == {"same": False}, "same_network_hint = 0 turns it off")
settings.put("same_network_hint", "1")

# ---- routes
class Req:
    def __init__(self, peer, headers):
        self.client = type("C", (), {"host": peer})()
        self.headers = headers
try:
    server.whoami_ip(Req(PROXY, {"cf-connecting-ip": HOME4}), n="nope")
    check(False, "/api/whoami-ip without the code is refused")
except Exception as e:
    check(getattr(e, "status_code", 0) == 404, "/api/whoami-ip without the code is a 404")
n = samenet.new_nonce()
r = server.whoami_ip(Req(PROXY, {"cf-connecting-ip": HOME4}), n=n)
check(json.loads(r.body) == {"ip": HOME4}, "with the code it answers the address the request came from")
r = server.same_network(Req(PROXY, {"CF-Connecting-IP": HOME4}), u={"id": 1})
check(r == {"same": True, "url": "http://192.0.2.10:8099"}, "/api/same-network gives the hint to a signed-in viewer (header names in any case)")
src = (ROOT / "app/server.py").read_text()
a = src.index('@app.get("/api/same-network")')
check("auth.require_user" in src[a:a + 160], "/api/same-network needs a sign-in")
check('target=samenet.loop' in src, "the self check runs in the background from start-up")
sn = (ROOT / "app/samenet.py").read_text()
check("urllib.request" in sn and sn.count("http") < 40 and "ipify" not in sn and "icanhazip" not in sn, "no outside what-is-my-address service is used")

# ---- the page
js = (ROOT / "app/static/app.js").read_text()
blk = js[js.index("async function checkSameNetwork() {"):js.index("function handleActivity(d) {")]
check('location.protocol !== "https:"' in blk and "isAndroidWebView()" in blk and "isTvMode()" in blk, "only asked from an https page in a browser (not the app, not TV mode)")
check('api("/api/same-network"' in blk and 'target="_blank"' in blk and 'rel="noopener"' in blk, "the hint is a link that opens the LAN address in a new tab")
check("Not now" in blk and "hide(30)" in blk and "localStorage.setItem(SAMENET.KEY" in blk, "Not now hides it for 30 days")
check("SAMENET.asked = true" in blk and "checkSameNetwork();" in js[js.index("function handleActivity(d) {"):][:200], "asked once per page load")
check("You sign in once more there." in blk, "it says a sign-in is needed there")
check(".samenet{" in (ROOT / "app/static/style.css").read_text(), "the bar has its style")

shutil.rmtree(TMP, ignore_errors=True)
print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
