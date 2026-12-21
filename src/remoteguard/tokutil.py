"""Small token helpers shared by the guard and rule modules."""
from __future__ import annotations

from remoteguard.handlers import spend
from remoteguard.tokenizer import Token

_EXPR_PREV_KW = frozenset({"return", "and", "or", "not", "in"})
_NO_EXPR_OPS = frozenset({")", "]", "}", ";"})
_ASSIGN = frozenset({"=", "+=", "-=", "*=", "/=", "..="})


def strip(body: list[Token]) -> list[Token]:
    return [t for t in body if t.kind != "comment"]


def is_op(tok: Token | None, *values: str) -> bool:
    return tok is not None and tok.kind in ("op", "keyword") and tok.value in values


def at(nc: list[Token], i: int) -> Token | None:
    return nc[i] if 0 <= i < len(nc) else None


def close_paren(nc: list[Token], k: int) -> int:
    """Index of the `)` matching the `(` at k (or the last index)."""
    depth = 0
    for i in range(k, len(nc)):
        spend()
        if is_op(nc[i], "("):
            depth += 1
        elif is_op(nc[i], ")"):
            depth -= 1
            if depth == 0:
                return i
    return len(nc) - 1


_PARENT_CACHE: list[tuple[list[Token], list[int]]] = []  # a few recent token lists


def _paren_parents(nc: list[Token]) -> list[int]:
    """For each index, the innermost unclosed `(` before it (-1 for none), built in one pass."""
    for seen, parents in _PARENT_CACHE:
        if seen is nc and len(parents) == len(nc):
            return parents
    spend(len(nc))
    parents = [-1] * len(nc)
    stack: list[int] = []
    for i, tok in enumerate(nc):
        parents[i] = stack[-1] if stack else -1
        if is_op(tok, "("):
            stack.append(i)
        elif is_op(tok, ")") and stack:
            stack.pop()
    _PARENT_CACHE.insert(0, (nc, parents))
    del _PARENT_CACHE[8:]
    return parents


def enclosing_parens(nc: list[Token], u: int):
    """Yield the index of every `(` that encloses token u, innermost first."""
    if u <= 0:
        return
    parents = _paren_parents(nc)
    k = parents[min(u, len(nc) - 1)] if u < len(nc) else _last_open(nc, parents)
    while k >= 0:
        spend()
        yield k
        k = parents[k]


def _last_open(nc: list[Token], parents: list[int]) -> int:
    """The innermost `(` still open after the last token."""
    last = len(nc) - 1
    tok = nc[last]
    if is_op(tok, "("):
        return last
    if is_op(tok, ")"):
        k = parents[last]
        return parents[k] if k >= 0 else -1
    return parents[last]


def callee(nc: list[Token], k: int) -> str:
    """Dotted name of the call whose `(` is at k, e.g. `Module.run` or `hum:TakeDamage`."""
    parts: list[str] = []
    j = k - 1
    while j >= 0 and (nc[j].kind == "name" or is_op(nc[j], ".", ":")):
        spend()
        parts.append(nc[j].value)
        j -= 1
    return "".join(reversed(parts))


def last_segment(name: str) -> str:
    return name.replace(":", ".").rsplit(".", 1)[-1]


def stmt_if(nc: list[Token], i: int) -> bool:
    """True when nc[i] is an `if` statement (not an `if` expression)."""
    if nc[i].value != "if" or nc[i].kind != "keyword":
        return False
    prev = at(nc, i - 1)
    if prev is None:
        return True
    if prev.kind == "op":
        return prev.value in _NO_EXPR_OPS
    return not (prev.kind == "keyword" and prev.value in _EXPR_PREV_KW)


def shadows(nc: list[Token], k: int) -> bool:
    """True when nc[k] re-declares its name (`local x`, `local a, x`, `for _, x in`)."""
    j = k - 1
    while j >= 0 and (nc[j].kind == "name" or is_op(nc[j], ",")):
        spend()
        j -= 1
    return is_op(at(nc, j), "local", "for") and j < k


def uses(nc: list[Token], name: str, start: int = 0) -> list[int]:
    """Indices where `name` is used. Stops at a shadowing declaration."""
    out: list[int] = []
    k = start
    for k in range(start, len(nc)):
        tok = nc[k]
        if tok.value != name or tok.kind not in ("name", "op"):
            continue
        prev, nxt = at(nc, k - 1), at(nc, k + 1)
        if is_op(prev, ".", ":"):
            continue
        if shadows(nc, k):
            break
        if is_op(nxt, "=") and (
            is_op(prev, "{", ",") or prev is None or stmt_start(nc, k)
        ):
            continue  # table key or plain assignment target
        if is_op(nxt, *(_ASSIGN - {"="})) and stmt_start(nc, k):
            continue
        out.append(k)
    spend(k - start + 1)  # the tokens actually read: a shadowing declaration ends it early
    return out


def stmt_start(nc: list[Token], k: int) -> bool:
    prev = at(nc, k - 1)
    return (
        prev is None
        or prev.line < nc[k].line
        or is_op(prev, ";", "then", "do", "else", "end")
    )
