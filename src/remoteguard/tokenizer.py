"""A small single-pass Luau tokenizer.

It never raises. Malformed input (unterminated strings or comments) produces
tokens up to the problem plus a warning string that includes the line number.
Whitespace is skipped; comments are kept as "comment" tokens.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

KEYWORDS = frozenset(
    "and break continue do else elseif end false for function if in local nil "
    "not or repeat return then true until while".split()
)

# Longest operators first so that e.g. "..=" wins over ".." and ".".
OPERATORS = ["...", "..=", "//=", "==", "~=", "<=", ">=", "+=", "-=", "*=", "/=", "%=",
             "^=", "..", "//", "::", "->"]

_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_NUMBER = re.compile(
    r"0[xX][0-9a-fA-F_]+(?:\.[0-9a-fA-F_]*)?(?:[pP][+-]?[0-9]+)?"
    r"|0[bB][01_]+"
    r"|(?:[0-9][0-9_]*\.?[0-9_]*|\.[0-9][0-9_]*)(?:[eE][+-]?[0-9]+)?"
)
_DIGITS = "0123456789"
_LONG_OPEN = re.compile(r"\[(=*)\[")


@dataclass(frozen=True)
class Token:
    kind: str  # "name", "keyword", "string", "number", "op" or "comment"
    value: str
    line: int  # 1-based
    col: int  # 1-based


def _after_z(src: str, pos: int) -> int:
    """`\\z` in a string skips the white space after it, line ends too."""
    pos += 2
    while pos < len(src) and src[pos] in " \t\f\v\n":
        pos += 1
    return pos


def _interpolated(src: str, pos: int) -> tuple[int, list[tuple[bool, int, int]]]:
    """Reads the `text {code} text` that starts at pos. Gives where it ends, or -1 if it doesn't, and its parts:
    whether each is code, and where it starts and ends."""
    parts: list[tuple[bool, int, int]] = []
    open_: list[str] = ["`"]  # the strings and braces that are still open
    n, i, start = len(src), pos + 1, pos + 1
    while i < n:
        ch = src[i]
        if open_[-1] == "`":
            if ch == "\\":
                i += 2
                continue
            if ch == "`":
                open_.pop()
                if not open_:
                    parts.append((False, start, i))
                    return i + 1, parts
            elif ch == "{":
                if len(open_) == 1:
                    parts.append((False, start, i))
                    start = i + 1
                open_.append("{")
        elif ch == "}":
            open_.pop()
            if len(open_) == 1:
                parts.append((True, start, i))
                start = i + 1
        elif ch in "`{":
            open_.append(ch)
        elif ch in "\"'":
            i += 1
            while i < n and src[i] != ch and src[i] != "\n":
                if src.startswith("\\z", i):
                    i = _after_z(src, i)
                else:
                    i += 2 if src[i] == "\\" else 1
        elif src.startswith("--", i) or ch == "[":
            long = _LONG_OPEN.match(src, i + 2 if ch == "-" else i)
            if long:
                end = src.find("]" + long.group(1) + "]", long.end())
                i = n if end < 0 else end + len(long.group(1)) + 1
            elif ch == "-":
                end = src.find("\n", i)
                i = n if end < 0 else end
        i += 1
    return -1, []


def interpolated_parts(raw: str) -> list[tuple[bool, str]]:
    """The parts of a `text {code} text` token, and whether each is code."""
    return [(is_code, raw[start:end]) for is_code, start, end in _interpolated(raw, 0)[1]]


def tokenize(source: str) -> list[Token]:
    return tokenize_with_warnings(source)[0]


def tokenize_with_warnings(source: str) -> tuple[list[Token], list[str]]:
    src = source.replace("\r\n", "\n").replace("\r", "\n")
    tokens: list[Token] = []
    warnings: list[str] = []
    n = len(src)
    i = 0
    line = 1
    broken = False  # after `{ that never ends, such strings are read up to the next `
    line_start = 0  # index of the first character of the current line

    def emit(kind: str, start: int, end: int, start_line: int, start_col: int) -> None:
        tokens.append(Token(kind, src[start:end], start_line, start_col))

    def advance_lines(start: int, end: int) -> None:
        nonlocal line, line_start
        count = src.count("\n", start, end)
        if count:
            line += count
            line_start = src.rfind("\n", start, end) + 1

    def long_bracket_end(pos: int, level: int) -> int:
        """Index just past the closing bracket, or -1 if unterminated."""
        close = "]" + "=" * level + "]"
        found = src.find(close, pos)
        return -1 if found < 0 else found + len(close)

    def quoted_end(pos: int, quote: str) -> tuple[int, bool]:
        """End index of a quoted string starting at pos, and whether it closed."""
        j = pos + 1
        while j < n:
            c = src[j]
            if src.startswith("\\z", j):
                j = _after_z(src, j)
                continue
            if c == "\\":
                j += 2
                continue
            if c == quote:
                return j + 1, True
            if c == "\n" and quote != "`":
                return j, False
            j += 1
        return n, False

    while i < n:
        ch = src[i]
        if ch == "\n":
            line += 1
            i += 1
            line_start = i
            continue
        if ch in " \t\f\v":
            i += 1
            continue
        col = i - line_start + 1
        start_line = line

        if src.startswith("--", i):
            m = _LONG_OPEN.match(src, i + 2)
            if m:
                end = long_bracket_end(m.end(), len(m.group(1)))
                if end < 0:
                    warnings.append(f"line {line}: unterminated long comment")
                    end = n
            else:
                end = src.find("\n", i)
                end = n if end < 0 else end
            emit("comment", i, end, start_line, col)
            advance_lines(i, end)
            i = end
        elif ch == "[" and _LONG_OPEN.match(src, i):
            m = _LONG_OPEN.match(src, i)
            end = long_bracket_end(m.end(), len(m.group(1)))
            if end < 0:
                warnings.append(f"line {line}: unterminated long string")
                end = n
            emit("string", i, end, start_line, col)
            advance_lines(i, end)
            i = end
        elif ch in "\"'`":
            end, closed = _interpolated(src, i)[0] if ch == "`" and not broken else -1, True
            if ch == "`" and end < 0 and not broken:
                broken = True
                warnings.append(f"line {line}: unterminated code in an interpolated string")
            if end < 0:
                end, closed = quoted_end(i, ch)
            if not closed:
                warnings.append(f"line {line}: unterminated string")
            emit("string", i, end, start_line, col)
            advance_lines(i, end)
            i = end
        elif ch in _DIGITS or (ch == "." and i + 1 < n and src[i + 1] in _DIGITS):
            m = _NUMBER.match(src, i)
            end = m.end()
            emit("number", i, end, start_line, col)
            i = end
        elif _NAME.match(src, i):
            end = _NAME.match(src, i).end()
            word = src[i:end]
            emit("keyword" if word in KEYWORDS else "name", i, end, start_line, col)
            i = end
        else:
            op = next((o for o in OPERATORS if src.startswith(o, i)), ch)
            emit("op", i, i + len(op), start_line, col)
            i += len(op)
    return tokens, warnings
