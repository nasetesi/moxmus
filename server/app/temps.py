"""2.12.6: CPU and GPU temperatures from sysfs hwmon. No root, no extra packages.

Reads /sys/class/hwmon (or $MS_HWMON_DIR) only. Results are cached for a few seconds.
NVIDIA is a fallback: nvidia-smi is used only when it is on PATH and no GPU hwmon
temp was found, and is given a short timeout so a hung binary cannot stall status.
"""
import os
import shutil
import subprocess
import threading
import time

CACHE_S = 5.0
NVIDIA_TIMEOUT_S = 1.5

# Prefer package / control readings over per-core or board sensors.
_CPU_PACK_LABELS = ("tctl", "tdie", "tccd1", "tccd2")
_GPU_CHIPS = ("amdgpu", "i915", "xe", "nouveau")
_CPU_CHIPS = ("k10temp", "coretemp", "zenpower")

_lock = threading.Lock()
_cache = {"at": 0.0, "val": None}


def _hwmon_dir():
    return os.environ.get("MS_HWMON_DIR", "/sys/class/hwmon")


def _read(path):
    try:
        with open(path, "r") as f:
            return f.read().strip()
    except (OSError, UnicodeDecodeError):
        return None


def _milli_c(path):
    """hwmon temp*_input is millidegrees C. Reject clearly bogus values."""
    raw = _read(path)
    if raw is None:
        return None
    try:
        n = int(raw.split()[0])
    except (ValueError, IndexError):
        return None
    c = n / 1000.0 if abs(n) > 200 else float(n)
    if c < -20 or c > 150:
        return None
    return int(round(c))


def _sensors(chip_dir):
    out = []
    try:
        names = os.listdir(chip_dir)
    except OSError:
        return out
    for fn in names:
        if not (fn.startswith("temp") and fn.endswith("_input")):
            continue
        num = fn[4:-6]  # "temp1_input" -> "1"
        label = _read(os.path.join(chip_dir, "temp%s_label" % num)) or ""
        val = _milli_c(os.path.join(chip_dir, fn))
        if val is not None:
            out.append((label, val))
    return out


def _chips():
    base = _hwmon_dir()
    out = []
    try:
        entries = os.listdir(base)
    except OSError:
        return out
    for name in entries:
        d = os.path.join(base, name)
        chip = _read(os.path.join(d, "name"))
        if not chip:
            continue
        out.append((chip, _sensors(d)))
    return out


def _is_package(label):
    l = (label or "").strip().lower()
    if l in _CPU_PACK_LABELS:
        return True
    # coretemp: "Package id 0", "Package id 1"
    return l.startswith("package id")


def _cpu_c(chips):
    packages, fallbacks, acpi = [], [], []
    for chip, sensors in chips:
        if chip in _CPU_CHIPS:
            for label, val in sensors:
                (packages if _is_package(label) else fallbacks).append(val)
        elif chip == "acpitz":
            acpi.extend(val for _label, val in sensors)
    # Hottest package is the useful number on a dual-socket machine.
    if packages:
        return max(packages)
    if fallbacks:
        return max(fallbacks)
    if acpi:
        return max(acpi)
    return None


def _gpu_from_hwmon(chips):
    """Return (temp_c or None, chip name or None). A known GPU with no temp still names the chip."""
    found_name = None
    found_temp = None
    for prefer in _GPU_CHIPS:
        for chip, sensors in chips:
            if chip != prefer:
                continue
            if found_name is None:
                found_name = chip
            if not sensors:
                continue
            by = {(label or "").strip().lower(): val for label, val in sensors}
            for key in ("junction", "tjunction", "edge"):
                if key in by:
                    return by[key], chip
            # Unlabelled i915/xe (or any other): first reading.
            return sensors[0][1], chip
    return found_temp, found_name


def _nvidia():
    # MS_NVIDIA_SMI=off disables the fallback (tests, or hosts that must not spawn nvidia-smi).
    # A path uses that binary; otherwise nvidia-smi is used only if it is on PATH.
    flag = (os.environ.get("MS_NVIDIA_SMI") or "auto").strip()
    low = flag.lower()
    if low in ("0", "off", "none", "no"):
        return None, None
    exe = flag if low not in ("", "auto", "1", "on", "yes") else shutil.which("nvidia-smi")
    if not exe:
        return None, None
    try:
        p = subprocess.run(
            [exe, "--query-gpu=temperature.gpu,name", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=NVIDIA_TIMEOUT_S,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None, None
    if p.returncode != 0 or not (p.stdout or "").strip():
        return None, None
    line = p.stdout.strip().splitlines()[0]
    parts = [x.strip() for x in line.split(",")]
    try:
        temp = int(round(float(parts[0])))
    except (ValueError, IndexError):
        return None, None
    if temp < -20 or temp > 150:
        return None, None
    name = parts[1] if len(parts) > 1 and parts[1] else "nvidia"
    return temp, name


def read(force=False):
    """Return {cpu_c, gpu_c, gpu_name}, each None when unavailable."""
    now = time.time()
    with _lock:
        if not force and _cache["val"] is not None and (now - _cache["at"]) < CACHE_S:
            return dict(_cache["val"])
    chips = _chips()
    cpu = _cpu_c(chips)
    gpu_c, gpu_name = _gpu_from_hwmon(chips)
    if gpu_c is None:
        n_c, n_name = _nvidia()
        if n_c is not None:
            gpu_c, gpu_name = n_c, n_name
        elif gpu_name is None and n_name:
            gpu_name = n_name
    val = {"cpu_c": cpu, "gpu_c": gpu_c, "gpu_name": gpu_name}
    with _lock:
        _cache["at"] = time.time()
        _cache["val"] = val
    return dict(val)


def clear_cache():
    """Tests only."""
    with _lock:
        _cache["at"] = 0.0
        _cache["val"] = None
