"""2.9.7: on the TV film page the action buttons stay on one row (the "..." button with them) and are
see-through; the focused button stays solid (MS-101)."""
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


print("2.9.7 TV film page buttons")
check(tuple(int(x) for x in version.__version__.split(".")) >= (2, 9, 7), "version is 2.9.7 or later (%s)" % version.__version__)

css = (ROOT / "app/static/tv-plex.css").read_text()
i = css.index("/* 2.9.7: film page buttons")
blk = css[i:]
SCOPE = "html.tv-mode.tv-plex.tv-plex-off "


def rule(selector_part):
    """The declarations of the first rule in the 2.9.7 block whose selector list contains selector_part."""
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", blk):
        if selector_part in m.group(1):
            return m.group(2)
    return ""


row = next((m.group(2) for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", blk)
            if m.group(1).strip().endswith(".actions.main-actions")), "")
check("flex-wrap: nowrap" in row, "the row of buttons does not wrap")
btn = rule(".actions.main-actions .btn,")
check("min-width: 0" in btn and "white-space: nowrap" in btn, "a button is as wide as its label (no 160 px minimum), on one line")
check("flex: 0 1 auto" in btn and "text-overflow: ellipsis" in btn and "overflow: hidden" in btn,
      "when five buttons do not fit, labels shorten instead of a button leaving the row")
more = rule(".actions.main-actions .more-btn")
check("min-width: 64px" in more, "the '...' button is a small square")
check("flex: 0 0 auto" in rule(".actions.main-actions .more-wrap"), "and it never shrinks away")

glass = rule(".actions .btn,\n")
m = re.search(r"background:\s*rgba\(\s*\d+,\s*\d+,\s*\d+,\s*([.\d]+)\s*\)", glass)
check(bool(m) and 0.15 <= float(m.group(1)) <= 0.45, "buttons are see-through (background alpha %s)" % (m.group(1) if m else "?"))
check("backdrop-filter: blur(" in glass and "-webkit-backdrop-filter: blur(" in glass, "with a blur of the artwork behind them")
check("color: #fff" in glass and "text-shadow:" in glass, "white text with a shadow, so it reads on a light backdrop")
m2 = re.search(r"border:\s*3px solid rgba\(\s*255,\s*255,\s*255,\s*([.\d]+)\s*\)", glass)
check(bool(m2), "a thin light edge of the same 3 px as before (no jump in size when focus moves)")
res = rule("#resume,")
m3 = re.search(r"rgba\(\s*255,\s*255,\s*255,\s*([.\d]+)\s*\)", res)
check(bool(m3) and 0.1 < float(m3.group(1)) < 0.5, "Resume is a shade brighter, still see-through")

foc = rule(".actions .btn:focus,")
check("text-shadow: none" in foc and "backdrop-filter: none" in foc, "the focused button drops the shadow and the blur")
before = css[:i]
check("background: #fff !important" in before and "color: #111 !important" in before,
      "and keeps the existing solid white focus rule (declared earlier, with !important)")
check("!important" not in blk, "nothing in the new block can override that focus rule")
check(all(sel.strip().startswith(SCOPE.strip()) for m in re.finditer(r"([^{}]+)\{", blk.split("*/", 1)[1])
          for sel in m.group(1).split(",") if sel.strip()),
      "every new rule is scoped to the TV film page layout (desktop and phone are untouched)")
lab = rule(".ways-row .ways-lab,")
check("font-size: 18px" in lab, "the 'Another way to watch' label is readable from a sofa")
check("opacity:" in rule(".actions .btn[disabled]"), "a copy that cannot be chosen looks dimmed")

js = (ROOT / "app/static/app.js").read_text()
check('<div class="actions main-actions">' in js and 'class="btn ghost more-btn" id="more"' in js and '<div class="more-wrap">' in js,
      "the page markup the rules target is what the page writes")
check('class="actions ways-row"' in js, "the ways row is an `actions` block, so it gets the same look")

print("\n%d failed" % failed)
sys.exit(1 if failed else 0)
