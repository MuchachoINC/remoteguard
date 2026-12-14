"""Token-level helpers and guard detection for the rules engine.

All functions here work on a comment-free token list (see `strip`). A guard
only counts when it comes before the use and is an early-exit `if`, an
`assert(...)`, a validator-style helper call, or wraps the use.
"""

from __future__ import annotations

from remoteguard.handlers import match_block_end, spend
from remoteguard.tokenizer import Token
from remoteguard.tokutil import at, close_paren, enclosing_parens, callee, is_op, stmt_if, stmt_start, strip

_OPENERS = frozenset({"function", "if", "do", "repeat"})
_COMPARE = frozenset({"<", ">", "<=", ">="})
_EQ = frozenset({"==", "~="})
_BOUND_FUNCS = frozenset({"clamp", "min", "max"})
_CONVERT_FUNCS = frozenset({"tonumber", "tostring"})
_VALIDATOR_PREFIXES = ("validate", "check", "is")


def _has_exit(nc: list[Token], a: int, b: int) -> bool:
    spend(max(0, b - a))
    depth = 0
    for i in range(a, b):
        tok = nc[i]
        if tok.kind == "keyword" and (
            tok.value in _OPENERS and (tok.value != "if" or stmt_if(nc, i))
        ):
            depth += 1
        elif tok.kind == "keyword" and tok.value in ("end", "until"):
            depth -= 1
        elif depth == 0:
            if tok.kind == "keyword" and tok.value in ("return", "break", "continue"):
                return True
            if tok.value == "error" and is_op(at(nc, i + 1), "("):
                return True
            if tok.value == "Kick" and is_op(at(nc, i - 1), ":"):
                return True
    return False


def _assigns(nc: list[Token], a: int, b: int, p: str) -> bool:
    spend(max(0, b - a))
    return any(
        nc[i].value == p
        and is_op(at(nc, i + 1), "=")
        and not is_op(at(nc, i - 1), ".", ":")
        for i in range(a, b)
    )


# --- predicates over a condition / argument span -------------------------------------


def _type_forms(cond: list[Token], p: str) -> list[bool]:
    """One flag per type check of p in cond: True when the form rejects the bad case."""
    spend(len(cond))
    forms: list[bool] = []
    for i, t in enumerate(cond):
        if (
            t.value in ("typeof", "type")
            and is_op(at(cond, i + 1), "(")
            and at(cond, i + 2) is not None
            and cond[i + 2].value == p
            and is_op(at(cond, i + 3), ")")
        ):
            op = at(cond, i + 4)
            lit = at(cond, i + 5)
            if is_op(op, "~="):
                forms.append(True)
            elif is_op(op, "=="):
                nil = lit is not None and lit.kind == "string" and lit.value.strip("\"'") == "nil"
                negated = is_op(at(cond, i - 1), "(") and is_op(at(cond, i - 2), "not")
                forms.append(nil or negated)
            elif is_op(at(cond, i - 1), "~="):
                forms.append(True)
            elif is_op(at(cond, i - 1), "=="):
                forms.append(is_op(at(cond, i - 3), "not"))
        elif (
            t.value == "table"
            and is_op(at(cond, i + 1), ".")
            and at(cond, i + 2) is not None
            and cond[i + 2].value in ("find", "contains")
            and is_op(at(cond, i + 3), "(")
        ):
            end = close_paren(cond, i + 3)
            spend(end - i)
            if any(x.value == p and x.kind == "name" for x in cond[i + 4 : end]):
                after = at(cond, end + 1)
                nil_cmp = is_op(after, "==") and _is_nil(at(cond, end + 2))
                forms.append(is_op(at(cond, i - 1), "not") or nil_cmp)
    return forms


def _type_pred(cond: list[Token], p: str) -> bool:
    return bool(_type_forms(cond, p))


def _bound_pred(cond: list[Token], p: str) -> bool:
    return any(
        t.value == p
        and t.kind == "name"
        and (is_op(at(cond, i - 1), *_COMPARE) or is_op(at(cond, i + 1), *_COMPARE))
        for i, t in enumerate(cond)
    )


def _inst_pred(cond: list[Token], p: str) -> bool:
    for i, t in enumerate(cond):
        if t.value != p or t.kind != "name" or is_op(at(cond, i - 1), ".", ":"):
            continue
        if (
            is_op(at(cond, i + 1), ":")
            and at(cond, i + 2) is not None
            and cond[i + 2].value in ("IsA", "IsDescendantOf", "IsAncestorOf")
        ):
            return True
        parent = (
            is_op(at(cond, i + 1), ".")
            and at(cond, i + 2) is not None
            and cond[i + 2].value == "Parent"
        )
        j = i + 3 if parent else i + 1
        if is_op(at(cond, j), *_EQ) and not _is_nil(at(cond, j + 1)):
            return True
        if not parent and is_op(at(cond, i - 1), *_EQ) and not _is_nil(at(cond, i - 2)):
            return True
    return False


def _is_nil(tok: Token | None) -> bool:
    return tok is not None and tok.kind == "keyword" and tok.value == "nil"


def _pred(cond: list[Token], p: str, kind: str) -> bool:
    if kind == "type":
        return _type_pred(cond, p) or _inst_pred(cond, p)
    if kind == "bound":
        return _bound_pred(cond, p)
    return _inst_pred(cond, p)


def _rejects(cond: list[Token], p: str, kind: str) -> bool:
    """Does the condition fire on the bad case? Only the type kind tracks polarity."""
    if kind != "type":
        return True
    return any(_type_forms(cond, p)) or _inst_pred(cond, p)


# --- guard constructs ----------------------------------------------------------------


def _is_validator(nc: list[Token], k: int) -> bool:
    seg = nc[k].value.lower()
    if seg.startswith(_VALIDATOR_PREFIXES):
        return True
    return k >= 2 and is_op(nc[k - 1], ".") and nc[k - 2].value == "t"


def _helper_guard(nc: list[Token], p: str, u: int) -> bool:
    for k in range(u):
        if (
            nc[k].kind != "name"
            or not is_op(at(nc, k + 1), "(")
            or not _is_validator(nc, k)
        ):
            continue
        end = close_paren(nc, k + 1)
        spend(end - k)
        if end != u and any(
            t.value == p
            and t.kind in ("name", "op")
            and not is_op(at(nc, i - 1), ".", ":")
            for i, t in enumerate(nc[k + 2 : end], k + 2)
        ):
            return True
    return False


def _assert_guard(nc: list[Token], p: str, u: int, kind: str) -> bool:
    for k in range(u):
        if (
            nc[k].value == "assert"
            and nc[k].kind == "name"
            and is_op(at(nc, k + 1), "(")
        ):
            end = close_paren(nc, k + 1)
            if _pred(nc[k + 2 : end], p, kind):
                return True
    return False


def _if_guard(nc: list[Token], p: str, u: int, kind: str) -> bool:
    for i in range(u):
        if not stmt_if(nc, i):
            continue
        spend(len(nc) - i)
        then = next(
            (
                j
                for j in range(i + 1, len(nc))
                if nc[j].value == "then" and nc[j].kind == "keyword"
            ),
            None,
        )
        if then is None or not _pred(nc[i + 1 : then], p, kind):
            continue
        if u < then:
            return True  # the use is inside the guard condition itself
        end = match_block_end(nc, i)
        if u < end:
            return True  # wrapped by the guard, or on its failure path
        cond = nc[i + 1 : then]
        if _rejects(cond, p, kind) and (
            _has_exit(nc, then + 1, end) or _assigns(nc, then + 1, end, p)
        ):
            return True
    return False


def _reassign_guard(nc: list[Token], p: str, u: int, kind: str) -> bool:
    funcs = (
        _BOUND_FUNCS
        if kind == "bound"
        else _CONVERT_FUNCS if kind == "type" else frozenset()
    )
    for k in range(u):
        if nc[k].value == p and is_op(at(nc, k + 1), "=") and stmt_start(nc, k):
            line = nc[k].line
            spend(len(nc) - k)
            rhs = [t for t in nc[k + 2 :] if t.line == line]
            if any(t.value in funcs for t in rhs):
                return True
    return False


def inline_bound(nc: list[Token], u: int) -> bool:
    """True when token u sits inside `math.clamp(...)`, `math.min(...)` or `math.max(...)`."""
    for k in enclosing_parens(nc, u):
        if callee(nc, k) in ("math.clamp", "math.min", "math.max"):
            return True
    return False


def _lookup_guard(nc: list[Token], p: str, u: int) -> bool:
    """`local item = ITEMS[p]` then `if not item then return end`: p must be a known key."""
    for k in range(u):
        if not (
            is_op(nc[k], "local") and k + 6 < u and nc[k + 1].kind == "name" and is_op(nc[k + 2], "=")
            and nc[k + 3].kind == "name" and is_op(nc[k + 4], "[") and nc[k + 5].value == p
            and nc[k + 5].kind == "name" and is_op(nc[k + 6], "]")
            and not is_op(at(nc, k + 7), ".", ":", "[", "(")
        ):
            continue
        item = nc[k + 1].value
        spend(u - k)
        for i in range(k + 7, u):
            if not stmt_if(nc, i):
                continue
            cond_end = next((j for j in range(i + 1, u) if is_op(nc[j], "then")), None)
            if cond_end is None:
                break
            cond = [t.value for t in nc[i + 1 : cond_end]]
            if cond in (["not", item], [item, "==", "nil"]):
                end = match_block_end(nc, i)
                if end < u and _has_exit(nc, cond_end + 1, end) and not _assigns(nc, k + 7, u, p):
                    return True
            break  # only the statement right after the lookup counts
    return False


def check(nc: list[Token], p: str, u: int, kind: str) -> bool:
    """Guard check on a comment-free token list."""
    spend(4 * u)
    return (
        (kind == "type" and _lookup_guard(nc, p, u))
        or _helper_guard(nc, p, u)
        or _assert_guard(nc, p, u, kind)
        or _if_guard(nc, p, u, kind)
        or _reassign_guard(nc, p, u, kind)
        or (kind == "bound" and inline_bound(nc, u))
    )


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
