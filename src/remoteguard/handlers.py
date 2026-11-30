"""Find server-side RemoteEvent/RemoteFunction handlers in a token stream."""
from __future__ import annotations

from dataclasses import dataclass

from remoteguard.tokenizer import Token

_CONNECT_METHODS = frozenset({"Connect", "Once", "ConnectParallel"})
_OPENERS = frozenset({"function", "if", "do", "repeat"})
# After these an `if` starts an expression (`x = if a then b else c`), not a block.
_EXPR_KEYWORDS = frozenset({"return", "and", "or", "not", "in"})
_NO_EXPR_OPS = frozenset({")", "]", "}", ";"})
_PAIRS = {"(": ")", "[": "]", "{": "}"}


@dataclass
class Handler:
    remote: str
    kind: str  # "event" or "invoke"
    params: list[str]
    body: list[Token]
    line: int
    path: str


def _is(tok: Token, value: str) -> bool:
    return tok.kind in ("op", "keyword") and tok.value == value


def _is_expr_if(prev: Token | None) -> bool:
    if prev is None:
        return False
    if prev.kind == "op":
        return prev.value not in _NO_EXPR_OPS
    return prev.kind == "keyword" and prev.value in _EXPR_KEYWORDS


def match_block_end(tokens: list[Token], start_index: int) -> int:
    """Index of the `end` (or `until`) closing the block opened at start_index."""
    last = len(tokens) - 1
    depth = 0
    prev: Token | None = None
    for i in range(start_index, len(tokens)):
        tok = tokens[i]
        if tok.kind == "comment":
            continue
        if tok.kind == "keyword":
            if tok.value in _OPENERS and not (tok.value == "if" and _is_expr_if(prev)):
                depth += 1
            elif tok.value in ("end", "until"):
                depth -= 1
                if depth <= 0:
                    return i
        prev = tok
    return last


def _skip_group(nc: list[Token], p: int, open_: str, close: str) -> int:
    """p points at open_; return the index of its matching close (or last index)."""
    depth = 0
    for i in range(p, len(nc)):
        if nc[i].kind == "op":
            if nc[i].value == open_:
                depth += 1
            elif nc[i].value == close:
                depth -= 1
                if depth == 0:
                    return i
    return len(nc) - 1


def _match_back(nc: list[Token], p: int) -> int:
    """p points at ) or ]; return the index of the matching opener (or 0)."""
    close = nc[p].value
    open_ = "(" if close == ")" else "["
    depth = 0
    for i in range(p, -1, -1):
        if nc[i].kind == "op":
            if nc[i].value == close:
                depth += 1
            elif nc[i].value == open_:
                depth -= 1
                if depth == 0:
                    return i
    return 0


def _expr_start(nc: list[Token], pos: int) -> int:
    """Start index of the name/./:/[]/() chain whose last token is nc[pos]."""
    while True:
        tok = nc[pos]
        if tok.kind == "op" and tok.value in (")", "]"):
            pos = _match_back(nc, pos)
            if pos > 0 and (nc[pos - 1].kind == "name" or nc[pos - 1].value in (")", "]")):
                pos -= 1
                continue
            return pos
        if tok.kind != "name":
            return pos + 1
        if pos >= 2 and nc[pos - 1].kind == "op" and nc[pos - 1].value in (".", ":") and (
                nc[pos - 2].kind == "name" or nc[pos - 2].value in (")", "]")):
            pos -= 2
            continue
        return pos


def _skip_type(nc: list[Token], p: int) -> int:
    """p is the first token of a type; return the index just past it."""
    while p < len(nc):
        tok = nc[p]
        if tok.kind == "op" and tok.value in ("(", "{"):
            p = _skip_group(nc, p, tok.value, _PAIRS[tok.value]) + 1
        elif tok.kind in ("name", "string") or (tok.kind == "keyword" and tok.value in ("nil", "true", "false")):
            p += 1
            while p + 1 < len(nc) and _is(nc[p], ".") and nc[p + 1].kind == "name":
                p += 2
            if p < len(nc) and _is(nc[p], "<"):
                p = _skip_group(nc, p, "<", ">") + 1
            elif tok.value == "typeof" and p < len(nc) and _is(nc[p], "("):
                p = _skip_group(nc, p, "(", ")") + 1
        else:
            return p
        while p < len(nc) and _is(nc[p], "?"):
            p += 1
        if p < len(nc) and nc[p].kind == "op" and nc[p].value in ("|", "&", "->"):
            p += 1
            continue
        return p
    return p


def _parse_function(nc: list[Token], f: int) -> tuple[list[str], int] | None:
    """Params and index of the last header token for the function keyword at f."""
    p = f + 1
    while p < len(nc) and (nc[p].kind == "name" or (nc[p].kind == "op" and nc[p].value in (".", ":"))):
        p += 1
    if p < len(nc) and _is(nc[p], "<"):
        p = _skip_group(nc, p, "<", ">") + 1
    if p >= len(nc) or not _is(nc[p], "("):
        return None
    params: list[str] = []
    depth = 0
    expect_param = True
    end = p
    for i in range(p, len(nc)):
        tok = nc[i]
        if tok.kind == "op" and tok.value in ("(", "[", "{", "<"):
            depth += 1
        elif tok.kind == "op" and tok.value in (")", "]", "}", ">"):
            depth -= 1
            if depth == 0:
                end = i
                break
        elif depth == 1:
            if _is(tok, ","):
                expect_param = True
            elif expect_param and (tok.kind == "name" or _is(tok, "...")):
                params.append(tok.value)
                expect_param = False
    else:
        return params, len(nc) - 1
    if end + 1 < len(nc) and _is(nc[end + 1], ":"):
        end = _skip_type(nc, end + 2) - 1
    return params, end


def _definitions(nc: list[Token]) -> dict[str, int]:
    """Map function names (`h`, `Module.onBuy`) to their `function` token index."""
    defs: dict[str, int] = {}
    for i, tok in enumerate(nc):
        if not _is(tok, "function"):
            continue
        j = i + 1
        name = ""
        while j < len(nc) and (nc[j].kind == "name" or (nc[j].kind == "op" and nc[j].value in (".", ":"))):
            name += "." if nc[j].value == ":" else nc[j].value
            j += 1
        if not name and i >= 2 and _is(nc[i - 1], "="):
            start = _expr_start(nc, i - 2)
            chain = nc[start:i - 1]
            if chain and all(t.kind == "name" or t.value == "." for t in chain):
                name = "".join(t.value for t in chain)
        if name:
            defs.setdefault(name, i)
    return defs


def _name_chain(nc: list[Token], p: int) -> tuple[str, int]:
    name = ""
    while p < len(nc) and nc[p].kind == "name":
        name += nc[p].value
        p += 1
        if p + 1 < len(nc) and _is(nc[p], ".") and nc[p + 1].kind == "name":
            name += "."
            p += 1
        else:
            break
    return name, p


def find_handlers(tokens: list[Token], path: str) -> list[Handler]:
    orig = [i for i, t in enumerate(tokens) if t.kind != "comment"]
    nc = [tokens[i] for i in orig]
    defs = _definitions(nc)
    handlers: list[Handler] = []
    for i, tok in enumerate(nc):
        if tok.kind != "name" or tok.value not in ("OnServerEvent", "OnServerInvoke"):
            continue
        if i < 2 or not _is(nc[i - 1], "."):
            continue
        if tok.value == "OnServerEvent":
            if not (i + 3 < len(nc) and _is(nc[i + 1], ":") and nc[i + 2].value in _CONNECT_METHODS
                    and _is(nc[i + 3], "(")):
                continue
            kind, arg = "event", i + 4
        else:
            if not (i + 2 < len(nc) and _is(nc[i + 1], "=")):
                continue
            kind, arg = "invoke", i + 2
        if arg >= len(nc):
            continue
        if _is(nc[arg], "function"):
            f = arg
        else:
            name, _ = _name_chain(nc, arg)
            if name not in defs:
                continue
            f = defs[name]
        parsed = _parse_function(nc, f)
        if parsed is None:
            continue
        params, header_end = parsed
        end_idx = match_block_end(tokens, orig[f])
        body = tokens[orig[header_end] + 1:end_idx]
        remote = "".join(t.value for t in nc[_expr_start(nc, i - 2):i - 1])
        handlers.append(Handler(remote, kind, params, body, tok.line, path))
    return handlers
