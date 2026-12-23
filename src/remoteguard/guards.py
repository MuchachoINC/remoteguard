"""Token-level guard detection for the rules engine.

All functions here work on a comment-free token list (see `strip`). A guard only counts when it has run
before the use: a condition that proves something about the value (see `proofs`), a validator-style helper
call, or a conversion.
"""

from __future__ import annotations

from bisect import bisect_left

from remoteguard.flow import cached, covered, places
from remoteguard.handlers import spend
from remoteguard.proofs import BOUND_FUNCS, SIDES, Proof, is_validator, number_limit, value_end
from remoteguard.tokenizer import Token
from remoteguard.tokutil import (
    ASSIGN_OPS, at, callee, close_paren, close_square, enclosing_parens, in_target_list, is_op, last_segment, stmt_start, strip,
)

_CONVERT_FUNCS = ("tonumber", "tostring")


def check(nc: list[Token], p: str, u: int, kind: str, others: tuple[str, ...] = (),
          fixed: frozenset[str] = frozenset()) -> bool:
    """Has p been checked whenever nc[u] is reached? kind: "type", "bound" or "instance".

    `others` are the other values the client sends and `fixed` the tables with known keys. Facts about nc
    are worked out once, so checking every use of p costs about one pass over the handler, not one per use.
    """
    spend()

    def ran(what: str) -> bool:
        return _check_ran(nc, p, u, what, others, fixed)

    if kind == "bound":
        # one side is enough, but it has to be the same side on every way to nc[u]
        return any(map(ran, SIDES)) or inline_bound(nc, u)
    return ran(kind) or (kind == "type" and _has_limits(nc, p) and ran("floor") and ran("ceiling"))


def _check_ran(nc: list[Token], p: str, u: int, kind: str, others: tuple[str, ...], fixed: frozenset[str]) -> bool:
    proof = cached(nc, ("proof", p, kind), lambda: Proof(nc, p, kind, others, fixed))
    if proof.covers(u):
        return True

    def build() -> tuple[list[int], list[bool]]:
        checks = list(proof.checks)
        if kind not in ("floor", "ceiling"):
            checks += [k for k, _ in cached(nc, ("helper", p), lambda: _helper_checks(nc, p)) if k not in proof.read]
            checks += _reassign_checks(nc, p, kind)
        return covered(nc, checks, proof.falls, proof.resets)

    at_index, holds = cached(nc, ("covered", p, kind), build)
    return holds[bisect_left(at_index, u) - 1]


def _has_limits(nc: list[Token], p: str) -> bool:
    """p is compared with numbers both ways. `"5" < 1` is an error, so code after both only runs for a number."""
    def look() -> bool:
        found = places(nc, p)
        spend(len(found))
        return sum(number_limit(nc, k) is not None for k in found) > 1

    return cached(nc, ("limits", p), look)


def _calls_named(nc: list[Token], test) -> list[tuple[int, int]]:
    """(name index, closing paren) for every `name(...)` call in nc whose name passes test."""
    spend(len(nc))
    found = []
    for k in range(len(nc)):
        if nc[k].kind == "name" and is_op(at(nc, k + 1), "(") and test(nc, k):
            found.append((k, close_paren(nc, k + 1)))
    return found


def _helper_checks(nc: list[Token], p: str) -> list[tuple[int, int]]:
    """Every validator-style call that is given p."""
    kept = []
    for k, end in cached(nc, ("validators",), lambda: _calls_named(nc, is_validator)):
        spend(end - k)
        if any(
            t.value == p and t.kind in ("name", "op") and not is_op(at(nc, i - 1), ".", ":")
            for i, t in enumerate(nc[k + 2 : end], k + 2)
        ):
            kept.append((k, end))
    return kept


def _reassign_checks(nc: list[Token], p: str, kind: str) -> list[int]:
    """Every `p = math.clamp(p, 0, 10)` for a number's size, or `p = tostring(p)` for a type."""
    if kind not in ("type", *SIDES):
        return []
    funcs = _CONVERT_FUNCS if kind == "type" else BOUND_FUNCS
    kept = []
    for k in places(nc, p):
        spend()
        if is_op(at(nc, k + 1), "=") and stmt_start(nc, k):
            value = range(k + 2, value_end(nc, k + 2))
            if any(nc[j].value in funcs for j in value) and all(
                    _converted(nc, j, k, funcs) for j in value if nc[j].value == p and not is_op(nc[j - 1], ".", ":")):
                kept.append(k)
    return kept


def _converted(nc: list[Token], u: int, start: int, funcs: tuple[str, ...]) -> bool:
    """The value nc[u] only goes into the result through one of funcs: not `save(id)` in `tostring(save(id))`."""
    if is_op(at(nc, u + 1), "and"):
        return True  # `id and tostring(id)`
    for k in enclosing_parens(nc, u):
        name = last_segment(callee(nc, k))
        if k < start or name in funcs:
            return k > start
        if name and funcs is _CONVERT_FUNCS and not callee(nc, k).startswith(("math.", "string.", "type")):
            return False
    return False


def inline_bound(nc: list[Token], u: int) -> bool:
    """True when token u sits inside `math.clamp(...)`, `math.min(...)` or `math.max(...)`."""
    for k in enclosing_parens(nc, u):
        if callee(nc, k) in ("math.clamp", "math.min", "math.max"):
            return True
    return False


def is_guarded(body: list[Token], param: str, use_index: int, kind: str) -> bool:
    """Is the use at body[use_index] of `param` guarded? kind: "type", "bound" or "instance"."""
    nc: list[Token] = []
    mapped = -1
    for i, tok in enumerate(body):
        if tok.kind == "comment":
            continue
        if i == use_index:
            mapped = len(nc)
        nc.append(tok)
    if mapped < 0:
        return False
    return check(nc, param, mapped, kind)


# --- fixed lookup tables ---------------------------------------------------------------


def _constructor_keys_are_strings(nc: list[Token], k: int) -> int | None:
    """Index of the `}` closing the table constructor at nc[k] when every entry has a string
    key (`name = v` or `["text"] = v`) and there is at least one, else None."""
    depth = 0
    entry_start = True
    entries = 0
    for j in range(k, len(nc)):
        spend()
        tok = nc[j]
        if is_op(tok, "(", "[", "{"):
            if depth == 1 and entry_start:
                if not (is_op(tok, "[") and at(nc, j + 1) is not None and nc[j + 1].kind == "string"
                        and is_op(at(nc, j + 2), "]") and is_op(at(nc, j + 3), "=")):
                    return None  # a positional value or a computed key
                entries += 1
                entry_start = False
            depth += 1
        elif is_op(tok, ")", "]", "}"):
            depth -= 1
            if depth == 0:
                return j if entries else None
        elif depth == 1 and is_op(tok, ",", ";"):
            entry_start = True
        elif depth == 1 and entry_start:
            if not (tok.kind == "name" and is_op(at(nc, j + 1), "=")):
                return None
            entries += 1
            entry_start = False
    return None


def fixed_tables_for_file(tokens: list[Token]) -> frozenset[str]:
    """Locals assigned a constructor with only string keys and otherwise only read by key.

    Any other appearance of the name (passed on, reassigned, written through, a method call,
    a second declaration or a parameter of the same name) rules the table out.
    """
    spend(len(tokens))
    nc = [t for t in tokens if t.kind != "comment"]
    candidates: dict[str, int] = {}
    for i, tok in enumerate(nc):
        if tok.kind != "name" or is_op(at(nc, i - 1), ".", ":"):
            continue
        if tok.value in candidates:
            continue  # a second `local T` is a bare appearance and rules T out below
        if not is_op(at(nc, i - 1), "local") or is_op(at(nc, i + 1), ","):
            continue
        j = i + 1
        if is_op(at(nc, j), ":"):  # `local T: {[string]: Item} = {`
            depth = 0
            while j < len(nc) and j < i + 64 and not (depth == 0 and is_op(nc[j], "=")):
                if is_op(nc[j], "(", "[", "{", "<"):
                    depth += 1
                elif is_op(nc[j], ")", "]", "}", ">"):
                    depth -= 1
                j += 1
        if is_op(at(nc, j), "=") and is_op(at(nc, j + 1), "{"):
            close = _constructor_keys_are_strings(nc, j + 1)
            nxt = at(nc, close + 1) if close is not None else None
            if close is not None and not (nxt is not None and nxt.kind == "op" and nxt.value not in (";",) or is_op(nxt, "and", "or")):
                candidates[tok.value] = i
    places: dict[str, list[int]] = {name: [] for name in candidates}
    for i, tok in enumerate(nc):  # one pass, so many tables in a large file stay linear
        if tok.kind == "name" and tok.value in places and i != candidates[tok.value] and not is_op(at(nc, i - 1), ".", ":"):
            places[tok.value].append(i)
    fixed = set()
    for name, found in places.items():
        ok = True
        reads = 0
        for i in found:
            spend()
            if is_op(at(nc, i + 1), "["):
                close = close_square(nc, i + 1)
                if close is None or is_op(at(nc, close + 1), *ASSIGN_OPS) or in_target_list(nc, close + 1):
                    ok = False
                    break
            elif is_op(at(nc, i + 1), ".") and at(nc, i + 2) is not None and nc[i + 2].kind == "name":
                if is_op(at(nc, i + 3), *ASSIGN_OPS) or in_target_list(nc, i + 3):
                    ok = False
                    break
            else:
                ok = False  # passed on, reassigned, a method call or a shadowing name
                break
            reads += 1
        if ok and reads:
            fixed.add(name)
    return frozenset(fixed)
