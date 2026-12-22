"""Type checks that hold inside a single expression.

`a and b`, `a or b` and `if a then b else c` skip the part they don't need, so in
`if typeof(x) == "number" then x else 0` or `type(x) == "table" and x or {}` the check covers
the other part. It says nothing about the code after the expression, unless its value replaces
the one it checked: `x = type(x) == "table" and x or {}`.
"""
from __future__ import annotations

from bisect import bisect_right

from remoteguard.guards import _cover_limit, _table, _typeof_calls
from remoteguard.handlers import _closes_generic, spend
from remoteguard.tokenizer import Token
from remoteguard.tokutil import at, is_op, stmt_if, stmt_start

_ASSIGN = ("=", "+=", "-=", "*=", "/=", "//=", "%=", "^=", "..=")
# What can stand right before a whole expression.
_LEFT = ("(", "[", "{", ",", ";", *_ASSIGN, "return", "if", "elseif", "then", "else", "while", "until", "in")
_IN_EXPR = frozenset({"and", "or", "not", "nil", "true", "false"})
_OPEN = {"(": ")", "[": "]", "{": "}"}
_VALUE_ENDS = (")", "]", "}", "...", "?", "nil", "true", "false", "end")


def inline_checked(nc: list[Token], p: str, u: int) -> bool:
    """The expression that reads p at nc[u] only gets there after checking typeof(p) itself, or
    p was replaced by the result of such an expression earlier in the block."""
    table = _table(nc)
    key = ("inline", p)
    if key not in table:
        spans = _merged(_spans(nc, p)) if p != "..." else ([], [])
        table[key] = spans, _replaced(nc, p, spans) if spans[0] else (0, 0)
    spans, (start, end) = table[key]
    return _inside(spans, u) or start <= u < end


def _inside(spans: tuple[list[int], list[int]], u: int) -> bool:
    starts, ends = spans
    k = bisect_right(starts, u) - 1
    return k >= 0 and u < ends[k]


def _replaced(nc: list[Token], p: str, spans: tuple[list[int], list[int]]) -> tuple[int, int]:
    """Where p holds the result of its last assignment, if that one reads p only where it has
    checked it: from there to the end of the block."""
    spend(len(nc))
    assigned = [k for k, tok in enumerate(nc) if tok.value == p and tok.kind == "name" and is_op(at(nc, k + 1), "=")
                and stmt_start(nc, k) and not is_op(at(nc, k - 1), ".", ":")]
    if not assigned:
        return 0, 0
    callback = next((j for j, tok in enumerate(nc) if is_op(tok, "function")), len(nc))
    if any(k > callback for k in assigned[:-1]):
        return 0, 0  # an earlier callback assigns it too, and that can run later
    k = assigned[-1]
    end, whole = _right(nc, k + 2)
    typed = {x + 2 for x in _typeof_calls(nc, p)}
    reads = [u for u in range(k + 2, end)
             if nc[u].value == p and nc[u].kind == "name" and not is_op(nc[u - 1], ".", ":") and u not in typed]
    if not whole or not reads or not all(_inside(spans, u) for u in reads):
        return 0, 0
    if any(is_op(nc[j], ".", "[") and (nc[j - 1].value == p or is_op(nc[j - 1], ")", "]", "}")) for j in range(k + 2, end)):
        return 0, 0  # a field of a checked table, `p.x` or `(p :: any).x`, can still be anything
    return end, _cover_limit(nc, p, end, end - 1)


def _spans(nc: list[Token], p: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for x in _typeof_calls(nc, p):
        spend(8)
        if any(a <= x < b for a, b in spans[-8:]):
            continue  # already covered by an earlier check, and so is everything it could add
        found = _comparison(nc, x)
        if found is not None:
            _grow(nc, *found, spans)
    return spans


def _merged(spans: list[tuple[int, int]]) -> tuple[list[int], list[int]]:
    starts: list[int] = []
    ends: list[int] = []
    for a, b in sorted(spans):
        if ends and a <= ends[-1]:
            ends[-1] = max(ends[-1], b)
        else:
            starts.append(a)
            ends.append(b)
    return starts, ends


def _comparison(nc: list[Token], x: int) -> tuple[int, int, bool] | None:
    """(start, end, holds when true) of `typeof(p) == "T"` or `"T" ~= typeof(p)` around nc[x]."""
    for op, literal, a, b in ((x + 4, x + 5, x, x + 6), (x - 1, x - 2, x - 2, x + 4)):
        text = at(nc, literal)
        if is_op(at(nc, op), "==", "~=") and text is not None and text.value[:1] in ("'", '"'):
            return None if text.value[1:-1] == "nil" else (a, b, nc[op].value == "==")
    return None


def _grow(nc: list[Token], a: int, b: int, truth: bool, spans: list[tuple[int, int]]) -> None:
    """nc[a:b] being true (or false, by `truth`) proves the type. Add every part of the
    expression that is only reached then, going outwards one level at a time."""
    while True:
        spend(4)
        if is_op(at(nc, a - 1), "(") and is_op(at(nc, b), ")"):
            a, b = a - 1, b + 1
            while is_op(at(nc, a - 1), "not"):
                a, truth = a - 1, not truth
            continue
        if not is_op(at(nc, a - 1), "and", "or", *_LEFT):
            return  # the end of a longer comparison or sum, or a call's arguments
        if not truth and is_op(nc[a - 1], "and"):
            return  # `x and typeof(p) ~= "T"` is false for either reason
        if is_op(at(nc, b), "and" if truth else "or"):
            start = b + 1
            b = _right(nc, start, stop_at_or=truth)[0]
            spans.append((start, b))
        a = _left(nc, a, stop_at_or=truth)
        if is_op(at(nc, a - 1), "if", "elseif") and is_op(at(nc, b), "then"):
            _branches(nc, b, truth, spans)
            return
        if not (is_op(at(nc, a - 1), "(") and is_op(at(nc, b), ")")):
            return


def _branches(nc: list[Token], then: int, truth: bool, spans: list[tuple[int, int]]) -> None:
    """The condition before nc[then] proves the type when true (its own branch is covered)
    or when false (every later condition and branch is)."""
    end, whole = _right(nc, then + 1)
    if truth:
        spans.append((then + 1, end))
        return
    start = end
    while whole and is_op(at(nc, end), "elseif", "else"):
        last = nc[end].value == "else"
        end, whole = _right(nc, end + 1)
        if last:
            break
        if whole and is_op(at(nc, end), "then"):
            end, whole = _right(nc, end + 1)
    spans.append((start, end))


def _new_statement(nc: list[Token], j: int) -> bool:
    """nc[j] is a name right after a finished value, so it starts the next statement."""
    if nc[j].kind != "name" or j == 0:
        return False
    prev = nc[j - 1]
    if is_op(prev, ">"):  # `x :: Array<string>` and then a new line, or `a > b`
        return prev.line < nc[j].line or _closes_generic(nc, j - 1)
    return prev.kind in ("name", "number", "string") or is_op(prev, *_VALUE_ENDS)


def _right(nc: list[Token], j: int, stop_at_or: bool = False) -> tuple[int, bool]:
    """(end, known) of the expression that starts at nc[j], or of its `and` group.

    `known` is False when a function inside it stops the reading: its body can run later.
    """
    start = j
    nested: list[str] = []  # the part each `if` expression opened inside is in
    while j < len(nc):
        spend()
        tok = nc[j]
        if is_op(tok, *_OPEN):
            closed = _close(nc, j)
            if closed is None:
                return j, False
            j = closed + 1
            continue
        if is_op(tok, ")", "]", "}", ",", ";", *_ASSIGN) or (j > start and _new_statement(nc, j)):
            return j, True
        if tok.kind == "keyword" and tok.value not in _IN_EXPR:
            if tok.value == "function":
                return j, False
            if tok.value == "if" and not (stmt_if(nc, j) and j > start):
                nested.append("cond")
                j += 1
                continue
            if tok.value not in ("then", "elseif", "else"):
                return j, True
            while nested and nested[-1] == "else":
                nested.pop()
            if not nested:
                return j, True
            nested[-1] = {"then": "body", "elseif": "cond", "else": "else"}[tok.value]
        elif stop_at_or and not nested and is_op(tok, "or"):
            return j, True
        j += 1
    return j, True


def _close(nc: list[Token], k: int) -> int | None:
    """Index of the bracket that closes nc[k], or None when a function body is inside."""
    stack: list[str] = []
    for j in range(k, len(nc)):
        spend()
        tok = nc[j]
        if is_op(tok, *_OPEN):
            stack.append(_OPEN[tok.value])
        elif is_op(tok, "function"):
            return None
        elif is_op(tok, ")", "]", "}"):
            if tok.value != stack.pop():
                return None
            if not stack:
                return j
    return None


def _left(nc: list[Token], a: int, stop_at_or: bool) -> int:
    """Start of the expression that nc[a] is in, or of its `and` group."""
    depth = 0
    j = a
    while j > 0:
        spend()
        tok = nc[j - 1]
        if is_op(tok, ")", "]", "}"):
            depth += 1
        elif depth and is_op(tok, *_OPEN):
            depth -= 1
        elif depth == 0 and (is_op(tok, *_LEFT) or (stop_at_or and is_op(tok, "or"))):
            break
        j -= 1
    return j
