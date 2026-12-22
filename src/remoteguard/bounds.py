"""Range checks that only stop zero and negative numbers.

`if amount <= 0 then return end` leaves `amount = 1e300` free to go on. This is deliberately
narrow: anything else that tests the value, or a value worked out from it, may be the limit.
"""
from __future__ import annotations

from remoteguard.guards import (
    _calls_named, _helper_guard, _if_statements, _parts, _table, inline_bound,
)
from remoteguard.handlers import match_block_end, spend
from remoteguard.inline import _right
from remoteguard.tokenizer import Token
from remoteguard.tokutil import at, callee, is_op, stmt_start, uses

_FLIP = {"<": ">", "<=": ">=", ">": "<", ">=": "<="}
_ROUNDING = ("", "math.abs", "math.floor", "math.ceil", "math.round")  # "" is a grouping parenthesis
_SMALL = frozenset({"0", "1"})
_MATH = ("+", "-", "*", "/", "//", "^", "%", "..")


def only_lower_bound(nc: list[Token], p: str, u: int) -> bool:
    """Every test of p before nc[u] compares it with 0 or 1 and leaves large numbers alone."""
    if _helper_guard(nc, p, u) or inline_bound(nc, u):
        return False
    table = _table(nc)
    key = ("lower", p)
    if key not in table:
        table[key] = _tests(nc, p) if not _limited_by_assignment(nc, p) else []
    found = False
    for start, stop, body, side in table[key]:
        spend()
        if start >= u:
            break
        if side is None or u < stop:
            return False
        inside = body is not None and u < body[1]
        if inside and u >= body[0]:
            return False  # in an `else` or `elseif`, where the check went the other way
        if side != (">" if inside or body is None else "<"):
            return False
        found = True
    return found


def _limited_by_assignment(nc: list[Token], p: str) -> bool:
    """p is assigned something that may be smaller than what came in. Arithmetic and rounding,
    as in `p = math.abs(p) * 2`, keep it as large as the client likes."""
    spend(len(nc))
    for j, tok in enumerate(nc):
        if not (tok.value == p and tok.kind == "name" and is_op(at(nc, j + 1), "=") and stmt_start(nc, j)):
            continue
        end, whole = _right(nc, j + 2)
        value = range(j + 2, end)
        if not whole or not any(nc[k].value == p and nc[k].kind == "name" for k in value):
            return True
        for k in value:
            spend()
            if (nc[k].kind == "string" or is_op(nc[k], "if", "{", *_FLIP)
                    or (is_op(nc[k], "(") and callee(nc, k) not in _ROUNDING)):
                return True
    return False


def _tests(nc: list[Token], p: str) -> list[tuple[int, int, tuple[int, int] | None, str | None]]:
    """(start, end, (end of the first branch, end of the `if`), side) for every `if` condition and
    `assert` that tests p or a local worked out from it. The branch is None for an `assert`. The
    side is "<" or ">" when all it does is compare p with 0 or 1 that way round, else None."""
    names = {p, *_derived(nc, p)}
    tests = []
    for i, then in _if_statements(nc):
        side = _side(nc, p, names, i + 1, then)
        if side != "":
            end = match_block_end(nc, i)
            parts = _parts(nc, i, then, end)
            tests.append((i, then, (parts[0][3], end) if parts else (then, end), side))
    for k, end in _calls_named(nc, lambda tokens, k: tokens[k].value == "assert"):
        side = _side(nc, p, names, k + 2, end)
        if side != "":
            tests.append((k, end, None, side))
    return sorted(tests, key=lambda test: test[0])


def _derived(nc: list[Token], p: str) -> set[str]:
    """Names assigned on a line that reads p: `local cost = price * p`, `ok, why = pay(p)`."""
    lines = {nc[u].line for u in uses(nc, p)}
    names = set()
    spend(len(nc))
    for j, tok in enumerate(nc):
        local = is_op(at(nc, j - 1), "local")
        if tok.kind == "name" and tok.line in lines and (local or stmt_start(nc, j)):
            found = {tok.value}
            while is_op(at(nc, j + 1), ",") and at(nc, j + 2) is not None and nc[j + 2].kind == "name":
                spend()
                j += 2
                found.add(nc[j].value)
            if local or is_op(at(nc, j + 1), "="):
                names |= found
    return names - {p}


def _side(nc: list[Token], p: str, names: set[str], start: int, end: int) -> str | None:
    """"" when nc[start:end] doesn't test any of the names, None when it isn't clear."""
    spend(max(0, end - start))
    side = ""
    for j in range(start, end):
        tok = nc[j]
        if tok.kind != "name" or tok.value not in names or is_op(at(nc, j - 1), ".", ":"):
            continue
        if tok.value != p:
            return None  # `if coins < cost` or `if not ok` may be the limit
        before, after = at(nc, j - 1), at(nc, j + 1)
        if is_op(before, *_MATH) or is_op(after, *_MATH[:6]):
            return None  # `if coins - p < 0` is an upper limit
        if is_op(after, *_FLIP) and _small(nc, j + 2) and not is_op(at(nc, j + 3), *_MATH):
            found = after.value[0]
        elif is_op(before, *_FLIP) and _small(nc, j - 2) and not is_op(at(nc, j - 3), *_MATH):
            found = _FLIP[before.value][0]
        elif _says_nothing_about_size(nc, p, j):
            continue
        else:
            return None
        if side and found != side:
            return None
        side = found
    return side


def _says_nothing_about_size(nc: list[Token], p: str, j: int) -> bool:
    """`typeof(p)`, `not p`, `p == nil`, `p ~= p` and `p % 1 ~= 0`."""
    before, after = at(nc, j - 1), at(nc, j + 1)
    if is_op(before, "("):
        return at(nc, j - 2) is not None and nc[j - 2].value in ("typeof", "type")
    if is_op(before, "not"):
        return is_op(after, "or", "and", "then")
    for op, other in ((after, at(nc, j + 2)), (before, at(nc, j - 2))):
        if is_op(op, "==", "~=") and other is not None and (is_op(other, "nil") or other.value == p):
            return True
    return is_op(after, "%")


def _small(nc: list[Token], j: int) -> bool:
    tok = at(nc, j)
    return tok is not None and tok.kind == "number" and tok.value in _SMALL
