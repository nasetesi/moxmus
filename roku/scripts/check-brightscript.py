#!/usr/bin/env python3
"""Roku-accurate BrightScript checks that brighterscript 0.73 does not perform.

The device tokenizer treats REM (any case) as a comment keyword, the same as `'`.
Using `rem` as a variable is a legal comment on its assignment line and a syntax
error on later lines. BrighterScript parses `rem` as a normal identifier and
exits 0, so this lexer is the gate that catches that class of reserved words.

`line` is not reserved on the device and is allowed.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

# Identifiers the Roku compiler will not accept as variable names.
# Type() and similar builtins may still appear as function calls.
RESERVED_VARS = {
    "rem", "stop", "run", "step", "then", "box", "eval", "pos", "tab",
    "and", "or", "not", "mod", "if", "else", "elseif", "endif", "for",
    "while", "function", "sub", "as", "return", "print", "goto", "dim",
    "end", "exit", "to", "in", "each", "next", "true", "false", "invalid",
    "endsub", "endfunction", "endif", "endwhile", "endfor", "elseif",
}

ROOT = Path(__file__).resolve().parents[1]


def tokenize(src: str):
    i = 0
    n = len(src)
    line = 1
    col = 1
    while i < n:
        ch = src[i]
        if ch == "\n":
            line += 1
            col = 1
            i += 1
            continue
        if ch in " \t\r":
            i += 1
            col += 1
            continue
        if ch == "'":
            while i < n and src[i] != "\n":
                i += 1
            continue
        if ch == '"':
            i += 1
            col += 1
            while i < n and src[i] != "\n":
                if src[i] == '"':
                    i += 1
                    col += 1
                    if i < n and src[i] == '"':
                        i += 1
                        col += 1
                        continue
                    break
                i += 1
                col += 1
            continue
        if ch.isalpha() or ch == "_":
            start_line, start_col, j = line, col, i
            while j < n and (src[j].isalnum() or src[j] == "_"):
                j += 1
            word = src[i:j]
            yield ("id", word, start_line, start_col)
            col += j - i
            i = j
            continue
        i += 1
        col += 1


def check_file(path: Path) -> list[str]:
    """Flag reserved identifiers used as names, not keywords in keyword position.

    `rem` is special: the device treats it as a comment starter anywhere it
    appears as a token, so any use as a variable is an error.

    Other reserved words are only an error when used as an assignment target
    (`box = 1`), not when they appear as keywords (`if x then return`) or as
    function calls (`Type(x)`). `line` is not reserved and is allowed.
    """
    errors = []
    text = path.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    tokens = list(tokenize(text))
    for idx, (kind, word, line, col) in enumerate(tokens):
        if kind != "id":
            continue
        low = word.lower()
        src_line = lines[line - 1] if line - 1 < len(lines) else ""
        after = src_line[col - 1 :]
        before = src_line[: col - 1].rstrip()
        if before.endswith("."):
            continue
        if low == "rem":
            errors.append(
                f"{path}: {line}:{col}: 'rem' is a reserved comment keyword in BrightScript "
                f"(same as ') and cannot be used as a variable; rename it (e.g. remain)"
            )
            continue
        if low not in {"stop", "run", "step", "box", "eval", "pos", "tab"}:
            continue
        if re.match(r"[A-Za-z_][A-Za-z0-9_]*\s*\(", after):
            continue
        # Assignment target: identifier, optional whitespace, equals (not <> or =>)
        if re.match(r"[A-Za-z_][A-Za-z0-9_]*\s*=(?![>=])", after):
            errors.append(
                f"{path}: {line}:{col}: '{word}' is reserved in BrightScript and cannot be used "
                f"as a variable name"
            )
    return errors


def main() -> int:
    files = sorted(ROOT.joinpath("source").rglob("*.brs")) + sorted(
        ROOT.joinpath("components").rglob("*.brs")
    )
    errors = []
    for f in files:
        errors.extend(check_file(f))
    if errors:
        print("BrightScript reserved-word check failed:", file=sys.stderr)
        for e in errors:
            print("  " + e, file=sys.stderr)
        return 1
    print(f"BrightScript reserved-word check passed ({len(files)} files).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
