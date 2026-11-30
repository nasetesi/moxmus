#!/usr/bin/env python3
"""Compile-gate and package the Movinite Roku channel.

Fails the build if the Roku-accurate reserved-word lexer or brighterscript
reports an error. Warnings (for example BS1107 auto-import) do not fail the
build. The zip is written only after both checks pass.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BSC = ROOT / "node_modules" / ".bin" / "bsc"
OUT = ROOT / "out"


def run(cmd, **kw):
    print("+", " ".join(map(str, cmd)))
    return subprocess.run(cmd, **kw)


def reserved_check() -> None:
    script = ROOT / "scripts" / "check-brightscript.py"
    r = run([sys.executable, str(script)])
    if r.returncode != 0:
        sys.exit(r.returncode)


def brighterscript_check() -> None:
    if not BSC.exists():
        print("brighterscript is not installed. From the roku/ folder run: npm install", file=sys.stderr)
        sys.exit(1)
    r = run(
        [str(BSC), "--project", "bsconfig.json", "--create-package", "false"],
        cwd=ROOT,
        capture_output=True,
        text=True,
    )
    out = (r.stdout or "") + (r.stderr or "")
    sys.stdout.write(out)
    # Fail on parser/compiler errors, not on warnings.
    error_lines = [
        ln for ln in out.splitlines()
        if " error " in ln.lower() or ln.lower().startswith("error")
        or " - error " in ln.lower()
    ]
    # brighterscript formats like: file:line:col - error BS1234: ...
    error_lines = [ln for ln in error_lines if " warning " not in ln.lower() and " - warning " not in ln.lower()]
    if r.returncode != 0 or error_lines:
        print("brighterscript reported errors; refusing to package.", file=sys.stderr)
        for ln in error_lines:
            print("  " + ln, file=sys.stderr)
        sys.exit(1)
    print("brighterscript passed (warnings only, if any).")


def version_from_manifest() -> str:
    major = minor = "0"
    build = "00000"
    for line in (ROOT / "manifest").read_text().splitlines():
        if line.startswith("major_version="):
            major = line.split("=", 1)[1].strip()
        elif line.startswith("minor_version="):
            minor = line.split("=", 1)[1].strip()
        elif line.startswith("build_version="):
            build = line.split("=", 1)[1].strip()
    # Channel version is major.minor.patch from AppVersion when possible.
    utils = (ROOT / "source" / "utils.brs").read_text()
    import re
    m = re.search(r'return "([0-9]+\.[0-9]+\.[0-9]+)"', utils)
    if m:
        return m.group(1)
    return f"{major}.{minor}.{int(build)}"


def package(version: str) -> Path:
    OUT.mkdir(exist_ok=True)
    dest = OUT / f"movinite-roku-{version}.zip"
    include_dirs = ["source", "components", "images", "fonts"]
    include_files = ["manifest", "README.md"]
    files = []
    for name in include_files:
        if (ROOT / name).is_file():
            files.append(name)
    for d in include_dirs:
        for dirpath, _, filenames in os.walk(ROOT / d):
            for fn in filenames:
                full = Path(dirpath) / fn
                rel = str(full.relative_to(ROOT))
                if ".DS_Store" in rel or rel.endswith(".zip"):
                    continue
                files.append(rel)
    files = sorted(set(files))
    if dest.exists():
        dest.unlink()
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for rel in files:
            z.write(ROOT / rel, rel)
    sha = hashlib.sha256(dest.read_bytes()).hexdigest()
    (Path(str(dest) + ".sha256")).write_text(f"{sha}  {dest.name}\n")
    print(f"wrote {dest}")
    print(f"files {len(files)}")
    print(f"bytes {dest.stat().st_size}")
    print(f"sha256 {sha}")
    with zipfile.ZipFile(dest) as z:
        names = z.namelist()
    assert "manifest" in names, "zip root must contain manifest"
    assert not any(n.startswith("store/") for n in names)
    return dest


def main() -> int:
    reserved_check()
    brighterscript_check()
    version = version_from_manifest()
    package(version)
    return 0


if __name__ == "__main__":
    sys.exit(main())
