"""2.12.6: CPU and GPU temperatures from a fake sysfs hwmon tree.

    python3 tests/test_temps.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
HWMON = tempfile.mkdtemp(prefix="ms-hwmon-")
os.environ["MS_HWMON_DIR"] = HWMON
os.environ["MS_NVIDIA_SMI"] = "off"

from app import temps  # noqa: E402

n_ok = 0


def check(cond, msg):
    global n_ok
    if not cond:
        print("FAIL -", msg)
        sys.exit(1)
    n_ok += 1
    print("ok -", msg)


def chip(name, entries, dirname=None):
    """Write a fake hwmon chip: name plus tempN_input / tempN_label pairs."""
    n = len(list(Path(HWMON).glob("hwmon*")))
    d = Path(HWMON) / (dirname or ("hwmon%d" % n))
    d.mkdir(parents=True, exist_ok=True)
    (d / "name").write_text(name + "\n")
    for i, (label, milli) in enumerate(entries, start=1):
        (d / ("temp%d_input" % i)).write_text(str(milli) + "\n")
        if label is not None:
            (d / ("temp%d_label" % i)).write_text(label + "\n")
    return d


def wipe():
    for p in Path(HWMON).iterdir():
        if p.is_dir():
            for f in p.iterdir():
                f.unlink()
            p.rmdir()
        else:
            p.unlink()
    temps.clear_cache()


# Empty tree (a VM): everything is null
wipe()
s = temps.read(force=True)
check(s == {"cpu_c": None, "gpu_c": None, "gpu_name": None}, "empty hwmon is all null (%s)" % s)

# Test server: Ryzen k10temp Tctl + amdgpu edge
wipe()
chip("k10temp", [("Tctl", 65000)])
chip("amdgpu", [("edge", 65000)])
s = temps.read(force=True)
check(s == {"cpu_c": 65, "gpu_c": 65, "gpu_name": "amdgpu"}, "k10temp Tctl + amdgpu edge (%s)" % s)

# Junction is preferred over edge on amdgpu
wipe()
chip("amdgpu", [("edge", 61000), ("junction", 78000)])
chip("k10temp", [("Tctl", 54000)])
s = temps.read(force=True)
check(s["gpu_c"] == 78 and s["cpu_c"] == 54, "amdgpu junction beats edge (%s)" % s)

# Tdie is accepted
wipe()
chip("k10temp", [("Tdie", 71000)])
s = temps.read(force=True)
check(s["cpu_c"] == 71, "k10temp Tdie (%s)" % s)

# Dual-socket coretemp: hottest package, not a core
wipe()
chip("coretemp", [
    ("Package id 0", 42000),
    ("Core 0", 36000),
    ("Core 13", 90000),
], "hwmon0")
chip("coretemp", [
    ("Package id 1", 47000),
    ("Core 0", 33000),
], "hwmon1")
# i915 with power/energy only: no temp files (Arc A310 on this kernel)
d = Path(HWMON) / "hwmon2"
d.mkdir()
(d / "name").write_text("i915\n")
(d / "energy1_input").write_text("17838317687\n")
(d / "in0_input").write_text("0\n")
s = temps.read(force=True)
check(s["cpu_c"] == 47, "hottest coretemp package, cores ignored (%s)" % s)
check(s["gpu_c"] is None and s["gpu_name"] == "i915", "i915 without temp*_input still names the GPU (%s)" % s)

# i915 / xe with a temp
wipe()
chip("coretemp", [("Package id 0", 54000)])
chip("xe", [("loc1", 61000)])
s = temps.read(force=True)
check(s == {"cpu_c": 54, "gpu_c": 61, "gpu_name": "xe"}, "xe GPU temp (%s)" % s)

# zenpower fallback, then acpitz if nothing else
wipe()
chip("zenpower", [("Tctl", 59000)])
s = temps.read(force=True)
check(s["cpu_c"] == 59, "zenpower Tctl (%s)" % s)
wipe()
chip("acpitz", [(None, 48000)])
s = temps.read(force=True)
check(s["cpu_c"] == 48, "acpitz fallback (%s)" % s)

# coretemp with only per-core sensors (no package label)
wipe()
chip("coretemp", [("Core 0", 41000), ("Core 1", 44000)])
s = temps.read(force=True)
check(s["cpu_c"] == 44, "coretemp falls back to hottest core (%s)" % s)

# Bogus / unreadable values are ignored
wipe()
d = chip("k10temp", [("Tctl", 999999000)])  # 999999 C, rejected
# overwrite with a non-integer too in a second chip
chip("coretemp", [])
(Path(HWMON) / "hwmon1" / "name").write_text("coretemp\n")
(Path(HWMON) / "hwmon1" / "temp1_input").write_text("not-a-number\n")
s = temps.read(force=True)
check(s["cpu_c"] is None, "out-of-range and junk readings are ignored (%s)" % s)

# Cache: a second read within CACHE_S reuses the snapshot even if files change
wipe()
chip("k10temp", [("Tctl", 50000)])
s1 = temps.read(force=True)
chip("k10temp", [("Tctl", 80000)], "hwmon0")  # overwrite same dir? chip() uses next index
# update the existing file
for p in Path(HWMON).glob("hwmon*/temp1_input"):
    p.write_text("80000\n")
s2 = temps.read()
check(s2 == s1 and s1["cpu_c"] == 50, "cached for a few seconds (%s then %s)" % (s1, s2))
time.sleep(0.05)
s3 = temps.read(force=True)
check(s3["cpu_c"] == 80, "force=True bypasses the cache (%s)" % s3)

# nvidia-smi fallback when no GPU hwmon temp (and times out cleanly)
os.environ["MS_NVIDIA_SMI"] = "auto"
wipe()
chip("coretemp", [("Package id 0", 40000)])


class _Done:
    def __init__(self, rc, out, delay=0):
        self.returncode = rc
        self.stdout = out
        self.stderr = ""
        self.delay = delay


def fake_which(name):
    return "/usr/bin/nvidia-smi" if name == "nvidia-smi" else None


def fake_run(cmd, **kw):
    check("timeout" in kw and kw["timeout"] == temps.NVIDIA_TIMEOUT_S, "nvidia-smi is given a timeout")
    return _Done(0, "61, NVIDIA GeForce GTX 1660\n")


orig_which, orig_run = temps.shutil.which, temps.subprocess.run
temps.shutil.which = fake_which
temps.subprocess.run = fake_run
temps.clear_cache()
s = temps.read(force=True)
temps.shutil.which, temps.subprocess.run = orig_which, orig_run
check(s["gpu_c"] == 61 and s["gpu_name"] == "NVIDIA GeForce GTX 1660", "nvidia-smi fallback (%s)" % s)

# nvidia-smi is not used when amdgpu already has a temp
wipe()
chip("k10temp", [("Tctl", 50000)])
chip("amdgpu", [("edge", 55000)])
called = []


def boom(*a, **k):
    called.append(1)
    raise AssertionError("nvidia-smi should not run")


temps.shutil.which = lambda n: "/usr/bin/nvidia-smi"
temps.subprocess.run = boom
temps.clear_cache()
s = temps.read(force=True)
temps.shutil.which, temps.subprocess.run = orig_which, orig_run
check(not called and s["gpu_c"] == 55 and s["gpu_name"] == "amdgpu", "nvidia-smi skipped when hwmon has a GPU temp")

# a hung nvidia-smi does not escape the timeout
wipe()
chip("coretemp", [("Package id 0", 40000)])


def hung(*a, **k):
    raise temps.subprocess.TimeoutExpired(cmd="nvidia-smi", timeout=k.get("timeout") or 1)


temps.shutil.which = fake_which
temps.subprocess.run = hung
temps.clear_cache()
s = temps.read(force=True)
temps.shutil.which, temps.subprocess.run = orig_which, orig_run
check(s["cpu_c"] == 40 and s["gpu_c"] is None, "nvidia-smi timeout returns null GPU temp (%s)" % s)

print("\n%d checks passed" % n_ok)
