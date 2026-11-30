"""Helpers so older server tests run under the CI Release workflow.

The workflow runs ``python3 tests/test_*.py`` from the server/ directory.
These utilities update callers to current signatures and provide skip/version
helpers. They do not change production code.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path


def version_tuple(v):
    parts = []
    for x in str(v).split("."):
        try:
            parts.append(int(x))
        except ValueError:
            break
    return tuple(parts) or (0,)


def at_least(current, needed):
    if isinstance(needed, str):
        needed = version_tuple(needed)
    if isinstance(current, str):
        current = version_tuple(current)
    n = max(len(current), len(needed))
    current = tuple(current) + (0,) * (n - len(current))
    needed = tuple(needed) + (0,) * (n - len(needed))
    return current >= needed


def schema_at_least(src, n):
    """True if a db.py (or similar) source string sets SCHEMA_VERSION to n or later."""
    m = re.search(r"SCHEMA_VERSION\s*=\s*(\d+)", src)
    return bool(m and int(m.group(1)) >= int(n))


def item_request(path="/api/items/0", query=""):
    """A Starlette Request, matching the current item_detail(request=...) signature."""
    from starlette.requests import Request
    return Request({
        "type": "http",
        "method": "GET",
        "path": path,
        "query_string": (query or "").encode(),
        "headers": [],
    })


def ensure_app_on_path():
    root = Path(__file__).resolve().parent.parent
    s = str(root)
    if s not in sys.path:
        sys.path.insert(0, s)
    return root


def have_playwright():
    try:
        from playwright.sync_api import sync_playwright  # noqa: F401
        return True
    except ImportError:
        return False


def skip(reason):
    print("skip:", reason)
    return True
