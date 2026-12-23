"""Detection rules RG001-RG007 for server-side remote handlers."""
from __future__ import annotations

import re
from functools import lru_cache
from dataclasses import dataclass

from remoteguard.flow import cached, places
from remoteguard.guards import check, fixed_tables_for_file, inline_bound
from remoteguard.proofs import INSTANCE_TESTS, is_set, number_limit
from remoteguard.handlers import PLAYER_NAMES, PLAYER_WORDS, Handler, _parse_function, match_block_end, names_a_player, spend
from remoteguard.inline import inline_checked
from remoteguard.tokenizer import Token, tokenize
from remoteguard.tokutil import at, callee, close_square, enclosing_parens, is_op, last_segment, stmt_start, strip, uses

RULES: dict[str, tuple[str, str]] = {
    "RG001": ("high", "Client argument used before a type check"),
    "RG002": ("high", "Client number reaches a sensitive sink without a bound check"),
    "RG003": ("high", "Client instance used without an ownership or class check"),
    "RG004": ("critical", "Client data reaches a code execution or lookup sink"),
    "RG005": ("medium", "No rate limit or cooldown"),
    "RG006": ("medium", "Server calls InvokeClient"),
    "RG007": ("low", "Client-controlled player parameter"),
}

_BENIGN_CALLS = frozenset({"print", "warn", "tostring", "tonumber", "type", "typeof", "FindFirstChild",
                           "WaitForChild", "FindFirstChildOfClass", "FireClient", "FireAllClients",
                           "select", "error"})
_BENIGN_PREFIXES = ("math.", "string.")
_INSTANCE_MEMBERS = frozenset({
    "Parent", "Character", "Humanoid", "Position", "CFrame", "Size", "Anchored", "CanCollide",
    "Transparency", "Material", "Color", "Health", "MaxHealth", "Backpack", "PrimaryPart", "Handle",
    "ClassName", "Destroy", "Clone", "FindFirstChild", "FindFirstChildOfClass", "WaitForChild",
    "GetChildren", "GetDescendants", "SetAttribute", "ClearAllChildren", "TakeDamage",
    "MoveTo", "PivotTo", "GetPivot", "Equip", "Unequip", "Activate"})
_INSTANCE_READS = frozenset({"GetAttribute", "GetAttributes", "HasTag", "GetTags"})
_SINK_METHODS = frozenset({"TakeDamage", "SetAsync", "UpdateAsync", "IncrementAsync"})
_SINK_FIELDS = frozenset({"Health", "Value", "MaxHealth", "WalkSpeed", "JumpPower"})
_MONEY_SUBSTR = ("cash", "coin", "gold", "money", "currency", "points", "balance")
_MONEY_WORDS = ("xp", "gem")
_ARITH = frozenset({"+", "-", "*", "/", "//", "%", "^"})
_TESTS = ("==", "~=", "<", ">", "<=", ">=")
# Calls that use their argument as it is, so nothing is left to check further down.
_ACTING_METHODS = _SINK_METHODS | {
    "AddItem", "AddTag", "ApplyDescription", "ApplyImpulse", "AwardBadge", "Blockcast", "ChangeState", "Fire", "GetAsync",
    "GetPartBoundsInBox", "GetPartBoundsInRadius", "GetPartsInPart", "GetPlayerByUserId", "Invoke", "JSONDecode", "Kick",
    "LoadAnimation", "LoadAsset", "MoveTo", "PivotTo", "PostAsync", "PromptBundlePurchase", "PromptGamePassPurchase",
    "PromptProductPurchase", "PromptPurchase", "PublishAsync", "Raycast", "RemoveAsync", "RequestAsync", "ReserveServer",
    "SetAttribute", "SetNetworkOwner", "SetPrimaryPartCFrame", "Spherecast", "Teleport", "TeleportAsync"}
_BUILTIN_CALLS = frozenset({"assert", "error", "game:GetService", "getmetatable", "ipairs", "next", "pairs", "pcall", "rawequal", "rawget",
                            "rawlen", "rawset", "setmetatable", "unpack", "xpcall"})
_BUILTIN_PREFIXES = ("bit32.", "buffer.", "coroutine.", "debug.", "os.", "table.", "task.", "utf8.", "BrickColor.",
                     "CFrame.", "Color3.", "Enum.", "Instance.", "Ray.", "TweenInfo.", "UDim.", "UDim2.", "Vector2.", "Vector3.")
_EXEC_CALLS = frozenset({"loadstring", "require", "getfenv", "setfenv", "Instance.new"})
_LOOKUP_ROOTS = frozenset({"game", "workspace", "ServerStorage", "ReplicatedStorage"})
_RATE_SUBSTR = ("cooldown", "debounce", "lastfired", "lastused", "ratelimit", "throttle")
_RATE_CALLS = frozenset({"tick", "time"})


@dataclass(frozen=True)
class Finding:
    rule: str
    severity: str
    path: str
    line: int
    remote: str
    message: str
    hint: str
    snippet: str


# name -> its definitions, each (params, body tokens without comments, defined with a colon)
_Funcs = dict


@lru_cache(maxsize=16)
def _file_functions(text: str) -> dict:
    return functions_for_file(tokenize(text))


_MAX_SAME_NAME = 8
_MAX_TYPE = 64  # tokens of a type annotation read to find the name it belongs to


def functions_for_file(tokens: list[Token]) -> dict:
    """Index same-file helpers from the already tokenized source.

    `Ops.put` is found in `local Ops = { put = function` too, and a method `Shop:buy` also as `self.buy`.
    """
    spend(len(tokens))
    nc = [t for t in tokens if t.kind != "comment"]
    funcs: dict = {}
    tables: list[str] = []  # the name of every table constructor around the token, "" when it has none
    for i, tok in enumerate(nc):
        if is_op(tok, "{"):
            tables.append(_assigned_name(nc, i, tables))
        elif is_op(tok, "}") and tables:
            tables.pop()
        if not (tok.kind == "keyword" and tok.value == "function"):
            continue
        j, name, colon = i + 1, "", False
        while j < len(nc) and (nc[j].kind == "name" or is_op(nc[j], ".", ":")):
            spend(len(name) + len(nc[j].value))
            colon = colon or nc[j].value == ":"
            name += nc[j].value.replace(":", ".")
            j += 1
        name = name or _assigned_name(nc, i, tables)
        if not name:
            continue
        parsed = _parse_function(nc, i)
        if parsed is None:
            helper: tuple = ((), (), colon)
        else:
            params, header_end = parsed
            end = match_block_end(nc, i)
            spend(max(0, end - header_end))
            helper = (tuple(params), nc[header_end + 1 : end], colon)
        _add_function(funcs, name, helper)
        if colon or helper[0][:1] == ("self",):
            _add_function(funcs, f"self.{last_segment(name)}", helper)
    return funcs


def _assigned_name(nc: list[Token], i: int, tables: list[str]) -> str:
    """The name that gets the value starting at nc[i]: `Ops.put` for `Ops.put = `, `put` for `local put: Put = `."""
    if not is_op(at(nc, i - 1), "="):
        return ""
    name, j = "", i - 2
    while j >= 0 and (nc[j].kind == "name" or is_op(nc[j], ".")):
        spend(len(name) + len(nc[j].value))
        name = nc[j].value + name
        j -= 1
    if is_op(at(nc, j), ":", "?", "}", ">", ")"):  # `local Ops: { [string]: Op } = {`
        stop = max(j - _MAX_TYPE, 0)
        while j > stop and not is_op(nc[j], "=", "local"):
            spend()
            j -= 1
        if is_op(at(nc, j), "local") and is_op(at(nc, j + 2), ":"):
            return nc[j + 1].value
    if tables and is_op(at(nc, j), "{", ",", ";"):  # a key: it belongs to the table around it
        return f"{tables[-1]}.{name}" if tables[-1] and name else ""
    return "" if is_op(at(nc, j), ",") else name  # `local a, b = ` gives the first value to `a`


def _add_function(funcs: dict, name: str, helper: tuple) -> None:
    """Keep each different definition once. With too many of one name, none of them can be trusted."""
    known = funcs.setdefault(name, [])
    if len(known) > _MAX_SAME_NAME:
        return
    params, body, colon = helper
    for seen_params, seen_body, seen_colon in known:
        spend(len(body))
        if (seen_params, seen_colon, len(seen_body)) == (params, colon, len(body)) and all(
            a.value == b.value for a, b in zip(seen_body, body)
        ):
            return
    known.append(helper if len(known) < _MAX_SAME_NAME else ((), (), colon))


def _others(params: tuple[str, ...], p: str) -> tuple[str, ...]:
    return tuple(x for x in params if x != p and x != "self" and x.lower() not in PLAYER_NAMES)


class _Ctx:
    def __init__(self, handler: Handler, source_lines: list[str], local_functions: dict | None,
                 tag_services: frozenset[str] | None = None, fixed_tables: frozenset[str] | None = None) -> None:
        self.h = handler
        self.nc = strip(handler.body)
        self.lines = source_lines
        self.locals = _file_functions("\n".join(source_lines)) if local_functions is None else local_functions
        self.findings: list[Finding] = []
        self.tag_services = tag_services
        self.fixed_tables = fixed_tables
        self.verdicts: dict[tuple, tuple[int, str]] = {}  # (helpers entered, helper, parameter) -> verdict

    def others(self, p: str) -> tuple[str, ...]:
        """The other values the client sends to this handler."""
        return _others(self.h.params[1:], p)

    def add(self, rule: str, line: int, message: str, hint: str, severity: str | None = None) -> None:
        text = self.lines[line - 1].strip() if 0 < line <= len(self.lines) else ""
        self.findings.append(Finding(rule, severity or RULES[rule][0], self.h.path, line,
                                     self.h.remote, message, hint, text))


# --- shared use classification -------------------------------------------------------

def _call_of(nc: list[Token], u: int) -> str | None:
    """Callee name when nc[u] is a direct argument of a call, else None."""
    if not (is_op(at(nc, u - 1), "(", ",") and is_op(at(nc, u + 1), ")", ",")):
        return None
    for k in enclosing_parens(nc, u):
        return callee(nc, k) if k > 0 and (nc[k - 1].kind == "name") else None
    return None


def _benign(nc: list[Token], u: int) -> bool:
    prev, nxt = at(nc, u - 1), at(nc, u + 1)
    if (is_op(prev, "[") and is_op(nxt, "]")) or (is_op(prev, "{") and is_op(nxt, "}")):
        return True  # table lookup key, or packing varargs
    if is_op(prev, "not") or is_op(nxt, "==", "~=") or is_op(prev, "==", "~="):
        return True
    if is_op(prev, "if", "elseif", "while") and is_op(nxt, "then", "do", "and", "or"):
        return True  # `if block then` only tests the value; `ready and amount or 1` passes it on
    if is_op(prev, "(", "=", "and", "or", "return") and is_op(nxt, "and"):
        return True  # `(id and T[id])` goes on with the next part, or with nil
    if is_op(prev, "and", "or") and is_op(nxt, "then"):
        return True  # the last operand of an `if`/`elseif` condition is only tested too
    if number_limit(nc, u) or (is_op(nxt, ":") and at(nc, u + 2) is not None and nc[u + 2].value in INSTANCE_TESTS):
        return True  # `id < 1`, `id:IsA("Tool")`: a test, and an error for a value of the wrong type
    name = _call_of(nc, u)
    if name == "assert" and is_op(prev, "(") and stmt_start(nc, u - 2):
        return True  # `assert(id, "missing")` on its own only tests the value
    if name == "table.find" and is_op(prev, ","):
        return True  # what is searched for, not the table that is searched
    return _field_tested(nc, u) or _logged(nc, u) or (
        bool(name) and (last_segment(name) in _BENIGN_CALLS or name.startswith(_BENIGN_PREFIXES)))


def _field_tested(nc: list[Token], u: int) -> bool:
    """A field of nc[u] is only tested: `if data.kind == "x"`, `if dir.Magnitude > 0`, `if data.ready then`."""
    end = u + 1
    while is_op(at(nc, end), ".", "["):
        if is_op(nc[end], "."):
            end += 2
            continue
        close = close_square(nc, end)
        if close is None or any(_is_call(nc, k) for k in range(end + 2, close)):
            return False
        end = close + 1
    before, after = at(nc, u - 1), at(nc, end)
    if end == u + 1 or is_op(before, "#") or is_op(after, ":") or _is_call(nc, end):
        return False
    if is_op(after, *_TESTS):
        return before is None or not is_op(before, *_ARITH, "..")
    if is_op(before, *_TESTS):
        return not is_op(after, *_ARITH, "..")
    if is_op(after, "do") and is_op(before, "and", "or"):
        return _in_while(nc, u)
    return is_op(before, "not") or (is_op(after, "then", "do") and is_op(before, "if", "elseif", "while", "and", "or")) or (
        is_op(after, "and", "or") and is_op(before, "if", "elseif", "while"))


def _in_while(nc: list[Token], u: int) -> bool:
    """nc[u] is in the condition of a `while`, not in the header of a `for`, where it says how often the loop runs."""
    depth = 0
    for k in range(u - 1, -1, -1):
        spend()
        depth += is_op(nc[k], ")", "]", "}") - is_op(nc[k], "(", "[", "{")
        if not depth and is_op(nc[k], "while", "for"):
            return nc[k].value == "while"
    return False


def _is_call(nc: list[Token], k: int) -> bool:
    """What a call is given starts at nc[k]: `f(x)`, `f{ x }` or `f"x"`."""
    tok = at(nc, k)
    return tok is not None and (tok.kind == "string" or is_op(tok, "(", "{")) and (
        nc[k - 1].kind == "name" or is_op(nc[k - 1], ")", "]"))


def _brackets(nc: list[Token]) -> list[int]:
    """For each token, the innermost bracket of any kind that is open there, -1 for none."""
    spend(len(nc))
    found, opened = [], [-1]
    for k, tok in enumerate(nc):
        if is_op(tok, ")", "]", "}") and len(opened) > 1:
            opened.pop()
        found.append(opened[-1])
        if is_op(tok, "(", "[", "{"):
            opened.append(k)
    return found


def _sent_back(ctx: _Ctx, nc: list[Token], u: int) -> bool:
    """nc[u] only goes back to its sender, in a table: `remote:FireClient(player, { id = id })`."""
    if nc is not ctx.nc or not ctx.h.params or not is_op(at(nc, u - 1), "{", ",", ";", "=") or not is_op(
            at(nc, u + 1), "}", ",", ";"):
        return False
    around = cached(nc, ("brackets",), lambda: _brackets(nc))
    k = around[u]
    while k > 0 and is_op(nc[k], "{") and is_op(nc[k - 1], "{", ",", ";", "=", "and", "or", "then", "else"):
        spend()
        k = around[k]
    sender = ctx.h.params[0]
    return (k > 0 and is_op(nc[k], "(") and callee(nc, k).endswith(":FireClient") and nc[k + 1].value == sender
            and is_op(at(nc, k + 2), ",") and not any(is_set(nc, x) for x in places(nc, sender)))


def _logged(nc: list[Token], u: int) -> bool:
    """nc[u] is only put in the text of a plain `warn(...)` or `error(...)`: `error("bad " .. id)`."""
    if not (is_op(at(nc, u - 1), "..", "or") or is_op(at(nc, u + 1), "..", "or")):
        return False
    for k in enclosing_parens(nc, u):
        name = callee(nc, k)
        if name:
            return name in ("warn", "error")
    return False


# --- RG003 / RG001 -------------------------------------------------------------------

_TAG_SERVICE = "CollectionService"


def _is_tag_service_expr(nc: list[Token], i: int) -> int | None:
    """Index after `game:GetService("CollectionService")` or `game.CollectionService` starting at nc[i]."""
    if not (at(nc, i) is not None and nc[i].kind == "name" and nc[i].value == "game") or is_op(at(nc, i - 1), ".", ":"):
        return None  # `Knit.GetService(...)` or `self.game` is something else
    if is_op(at(nc, i + 1), ".") and at(nc, i + 2) is not None and nc[i + 2].value == _TAG_SERVICE:
        return i + 3
    name = at(nc, i + 4)
    if (is_op(at(nc, i + 1), ":") and at(nc, i + 2) is not None and nc[i + 2].value == "GetService"
            and is_op(at(nc, i + 3), "(") and name is not None and name.kind == "string"
            and name.value[1:-1] == _TAG_SERVICE and is_op(at(nc, i + 5), ")")):
        return i + 6
    return None


def tag_services_for_file(tokens: list[Token]) -> frozenset[str]:
    """`CollectionService` plus every local the file assigns the service itself to."""
    spend(len(tokens))
    nc = [t for t in tokens if t.kind != "comment"]
    names = {_TAG_SERVICE}
    for i, tok in enumerate(nc):
        if not is_op(tok, "=") or i < 2 or nc[i - 1].kind != "name":
            continue
        end = _is_tag_service_expr(nc, i + 1)
        after = at(nc, end) if end is not None else None
        if end is None or (after is not None and after.kind == "op" and after.value not in ("::", ";", ",", "@")) or is_op(after, "and", "or"):
            continue  # something is chained or combined after the service, so the local may not be the service
        j = i - 1
        if is_op(at(nc, j - 1), ":"):
            j -= 2  # `local Tags: CollectionService = ...`
        if j >= 1 and nc[j].kind == "name" and is_op(nc[j - 1], "local"):
            names.add(nc[j].value)
    return frozenset(names)


def _fixed_tables(ctx: _Ctx) -> frozenset[str]:
    if ctx.fixed_tables is None:
        ctx.fixed_tables = fixed_tables_for_file(tokenize("\n".join(ctx.lines)))
    return ctx.fixed_tables


def _tag_service_names(ctx: _Ctx) -> frozenset[str]:
    if ctx.tag_services is None:
        ctx.tag_services = tag_services_for_file(tokenize("\n".join(ctx.lines)))
    return ctx.tag_services


def _service_tag_read(ctx: _Ctx, u: int) -> str | None:
    """Method name when nc[u] is the object in `CollectionService:HasTag(obj, ...)` or `:GetTags(obj)`.

    The receiver must be the service, because `part:HasTag(tag)` takes a tag name there instead.
    """
    nc = ctx.nc
    if not (is_op(at(nc, u - 1), "(") and is_op(at(nc, u + 1), ",", ")", "::")):
        return None  # only the whole first argument, with or without a cast
    method = at(nc, u - 2)
    if method is None or method.kind != "name" or method.value not in ("HasTag", "GetTags") or not is_op(at(nc, u - 3), ":"):
        return None
    receiver = at(nc, u - 4)
    if receiver is None:
        return None
    if receiver.kind == "name" and not is_op(at(nc, u - 5), ".", ":"):
        return method.value if receiver.value in _tag_service_names(ctx) else None
    # `game.CollectionService:HasTag(obj)` or `game:GetService("CollectionService"):HasTag(obj)`
    inline = _is_tag_service_expr(nc, u - 6) == u - 3 or _is_tag_service_expr(nc, u - 9) == u - 3
    return method.value if inline else None


def _rg003(ctx: _Ctx, p: str) -> bool:
    nc = ctx.nc
    weak: tuple[int, str] | None = None  # first medium finding, kept in case no high one follows
    for u in uses(nc, p):
        nxt = at(nc, u + 2)
        member = is_op(at(nc, u + 1), ".", ":") and nxt is not None and nxt.value in _INSTANCE_MEMBERS
        read = nxt.value if is_op(at(nc, u + 1), ":") and nxt is not None and nxt.value in _INSTANCE_READS else None
        read = read or _service_tag_read(ctx, u)
        parent = _new_instance_parent(nc, u)
        if not (member or read or parent) or (weak and not member) or check(nc, p, u, "instance", ctx.others(p)):
            continue
        if member:
            ctx.add("RG003", nc[u].line, f"Client-supplied '{p}' is used as an Instance without an ownership or class check.",
                    f"Check {p}:IsA(...) and {p}:IsDescendantOf(...) before using it.")
            return True
        if weak is None:
            weak = (u, read or "")
    if weak is None:
        return False
    u, read = weak
    if read:
        ctx.add("RG003", nc[u].line, f"Client-supplied '{p}' is read with {read}() without an ownership or class check, so the client chooses which object's data the server trusts.",
                f"Check {p}:IsA(...) and {p}:IsDescendantOf(...) before trusting what it reports.", "medium")
    else:
        ctx.add("RG003", nc[u].line, f"Client-supplied '{p}' is the parent of a new Instance without an ownership or class check, so the client chooses where it goes.",
                f"Check {p}:IsA(...) and {p}:IsDescendantOf(...) before parenting to it.", "medium")
    return False  # a medium warning must not hide RG001 for the same value


_TYPE_JOINS = (".", "?", "|", "&", "->", "...", "nil", "true", "false")


_TYPE_ENDS = ("?", ")", "]", "}", ">", "nil", "true", "false")


def _cast_end(nc: list[Token], i: int) -> int:
    """Index of the last token of the type in the cast whose `::` is at nc[i]."""
    stack: list[tuple[str, int]] = []  # open brackets and where; "<" is a generic argument list
    j = i + 1
    while j < len(nc):
        spend()
        tok = nc[j]
        prev = nc[j - 1]  # `<` after a finished type or a literal compares; anywhere else it may open generics
        generic = is_op(tok, "<") and not (is_op(prev, *_TYPE_ENDS) or prev.kind in ("string", "number"))
        if is_op(tok, "(", "[", "{") or generic:
            stack.append((tok.value, j))
        elif is_op(tok, ")", "]", "}"):
            unclosed = None
            while stack and stack[-1][0] == "<":
                unclosed = stack.pop()[1]  # a `<` left open was a comparison, as in `typeof(a < b)`
            if not stack:
                # Outside every bracket the comparison ends the type: `x :: number < 10 and a or b`.
                return (unclosed if unclosed is not None else j) - 1
            stack.pop()
        elif is_op(tok, ">") and (not stack or stack[-1][0] == "<"):
            if not stack:
                break
            stack.pop()
        elif not stack and not (tok.kind in ("name", "string") or is_op(tok, *_TYPE_JOINS)):
            break  # `,`, `and`, `or`, a comparison: the type is over
        j += 1
    if stack and stack[0][0] == "<":
        return stack[0][1] - 1  # never closed, so it compared
    return j - 1


def _new_instance_parent(nc: list[Token], u: int) -> bool:
    """nc[u] is the whole second argument of `Instance.new(class, parent)`, allowing
    grouping parentheses and type casts around it, as in `((parent :: Part))`."""
    if not is_op(at(nc, u - 1), ",", "("):
        return False
    lo = hi = u
    tail = False
    while True:
        spend()
        while is_op(at(nc, hi + 1), "::"):
            hi = _cast_end(nc, hi + 1)
        # `p or workspace`: when the client sends an object, it is the parent.
        if not tail and _is_keyword(at(nc, hi + 1), "or"):
            hi, tail = _or_tail_end(nc, hi + 1), True
        # A `(` after `,` or `(` groups; the tokens up to hi are balanced, so a `)` next closes it.
        if is_op(at(nc, lo - 1), "(") and is_op(at(nc, lo - 2), ",", "(") and is_op(at(nc, hi + 1), ")"):
            lo, hi = lo - 1, hi + 1
            continue
        break
    if not (is_op(at(nc, lo - 1), ",") and is_op(at(nc, hi + 1), ")")):
        return False
    k = next(enclosing_parens(nc, lo), None)
    return k is not None and callee(nc, k) == "Instance.new" and _arg_index_in(nc, k, lo) == 1


def _is_keyword(tok: Token | None, value: str) -> bool:
    return tok is not None and tok.kind == "keyword" and tok.value == value


def _or_tail_end(nc: list[Token], k: int) -> int:
    """nc[k] is `or`: the last token of the expression it starts, up to the `,` or `)` that ends it."""
    depth = 0
    x = k + 1
    while x < len(nc):
        spend()
        tok = nc[x]
        if is_op(tok, "(", "[", "{"):
            depth += 1
        elif is_op(tok, ")", "]", "}"):
            if depth == 0:
                break
            depth -= 1
        elif depth == 0 and is_op(tok, ","):
            break
        x += 1
    return x - 1


def _arg_index(nc: list[Token], u: int) -> int:
    """Zero-based position of nc[u] in the argument list of its call."""
    return _arg_index_in(nc, next(enclosing_parens(nc, u)), u)


def _arg_index_in(nc: list[Token], k: int, u: int) -> int:
    """Zero-based position of nc[u] in the argument list opened at nc[k]."""
    depth = count = 0
    spend(max(0, u - k))
    x = k + 1
    while x < u:
        tok = nc[x]
        if is_op(tok, "function"):
            x = match_block_end(nc, x)  # `return 1, 2` inside it is not two arguments
        elif is_op(tok, "(", "[", "{"):
            depth += 1
        elif is_op(tok, ")", "]", "}"):
            depth -= 1
        elif depth == 0 and is_op(tok, ","):
            count += 1
        x += 1
    return count


_REDECLARED: list[tuple[list[Token], frozenset[str]]] = []  # a few recent token lists


def _redeclared(nc: list[Token]) -> frozenset[str]:
    """Names that are a local, a loop variable or a parameter somewhere in nc, unless the local is
    itself a function or a table: `use` after `local use = Lib.use` may not be the file's own `use`.

    `local self` stays the object the methods belong to; a parameter called `self` can be any object.
    """
    for seen, names in _REDECLARED:
        if seen is nc:
            return names
    spend(len(nc))
    found: set[str] = set()
    for i, tok in enumerate(nc):
        if is_op(tok, "local", "for"):
            j = i + 1
            while at(nc, j) is not None and nc[j].kind == "name":
                if nc[j].value != "self" and not (is_op(at(nc, j + 1), "=") and is_op(at(nc, j + 2), "function", "{")):
                    found.add(nc[j].value)
                if not is_op(at(nc, j + 1), ","):
                    break
                j += 2
        elif is_op(tok, "function"):
            parsed = _parse_function(nc, i)
            found.update(parsed[0] if parsed else ())
    names = frozenset(found)
    _REDECLARED.insert(0, (nc, names))
    del _REDECLARED[8:]
    return names


def _unguarded(ctx: _Ctx, nc: list[Token], p: str, others: tuple[str, ...]) -> list[int]:
    return [u for u in uses(nc, p)
            if (not (_benign(nc, u) or _sent_back(ctx, nc, u)) or (_call_of(nc, u) or "").replace(":", ".") in ctx.locals)
            and not check(nc, p, u, "type", others, _fixed_tables(ctx)) and not inline_checked(nc, p, u)]


_SAFE, _UNSEEN, _BAD = 0, 1, 2
_HELPER_DEPTH = 3


def _acts_on(nc: list[Token], u: int, name: str) -> bool:
    """The call receiving nc[u] uses it as it is: a Roblox or Luau function, not one that could check it."""
    return bool(last_segment(name) in _ACTING_METHODS or name in _BUILTIN_CALLS or name.startswith(_BUILTIN_PREFIXES)
                or _creates_tween(nc, u, name)
                or _sink(nc, u) or _exec_sink(nc, u))


def _creates_tween(nc: list[Token], u: int, name: str) -> bool:
    """`TweenService:Create(p, ...)`, or the same on `game:GetService("TweenService")` directly."""
    if name == ":Create":
        service = at(nc, next(enclosing_parens(nc, u)) - 4)
        return service is not None and service.kind == "string" and service.value[1:-1] == "TweenService"
    return name.endswith(":Create") and "tween" in name.lower()


def _verdict(ctx: _Ctx, nc: list[Token], p: str, u: int, entered: tuple = (),
             params: tuple = (), skip: int = 0) -> tuple[int, str]:
    """How an unguarded use ends: checked further down, passed out of sight (and to which call), or used as it is.

    When p is `...`, its first `skip` values are not the client's.
    """
    name = _call_of(nc, u)
    if not name:
        return _BAD, ""
    dotted = name.replace(":", ".")
    helpers = ctx.locals.get(dotted)
    if not helpers:
        # RG002 to RG004 only read the handler itself, so a sink inside a helper has to count here.
        if last_segment(name).lower().startswith(("validate", "check", "is")) or (entered and _acts_on(nc, u, name)):
            return _BAD, ""
        return _UNSEEN, dotted
    if len(entered) == _HELPER_DEPTH:
        return _BAD, ""
    idx, rest = _arg_index(nc, u), False
    if p == "...":
        rest = is_op(at(nc, u + 1), ")")
        if not rest and skip:
            return _SAFE, ""  # `f(..., 1)` passes on only the first value
        idx += skip
    key = (*entered, (name, idx, rest))
    if key[-1] in entered:
        return _BAD, ""
    if key not in ctx.verdicts:
        ctx.verdicts[key] = _worst(_helper_verdict(ctx, h, key) for h in helpers)
    verdict = ctx.verdicts[key]
    root = dotted.split(".", 1)[0]
    if verdict[0] == _SAFE and (root in params or root in _redeclared(nc)):
        return _UNSEEN, dotted  # the name may stand for something else here
    return verdict


def _worst(verdicts) -> tuple[int, str]:
    worst = (_SAFE, "")
    for verdict in verdicts:
        if verdict[0] > worst[0]:
            worst = verdict
        if worst[0] == _BAD:
            break
    return worst


def _helper_verdict(ctx: _Ctx, helper: tuple, entered: tuple) -> tuple[int, str]:
    """The worst end of the parameter that the last call in `entered` fills, inside that same-file function."""
    params, body, def_colon = helper
    name, idx, rest = entered[-1]
    idx += (":" in name) - def_colon
    skip = 0
    if params and params[-1] == "..." and idx >= len(params):
        skip = idx - len(params) + 1
        idx = len(params) - 1
    if not 0 <= idx < len(params):
        return _SAFE if rest and idx >= 0 else _BAD, ""
    filled = params[idx:] if rest else params[idx : idx + 1]  # a last `...` can fill every parameter from there on
    # `self` in a method is the object it belongs to; in a plain function it can be anything.
    names = tuple(x for x in params if x != "self") if "." in name or ":" in name else params
    spend(len(body) * len(filled))
    return _worst(_verdict(ctx, body, p, u, entered, names, skip) for p in filled for u in _unguarded(ctx, body, p, _others(params, p)))


def _rg001(ctx: _Ctx, p: str) -> None:
    nc = ctx.nc
    found = [(u, v, outside) for u in _unguarded(ctx, nc, p, ctx.others(p))
             for v, outside in (_verdict(ctx, nc, p, u),) if v != _SAFE]
    if not found:
        return
    first, _, outside = found[0]
    line = nc[first].line
    if all(v == _UNSEEN for _, v, _ in found):
        name = _call_of(nc, first).replace(":", ".")
        route = f"to {name}()" if name == outside else f"through {name}() to {outside}()"
        ctx.add("RG001", line, f"'{p}' is passed {route}, so I can't see whether it is validated.",
                f"Check typeof({p}) before passing it on, or confirm the callee validates it.", "low")
    else:
        ctx.add("RG001", line, f"Client-supplied '{p}' is used before any type check; a type annotation is not a runtime check.",
                f"Add `if typeof({p}) ~= \"{ctx.h.types.get(p, 'expected')}\" then return end` before using it.")


# --- RG002 ---------------------------------------------------------------------------

def _is_money(name: str) -> bool:
    words = [w.lower() for w in re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?![a-z])", name)]
    return any(s in name.lower() for s in _MONEY_SUBSTR) or any(w.rstrip("s") in _MONEY_WORDS for w in words)


def _sink(nc: list[Token], u: int) -> str | None:
    for k in enclosing_parens(nc, u):
        name = callee(nc, k)
        if ":" in name and last_segment(name) in _SINK_METHODS:
            return f":{last_segment(name)}()"
    for j in range(u - 1, -1, -1):
        if nc[j].line != nc[u].line:
            break
        spend()  # reads back along the line, once per use: a very long line is charged
        if is_op(nc[j], "=", "+=", "-="):
            lhs = at(nc, j - 1)
            if lhs is None or lhs.kind != "name" or is_op(at(nc, j - 2), "local"):
                return None
            if lhs.value in _SINK_FIELDS and is_op(at(nc, j - 2), "."):
                return f".{lhs.value}"
            return f"'{lhs.value}'" if _is_money(lhs.value) else None
    return None


def _alias(nc: list[Token], u: int) -> tuple[str, int] | None:
    """`local v = p * 2` style one-step alias; returns (name, index of v)."""
    arith = (is_op(at(nc, u - 1), *_ARITH) or is_op(at(nc, u + 1), *_ARITH)
             or (is_op(at(nc, u - 1), "=") and not is_op(at(nc, u + 1), ".", ":", "[")))
    for j in range(u - 1, -1, -1):
        if nc[j].line != nc[u].line:
            break
        spend()  # reads back along the line, once per use: a very long line is charged
        if is_op(nc[j], "=") and nc[j - 1].kind == "name" and is_op(at(nc, j - 2), "local"):
            end = j + 1
            while end < len(nc) and nc[end].line == nc[u].line:
                end += 1
            spend(end - j)
            if arith and not any(t.value in ("clamp", "min", "max") for t in nc[j + 1 : end]):
                return nc[j - 1].value, j - 1
            return None
    return None


def _non_number_typed(nc: list[Token], p: str) -> bool:
    for i, t in enumerate(nc):
        if t.value in ("typeof", "type") and at(nc, i + 2) is not None and nc[i + 2].value == p:
            lit = next((x for x in nc[i + 3:i + 6] if x.kind == "string"), None)
            if lit is not None and lit.value.strip("\"'") != "number":
                return True
    return False


def _number_checked(nc: list[Token], p: str, end: int) -> bool:
    """A `typeof(p)` or `type(p)` comparison with "number", in either order, before token end."""
    def is_number(tok: Token | None) -> bool:
        return tok is not None and tok.kind == "string" and tok.value.strip("\"'") == "number"

    for i, t in enumerate(nc[:end]):
        if (
            t.value in ("typeof", "type")
            and is_op(at(nc, i + 1), "(")
            and at(nc, i + 2) is not None
            and nc[i + 2].value == p
            and is_op(at(nc, i + 3), ")")
        ):
            after = is_op(at(nc, i + 4), "==", "~=") and is_number(at(nc, i + 5))
            before = is_op(at(nc, i - 1), "==", "~=") and is_number(at(nc, i - 2))
            if after or before:
                return True
    return False


def _rg002(ctx: _Ctx, p: str) -> None:
    nc = ctx.nc
    if _non_number_typed(nc, p):
        return
    names = [(p, 0)]
    for u in uses(nc, p):
        alias = _alias(nc, u)
        if alias and not check(nc, p, u, "bound", ctx.others(p)):
            names.append((alias[0], alias[1] + 1))
    hits = []
    for name, start in names:
        for u in uses(nc, name, start):
            sink = _sink(nc, u)
            if sink and not inline_bound(nc, u) and not check(nc, name, u, "bound", ctx.others(p)):
                hits.append((nc[u].line, sink, u))
                break
    if hits:
        line, sink, index = min(hits)
        subject = "Client number" if _number_checked(nc, p, index) else "Client value"
        ctx.add("RG002", line, f"{subject} '{p}' reaches {sink} without a range check.",
                f"Add `if not ({p} >= 1 and {p} <= LIMIT) then return end` with your own limits before using it. "
                "That form also stops NaN, which math.clamp lets through.")


# --- RG004 ---------------------------------------------------------------------------

def _exec_sink(nc: list[Token], u: int) -> str | None:
    prev = at(nc, u - 1)
    if is_op(prev, "[") and is_op(at(nc, u + 1), "]"):
        root = at(nc, u - 2)
        if root is not None and root.kind == "name" and root.value in _LOOKUP_ROOTS:
            return f"{root.value}[...]"
    for k in enclosing_parens(nc, u):
        name = callee(nc, k)
        if name == "Instance.new" and _arg_index_in(nc, k, u) != 0:
            continue  # only the class name selects code; the parent argument does not
        if name in _EXEC_CALLS:
            return f"{name}()"
    return None


def _rg004(ctx: _Ctx, p: str) -> None:
    for u in uses(ctx.nc, p):
        sink = _exec_sink(ctx.nc, u)
        if sink:
            ctx.add("RG004", ctx.nc[u].line, f"Client-supplied '{p}' selects a code or lookup target in {sink}. Review the allowed values and impact.",
                    f"Map {p} through a server-side whitelist table instead of using it directly.")
            return


# --- handler-level rules -------------------------------------------------------------

def _rate_limited(nc: list[Token]) -> bool:
    for i, t in enumerate(nc):
        if t.kind != "name":
            continue
        low = t.value.lower()
        if any(s in low for s in _RATE_SUBSTR) or t.value in ("DateTime", "GetServerTimeNow"):
            return True
        if t.value == "os" and is_op(at(nc, i + 1), ".") and at(nc, i + 2) is not None and nc[i + 2].value in ("clock", "time"):
            return True
        if t.value in _RATE_CALLS and is_op(at(nc, i + 1), "(") and not is_op(at(nc, i - 1), ".", ":"):
            return True
    return False


def _rg007(ctx: _Ctx) -> None:
    params = ctx.h.params
    if not params or names_a_player(params[0]):
        return
    later = [p for p in params[1:] if any(w in p.lower() for w in PLAYER_WORDS) or p.lower() == "ply"]
    if later:
        ctx.add("RG007", ctx.h.line, f"First parameter '{params[0]}' is not named like a player, but '{later[0]}' is. The client may be sending a player.",
                "The first parameter is always the calling player; never trust a player passed by the client.")


def analyze(handler: Handler, source_lines: list[str], *, local_functions: dict | None = None,
            tag_services: frozenset[str] | None = None, fixed_tables: frozenset[str] | None = None) -> list[Finding]:
    spend(max(1, len(handler.params) - 1) * len(handler.body))
    ctx = _Ctx(handler, source_lines, local_functions, tag_services, fixed_tables)
    client = handler.params[1:]
    for p in client:
        _rg004(ctx, p)
        if p == "...":
            _rg001(ctx, p)
            continue
        if not _rg003(ctx, p):
            _rg001(ctx, p)
        _rg002(ctx, p)
    if handler.kind == "event" and client and not _rate_limited(ctx.nc):
        ctx.add("RG005", handler.line, "No rate-limit pattern recognized. Check whether the server limits calls.",
                "Keep a table of last-fired times keyed by player and return early when it is too soon.")
    for i, tok in enumerate(ctx.nc):
        if tok.value == "InvokeClient" and is_op(at(ctx.nc, i - 1), ":") and is_op(at(ctx.nc, i + 1), "("):
            ctx.add("RG006", tok.line, "InvokeClient waits for the client to answer; a client that never replies can hang this thread.",
                    "Use FireClient and a separate RemoteEvent for the reply instead.")
            break
    _rg007(ctx)
    return sorted(ctx.findings, key=lambda f: (f.line, f.rule))
