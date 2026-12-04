#!/usr/bin/env python3
"""Compile-gate and package the MOXMUS Roku channel.

Fails the build if the Roku-accurate BrightScript lexer or brighterscript
reports an error. Warnings (for example BS1107 auto-import) do not fail the
build. The zip is written only after every check passes.

Three packaging gates cover incidents that already cost this channel a
release each:

* **Empty asset folder.** 1.0.1 shipped with `images/player`, `images/patches`,
  `images/ring`, `images/icons` and `images/lib` emptied by a CIFS copy. It
  built and installed clean, and the player had no transport controls, no focus
  highlights and a blank white Play button. Every packaged folder must now hold
  at least one file.
* **Fewer files than the last build.** The same copy made the zip 234 KB
  smaller than its predecessor and nobody noticed. The packaged file count is
  now compared with the newest zip in `out/`, per top-level folder, and a drop
  fails the build (`--allow-shrink` when a removal is intended).
* **Version disagreement.** A `build_version` sed that stopped matching once
  left builds carrying manifest 1.0.00004 while `AppVersion()` said 0.1.49 -
  indistinguishable from the real 1.0.4 over ECP. The manifest and
  `AppVersion()` must now agree before anything is packaged.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "out"


def bsc_path() -> Path:
    """Where to find brighterscript.

    Normally `roku/node_modules/.bin/bsc` after `npm install`. A CIFS/SMB share
    cannot hold `node_modules` (npm needs a symlink for the `bsc` shim and gets
    ENOTSUP), so when the channel is built from the share, install
    brighterscript anywhere local and point `ROKU_BSC` at its `bsc`.
    """
    env = os.environ.get("ROKU_BSC", "").strip()
    if env:
        return Path(env)
    return ROOT / "node_modules" / ".bin" / "bsc"


def run(cmd, **kw):
    print("+", " ".join(map(str, cmd)))
    return subprocess.run(cmd, **kw)


def reserved_check() -> None:
    script = ROOT / "scripts" / "check-brightscript.py"
    r = run([sys.executable, str(script)])
    if r.returncode != 0:
        sys.exit(r.returncode)


def brighterscript_check() -> None:
    bsc = bsc_path()
    if not bsc.exists():
        print(
            "brighterscript is not installed. From the roku/ folder run: npm install\n"
            "On a CIFS share npm cannot create the bsc symlink; install it somewhere "
            "local and set ROKU_BSC=/path/to/node_modules/.bin/bsc",
            file=sys.stderr,
        )
        sys.exit(1)
    r = run(
        [str(bsc), "--project", "bsconfig.json", "--create-package", "false"],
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
    # bsc can print a thrown error object (`[Error: EPERM ...]`) and still exit 0.
    # That form is not a compile diagnostic and does not match the filter above,
    # so say so out loud rather than reporting a clean run. It does not affect the
    # zip: package() builds it from packaged_files(), never from bsc's staging
    # folder, which is what fails on a CIFS share.
    thrown = [ln for ln in out.splitlines() if ln.lstrip().startswith("[Error")]
    if thrown:
        print("brighterscript diagnostics are clean, but bsc threw outside them:")
        for ln in thrown:
            print("  " + ln)
        print("  (staging/copy only - the zip is built from the source tree, not staging.)")
    print("brighterscript passed (warnings only, if any).")


# 1.0.31 added "videos" (the boot intro plays from pkg:/videos/intro.mp4).
# A folder missing here is packaged silently as nothing: the channel still builds
# and installs, and only fails on the device when it asks for the file.
INCLUDE_DIRS = ["source", "components", "images", "fonts", "videos"]
INCLUDE_FILES = ["manifest", "README.md"]


def packaged_files() -> list[str]:
    """The exact relative paths that go into the zip."""
    files = []
    for name in INCLUDE_FILES:
        if (ROOT / name).is_file():
            files.append(name)
    for d in INCLUDE_DIRS:
        for dirpath, _, filenames in os.walk(ROOT / d):
            for fn in filenames:
                full = Path(dirpath) / fn
                rel = str(full.relative_to(ROOT))
                if ".DS_Store" in rel or rel.endswith(".zip"):
                    continue
                files.append(rel)
    return sorted(set(files))


def top_level(rel: str) -> str:
    return rel.split("/", 1)[0] if "/" in rel else "(root)"


def asset_check(files: list[str]) -> None:
    """Every packaged folder must hold at least one file.

    This is the 1.0.1 gate: a folder that exists but is empty packages and
    installs without complaint, and the screen it draws is simply missing.
    """
    empty = []
    for d in INCLUDE_DIRS:
        base = ROOT / d
        if not base.is_dir():
            empty.append(f"{d} (missing)")
            continue
        for dirpath, _, filenames in os.walk(base):
            usable = [
                fn for fn in filenames
                if fn != ".DS_Store" and not fn.endswith(".zip")
            ]
            if not usable:
                empty.append(str(Path(dirpath).relative_to(ROOT)))
    if empty:
        print("empty asset folder(s); refusing to package:", file=sys.stderr)
        for e in sorted(empty):
            print(f"  {e}", file=sys.stderr)
        print(
            "  1.0.1 shipped this way (images/player, patches, ring, icons, lib) and "
            "the player lost every control.",
            file=sys.stderr,
        )
        sys.exit(1)
    print(f"asset check passed ({len(files)} files, no empty folder).")


def previous_zip() -> Path | None:
    """The newest channel zip in out/, if there is one."""
    zips = [z for z in OUT.glob("*-roku-*.zip") if z.is_file()]
    if not zips:
        return None
    return max(zips, key=lambda z: z.stat().st_mtime)


def regression_check(files: list[str], allow_shrink: bool) -> None:
    """Compare the file count with the last build, per top-level folder."""
    prev = previous_zip()
    if prev is None:
        print("no previous zip in out/; skipping the file-count comparison.")
        return
    with zipfile.ZipFile(prev) as z:
        old_names = [n for n in z.namelist() if not n.endswith("/")]
    old_counts: dict[str, int] = {}
    for n in old_names:
        old_counts[top_level(n)] = old_counts.get(top_level(n), 0) + 1
    new_counts: dict[str, int] = {}
    for n in files:
        new_counts[top_level(n)] = new_counts.get(top_level(n), 0) + 1

    drops = []
    for key in sorted(set(old_counts) | set(new_counts)):
        was, now = old_counts.get(key, 0), new_counts.get(key, 0)
        if now < was:
            drops.append(f"{key}: {was} -> {now}")
    if drops and not allow_shrink:
        print(
            f"fewer files than {prev.name}; refusing to package:", file=sys.stderr
        )
        for d in drops:
            print(f"  {d}", file=sys.stderr)
        print(
            "  Pass --allow-shrink if the removal is intended. A silent drop is how "
            "1.0.1 lost its image folders.",
            file=sys.stderr,
        )
        sys.exit(1)
    if drops:
        print(f"--allow-shrink: accepting fewer files than {prev.name}: {', '.join(drops)}")
    else:
        print(
            f"file-count check passed against {prev.name} "
            f"({len(old_names)} -> {len(files)} files)."
        )


def version_check() -> str:
    """The manifest and AppVersion() must describe the same build.

    Returns the agreed `major.minor.patch`. The manifest `build_version` is the
    patch number zero-padded to five digits, the convention set at 1.0.0.
    """
    import re

    text = (ROOT / "manifest").read_text()
    fields = {}
    for line in text.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            fields[k.strip()] = v.strip()
    missing = [k for k in ("major_version", "minor_version", "build_version") if k not in fields]
    if missing:
        print(f"manifest is missing {', '.join(missing)}", file=sys.stderr)
        sys.exit(1)

    utils = (ROOT / "source" / "utils.brs").read_text()
    m = re.search(r'return "([0-9]+)\.([0-9]+)\.([0-9]+)"', utils)
    if not m:
        print(
            "AppVersion() in source/utils.brs does not return an X.Y.Z string",
            file=sys.stderr,
        )
        sys.exit(1)
    major, minor, patch = m.group(1), m.group(2), m.group(3)

    problems = []
    if fields["major_version"] != major:
        problems.append(
            f"manifest major_version={fields['major_version']} but AppVersion() says {major}"
        )
    if fields["minor_version"] != minor:
        problems.append(
            f"manifest minor_version={fields['minor_version']} but AppVersion() says {minor}"
        )
    try:
        build = int(fields["build_version"])
    except ValueError:
        problems.append(f"manifest build_version={fields['build_version']} is not a number")
        build = -1
    if build >= 0 and build != int(patch):
        problems.append(
            f"manifest build_version={fields['build_version']} ({build}) but AppVersion() "
            f"patch is {patch}"
        )
    if problems:
        print("manifest and AppVersion() disagree; refusing to package:", file=sys.stderr)
        for pr in problems:
            print(f"  {pr}", file=sys.stderr)
        print(
            "  A build whose manifest and AppVersion() differ cannot be identified over "
            "ECP. Set build_version to the patch number, zero-padded to five digits.",
            file=sys.stderr,
        )
        sys.exit(1)
    version = f"{major}.{minor}.{patch}"
    print(f"version check passed (manifest {major}.{minor}.{fields['build_version']} = {version}).")
    return version


def package(version: str, files: list[str]) -> Path:
    OUT.mkdir(exist_ok=True)
    dest = OUT / f"moxmus-roku-{version}.zip"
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


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    allow_shrink = "--allow-shrink" in argv
    reserved_check()
    brighterscript_check()
    version = version_check()
    files = packaged_files()
    asset_check(files)
    regression_check(files, allow_shrink)
    package(version, files)
    return 0


if __name__ == "__main__":
    sys.exit(main())
