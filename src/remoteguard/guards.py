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
            if tok.value == "error" and is_op(at(nc, i + 1), "(") and (
                not is_op(at(nc, i - 1), ".", ":") or (i >= 2 and nc[i - 2].value == "_G")
            ):
                return True  # `Log.error("bad")` only logs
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
            if any(cond[x].value == p and cond[x].kind == "name" and not is_op(cond[x - 1], ".", ":")
                   for x in range(i + 4, min(end, len(cond)))):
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
        # `item.price > 5` bounds another table's field, not p; `price.price` is p's own
        and (not is_op(at(cond, i - 1), ".", ":") or (i >= 2 and cond[i - 2].value == p))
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


def _cached(nc: list[Token], key: tuple, build):
    """A fact about nc worked out once per token list (see _table)."""
    table = _table(nc)
    if key not in table:
        table[key] = build()
    return table[key]


def _calls_named(nc: list[Token], test) -> list[tuple[int, int]]:
    """(name index, closing paren) for every `name(...)` call in nc whose name passes test."""
    spend(len(nc))
    found = []
    for k in range(len(nc)):
        if nc[k].kind == "name" and is_op(at(nc, k + 1), "(") and test(nc, k):
            found.append((k, close_paren(nc, k + 1)))
    return found


def _helper_guard(nc: list[Token], p: str, u: int) -> bool:
    def build() -> list[tuple[int, int]]:
        calls = _cached(nc, ("validators",), lambda: _calls_named(nc, _is_validator))
        kept = []
        for k, end in calls:
            spend(end - k)
            if any(
                t.value == p and t.kind in ("name", "op") and not is_op(at(nc, i - 1), ".", ":")
                for i, t in enumerate(nc[k + 2 : end], k + 2)
            ):
                kept.append((k, end))
        return kept

    for k, end in _cached(nc, ("helper", p), build):
        spend()
        if k >= u:
            break
        if end != u:
            return True
    return False


def _assert_guard(nc: list[Token], p: str, u: int, kind: str) -> bool:
    def build() -> list[int]:
        calls = _cached(nc, ("asserts",), lambda: _calls_named(nc, lambda n, k: n[k].value == "assert"))
        return [k for k, end in calls if _pred(nc[k + 2 : end], p, kind)]

    for k in _cached(nc, ("assert", p, kind), build):
        spend()
        if k >= u:
            break
        return True
    return False


def _if_statements(nc: list[Token]) -> list[tuple[int, int]]:
    """(if index, its `then`) for every `if` statement with a `then`."""
    spend(len(nc))
    found = []
    then = None  # the nearest `then` after i; reading backwards finds it without searching again
    for i in range(len(nc) - 1, -1, -1):
        if nc[i].value == "then" and nc[i].kind == "keyword":
            then = i
        elif then is not None and stmt_if(nc, i):
            spend(then - i)
            found.append((i, then))
    return found[::-1]


def _if_guard(nc: list[Token], p: str, u: int, kind: str) -> bool:
    table = _table(nc)
    for i, then in _cached(nc, ("ifs",), lambda: _if_statements(nc)):
        if i >= u:
            break
        spend(4)  # each earlier `if` is looked at again for every use, so charge it
        key = ("pred", i, p, kind)
        if key not in table:
            table[key] = _pred(nc[i + 1 : then], p, kind)
        if not table[key]:
            if kind == "type" and u > then and _plain_chain_guards(nc, p, u, i, then):
                return True
            continue
        if u < then:
            return True  # the use is inside the guard condition itself
        end = _cached(nc, ("end", i), lambda: match_block_end(nc, i))
        if u < end:
            if kind == "type" and _plain_cond(nc, i, then, p) == "==" and _outside_positive_part(nc, p, u, i, then, end):
                continue  # `else` / unrelated `elseif` of `if typeof(x) == "T"`: x was not checked there
            return True  # wrapped by the guard, or on its failure path
        if _cached(nc, ("rejects", i, p, kind), lambda: _rejects(nc[i + 1 : then], p, kind) and (
            _has_exit(nc, then + 1, end) or _assigns(nc, then + 1, end, p)
        )):
            return True
        if kind == "type" and _plain_chain_guards(nc, p, u, i, then):
            return True
    return False


# --- exact if-chain shapes ------------------------------------------------------------
# These two rules change the general answer above only for chains whose conditions are
# each a single plain check of p, so a guess about anything more complex never applies.


def _plain(cond: list[Token], p: str) -> str | None:
    """'==' or '~=' for exactly `typeof(p) == "T"` / `"T" ~= typeof(p)`; 'nil' for `not p` / `p == nil`."""
    vals = [(t.kind, t.value) for t in cond]
    call = [("name", "typeof"), ("op", "("), ("name", p), ("op", ")")]
    call_type = [("name", "type"), ("op", "("), ("name", p), ("op", ")")]
    if len(cond) == 6 and vals[:4] in (call, call_type) and vals[4][1] in ("==", "~=") and cond[5].kind == "string":
        return vals[4][1]
    if len(cond) == 6 and cond[0].kind == "string" and vals[1][1] in ("==", "~=") and vals[2:] in (call, call_type):
        return vals[1][1]
    if vals == [("keyword", "not"), ("name", p)] or vals in (
        [("name", p), ("op", "=="), ("keyword", "nil")], [("keyword", "nil"), ("op", "=="), ("name", p)]
    ):
        return "nil"
    return None


def _plain_cond(nc: list[Token], i: int, then: int, p: str) -> str | None:
    """_plain for the condition of the `if` at nc[i]. Every plain check has at most 6 tokens, so
    a longer condition is answered without copying it for every use of p."""
    return _plain(nc[i + 1 : then], p) if then - i <= 7 else None


_parts_cache: list[tuple[list[Token], dict]] = []  # (token list, facts about it), newest first


def _table(nc: list[Token]) -> dict:
    """Facts about one token list. A few recent lists are kept, so a rule that looks at a
    helper's body in the middle of a handler does not throw the handler's facts away."""
    for n, (seen, table) in enumerate(_parts_cache):
        if seen is nc:
            if n:
                _parts_cache.insert(0, _parts_cache.pop(n))
            return table
    table = {}
    _parts_cache.insert(0, (nc, table))
    del _parts_cache[4:]
    return table


def _parts(nc: list[Token], i: int, then: int, end: int) -> list[tuple[int, int, int, int]] | None:
    """Cached _split_parts: a handler checks many uses against the same `if`."""
    table = _table(nc)
    if i not in table:
        table[i] = _split_parts(nc, i, then, end)
    return table[i]


def _split_parts(nc: list[Token], i: int, then: int, end: int) -> list[tuple[int, int, int, int]] | None:
    """(cond start, cond end, body start, body end) for each part of the `if` at nc[i].

    An `else` part has cond start == cond end. None when an if-expression makes it unclear.
    """
    out: list[tuple[int, int, int, int]] = []
    c0, c1, b0 = i + 1, then, then + 1
    depth = 0
    j = then + 1
    spend(max(0, end - then))
    while j < end:
        tok = nc[j]
        if tok.kind == "keyword":
            if tok.value in _OPENERS and (tok.value != "if" or stmt_if(nc, j)):
                depth += 1
            elif tok.value in ("end", "until"):
                depth -= 1
            elif depth == 0 and tok.value == "if":
                return None  # an if-expression at this level: leave the general answer
            elif depth == 0 and tok.value in ("else", "elseif"):
                out.append((c0, c1, b0, j))
                if tok.value == "else":
                    c0 = c1 = b0 = j + 1
                else:
                    k = next((x for x in range(j + 1, end) if nc[x].kind == "keyword" and nc[x].value == "then"), None)
                    if k is None:
                        return None
                    c0, c1, b0 = j + 1, k, k + 1
                    j = k
        j += 1
    out.append((c0, c1, b0, end))
    return out


_OPERATOR_KW = frozenset({"and", "or", "not", "in", "return"})


def _statement_here(nc: list[Token], x: int) -> bool:
    """nc[x] starts a statement: a new line or `;`/block keyword before it, and no operator."""
    prev = at(nc, x - 1)
    if prev is not None and prev.kind == "op" and prev.value not in (")", "]", "}", ";"):
        return False  # `strict and\n error(...)`, `x =\n error(...)`, `f(\n error(...))`
    if prev is not None and prev.kind == "keyword" and prev.value in _OPERATOR_KW:
        return False
    return stmt_start(nc, x)


def _ends_with_exit(nc: list[Token], b0: int, b1: int) -> bool:
    """The part's last top-level statement is `return ...` or `error(...)` (cached per part)."""
    table = _table(nc)
    key = ("exit", b0, b1)
    if key in table:
        return table[key]
    spend(max(0, b1 - b0))
    depth = 0
    last_exit = False
    for x in range(b0, b1):
        tok = nc[x]
        if tok.kind == "keyword" and (tok.value in _OPENERS and (tok.value != "if" or stmt_if(nc, x))):
            if depth == 0:
                last_exit = False
            depth += 1
        elif tok.kind == "keyword" and tok.value in ("end", "until"):
            depth -= 1
        elif depth == 0 and _statement_here(nc, x):
            last_exit = (tok.kind == "keyword" and tok.value == "return") or (
                tok.value == "error" and is_op(at(nc, x + 1), "(")
            )
    table[key] = last_exit
    return last_exit


def _cover_limit(nc: list[Token], p: str, i: int, end: int) -> int:
    """How far past the `if` (closing at nc[end]) a chain's check of p can hold.

    It stops where an enclosing block or branch closes (the `if` sat in a loop, function
    or branch that later code is outside of). A chain whose value p is assigned anywhere
    from the `if` on never holds (-1): tracking where a new value counts (loops, callbacks,
    several statements on a line) is left to the earlier answer.
    """
    spend(len(nc) - i)
    if _assigned_after(nc, p, i):
        return -1
    depth = 0
    values = 0  # `if` expressions still waiting for their `else`, which every one of them has
    for x in range(end + 1, len(nc)):
        tok = nc[x]
        if tok.kind == "keyword":
            if tok.value in _OPENERS and (tok.value != "if" or stmt_if(nc, x)):
                depth += 1
            elif tok.value in ("end", "until"):
                depth -= 1
                if depth < 0:
                    return x
            elif depth == 0 and tok.value == "if":
                values += 1
            elif depth == 0 and tok.value in ("else", "elseif"):
                if not values:
                    return x
                values -= tok.value == "else"
    return len(nc)


_ASSIGN_OPS = ("=", "+=", "-=", "*=", "/=", "..=", "%=", "^=", "//=")


def _assigned_after(nc: list[Token], p: str, i: int) -> bool:
    """Loosely: p appears left of an assignment token on the same line, anywhere from nc[i] on.

    Reads backwards once, so a long line costs one pass rather than one per use of p.
    """
    assigned_line = None
    for x in range(len(nc) - 1, i - 1, -1):
        tok = nc[x]
        if is_op(tok, *_ASSIGN_OPS):
            assigned_line = tok.line
        elif (tok.line == assigned_line and tok.value == p and tok.kind == "name"
              and not is_op(at(nc, x - 1), ".", ":")):
            return True
    return False


def _plain_chain_guards(nc: list[Token], p: str, u: int, i: int, then: int) -> bool:
    """Code after the `if` is reached only with p checked, judged from plain checks alone.

    `if not p then return elseif typeof(p) ~= "T" then return end`, and
    `if typeof(p) == "T" then ... else return end`. The use must sit in the same block
    as the `if` (or deeper), and p must not be assigned again in between.
    """
    if _plain_cond(nc, i, then, p) is None:
        return False  # cheap: the first condition must already be a plain check of p
    table = _table(nc)
    key = ("chain", i, p)
    if key not in table:
        table[key] = _chain_limit(nc, p, i, then)
    end, limit = table[key]
    return end < u < limit


def _chain_limit(nc: list[Token], p: str, i: int, then: int) -> tuple[int, int]:
    """(end of the `if`, index the chain's check holds until); a limit of -1 means it never does."""
    end = match_block_end(nc, i)
    parts = _parts(nc, i, then, end)
    if parts is None:
        return end, -1
    forms = [_plain(nc[c0:c1], p) if c0 < c1 else "else" for c0, c1, _, _ in parts]
    if None in forms:
        return end, -1
    if "else" not in forms and all(f in ("~=", "nil") for f in forms) and "~=" in forms:
        ok = all(_ends_with_exit(nc, b0, b1) for _, _, b0, b1 in parts)
    elif forms == ["==", "else"]:
        ok = _ends_with_exit(nc, parts[1][2], parts[1][3])
    else:
        ok = False
    return end, (_cover_limit(nc, p, i, end) if ok else -1)


def _typeof_calls(nc: list[Token], p: str) -> list[int]:
    table = _table(nc)
    key = ("typeof", p)
    if key not in table:
        spend(len(nc))
        table[key] = [
            x for x in range(len(nc))
            if nc[x].value in ("typeof", "type") and nc[x].kind == "name" and is_op(at(nc, x + 1), "(")
            and at(nc, x + 2) is not None and nc[x + 2].value == p and is_op(at(nc, x + 3), ")")
        ]
    return table[key]


def _outside_positive_part(nc: list[Token], p: str, u: int, i: int, then: int, end: int) -> bool:
    """u is in the `else`, or in an `elseif` whose condition doesn't name p, of `if typeof(p) == "T"`."""
    parts = _parts(nc, i, then, end)
    if parts is None or len(parts) < 2 or not parts[1][0] <= u < end:
        return False  # u is in the `then` part (or the conditions): nothing to change
    spend(len(parts))
    for n, (c0, c1, b0, b1) in enumerate(parts):
        if b0 <= u < b1 and n > 0:
            if c0 == c1:
                if len(parts) != 2:
                    return False  # the else after other elseifs: leave it
            elif any(
                nc[x].value == p and nc[x].kind == "name"
                for e0, e1, _, _ in parts[1 : n + 1] for x in range(e0, e1)
            ):
                return False
            if any(not i < x < then and x < u for x in _typeof_calls(nc, p)):
                return False  # p's type also read elsewhere (`local kind = typeof(p)`): keep the earlier answer
            return not _only_logged(nc, u)  # only logged: keep the earlier answer
    return False


def _only_logged(nc: list[Token], u: int) -> bool:
    """u sits in the arguments of a plain `print(...)`, `warn(...)` or `error(...)` call."""
    for k in enclosing_parens(nc, u):
        name = at(nc, k - 1)
        if (
            name is not None and name.kind == "name" and name.value in ("print", "warn", "error")
            and not is_op(at(nc, k - 2), ".", ":")
        ):
            return True
    return False


def _reassign_guard(nc: list[Token], p: str, u: int, kind: str) -> bool:
    funcs = (
        _BOUND_FUNCS
        if kind == "bound"
        else _CONVERT_FUNCS if kind == "type" else frozenset()
    )

    def build() -> list[int]:
        spend(len(nc))
        kept = []
        for k in range(len(nc)):
            if nc[k].value == p and is_op(at(nc, k + 1), "=") and stmt_start(nc, k):
                end = _rhs_end(nc, k + 2)
                if any(nc[j].value in funcs for j in range(k + 2, end)):
                    kept.append(k)
        return kept

    for k in _cached(nc, ("reassign", p, kind), build):
        spend()
        if k >= u:
            break
        return True
    return False


_VALUE_ENDS = frozenset({")", "]", "}", "...", "nil", "true", "false"})
_STATEMENT_KW = frozenset({"local", "if", "for", "while", "repeat", "return", "do", "end", "break",
                           "continue", "else", "elseif", "until", "then"})


def _rhs_end(nc: list[Token], a: int) -> int:
    """Index just past the expression that starts at nc[a], within its line: it ends at `;`, at a
    statement keyword, or where a name follows a finished value with no operator between, as in
    `p = p + 1 wallet.balance = p`."""
    line = nc[a - 1].line if a > 0 else 0
    depth = 0
    if_expr = False  # `p = if c then tostring(p) else ""`: its then/else belong to the value
    j = a
    while j < len(nc) and nc[j].line == line:
        spend()
        tok, prev = nc[j], nc[j - 1]
        prev_ends = j > a and (prev.kind in ("name", "number", "string") or is_op(prev, *_VALUE_ENDS))
        if tok.kind == "keyword" and tok.value == "if" and not prev_ends:
            if_expr = True
        elif if_expr and tok.kind == "keyword" and tok.value in ("then", "else", "elseif"):
            pass
        elif is_op(tok, "(", "[", "{"):
            depth += 1
        elif is_op(tok, ")", "]", "}"):
            depth -= 1
            if depth < 0:
                break
        elif depth == 0 and j > a:
            if is_op(tok, ";", ",") or (tok.kind == "keyword" and tok.value in _STATEMENT_KW):
                break
            if tok.kind == "name" and prev_ends:
                break
        j += 1
    return j


def inline_bound(nc: list[Token], u: int) -> bool:
    """True when token u sits inside `math.clamp(...)`, `math.min(...)` or `math.max(...)`."""
    for k in enclosing_parens(nc, u):
        if callee(nc, k) in ("math.clamp", "math.min", "math.max"):
            return True
    return False


def check(nc: list[Token], p: str, u: int, kind: str) -> bool:
    """Guard check on a comment-free token list. Facts about nc are worked out once, so
    checking every use of p costs about one pass over the handler, not one per use."""
    spend()
    return (
        _helper_guard(nc, p, u)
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
                close = _close_square(nc, i + 1)
                if close is None or is_op(at(nc, close + 1), *_ASSIGN_OPS) or _in_target_list(nc, close + 1):
                    ok = False
                    break
            elif is_op(at(nc, i + 1), ".") and at(nc, i + 2) is not None and nc[i + 2].kind == "name":
                if is_op(at(nc, i + 3), *_ASSIGN_OPS) or _in_target_list(nc, i + 3):
                    ok = False
                    break
            else:
                ok = False  # passed on, reassigned, a method call or a shadowing name
                break
            reads += 1
        if ok and reads:
            fixed.add(name)
    return frozenset(fixed)


def _in_target_list(nc: list[Token], k: int) -> bool:
    """nc[k] is a comma and the targets after it lead to `=`: `T[k], n = v, 1` writes to T.

    A list too long to follow within 64 tokens counts as a write.
    """
    limit = k + 64
    while is_op(at(nc, k), ","):
        k += 1
        depth = 0
        while k < len(nc):
            if k > limit:
                return True
            spend()
            tok = nc[k]
            if is_op(tok, "(", "[", "{"):
                depth += 1
            elif is_op(tok, ")", "]", "}"):
                if depth == 0:
                    return False
                depth -= 1
            elif depth == 0 and is_op(tok, ",", "="):
                break
            elif depth == 0 and not (tok.kind == "name" or is_op(tok, ".", ":", "<", ">", "<<", ">>")
                                     or (tok.kind == "string" and not is_op(at(nc, k - 1), ","))):
                return False
            k += 1
    return is_op(at(nc, k), "=")


def _close_square(nc: list[Token], k: int) -> int | None:
    depth = 0
    for j in range(k, len(nc)):
        spend()
        if is_op(nc[j], "(", "[", "{"):
            depth += 1
        elif is_op(nc[j], ")", "]", "}"):
            depth -= 1
            if depth == 0:
                return j if is_op(nc[j], "]") else None
    return None


def lookup_guarded(nc: list[Token], p: str, u: int, fixed: frozenset[str]) -> bool:
    """`local item = T[p]` followed directly by `if not item then ... return end` in the same
    block, with T a fixed table, covers later uses of p in that block: p is one of T's string keys."""
    if not fixed:
        return False
    table = _table(nc)
    key = ("lookup", p)
    if key not in table:
        table[key] = _lookup_spans(nc, p, fixed)
    return any(start < u < stop for start, stop in table[key])


def _lookup_spans(nc: list[Token], p: str, fixed: frozenset[str]) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    spend(len(nc))
    for i, tok in enumerate(nc):
        if not (is_op(tok, "local") and at(nc, i + 1) is not None and nc[i + 1].kind == "name"
                and is_op(at(nc, i + 2), "=") and at(nc, i + 3) is not None and nc[i + 3].value in fixed
                and nc[i + 3].kind == "name" and is_op(at(nc, i + 4), "[") and at(nc, i + 5) is not None
                and nc[i + 5].kind == "name" and nc[i + 5].value == p and is_op(at(nc, i + 6), "]")
                and stmt_start(nc, i)):
            continue
        item = nc[i + 1].value
        f = i + 7
        if not (at(nc, f) is not None and nc[f].kind == "keyword" and nc[f].value == "if" and stmt_start(nc, f)):
            continue  # the check must be the next statement
        cond = nc[f + 1 : f + 4]
        then = f + 3
        if not (len(cond) == 3 and is_op(cond[0], "not") and cond[1].value == item and cond[1].kind == "name"
                and is_op(cond[2], "then")):
            left, right = at(nc, f + 1), at(nc, f + 3)
            if not (is_op(at(nc, f + 2), "==") and is_op(at(nc, f + 4), "then") and left is not None and right is not None
                    and ((left.kind == "name" and left.value == item and _is_nil(right))
                         or (_is_nil(left) and right.kind == "name" and right.value == item))):
                continue
            then = f + 4
        end = match_block_end(nc, f)
        parts = _parts(nc, f, then, end)
        if not parts or len(parts) != 1 or not _ends_with_exit(nc, parts[0][2], parts[0][3]):
            continue
        stop = _cover_limit(nc, p, f, end)
        if stop > end:
            spans.append((end, stop))
    return spans

