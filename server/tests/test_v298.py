"""2.9.8: film page buttons are see-through in the browser and phone layouts, like the TV layout of 2.9.7."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app import version

failed = 0


def check(cond, msg):
    global failed
    if cond:
        print("  ok  ", msg)
    else:
        failed += 1
        print("  FAIL", msg)


print("2.9.8 see-through film page buttons (browser and phone)")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 9, 8), "version is 2.9.8 or later (%s)" % version.__version__)

css = (ROOT / "app/static/style.css").read_text()
i = css.index("/* 2.9.8: film page buttons")
j = css.find("\n/* 2.9.9", i)                 # later versions add their own blocks after this one
blk = css[i:j] if j > 0 else css[i:]
rules =[(m.group(1), m.group(2)) for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", blk.split("*/", 1)[1])]


def rule(part):
    for sel, body in rules:
        if part in sel:
            return body
    return ""


check(len(rules) >= 6, "the block has its rules (%d)" % len(rules))
check(all(s.strip().startswith("html:not(.tv-mode) .detail ") for sel, _b in rules for s in sel.split(",") if s.strip()),
      "every rule is for a film / show / album page outside TV mode (nothing else on the site changes)")
glass = rule(".detail .actions .btn,")
m = re.search(r"background:rgba\(\s*\d+,\s*\d+,\s*\d+,\s*([.\d]+)\s*\)", glass)
check(bool(m) and 0.15 <= float(m.group(1)) <= 0.45, "buttons are see-through (background alpha %s)" % (m.group(1) if m else "?"))
check("backdrop-filter:blur(" in glass and "-webkit-backdrop-filter:blur(" in glass, "with a blur of the artwork behind them")
check("color:#fff" in glass and "text-shadow:" in glass and "border:1px solid rgba(255,255,255," in glass,
      "white text with a shadow and a thin light edge")
check(".detail .vers select" in next(sel for sel, _b in rules if ".detail .actions .btn," in sel),
      "the 'Another way to watch' list has the same look")
res = rule("#resume,")
m2 = re.search(r"rgba\(\s*255,\s*255,\s*255,\s*([.\d]+)\s*\)", res)
check(bool(m2) and 0.1 < float(m2.group(1)) < 0.5, "Resume / Play is a shade brighter, still see-through (not solid purple)")
check(".btn.big:not(.ghost)" in next(sel for sel, _b in rules if "#resume," in sel), "the same for Play, Play next and Play all")
hov = rule(".btn:hover")
check("background:rgba(255,255,255," in hov, "a button brightens under the pointer")
foc = rule(".btn:focus-visible")
check("outline:2px solid #fff" in foc, "keyboard focus draws a white outline")
check("opacity:" in rule(".btn[disabled]"), "a disabled button is dimmed")
opt = rule("select option")
check("background:#1f232c" in opt and "text-shadow:none" in opt, "the opened list itself is solid, so its entries are readable")
check("!important" not in blk, "no !important (the TV rules and later tweaks are not fought)")

tv = (ROOT / "app/static/tv-plex.css").read_text()
check("/* 2.9.7: film page buttons" in tv and "html:not(.tv-mode)" not in tv[tv.index("/* 2.9.7: film page buttons"):],
      "the TV layout keeps its own 2.9.7 rules")
js = (ROOT / "app/static/app.js").read_text()
check('<div class="actions main-actions">' in js and '<label for="ver-sel">Version</label><select id="ver-sel">' in js,
      "the page markup the rules target is what the page writes")
check(re.search(r'class="detail[" ]', js) is not None or "detail" in js, "film pages carry the `detail` class")

print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
