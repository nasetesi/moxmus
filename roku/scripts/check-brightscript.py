#!/usr/bin/env python3
"""Roku-accurate BrightScript checks that brighterscript 0.73 does not perform.

The device tokenizer treats REM (any case) as a comment keyword, the same as `'`.
Using `rem` as a variable is a legal comment on its assignment line and a syntax
error on later lines. BrighterScript parses `rem` as a normal identifier and
exits 0, so this lexer is the gate that catches that class of reserved words.

`line` is not reserved on the device and is allowed.

Two further checks cover the firmware traps this channel keeps hitting:

* **String methods written as global functions.** BrightScript has no global
  `Trim()` / `Replace()` / `Split()`; they exist only on `ifStringOps`. The
  device throws at the moment the line runs, so a menu can compile, ship and
  then fail the first time it opens (caught by hand just before 1.0.20).
* **The index base.** `ifStringOps.Mid()` and `.Instr()` are **0-based**, and
  `.Instr()` returns **-1** when there is no match. A 1-based loop index or a
  `= 0` / `> 0` test on an `Instr()` result is the single most repeated bug in
  this channel (five `Mid()` incidents through 1.0.10, then three `Instr()`
  sites found in 1.0.21).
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


# Methods that exist only on an interface (ifStringOps / ifArray / ifAssocArray).
# There is no global function of these names, so a bare `Trim(x)` call throws on
# the device. Names the project declares itself are allowed (see DECLARED).
METHOD_ONLY = {
    "trim", "replace", "split", "splitlines", "startswith", "endswith",
    "tokenize", "entitize", "escape", "unescape", "isempty",
    "push", "pop", "shift", "unshift", "join", "sort", "sortby", "reverse",
    "keys", "items", "lookup", "doesexist", "addreplace", "append", "clear",
}

# Comparisons that are valid on a 0-based Instr() result (-1 means no match).
INSTR_OK = {(">=", 0), ("<", 0), ("=", -1), ("<>", -1), (">", -1), ("<=", -1)}


def declared_names(files: list[Path]) -> set[str]:
    """Every function/sub this project declares, lowercased."""
    names = set()
    for f in files:
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            m = re.match(r"\s*(?:function|sub)\s+([A-Za-z_][A-Za-z0-9_]*)", line, re.I)
            if m:
                names.add(m.group(1).lower())
    return names


def _close_paren(line: str, open_idx: int) -> int:
    """Index of the paren matching the one at open_idx, or -1."""
    depth = 0
    in_str = False
    for j in range(open_idx, len(line)):
        c = line[j]
        if c == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return j
    return -1


def check_method_only(path: Path, tokens, lines, declared) -> list[str]:
    """Flag interface-only methods called as global functions."""
    errors = []
    for kind, word, line, col in tokens:
        if kind != "id":
            continue
        low = word.lower()
        if low not in METHOD_ONLY or low in declared:
            continue
        src_line = lines[line - 1] if line - 1 < len(lines) else ""
        before = src_line[: col - 1].rstrip()
        after = src_line[col - 1 :]
        if before.endswith("."):
            continue  # a real method call
        if re.match(r"[A-Za-z_][A-Za-z0-9_]*\s*\(", after):
            errors.append(
                f"{path}: {line}:{col}: '{word}' is a method, not a global function in "
                f"BrightScript; write it as <value>.{word}(...) or the device throws when "
                f"this line runs"
            )
    return errors


def check_instr_base(path: Path, tokens, lines) -> list[str]:
    """Flag 0-based Instr() results tested as if 0 meant 'not found'.

    `ifStringOps.Instr()` returns the 0-based index of the match, or -1. So 0 is
    a match at the start of the string, and `= 0` / `> 0` are both wrong.
    Covers the direct form (`s.Instr(x) > 0`) and the assigned form
    (`i = s.Instr(x)` followed by `if i = 0`).
    """
    errors = []
    for kind, word, line, col in tokens:
        if kind != "id" or word.lower() != "instr":
            continue
        src_line = lines[line - 1] if line - 1 < len(lines) else ""
        before = src_line[: col - 1].rstrip()
        if not before.endswith("."):
            continue  # the 3-argument global Instr() is 1-based; not our concern
        open_idx = src_line.find("(", col - 1)
        if open_idx < 0:
            continue
        close_idx = _close_paren(src_line, open_idx)
        if close_idx < 0:
            continue
        tail = src_line[close_idx + 1 :]
        m = re.match(r"\s*(=|<>|>=|<=|>|<)\s*(-?[0-9]+)", tail)
        if m:
            op, num = m.group(1), int(m.group(2))
            if (op, num) not in INSTR_OK:
                errors.append(
                    f"{path}: {line}: '.Instr(...) {op} {num}' - Instr is 0-based and "
                    f"returns -1 for no match, so 0 is a match at the start; "
                    f"use '>= 0' for found and '< 0' for not found"
                )
            continue
        # Assigned form: remember the variable and check the lines that follow.
        # `before` ends at the receiver's dot, e.g. "idx = low." or
        # "if skipLine = false then arrow = line.".
        am = re.search(
            r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*[A-Za-z_][A-Za-z0-9_.\[\]]*\.$", before
        )
        if not am:
            continue
        var = am.group(1)
        pat = re.compile(
            r"\b" + re.escape(var) + r"\s*(=|<>|>=|<=|>|<)\s*(-?[0-9]+)\b"
        )
        for look in range(line, min(line + 12, len(lines))):
            follow = lines[look]
            if re.match(r"\s*" + re.escape(var) + r"\s*=[^=]", follow):
                break  # reassigned; stop following it
            fm = pat.search(follow)
            if not fm:
                continue
            op, num = fm.group(1), int(fm.group(2))
            if (op, num) not in INSTR_OK:
                errors.append(
                    f"{path}: {look + 1}: '{var} {op} {num}' tests an Instr() result from "
                    f"line {line}; Instr is 0-based and returns -1 for no match, so use "
                    f"'>= 0' for found and '< 0' for not found"
                )
            break
    return errors


def check_mid_loop_base(path: Path, lines) -> list[str]:
    """Flag a 1-based loop index used with the 0-based .Mid() / .Instr().

    `"abc".Mid(1, 1)` is "b", not "a". A loop that starts its index at 1 and
    walks a string with Mid() skips character 0 and reads one past the end.
    """
    errors = []
    call = re.compile(r"\.(Mid|Instr)\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*[,)]", re.I)
    for n, line in enumerate(lines):
        if line.lstrip().startswith("'"):
            continue
        for m in call.finditer(line):
            method, var = m.group(1), m.group(2)
            init_one = re.compile(
                r"(?:^|\b)(?:for\s+)?" + re.escape(var) + r"\s*=\s*1\b", re.I
            )
            init_zero = re.compile(r"(?:^|\b)" + re.escape(var) + r"\s*=\s*0\b", re.I)
            for back in range(n - 1, max(n - 21, -1), -1):
                prev = lines[back]
                if prev.lstrip().startswith("'"):
                    continue
                if init_zero.search(prev):
                    break
                if init_one.search(prev):
                    errors.append(
                        f"{path}: {n + 1}: '.{method}({var}, ...)' with '{var}' started at 1 "
                        f"on line {back + 1}; Mid/Instr are 0-based on the device, so this "
                        f"skips character 0 and runs one past the end"
                    )
                    break
    return errors


def main() -> int:
    files = sorted(ROOT.joinpath("source").rglob("*.brs")) + sorted(
        ROOT.joinpath("components").rglob("*.brs")
    )
    declared = declared_names(files)
    groups = {
        "reserved-word": [],
        "method-as-global": [],
        "Instr index base": [],
        "Mid/Instr loop base": [],
    }
    for f in files:
        text = f.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        tokens = list(tokenize(text))
        groups["reserved-word"].extend(check_file(f))
        groups["method-as-global"].extend(check_method_only(f, tokens, lines, declared))
        groups["Instr index base"].extend(check_instr_base(f, tokens, lines))
        groups["Mid/Instr loop base"].extend(check_mid_loop_base(f, lines))

    failed = {name: errs for name, errs in groups.items() if errs}
    if failed:
        for name, errs in failed.items():
            print(f"BrightScript {name} check failed:", file=sys.stderr)
            for e in errs:
                print("  " + e, file=sys.stderr)
        return 1
    print(
        f"BrightScript checks passed ({len(files)} files): reserved words, "
        f"method-as-global, Instr index base, Mid/Instr loop base."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
