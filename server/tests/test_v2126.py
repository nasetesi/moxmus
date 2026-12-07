"""2.12.6: CPU and GPU temperatures on the server status card.

    python3 tests/test_v2126.py
"""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
os.environ["MS_DATA_DIR"] = tempfile.mkdtemp(prefix="ms-v2126-") + "/data"
from app.version import __version__  # noqa: E402

fails = []


def check(cond, msg):
    print(("  ok - " if cond else "  FAIL - ") + msg, flush=True)
    if not cond:
        fails.append(msg)


def section(t):
    print("\n" + t, flush=True)


section("version")
check(tuple(int(x) for x in __version__.split(".")) >= (2, 12, 6), "version is 2.12.6 or later (%s)" % __version__)

js = (ROOT / "app" / "static" / "app.js").read_text()
sysstat = (ROOT / "app" / "sysstat.py").read_text()
temps_src = (ROOT / "app" / "temps.py").read_text()

section("status API")
check("from . import temps" in sysstat or "from . import temps as _temps" in sysstat,
      "sysstat reads temperatures from temps.py")
check('"temps": tstat' in sysstat, "the status snapshot includes a temps field")
check("def read(" in temps_src and "cpu_c" in temps_src and "gpu_c" in temps_src,
      "temps.read returns cpu_c and gpu_c")
check("nvidia-smi" in temps_src and "timeout" in temps_src,
      "nvidia-smi is optional and timed out")
check("MS_HWMON_DIR" in temps_src, "tests can point the reader at a fake sysfs tree")
check("import sensors" not in temps_src and "psutil" not in temps_src,
      "no extra temperature packages")

section("status card")
check("function tempsRow(" in js and "function fmtTempC(" in js, "the card has temperature helpers")
check('label} ${fmtTempC(c)}' in js or "label} ${fmtTempC(c)}" in js, "the card shows 'CPU 54 °C' style text")
check("sysLevel(c, 80, 90)" in js, "amber at 80 °C and red at 90 °C")
check('t.cpu_c == null && t.gpu_c == null' in js, "the row is hidden when both temps are null")
check("${tempsRow(d)}" in js, "the temperature row is on the Server status panel")
check("tempsTip(d)" in js, "the top-bar tooltip includes temperatures when they exist")
check("disableScreenSaver" not in temps_src, "temps.py does not touch the screensaver")

# Wire the reader through sysstat.status() with a fake tree (and a fake /proc so
# this test does not depend on the machine it runs on).
section("sysstat includes temps")
proc = tempfile.mkdtemp(prefix="ms-v2126-proc-")
hw = tempfile.mkdtemp(prefix="ms-v2126-hw-")
os.environ["MS_PROC_DIR"] = proc
os.environ["MS_HWMON_DIR"] = hw
os.environ["MS_NVIDIA_SMI"] = "off"


def w(base, rel, text):
    p = Path(base) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


w(proc, "stat", "cpu  10 0 0 90 0 0 0 0 0 0\ncpu0 10 0 0 90 0 0 0 0 0 0\nintr 1\n")
w(proc, "meminfo", "MemTotal: 1000000 kB\nMemFree: 400000 kB\nMemAvailable: 500000 kB\n"
  "SwapTotal: 0 kB\nSwapFree: 0 kB\n")
w(proc, "loadavg", "0.10 0.10 0.10 1/100 1\n")
w(proc, "uptime", "10.0 10.0\n")
w(proc, "self/status", "Name:\tpython3\nVmRSS:\t  1024 kB\n")
w(hw, "hwmon0/name", "k10temp\n")
w(hw, "hwmon0/temp1_input", "54000\n")
w(hw, "hwmon0/temp1_label", "Tctl\n")
w(hw, "hwmon1/name", "amdgpu\n")
w(hw, "hwmon1/temp1_input", "61000\n")
w(hw, "hwmon1/temp1_label", "edge\n")

# Import after the env is set: sysstat.PROC is bound at import, temps reads the env each call.
import app.sysstat as sysstat_mod  # noqa: E402
# If this process already imported sysstat (it shouldn't), PROC may be /proc.
if getattr(sysstat_mod, "PROC", None) != proc:
    sysstat_mod.PROC = proc
from app import temps as temps_mod  # noqa: E402
temps_mod.clear_cache()
snap = sysstat_mod._sample()
check(snap.get("temps") == {"cpu_c": 54, "gpu_c": 61, "gpu_name": "amdgpu"},
      "status snapshot temps match the fake tree (%s)" % snap.get("temps"))

# Empty hwmon (the VM): temps are null, the card hides the row
for p in Path(hw).rglob("*"):
    if p.is_file():
        p.unlink()
# leave empty dirs
temps_mod.clear_cache()
snap2 = sysstat_mod._sample()
check(snap2.get("temps") == {"cpu_c": None, "gpu_c": None, "gpu_name": None},
      "no sensors: temps are null (%s)" % snap2.get("temps"))

if fails:
    print("\n%d failed" % len(fails))
    sys.exit(1)
print("\nall checks passed")
