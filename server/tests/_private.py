"""Names that must never appear in public files (host names, share names, account names).

The list itself is not kept in the repository. Put one name per line in the file named by
MOXMUS_PRIVATE_NAMES (default ~/.config/moxmus/private-names). Without that file the
checks that use names() have nothing to look for and pass.
"""
import os
from pathlib import Path


def names():
    p = Path(os.environ.get("MOXMUS_PRIVATE_NAMES") or (Path.home() / ".config" / "moxmus" / "private-names"))
    try:
        return tuple(l.strip() for l in p.read_text().splitlines() if l.strip() and not l.startswith("#"))
    except OSError:
        return ()
