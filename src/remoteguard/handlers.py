"""Find server-side RemoteEvent/RemoteFunction handlers in a token stream."""
from __future__ import annotations

import re

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import Iterator

from remoteguard.tokenizer import Token

_CONNECT_METHODS = frozenset({"Connect", "Once", "ConnectParallel"})
# `connect` is the old spelling. Roblox events still accept it; Knit's signals never had it.
_EVENT_METHODS = _CONNECT_METHODS | {"connect"}
_MAX_HANDLER_NESTING = 500
_OPENERS = frozenset({"function", "if", "do", "repeat"})
# After these an `if` starts an expression (`x = if a then b else c`), not a block.
_EXPR_KEYWORDS = frozenset({"return", "and", "or", "not", "in", "if", "elseif", "while", "until"})
# `?` only ends an optional type and `...` a value, so an `if` after them starts a statement.
_NO_EXPR_OPS = frozenset({")", "]", "}", ";", "?", "..."})
_PAIRS = {"(": ")", "[": "]", "{": "}"}
PLAYER_NAMES = frozenset({"player", "plr", "p", "sender", "client", "caller", "plyr", "ply", "who"})
PLAYER_WORDS = ("player", "plr", "plyr")
_TYPE_LENGTH = 60  # tokens looked at for the annotation in `local Net: { [string]: any } = {}`


class AnalysisLimit(RuntimeError):
    """The work budget is exhausted before analysis can complete."""


@dataclass
class AnalysisBudget:
    remaining: int


_BUDGET: ContextVar[AnalysisBudget | None] = ContextVar("analysis_budget", default=None)


@contextmanager
def analysis_budget(remaining: int):
    token = _BUDGET.set(AnalysisBudget(remaining))
    try:
        yield
    finally:
        _BUDGET.reset(token)


def spend(work: int = 1) -> None:
    budget = _BUDGET.get()
    if budget is not None:
        budget.remaining -= work
        if budget.remaining < 0:
            raise AnalysisLimit


@dataclass
class Handler:
    remote: str
    kind: str  # "event" or "invoke"
    params: list[str]
    body: list[Token]
    line: int
    path: str
    types: dict[str, str] = field(default_factory=dict)


def _is(tok: Token, value: str) -> bool:
    return tok.kind in ("op", "keyword") and tok.value == value


_MAX_GENERIC_TOKENS = 256
_TYPE_OPS = frozenset({",", ".", "...", ":", "?", "|", "&", "->"})


def _closes_generic(tokens: list[Token], i: int) -> bool:
    """The `>` at i ends a type such as `Array<number>` rather than comparing two values."""
    stack = [">"]
    for j in range(i - 1, max(-1, i - 1 - _MAX_GENERIC_TOKENS), -1):
        spend()
        tok = tokens[j]
        if tok.kind == "comment":
            continue
        if tok.kind == "op" and tok.value in (">", ")", "]", "}"):
            stack.append(tok.value)
        elif tok.kind == "op" and tok.value in ("(", "[", "{"):
            if stack.pop() != _PAIRS[tok.value]:
                return False
        elif stack[-1] == ")":
            continue  # function type parameters, or the expression in `typeof(...)`
        elif _is(tok, "<"):
            if stack.pop() != ">":
                return False
            if not stack:
                return _names_a_type(tokens, j)
        elif not (tok.kind in ("name", "string") or (tok.kind == "op" and tok.value in _TYPE_OPS)
                  or (tok.kind == "keyword" and tok.value in ("nil", "true", "false"))):
            return False
    return False


def _names_a_type(tokens: list[Token], lt: int) -> bool:
    """The name in front of the `<` at lt stands where only a type can: `x < y, z >` compares."""
    p = _previous(tokens, lt)
    if p < 0 or tokens[p].kind != "name":
        return False
    p = _previous(tokens, p)
    while p > 0 and _is(tokens[p], "."):
        p = _previous(tokens, _previous(tokens, p))
    if p < 0 or not _is(tokens[p], "="):
        return p >= 0 and tokens[p].kind == "op" and tokens[p].value in (":", "::", "->", "|", "&")
    # `type Name = Array<number>`, or `type Name<T> = Array<T>`
    after = p
    for _ in range(_MAX_GENERIC_TOKENS):
        spend()
        after, p = p, _previous(tokens, p)
        if p < 0:
            return False
        tok = tokens[p]
        if tok.kind == "name" and tok.value == "type" and tokens[after].kind == "name":
            return True
        if not (tok.kind == "name" or (tok.kind == "op" and tok.value in ("<", ">", ",", "..."))):
            return False
    return False


def _previous(tokens: list[Token], i: int) -> int:
    """Index of the last token before i that is not a comment, or -1."""
    i -= 1
    while i >= 0 and tokens[i].kind == "comment":
        spend()
        i -= 1
    return i


def is_expr_if(tokens: list[Token], i: int) -> bool:
    """The `if` at i starts an expression (`x = if a then b else c`), not a statement."""
    p = _previous(tokens, i)
    if p < 0:
        return False
    prev = tokens[p]
    if _is(prev, ">"):
        return not _closes_generic(tokens, p)
    if prev.kind == "op":
        return prev.value not in _NO_EXPR_OPS
    if prev.kind == "keyword" and prev.value in ("then", "else"):
        return p in _value_branches(tokens)
    return prev.kind == "keyword" and prev.value in _EXPR_KEYWORDS


_branches_cache: list[tuple[list[Token], set[int]]] = []  # newest first


def _value_branches(tokens: list[Token]) -> set[int]:
    """Index of every `then` and `else` that belongs to an `if` expression, so that the second
    `if` in `x = if a then if b then 1 else 2 else 3` is read as part of the value too."""
    for seen, found in _branches_cache:
        if seen is tokens:
            return found
    found: set[int] = set()
    _branches_cache.insert(0, (tokens, found))
    del _branches_cache[4:]
    spend(len(tokens))
    blocks: list[bool] = []  # what is open: True for an `if` expression waiting for its `else`
    for i, tok in enumerate(tokens):
        if tok.kind != "keyword":
            continue
        if tok.value == "if" and is_expr_if(tokens, i):  # asks only about branches already found
            blocks.append(True)
        elif tok.value in _OPENERS:
            blocks.append(False)
        elif tok.value in ("end", "until"):
            while blocks and blocks.pop():
                pass
        elif tok.value in ("then", "else") and blocks and blocks[-1]:
            found.add(i)
            if tok.value == "else":
                blocks.pop()
    return found


def match_block_end(
    tokens: list[Token],
    start_index: int,
    *,
    max_depth: int | None = None,
    header_end: int | None = None,
) -> int:
    """Index of the closing token, or -1 if the optional depth limit is exceeded.

    header_end is the last token of a function header; a return type such as
    `Array<number>` must not make the first `if` of the body look like an expression.
    """
    last = len(tokens) - 1
    depth = 0
    for i in range(start_index, len(tokens)):
        spend()
        tok = tokens[i]
        if tok.kind == "comment":
            continue
        if header_end is not None and start_index < i <= header_end:
            continue
        if tok.kind == "keyword":
            if tok.value in _OPENERS and not (tok.value == "if" and is_expr_if(tokens, i)):
                depth += 1
                if max_depth is not None and depth > max_depth:
                    return -1
            elif tok.value in ("end", "until"):
                depth -= 1
                if depth <= 0:
                    return i
    return last


def _skip_group(nc: list[Token], p: int, open_: str, close: str) -> int:
    """p points at open_; return the index of its matching close (or last index)."""
    depth = 0
    parens = 0  # inside a generic list: `Service<typeof(2 > 1)>` compares between its parentheses
    for i in range(p, len(nc)):
        spend()
        if nc[i].kind == "op":
            if open_ == "<" and nc[i].value in ("(", ")"):
                parens = max(0, parens + (1 if nc[i].value == "(" else -1))
            elif parens:
                continue
            elif nc[i].value == open_:
                depth += 1
            elif nc[i].value == close:
                depth -= 1
                if depth == 0:
                    return i
    return len(nc) - 1


def _typeof_end(nc: list[Token], i: int) -> int:
    """The closing `)` when nc[i] starts `typeof(...)` in a type, else -1. What it holds is an
    expression, where `<` and `>` compare."""
    if nc[i].kind == "name" and nc[i].value == "typeof" and i + 1 < len(nc) and _is(nc[i + 1], "("):
        end = _skip_group(nc, i + 1, "(", ")")
        return end if _is(nc[end], ")") else -1
    return -1


def _match_back(nc: list[Token], p: int) -> int:
    """p points at ) or ]; return the index of the matching opener (or 0)."""
    close = nc[p].value
    open_ = "(" if close == ")" else "["
    depth = 0
    for i in range(p, -1, -1):
        spend()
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


# Annotations whose name is exactly what typeof() returns for a value of that type.
_TYPEOF_NAMES = frozenset({
    "boolean", "number", "string", "buffer",
    "BrickColor", "CFrame", "Color3", "ColorSequence", "EnumItem", "Instance", "NumberRange",
    "NumberSequence", "Ray", "Rect", "Region3", "Region3int16", "TweenInfo", "UDim", "UDim2",
    "Vector2", "Vector2int16", "Vector3", "Vector3int16",
})


def _generic_names(nc: list[Token], lt: int) -> set[str]:
    """Names declared by the generic list opening at lt: outer-level names after `<` or `,`.

    The walk is bounded and stops at a keyword, so a `<` that is really a comparison
    cannot make it run through the rest of the file.
    """
    names: set[str] = set()
    depth = 0
    for i in range(lt, min(len(nc), lt + _MAX_GENERIC_TOKENS)):
        spend()
        tok = nc[i]
        if tok.kind == "keyword":
            break
        if tok.kind == "op" and tok.value in ("<", "(", "{", "["):
            depth += 1
        elif tok.kind == "op" and tok.value in (">", ")", "}", "]"):
            depth -= 1
            if depth <= 0:
                break
        elif depth == 1 and tok.kind == "name" and (_is(nc[i - 1], "<") or _is(nc[i - 1], ",")):
            names.add(tok.value)
    return names


def _declared_types(nc: list[Token]) -> frozenset[str]:
    """Names the file can rebind as a type: `type Name = ...` and generic parameters `<T, U>`."""
    spend(len(nc))
    names: set[str] = set()
    for i in range(len(nc) - 2):
        tok = nc[i]
        if tok.kind == "name" and tok.value == "type" and nc[i + 1].kind == "name":
            if _is(nc[i + 2], "="):
                names.add(nc[i + 1].value)
            elif _is(nc[i + 2], "<"):
                names.add(nc[i + 1].value)
                names |= _generic_names(nc, i + 2)
        elif _is(tok, "function"):
            p = i + 1
            while p < len(nc) and (nc[p].kind == "name" or (nc[p].kind == "op" and nc[p].value in (".", ":"))):
                p += 1
            if p < len(nc) and _is(nc[p], "<"):
                names |= _generic_names(nc, p)
    return frozenset(names)


def _annotated_types(nc: list[Token], f: int, shadowed: frozenset[str]) -> dict[str, str]:
    """Parameters declared as `name: T`, where T is one plain type that typeof() reports by name."""
    p = f + 1
    while p < len(nc) and (nc[p].kind == "name" or (nc[p].kind == "op" and nc[p].value in (".", ":"))):
        p += 1
    if p < len(nc) and _is(nc[p], "<"):
        p = _skip_group(nc, p, "<", ">") + 1
    types: dict[str, str] = {}
    depth = 0
    typeof_end = -1
    for i in range(p, len(nc)):
        spend()
        tok = nc[i]
        if i <= typeof_end:
            continue
        typeof_end = _typeof_end(nc, i)
        if typeof_end < 0 and tok.kind == "op" and tok.value in ("(", "[", "{", "<"):
            depth += 1
        elif tok.kind == "op" and tok.value in (")", "]", "}", ">"):
            depth -= 1
            if depth <= 0:
                break
        elif (
            depth == 1
            and tok.kind == "name"
            and i + 3 < len(nc)
            and (_is(nc[i - 1], "(") or _is(nc[i - 1], ","))
            and _is(nc[i + 1], ":")
            and nc[i + 2].kind == "name"
            and nc[i + 2].value in _TYPEOF_NAMES
            and nc[i + 2].value not in shadowed
            and (_is(nc[i + 3], ",") or _is(nc[i + 3], ")"))
        ):
            types[tok.value] = nc[i + 2].value
    return types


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
    typeof_end = -1
    for i in range(p, len(nc)):
        spend()
        tok = nc[i]
        if i <= typeof_end:
            continue
        typeof_end = _typeof_end(nc, i)
        if typeof_end < 0 and tok.kind == "op" and tok.value in ("(", "[", "{", "<"):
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


def _definition_name(nc: list[Token], i: int) -> str:
    parts = []
    j = i + 1
    while j < len(nc) and (nc[j].kind == "name" or (nc[j].kind == "op" and nc[j].value in (".", ":"))):
        parts.append(nc[j].value.replace(":", "."))
        j += 1
    if parts:
        return "".join(parts)
    if i >= 2 and _is(nc[i - 1], "="):
        start = _expr_start(nc, i - 2)
        chain = nc[start:i - 1]
        if all(t.kind == "name" or _is(t, ".") for t in chain):
            return "".join(t.value for t in chain)
    return ""


def _local_names(nc: list[Token], i: int) -> Iterator[str]:
    while i < len(nc) and nc[i].kind == "name":
        yield nc[i].value
        i += 1
        if i < len(nc) and _is(nc[i], ":"):
            i = _skip_type(nc, i + 1)
        if i == len(nc) or not _is(nc[i], ","):
            break
        i += 1


@dataclass
class _Scope:
    kind: str
    names: dict[str, int | None] = field(default_factory=dict)


def _observe_scope(
    nc: list[Token], i: int, scopes: list[_Scope], expression_start: int
) -> int:
    # Expression branches do not introduce statement scopes.
    tok = nc[i]
    if tok.kind != "keyword":
        return expression_start

    scope = scopes[-1]
    if tok.value == "local":
        scope.names.update(dict.fromkeys(_local_names(nc, i + 1)))
    elif tok.value == "function":
        name = _definition_name(nc, i)
        if name:
            scope.names[name] = i
        parsed = _parse_function(nc, i)
        names = dict.fromkeys(parsed[0]) if parsed is not None else {}
        scopes.append(_Scope("function", names))
    elif tok.value == "if":
        prev = nc[i - 1] if i else None
        expression = is_expr_if(nc, i) or i == expression_start or (
            scope.kind == "if-expression" and prev is not None and _is(prev, "then")
        )
        scopes.append(_Scope("if-expression" if expression else "if"))
    elif tok.value in ("else", "elseif"):
        if scope.kind == "if":
            scope.names.clear()
        elif scope.kind == "if-expression" and tok.value == "else":
            scopes.pop()
            expression_start = i + 1
    elif tok.value == "for":
        scopes.append(_Scope("for-header", dict.fromkeys(_local_names(nc, i + 1))))
    elif tok.value == "do" and scope.kind == "for-header":
        scope.kind = "do"
    elif tok.value in ("do", "repeat"):
        scopes.append(_Scope(tok.value))
    elif tok.value in ("end", "until") and len(scopes) > 1:
        scopes.pop()
    return expression_start


def _visible_function(name: str, scopes: list[_Scope]) -> int | None:
    root = name.partition(".")[0]
    for scope in reversed(scopes):
        spend()
        if scope.kind == "for-header":
            continue
        if name in scope.names:
            return scope.names[name]
        if root in scope.names:
            return None
    return None


_PLAIN_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")  # `M["shop.buy"]` is not `M.shop.buy`


def _field_functions(nc: list[Token]) -> dict[str, int]:
    """`function A.b(` definitions anywhere in the file, by name.

    A name is kept only when it is unambiguous: the field is defined once in any form
    (`function A.b`, `function A:b`, `A.b = ...`) and its table name `A` is declared once.
    """
    found: dict[str, int] = {}
    defined: dict[str, int] = {}
    declared: dict[str, int] = {}
    brackets: list[str] = []  # open `(`, `[`, `{` and blocks ("do") around the current token
    for i, tok in enumerate(nc):
        spend()
        if tok.kind == "op" and tok.value in ("(", "[", "{"):
            brackets.append(tok.value)
        elif tok.kind == "op" and tok.value in (")", "]", "}") and brackets:
            while len(brackets) > 1 and brackets[-1] == "do":
                brackets.pop()  # a level left open by malformed code ends with its bracket
            brackets.pop()
        elif tok.kind == "keyword" and tok.value == "if" and (
            (brackets and brackets[-1] != "do") or is_expr_if(nc, i)
        ):
            pass  # `if a then b else c` used as a value has no `end`
        elif tok.kind == "keyword" and tok.value in ("function", "if", "do", "repeat"):
            # `while`/`for` open their block with `do`; a function body inside a table is not the table
            brackets.append("do")
        elif tok.kind == "keyword" and tok.value in ("end", "until") and brackets and brackets[-1] == "do":
            brackets.pop()
        if tok.kind != "name":
            continue
        prev = nc[i - 1] if i else None
        if prev is not None and (_is(prev, "local") or (_is(prev, "function") and i >= 2 and _is(nc[i - 2], "local"))):
            declared[tok.value] = declared.get(tok.value, 0) + 1
        if prev is not None and prev.kind == "op" and prev.value in (".", ":"):
            continue
        name, p = _name_chain(nc, i)
        key = nc[p + 1] if p + 3 < len(nc) and _is(nc[p], "[") else None
        if (key is not None and key.kind == "string" and key.value[:1] in "\"'" and _is(nc[p + 2], "]")
                and _is(nc[p + 3], "=") and _PLAIN_NAME.fullmatch(key.value[1:-1])):
            field = f"{name}.{key.value[1:-1]}"  # `M["buy"] = other` replaces `M.buy`
            defined[field] = defined.get(field, 0) + 1
            continue
        if "." not in name and not (p < len(nc) and _is(nc[p], ":")):
            table_key = bool(brackets) and brackets[-1] == "{" and prev is not None and prev.kind == "op" and prev.value in ("{", ",", ";")
            if p < len(nc) and _is(nc[p], "=") and not table_key and not (prev is not None and _is(prev, "local")):
                declared[name] = declared.get(name, 0) + 1  # `{ M = M }` names a key, it does not assign M
            continue
        if p + 1 < len(nc) and _is(nc[p], ":") and nc[p + 1].kind == "name":
            name, p = name + "." + nc[p + 1].value, p + 2
        is_def = prev is not None and _is(prev, "function")
        if is_def or (p < len(nc) and _is(nc[p], "=")):
            defined[name] = defined.get(name, 0) + 1
            colon = any(_is(t, ":") for t in nc[i:p])
            if is_def and not colon and p < len(nc) and _is(nc[p], "("):
                found[name] = i - 1  # a colon method would receive the player as self
    return {
        name: f for name, f in found.items()
        if defined.get(name) == 1 and declared.get(name.partition(".")[0], 0) <= 1
    }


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


_MAX_SERVICE_LOOKBACK = 64


def _call_chain_start(nc: list[Token], i: int) -> int:
    """Start of the `Knit.` or `require(path).` chain that ends at nc[i]."""
    s = i
    while s >= 2 and _is(nc[s - 1], "."):
        if nc[s - 2].kind == "name":
            s -= 2
            continue
        if not _is(nc[s - 2], ")"):
            break
        depth = 0
        j = s - 2
        while j >= 0 and s - j <= _MAX_SERVICE_LOOKBACK:
            if _is(nc[j], ")"):
                depth += 1
            elif _is(nc[j], "("):
                depth -= 1
                if depth == 0:
                    break
            j -= 1
        if j < 1 or depth != 0 or nc[j - 1].kind != "name" or nc[j - 1].value != "require":
            break
        s = j - 1
    while s >= 1 and _is(nc[s - 1], "("):
        s -= 1
    return s


def knit_services(tokens: list[Token]) -> frozenset[str]:
    """Names assigned from a `CreateService` call; their `Client` tables are exposed to players."""
    nc = [t for t in tokens if t.kind != "comment"]
    names: set[str] = set()
    for i, tok in enumerate(nc):
        if tok.kind == "name" and tok.value == "CreateService":
            name = _service_name_at(nc, i)
            if name is not None:
                names.add(name)
    return frozenset(names)


def _service_name_at(nc: list[Token], i: int) -> str | None:
    """nc[i] is `CreateService`: the name its result is assigned to, or None."""
    if i + 1 >= len(nc):
        return None
    nxt = nc[i + 1]
    if not (nxt.kind == "string" or (nxt.kind == "op" and nxt.value in ("(", "{"))):
        return None
    s = _call_chain_start(nc, i)
    if s < 2 or not _is(nc[s - 1], "="):
        return None
    # `local S: Knit.Service = ...` names S right after `local`, before the annotation.
    name: Token | None = nc[s - 2]
    if name.kind != "name" or (
        s >= 3 and nc[s - 3].kind == "op" and nc[s - 3].value in (".", ":", "&", "|")
    ):
        name = None
        for j in range(s - 3, max(-1, s - 2 - _MAX_SERVICE_LOOKBACK), -1):
            if _is(nc[j], "local"):
                # The annotation must run right up to the `=`; otherwise it ends an earlier statement.
                if _is(nc[j + 2], ":") and _skip_type(nc, j + 3) == s - 1:
                    name = nc[j + 1]
                break
            if nc[j].kind == "keyword" or (nc[j].kind == "op" and nc[j].value in ("=", ";")):
                break
    return name.value if name is not None and name.kind == "name" else None


def _client_table_functions(nc: list[Token]) -> dict[int, str]:
    """Functions written as entries of the `Client` table inside a CreateService call,
    `CreateService { Client = { Buy = function(self, player) ... end } }`, found in one pass:
    index of `function` -> display name such as `ShopService.Client.Buy`."""
    spend(len(nc))
    found: dict[int, str] = {}
    stack: list[tuple[str, str] | None] = []  # per open bracket: ("service", name), ("client", name) or None
    k = -1
    while k + 1 < len(nc):
        k += 1
        tok = nc[k]
        if tok.kind == "op" and tok.value == "{":
            tag = None
            call = k - 1 if k >= 1 and nc[k - 1].kind == "name" else (
                k - 2 if k >= 2 and _is(nc[k - 1], "(") else -1)
            if call >= 0 and nc[call].kind == "name" and nc[call].value == "CreateService":
                service = _service_name_at(nc, call)
                tag = ("service", service) if service is not None else None
            elif (
                stack and stack[-1] is not None and stack[-1][0] == "service" and k >= 3
                and _is(nc[k - 1], "=") and nc[k - 2].kind == "name" and nc[k - 2].value == "Client"
                and (_is(nc[k - 3], "{") or _is(nc[k - 3], ",") or _is(nc[k - 3], ";"))
            ):
                tag = ("client", stack[-1][1])
            stack.append(tag)
        elif tok.kind == "op" and tok.value in ("(", "["):
            stack.append(None)
        elif tok.kind == "op" and tok.value in (")", "]", "}"):
            if stack:
                stack.pop()
        elif _is(tok, "function") and stack and stack[-1] is not None:
            key = _entry_key(nc, k) if stack[-1][0] == "client" else None
            if key is not None:
                found[k] = f"{stack[-1][1]}.Client.{key}"
            # Skip the body: a function value's own statements are not entries of the table.
            parsed = _parse_function(nc, k)  # a return type such as `Array<number>` must not end it early
            k = max(k, match_block_end(nc, k, header_end=parsed[1] if parsed else None))
    return found


def _string_value(text: str) -> str:
    """The text of a quoted string token without its one pair of quotes."""
    return text[1:-1] if len(text) >= 2 and text[0] == text[-1] and text[0] in "\"'" else text


def _entry_key(nc: list[Token], f: int) -> str | None:
    """The plain key of a table entry whose value is the `function` at nc[f]: `Buy = function`
    or `["Buy"] = function`, right after `{`, `,` or `;`."""
    if f < 3 or not _is(nc[f - 1], "="):
        return None
    if nc[f - 2].kind == "name":
        key, start = nc[f - 2].value, f - 2
    elif _is(nc[f - 2], "]") and nc[f - 3].kind == "string" and f >= 4 and _is(nc[f - 4], "["):
        key, start = _string_value(nc[f - 3].value), f - 4
    else:
        return None
    if start < 1 or not (_is(nc[start - 1], "{") or _is(nc[start - 1], ",") or _is(nc[start - 1], ";")):
        return None
    return key if _PLAIN_KEY.match(key) else None


_PLAIN_KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")


def uses_knit(tokens: list[Token]) -> bool:
    """The file builds a Knit service."""
    return bool(knit_services(tokens))


def _knit_method(nc: list[Token], f: int, services: frozenset[str]) -> tuple[str, bool] | None:
    """For `function Service.Client:Method(` at f, return (display name, defined with a colon)."""
    p = f + 1
    parts: list[str] = []
    seps: list[str] = []
    while p < len(nc) and nc[p].kind == "name":
        parts.append(nc[p].value)
        p += 1
        if p + 1 < len(nc) and nc[p].kind == "op" and nc[p].value in (".", ":") and nc[p + 1].kind == "name":
            seps.append(nc[p].value)
            p += 1
        else:
            break
    if len(parts) != 3 or parts[0] not in services or parts[1] != "Client" or seps[0] != ".":
        return None
    name = "".join(part + sep for part, sep in zip(parts, seps)) + parts[-1]
    return name, seps[-1] == ":"


def _knit_owner(
    nc: list[Token], i: int, services: frozenset[str], *, allow_self: bool = True
) -> bool:
    """nc[i] is `Client`; it must be reached as `<service>.Client` (or `self.Client`)."""
    if i < 2 or not _is(nc[i - 1], ".") or nc[i - 2].kind != "name":
        return False
    if i >= 3 and nc[i - 3].kind == "op" and nc[i - 3].value in (".", ":"):
        return False
    owner = nc[i - 2].value
    return owner in services or (allow_self and owner == "self")


def names_a_player(name: str) -> bool:
    low = name.lower()
    return low in PLAYER_NAMES or any(word in low for word in PLAYER_WORDS)


def _definition(nc: list[Token], i: int) -> int:
    """Index of the `function` in `function Remotes.Buy.OnServerInvoke(` when nc[i] is the last name, else -1."""
    if i < 3 or nc[i].value != "OnServerInvoke" or not _is(nc[i - 1], ".") or i + 1 >= len(nc):
        return -1
    if not (_is(nc[i + 1], "(") or _is(nc[i + 1], "<")):
        return -1
    while i > 1 and _is(nc[i - 1], ".") and nc[i - 2].kind == "name":
        spend()
        i -= 2
    return i - 1 if i and _is(nc[i - 1], "function") else -1


def _own_tables(nc: list[Token]) -> frozenset[str]:
    """The names that only ever stand for a table written out in the file: `Net` and `Net.Server` in
    `local Net = { Server = {} }`."""
    spend(len(nc))
    found: set[str] = set()
    others: set[str] = set()
    around: list[str] = []  # the name of each table that is open here
    for k, tok in enumerate(nc):
        if _is(tok, "}") and around:
            around.pop()
        elif _is(tok, "{"):
            made = k > 1 and _is(nc[k - 1], "(") and nc[k - 2].value == "setmetatable"
            names = _assigned_names(nc, k - 3 if made else k - 1)
            if around:
                name = f"{around[-1]}.{names[0]}" if names[0] and around[-1] else ""
            else:
                name = names[0] if len(names) == 1 else ""  # not sure which one of `a, b = {}, c`
            around.append(name)
            found.add(name)
        elif _is(tok, "=") and not around and k + 1 < len(nc) and not _is(nc[k + 1], "{") and nc[k + 1].value != "setmetatable":
            others.update(_assigned_names(nc, k))
    return frozenset(found - others)


def _assigned_names(nc: list[Token], k: int) -> list[str]:
    """`Net.Server` in `Net.Server = ...`, `Net` in `local Net: Type = ...`, or `b` and `a` in `a, b = ...`,
    where nc[k] is the `=`. One empty text when it assigns nothing with a name."""
    names: list[str] = []
    end = k if k > 0 and _is(nc[k], "=") else 0  # just past a target, with its type
    while end > 0:
        name = end - 1
        for n in range(end - 1, max(end - _TYPE_LENGTH, 1), -1):
            spend()
            if _is(nc[n], ":") and (_is(nc[n - 2], "local") or _is(nc[n - 2], ",")) and _skip_type(nc, n + 1) == end:
                name = n - 1
                break
            if nc[n].kind == "keyword" and nc[n].value not in ("nil", "true", "false"):
                break
        if nc[name].kind != "name":
            break
        start = _expr_start(nc, name)
        names.append("".join(tok.value for tok in nc[start:name + 1]))
        end = start - 1 if start and _is(nc[start - 1], ",") else 0
    return names or [""]


def find_handlers(
    tokens: list[Token], path: str, *, warnings: list[str] | None = None
) -> list[Handler]:
    orig = [i for i, t in enumerate(tokens) if t.kind != "comment"]
    nc = [tokens[i] for i in orig]
    scopes = [_Scope("file")]
    expression_start = -1
    handlers: list[Handler] = []
    shadowed: frozenset[str] | None = None
    field_functions: dict[str, int] | None = None
    client_entries: dict[int, str] | None = None
    knit_signal = -1
    own_tables: frozenset[str] | None = None
    services = knit_services(nc)
    knit = bool(services)
    for i, tok in enumerate(nc):
        spend()
        expression_start = _observe_scope(nc, i, scopes, expression_start)
        drop_self = False
        definition = -1
        remote: str | None = None
        if knit and _is(tok, "function"):
            # A method on a Knit service's Client table is callable by any player.
            method = _knit_method(nc, i, services)
            if method is not None:
                remote, colon = method
                kind, arg, drop_self = "invoke", i, not colon
            else:
                # `Client = { Buy = function(self, player, ...) ... end }` inside CreateService.
                if client_entries is None:
                    client_entries = _client_table_functions(nc)
                remote = client_entries.get(i)
                if remote is None:
                    continue
                kind, arg, drop_self = "invoke", i, True
        elif (
            knit and tok.kind == "name" and tok.value == "Client"
            and _knit_owner(nc, i, services)
            and i + 5 < len(nc) and _is(nc[i + 1], ".") and nc[i + 2].kind == "name"
            and _is(nc[i + 3], ":") and nc[i + 4].value in _CONNECT_METHODS and _is(nc[i + 5], "(")
        ):
            # A Knit client signal: `self.Client.Signal:Connect(function(player, ...)`.
            remote = "".join(t.value for t in nc[_expr_start(nc, i + 2):i + 3])
            kind, arg = "event", i + 6
            knit_signal = i + 2
        elif (
            knit and tok.kind == "name" and tok.value == "Client"
            and _knit_owner(nc, i, services, allow_self=False)
            and i + 4 < len(nc) and _is(nc[i + 1], ".") and nc[i + 2].kind == "name"
            and _is(nc[i + 3], "=") and _is(nc[i + 4], "function")
        ):
            # `Service.Client.Method = function(self, player, ...)`.
            remote = f"{nc[i - 2].value}.Client.{nc[i + 2].value}"
            kind, arg, drop_self = "invoke", i + 4, True
        elif (
            knit and tok.kind == "name" and tok.value == "Client"
            and _knit_owner(nc, i, services, allow_self=False)
            and i + 6 < len(nc) and _is(nc[i + 1], "[") and nc[i + 2].kind == "string"
            and _is(nc[i + 3], "]") and _is(nc[i + 4], "=") and _is(nc[i + 5], "function")
            and _PLAIN_KEY.match(_string_value(nc[i + 2].value))
        ):
            # `Service.Client["Method"] = function(self, player, ...)`.
            remote = f"{nc[i - 2].value}.Client.{_string_value(nc[i + 2].value)}"
            kind, arg, drop_self = "invoke", i + 5, True
        elif tok.kind != "name" or tok.value not in ("OnServerEvent", "OnServerInvoke"):
            continue
        elif (definition := _definition(nc, i)) >= 0:
            if knit and _knit_method(nc, definition, services) is not None:
                continue  # already found at `function`
            kind, arg = "invoke", definition
        elif i < 2 or not _is(nc[i - 1], "."):
            continue
        elif tok.value == "OnServerEvent":
            if not (i + 3 < len(nc) and _is(nc[i + 1], ":") and nc[i + 2].value in _EVENT_METHODS
                    and _is(nc[i + 3], "(")):
                continue
            if i == knit_signal:
                continue  # a Knit signal with this name, already found at `Client`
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
            f = _visible_function(name, scopes)
            if f is None and "." in name:
                # `remote.OnServerInvoke = Module.handler` runs when the binding line runs, so a
                # table function defined anywhere in the file (often below) is the handler.
                if field_functions is None:
                    field_functions = _field_functions(nc)
                f = field_functions.get(name)
            if f is None:
                continue
        parsed = _parse_function(nc, f)
        if parsed is None:
            continue
        params, header_end = parsed
        if drop_self:
            # `function Service.Client.Method(self, player, ...)` names the service table first.
            params = params[1:]
        if definition >= 0 and not (params and (names_a_player(params[0]) or params[0].startswith("_"))):
            # `function Net.OnServerInvoke(name, callback)` on the file's own table registers a handler.
            if own_tables is None:
                own_tables = _own_tables(nc)
            if "".join(tok.value for tok in nc[definition + 1:i - 1]) in own_tables:
                continue
        # The outer function itself does not count toward the nested-block limit.
        end_idx = match_block_end(
            tokens, orig[f], max_depth=_MAX_HANDLER_NESTING + 1, header_end=orig[header_end]
        )
        if end_idx < 0:
            if warnings is not None:
                warnings.append(
                    f"line {tok.line}: skipped remote handler because block nesting "
                    f"exceeds {_MAX_HANDLER_NESTING}"
                )
            continue
        if end_idx == len(tokens) - 1 and not (_is(tokens[end_idx], "end") or _is(tokens[end_idx], "until")):
            end_idx += 1  # the file stops before the closing `end`: keep its last token
        body = tokens[orig[header_end] + 1:end_idx]
        if remote is None:
            remote = "".join(t.value for t in nc[_expr_start(nc, i - 2):i - 1])
        if shadowed is None:
            shadowed = _declared_types(nc)
        types = _annotated_types(nc, f, shadowed)
        handlers.append(Handler(remote, kind, params, body, tok.line, path, types))
    return handlers
