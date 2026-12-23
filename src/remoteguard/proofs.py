"""What the conditions around a client value say about it: `typeof(id) == "string"`, `if not ok`, `if found`."""
from __future__ import annotations

import re
from bisect import bisect_right

from remoteguard.flow import block_end, branches, cached, loops_around, places
from remoteguard.handlers import match_block_end, spend
from remoteguard.tokenizer import Token
from remoteguard.tokutil import (
    ASSIGN_OPS, VALUE_ENDS, at, callee, close_paren, close_square, enclosing_parens, in_target_list, is_op, shadows, statement_here,
    stmt_if, stmt_start,
)

_VALIDATOR_PREFIXES = ("validate", "check", "is")
INSTANCE_TESTS = ("IsA", "IsDescendantOf", "IsAncestorOf")
_EQUAL = ("==", "~=")
_COMPARE = ("<", ">", "<=", ">=")
_ARITHMETIC = ("+", "-", "*", "/", "//", "%", "^", "..", "#", "not", "==", "~=", "<", ">", "<=", ">=")
BOUND_FUNCS = ("clamp", "min", "max")
SIDES = ("above", "below")
_BEFORE_VALUE = ("(", "=", ",", ";", "and", "or", "not", "if", "elseif", "while", "until", "return")
# globals that give the server's own values
_SERVER_NAMES = frozenset({
    "Vector3", "Vector2", "CFrame", "Color3", "BrickColor", "UDim", "UDim2", "Enum", "Instance", "Random", "Ray",
    "NumberRange", "NumberSequence", "ColorSequence", "TweenInfo", "DateTime", "math", "os", "table", "tick", "time",
    "workspace", "Workspace", "game", "script",
})
_MAX_DEPTH = 20  # brackets inside brackets in one condition
_IN_BRACES = re.compile(r"\{([^{}]*)\}")
_VARIABLE = re.compile(r"(?<![\w.:])[A-Za-z_]\w*")


def is_nil(tok: Token | None) -> bool:
    return tok is not None and tok.kind == "keyword" and tok.value == "nil"


def is_validator(nc: list[Token], k: int) -> bool:
    seg = nc[k].value.lower()
    if seg.startswith(_VALIDATOR_PREFIXES):
        return True
    return k >= 2 and is_op(nc[k - 1], ".") and nc[k - 2].value == "t"


def number_limit(nc: list[Token], k: int) -> str | None:
    """"floor" or "ceiling" when the name at nc[k] is one whole side of a comparison with a number, by what
    it says when true: `id >= 1` is a floor, `id > #LIST` too, and `10 > id` a ceiling."""
    before, after = at(nc, k - 1), at(nc, k + 1)
    if nc[k].kind != "name":
        return None
    if is_op(after, *_COMPARE):
        other = k + 3 if is_op(at(nc, k + 2), "-") else k + 2
        if not (before is None or is_op(before, *_BEFORE_VALUE)) or not (
                is_op(at(nc, k + 2), "#") or (at(nc, other) is not None and nc[other].kind == "number")):
            return None
        return "floor" if after.value[0] == ">" else "ceiling"
    if not is_op(before, *_COMPARE) or is_op(after, ".", ":", "[", "(", "+", "-", "*", "/", "//", "%", "^", ".."):
        return None
    j = k - 2
    if j >= 0 and nc[j].kind == "number":
        known = is_op(at(nc, j - 1), "-", *_BEFORE_VALUE)
    else:
        while j >= 0 and (nc[j].kind == "name" or is_op(nc[j], ".")):
            spend()
            j -= 1
        known = j < k - 2 and is_op(at(nc, j), "#")
    return ("floor" if before.value[0] == "<" else "ceiling") if known else None


# whether a value was checked where a local is true, where it is false, and where it isn't nil
Says = tuple[bool, bool, bool]
Copies = dict[str, list[tuple[int, int, bool]]]


class Proof:
    """What the conditions in nc say about the client value p.

    `kind` is what has to be known about it: its "type", which "instance" it is, that it was compared and is
    "above" or "below" something, or that a number has a "floor" or a "ceiling".
    """

    def __init__(self, nc: list[Token], p: str, kind: str, others: tuple[str, ...] = (),
                 fixed: frozenset[str] = frozenset()) -> None:
        self.nc, self.p, self.kind, self.fixed = nc, p, kind, fixed
        self.missing = True  # nothing sent is as good as checked
        self.checks: list[int] = []  # from here on p was checked
        self.falls: set[int] = set()  # a `then` whose condition is only false when p was checked
        self.spans: list[tuple[int, int]] = []  # code that only runs for a checked p, or to turn a bad one away
        self.read: set[int] = set()  # validator calls whose result is followed here
        self.sent = frozenset({p, *others, "..."})
        self.copies = cached(nc, ("copies", self.sent), lambda: _copies(nc, self.sent))
        # from here on p is another value
        self.resets, defaults = _new_values(nc, p, others, size=kind in SIDES + ("floor", "ceiling"))
        # a call in the middle of an expression, or before a stored result is used, could change p
        self.set_by_call = cached(nc, ("set in a function", p), lambda: _set_in_a_function(nc, p))
        # a result stored before one of these is about the old value
        self.replaced = loops_around(nc, [*self.resets, *(k for k, known in defaults if not known)])
        # local -> (from, until, what it says, the same with `missing` off)
        self.known: dict[str, list[tuple[int, int, Says, Says]]] = {}
        self.types: list[tuple[str, int, int]] = []  # (local, from, until) for `local kind = typeof(p)`
        self._read_stored({})
        found = self._found() if kind in ("type", "instance") else {}
        if found:
            self._read_stored(found)
        only_bad: list[tuple[int, int]] = []
        for chain in branches(nc):
            for start, then, end, left in chain:
                if start == then:  # `if found then ... else return "unknown " .. p end`
                    first, last = chain[0][:2]
                    if len(chain) == 2 and last == first + 2 and self.shows(first + 1, last, True):
                        only_bad.append((then, end))
                    continue
                if not self._about_p(start + 1, then):
                    continue
                self._inside(start + 1, then)
                if self.shows(start + 1, then, True):
                    self.checks.append(then)
                if self.shows(start + 1, then, False):
                    self.falls.add(then)
                if self._only_for_bad(start + 1, then):
                    only_bad.append((then, end))
        for k in cached(nc, ("assert calls",), lambda: _assert_calls(nc)):
            end = value_end(nc, k + 2)
            self._inside(k + 2, end)
            if self.shows(k + 2, end, True):
                self.checks.append(k)
        # `if typeof(p) ~= "string" then p = "none" end`
        self.checks += [k for k, known in defaults if known or any(a < k < b for a, b in only_bad)]
        for a, b in only_bad:  # `return false, "unknown " .. p` tells the client what it sent
            spend(b - a)
            self.spans += [(k, _list_end(nc, k + 1)) for k in range(a, b) if is_op(nc[k], "return")]
        self.spans = _joined(self.spans)

    def covers(self, u: int) -> bool:
        """nc[u] is in one of the spans."""
        spend()
        if self.set_by_call:
            return False
        n = bisect_right(self.spans, (u, len(self.nc))) - 1
        return n >= 0 and u < self.spans[n][1]

    def _about_p(self, a: int, b: int) -> bool:
        """nc[a:b] has p in it, or a local that says something about p."""
        spend()
        names = cached(self.nc, ("names", a, b), lambda: _names_in(self.nc, a, b)[0])
        return self.p in names or not names.isdisjoint(self.known) or any(name in names for name, _, _ in self.types)

    # --- one condition ---

    def shows(self, a: int, b: int, truth: bool, depth: int = 0) -> bool:
        """nc[a:b] is only true (or, with truth False, only false) when p was checked, or when p is nil or false."""
        nc = self.nc
        if depth > _MAX_DEPTH:
            return False
        a, b = self._bare(a, b)
        ors, ands, compares = _operators(nc, a, b)
        if a >= b or ors is None:
            return False
        # `a or b` is true when either is, and false only when both are; `and` is the other way round.
        for cuts, one_is_enough in ((ors, not truth), (ands, truth)):
            if cuts:
                results = (self.shows(x, y, truth, depth + 1) for x, y in _split(a, b, cuts))
                return any(results) if one_is_enough else all(results)
        if compares:
            return len(compares) == 1 and not is_op(nc[a], "not") and self._comparison(a, compares[0], b, truth)
        if is_op(nc[a], "not"):
            return self.shows(a + 1, b, not truth, depth + 1)
        if b - a > 1:
            return truth and self._tests(a, b)
        if nc[a].kind == "name":
            return self.missing and not truth if nc[a].value == self.p else self._local(a)[0 if truth else 1]
        return truth and is_op(nc[a], "nil", "false")  # `T and T.x or nil` is never true through its `nil`

    def _shows_unless_nil(self, a: int, b: int) -> bool:
        """nc[a:b] is only something other than nil when p was checked. `false` is not nil, so a test never is."""
        nc = self.nc
        a, b = self._bare(a, b)
        ors, ands, compares = _operators(nc, a, b)
        if a >= b or ors is None:
            return False
        if ors:  # `x and T[p] or nil`: the part before the last counts when it is true
            *first, (x, y) = _split(a, b, ors)
            return all(self.shows(*part, True) for part in first) and self._shows_unless_nil(x, y)
        if ands or compares or is_op(nc[a], "not"):
            return False
        if b - a == 1:
            return is_nil(nc[a]) or (nc[a].kind == "name" and self._local(a)[2])
        return not is_validator(nc, next(enclosing_parens(nc, b - 1), a + 1) - 1) and self._tests(a, b)

    def _inside(self, a: int, b: int, depth: int = 0) -> None:
        """In `not isValid(p) or T[p]` the second part only runs for a checked p."""
        nc = self.nc
        a, b = self._bare(a, b)
        ors, ands, compares = _operators(nc, a, b)
        if depth > _MAX_DEPTH or a >= b or ors is None:
            return
        if ors or ands:
            known = False
            for x, y in _split(a, b, ors or ands):
                self._inside(x, y, depth + 1)
                if y < b and not known and self.shows(x, y, not ors):
                    self.spans.append((y, b))
                    known = True
            return
        if is_op(nc[a], "not") and not compares:
            self._inside(a + 1, b, depth + 1)
            return
        for x, y in _split(a, b, compares):
            if self._tests(x, y) and is_op(nc[y - 1], ")"):
                self.read.add(next(enclosing_parens(nc, y - 1)) - 1)
                self.spans.append((x, y))

    def _bare(self, a: int, b: int) -> tuple[int, int]:
        """nc[a:b] without brackets around all of it."""
        while a < b and is_op(self.nc[a], "(") and close_paren(self.nc, a) == b - 1:
            a, b = a + 1, b - 1
        return a, b

    def _only_for_bad(self, a: int, b: int, depth: int = 0) -> bool:
        """nc[a:b] is only true for a p that failed its check or is missing: `not id or typeof(id) ~= "string"`."""
        a, b = self._bare(a, b)
        ors, ands, _ = _operators(self.nc, a, b)
        if depth > _MAX_DEPTH or a >= b or ors is None:
            return False
        if ors or ands:
            parts = (self._only_for_bad(x, y, depth + 1) for x, y in _split(a, b, ors or ands))
            return all(parts) if ors else any(parts)
        if self.shows(a, b, True):
            return True
        self.missing = False
        try:
            return self.shows(a, b, False)
        finally:
            self.missing = True

    def _local(self, k: int) -> Says:
        """What a local at nc[k] says when it is true, when it is false, and when it isn't nil."""
        entries = self.known.get(self.nc[k].value, [])
        n = bisect_right(entries, k, key=lambda entry: entry[0]) - 1
        if n < 0 or k >= entries[n][1]:
            return False, False, False
        return entries[n][2 if self.missing else 3]

    def _comparison(self, a: int, op: int, b: int, truth: bool) -> bool:
        nc = self.nc
        if is_op(nc[op], *_COMPARE):
            return self._ordered(a, op, b, truth)
        same = (nc[op].value == "==") == truth
        sides = ((a, op), (op + 1, b))
        for (x, y), (other, stop) in (sides, sides[::-1]):
            if stop - other == 1 and is_op(nc[other], "true", "false") and y - x > 1:  # `isValid(p) == false`
                return (same == (nc[other].value == "true")) and self._tests(x, y)
            if stop - other == 1 and is_nil(nc[other]):  # `found == nil`, `table.find(LIST, p) ~= nil`
                if y - x == 1 and nc[x].value == self.p:
                    return self.missing and same
                return not same and self._shows_unless_nil(x, y)
        for (x, y), other in (sides, sides[::-1]):
            if self._is_value_or_type(x, y):
                if y - x == 3:
                    self.spans.append((x, y))  # reading `p.Parent` here is the check itself
                return same and not self._sent_too(*other)
        return False

    def _ordered(self, a: int, op: int, b: int, truth: bool) -> bool:
        nc, p = self.nc, self.p

        def named(k: int) -> bool:
            tok = at(nc, k)
            return tok is not None and tok.kind == "name" and tok.value == p

        if self.kind in SIDES:
            # `amount > 10` and `price * amount > 10`, not `item.amount > 10`; `amount.amount` is p's own
            left = named(op - 1) and (not is_op(at(nc, op - 2), ".", ":") or named(op - 3))
            right = named(op + 1) and (not is_op(at(nc, op + 2), ".", ":", "(", "[") or named(op + 3))
            above = (nc[op].value[0] == ">") == left
            return (left or right) and (above == (self.kind == "above")) == truth
        if self.kind not in ("floor", "ceiling"):
            return False
        for x, alone in ((a, op - a == 1), (op + 1, b - op == 2)):
            if alone and nc[x].value == p and (limit := number_limit(nc, x)):
                return (limit == self.kind) == truth
        return False

    def _is_value_or_type(self, x: int, y: int) -> bool:
        """nc[x:y] is `p`, `p.Parent` or, when the type is what matters, `typeof(p)`."""
        nc, p = self.nc, self.p
        if self.kind not in ("type", "instance") or x >= y:
            return False
        if y - x == 1 and nc[x].kind == "name" and any(
                name == nc[x].value and start <= x < until for name, start, until in self.types):
            return True
        if nc[x].kind == "name" and nc[x].value == p:
            return y - x == 1 or (y - x == 3 and is_op(nc[x + 1], ".") and nc[x + 2].value == "Parent")
        return (self.kind == "type" and y - x == 4 and nc[x].kind == "name" and nc[x].value in ("typeof", "type")
                and is_op(nc[x + 1], "(") and nc[x + 2].value == p and is_op(nc[x + 3], ")"))

    def _tests(self, a: int, b: int) -> bool:
        """nc[a:b] is one call or lookup that is only true for a good p: `isValid(p)`, `p:IsA("Tool")`, `PRICES[p]`."""
        nc, p = self.nc, self.p
        if self.kind == "type" and b - a > 3 and nc[a].value in self.fixed and is_op(nc[a + 1], "[") and (
                nc[a + 2].value == p and nc[a + 2].kind == "name" and is_op(nc[a + 3], "]")):
            return b - a == 4 or is_op(nc[a + 4], ".", "[", ":")  # `PRICES[p]`, `ITEMS[p].price`: one of its keys
        if b - a < 3 or not is_op(nc[b - 1], ")"):
            return False
        k = next(enclosing_parens(nc, b - 1), -1)
        name = callee(nc, k) if k > a else ""
        if not name or a != k - 2 * (name.count(".") + name.count(":")) - 1:
            return False
        if nc[a].value == p:
            return self.kind in ("type", "instance") and k == a + 3 and is_op(nc[a + 1], ":") and nc[a + 2].value in INSTANCE_TESTS
        if not is_validator(nc, k - 1) and not (self.kind == "type" and name in ("table.find", "table.contains")):
            return False
        spend(b - k)
        if name.startswith("table.") and self._sent_too(k + 1, value_end(nc, k + 1)):
            return False  # `table.find(list, p)` in a list the client sent as well
        return any(nc[x].value == p and nc[x].kind in ("name", "op") and is_op(nc[x - 1], "(", ",")
                   and is_op(nc[x + 1], ")", ",") for x in range(k + 1, b - 1))

    def _sent_too(self, a: int, b: int) -> bool:
        """nc[a:b] is a value the client sent as well: being equal to it proves nothing about p."""
        spend(b - a)
        return _is_sent(self.nc, a, b, self.sent, self.copies)

    # --- results kept in a local ---

    def _until(self, a: int, until: int) -> int:
        """How far something found out at nc[a] is about the same p."""
        for k, loops in self.replaced.items():
            if k > a:
                until = min([until, k, *(start for start in loops if start > a)])
        return until

    def _says(self, a: int, b: int) -> Says:
        return self.shows(a, b, True), self.shows(a, b, False), self._shows_unless_nil(a, b)

    def _read_stored(self, found: dict[str, tuple[int, int, bool]]) -> None:
        """`local ok = typeof(id) == "string"`, read in order so that one may build on another."""
        self.types = []
        self.known = {}
        if self.set_by_call:
            return
        self.known = {name: [(k, self._until(k, until), (True, False, empty), (True, False, empty))]
                      for name, (k, until, empty) in found.items()}
        for name, start, until, a in cached(self.nc, ("stored",), lambda: _stored(self.nc)):
            if name == self.p or not self._about_p(a, start):
                continue
            self._inside(a, start)
            until = self._until(a, until)
            if start >= until:
                continue
            if self.kind == "type" and start - a == 4 and self._is_value_or_type(a, start):
                self.types.append((name, start, until))
                continue
            says = self._says(a, start)
            if any(says):
                self.missing = False
                strictly = self._says(a, start)
                self.missing = True
                self.known.setdefault(name, []).append((start, until, says, strictly))

    def _found(self) -> dict[str, tuple[int, int, bool]]:
        """Locals that are only set where p was found equal to something: {name: (where, how far the local
        lasts, was it nil before)}.

        `local found = nil`, then `if item.id == p then found = item end` with no other assignment.
        """
        nc = self.nc
        names: dict[str, int] = {}
        for chain in branches(nc):
            for start, then, end, _ in chain:
                if start == then or not self._about_p(start + 1, then) or not self.shows(start + 1, then, True):
                    continue
                for k in range(then + 1, end):
                    spend()
                    if nc[k].kind == "name" and is_op(at(nc, k + 1), "=") and stmt_start(nc, k) and nc[k].value != self.p:
                        names.setdefault(nc[k].value, k)
        if not names:
            return {}
        spend(len(nc))
        declared: dict[str, tuple[int, bool]] = {}
        for k, tok in enumerate(nc):
            if tok.kind != "name" or tok.value not in names or k == names[tok.value]:
                continue
            if tok.value not in declared and k < names[tok.value] and _starts_empty(nc, k):
                declared[tok.value] = block_end(nc, k), not is_op(at(nc, _after_type(nc, k) + 1), "false")
            elif _is_set(nc, k):
                del names[tok.value]
        return {name: (k, *declared[name]) for name, k in names.items() if name in declared}


def _is_sent(nc: list[Token], a: int, b: int, sent: frozenset[str], copies: Copies) -> bool:
    """nc[a:b] can be a value the client sent, a field of one, or a text with one in it: `x`, `x.name`, `{x}` in backticks."""
    names = _names_in(nc, a, b)[1]
    for tok in nc[a:b]:
        if tok.kind == "string" and tok.value[0] == "`":
            names.update(name for part in _IN_BRACES.findall(tok.value) for name in _VARIABLE.findall(part))
    return any(name in sent or _is_copy(copies, name, a) for name in names)


def _is_copy(copies: Copies, name: str, k: int) -> bool:
    for start, until, copied in reversed(copies.get(name, [])):
        spend()
        if start <= k < until:
            return copied
    return False


def _copies(nc: list[Token], sent: frozenset[str]) -> Copies:
    """The locals, loop variables and parameters in nc: {name: [(from, until, does it hold what the client sent)]}.

    `local list = mode.items` does, and so does `item` in `for _, item in list do`.
    """
    copies: Copies = {}
    spend(len(nc))
    for k in range(1, len(nc)):
        if nc[k].kind == "name" and _is_parameter(nc, k):
            copies.setdefault(nc[k].value, []).append((k, block_end(nc, k), False))
        if nc[k].kind != "name" or not is_op(nc[k - 1], "local", "for"):
            continue
        names = [k]
        j = _after_type(nc, k)
        while is_op(at(nc, j), ",") and at(nc, j + 1) is not None:
            names.append(j + 1)
            j = _after_type(nc, j + 1)
        a = j + 1
        if is_op(at(nc, j), "in"):
            if nc[a:] and nc[a].value in ("pairs", "ipairs", "next") and is_op(at(nc, a + 1), "(", ","):
                a += 2  # `pairs(list)`, `next, list`
            copied = [_is_sent(nc, a, value_end(nc, a), sent, copies)] * len(names)
        else:
            copied = [False] * len(names)
            for n in range(len(names) if is_op(at(nc, j), "=") and is_op(nc[k - 1], "local") else 0):
                b = value_end(nc, a)
                copied[n] = _is_sent(nc, a, b, sent, copies)
                a = b + 1
                if not is_op(at(nc, b), ","):
                    break
        # a loop's variables last for its body, a local for the rest of its block
        start = _list_end(nc, j + 1) if is_op(nc[k - 1], "for") else a - 1
        until = block_end(nc, start if is_op(nc[k - 1], "for") else k)
        for x, holds in zip(names, copied):
            copies.setdefault(nc[x].value, []).append((start, until, holds))
    return copies


def _set_in_a_function(nc: list[Token], p: str) -> bool:
    """A function inside nc gives p another value."""
    found = places(nc, p)
    spend(len(found))
    own = [(k, block_end(nc, k)) for k in found if shadows(nc, k) or _is_parameter(nc, k)]
    # not where p is a variable of that function itself
    spend(len(found) * len(own))
    changed = [k for k in found if _is_set(nc, k) and not any(a <= k < b for a, b in own)]
    return any(nc[start].value == "function" for starts in loops_around(nc, changed).values() for start in starts)


def _joined(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The same places in order, with overlapping ones made into one."""
    joined: list[tuple[int, int]] = []
    for a, b in sorted(spans):
        if joined and a <= joined[-1][1]:
            joined[-1] = joined[-1][0], max(b, joined[-1][1])
        else:
            joined.append((a, b))
    return joined


def _assert_calls(nc: list[Token]) -> list[int]:
    spend(len(nc))
    return [k for k, tok in enumerate(nc) if tok.value == "assert" and tok.kind == "name" and is_op(at(nc, k + 1), "(")]


def _split(a: int, b: int, cuts: list[int]) -> list[tuple[int, int]]:
    return list(zip([a, *(x + 1 for x in cuts)], [*cuts, b]))


def _operators(nc: list[Token], a: int, b: int) -> tuple[list[int] | None, list[int], list[int]]:
    """Where nc[a:b] has `or`, `and` and comparisons outside brackets; None when it holds an `if` or a function."""
    spend(max(0, b - a))
    ors: list[int] = []
    ands: list[int] = []
    compares: list[int] = []
    depth = 0
    for x in range(a, b):
        if is_op(nc[x], "if", "function"):
            return None, [], []
        if is_op(nc[x], "(", "[", "{"):
            depth += 1
        elif is_op(nc[x], ")", "]", "}"):
            depth -= 1
        elif depth == 0 and is_op(nc[x], "or"):
            ors.append(x)
        elif depth == 0 and is_op(nc[x], "and"):
            ands.append(x)
        elif depth == 0 and is_op(nc[x], *_EQUAL, *_COMPARE):
            compares.append(x)
    return ors, ands, compares


# --- locals and what is written to them ------------------------------------------------


def _stored(nc: list[Token]) -> list[tuple[str, int, int, int]]:
    """(name, end of its value, how far the local lasts, start of its value) for every `local ok = value`
    whose local is never set again."""
    spend(len(nc))
    values: list[tuple[int, int]] = []
    for k in range(1, len(nc)):
        if nc[k].kind == "name" and is_op(nc[k - 1], "local"):
            j = _after_type(nc, k)
            if is_op(at(nc, j), "="):
                values.append((k, j + 1))
    lasting = ((k, a, _lasts(nc, k)) for k, a in values)
    return [(nc[k].value, value_end(nc, a), until, a) for k, a, until in lasting if until is not None]


def _lasts(nc: list[Token], k: int) -> int | None:
    """How far the local declared at nc[k] is what its name stands for, or None when it is set again."""
    end = until = block_end(nc, k)
    found = places(nc, nc[k].value)
    for x in found[bisect_right(found, k) :]:
        spend()
        if x >= end:
            break
        if not _is_set(nc, x):
            continue
        if not shadows(nc, x) and not _is_parameter(nc, x):
            return None
        until = min(until, x)
        if is_op(nc[x - 1], "local") and block_end(nc, x) == end:
            break  # what comes after belongs to that other local
    return until


def _after_type(nc: list[Token], k: int) -> int:
    """Index of what follows the name at nc[k] and its type, when that is on the same line."""
    j = k + 1
    while is_op(at(nc, k + 1), ":") and j < len(nc) and nc[j].line == nc[k].line and not is_op(nc[j], "=", ";"):
        spend()
        j += 1
    return j


def _starts_empty(nc: list[Token], k: int) -> bool:
    """nc[k] is the name in `local found`, `local found = nil` or `local found: Item? = false`."""
    if not is_op(at(nc, k - 1), "local"):
        return False
    j = _after_type(nc, k)
    if is_op(at(nc, j), "="):
        return is_op(at(nc, j + 1), "nil", "false") and (j + 2 >= len(nc) or is_op(nc[j + 2], ";") or stmt_start(nc, j + 2))
    return j >= len(nc) or is_op(nc[j], ";") or nc[j].line > nc[k].line


def value_end(nc: list[Token], a: int) -> int:
    """Index just past the value that starts at nc[a]: where something follows that can't continue it."""
    depth = 0
    waiting = 0  # `if` expressions still waiting for their `else`
    ended = False  # nc[a:j] is a complete value, as far as brackets go
    j = a
    while j < len(nc):
        spend()
        tok = nc[j]
        if is_op(tok, "(", "[", "{"):
            depth += 1
        elif is_op(tok, ")", "]", "}"):
            depth -= 1
            if depth < 0:
                return j
        elif is_op(tok, "function"):
            j = match_block_end(nc, j)
        elif depth == 0 and (is_op(tok, ",", ";", "=") or (ended and tok.kind in ("name", "number"))):
            return j
        elif depth == 0 and tok.kind == "keyword":
            if waiting and is_op(tok, "then", "elseif", "else"):
                waiting -= tok.value == "else"
            elif not ended and is_op(tok, "if"):
                waiting += 1
            elif not is_op(tok, "and", "or") if ended else not is_op(tok, "not", "nil", "true", "false"):
                return j  # the next statement, or `else` after a `return` without a value
        ended = nc[j].kind in ("name", "number", "string") or is_op(nc[j], *VALUE_ENDS, "end")
        j += 1
    return len(nc)


def _list_end(nc: list[Token], a: int) -> int:
    """Index just past the values that start at nc[a], with commas between them."""
    end = value_end(nc, a)
    while is_op(at(nc, end), ","):
        end = value_end(nc, end + 1)
    return end


def _new_values(nc: list[Token], p: str, others: tuple[str, ...], size: bool) -> tuple[list[int], list[tuple[int, bool]]]:
    """Where p is set to another value the client sent, and where to something else, with whether that is
    sure to come from the server: `p = "none"`, `p = Vector3.new()`, `p = DEFAULT_ITEM`.

    With `size`, `p = other * 2` and `p *= other` are such values too, although they are sure to be numbers.
    """
    resets: list[int] = []
    defaults: list[tuple[int, bool]] = []
    for k in places(nc, p):
        spend()
        if not _is_set(nc, k) or shadows(nc, k) or _is_parameter(nc, k):
            continue
        a = k + 1
        while a < len(nc) and not is_op(nc[a], *ASSIGN_OPS):
            a += 1
        plain = is_op(at(nc, a), "=")
        a += 1
        b = value_end(nc, a)
        for _ in range(_targets_before(nc, k)):  # `n, p = 1, x`
            if is_op(at(nc, b), ","):
                a, b = b + 1, value_end(nc, b + 1)
        spend(b - k)
        names, direct, sizes = _names_in(nc, a, b)
        if size and sizes & set(others):
            resets.append(k)
        elif p in names or not plain:
            continue  # `p = p:lower()`, `p += 1`
        elif direct & {*others, "..."}:
            resets.append(k)
        elif not names & set(others):
            defaults.append((k, all(name in _SERVER_NAMES or name.isupper() for name in names)))
    return resets, defaults


def _targets_before(nc: list[Token], k: int) -> int:
    """How many targets come before nc[k] in an assignment: 1 for `p` in `T[i].x, p = 1, 2`."""
    count = 0
    j = k - 1
    while is_op(at(nc, j), ","):
        count += 1
        j -= 1
        depth = 0
        while j >= 0:
            spend()
            if is_op(nc[j], ")", "]", "}"):
                depth += 1
            elif is_op(nc[j], "(", "[", "{"):
                depth -= 1
            elif depth == 0 and nc[j].kind == "name" and not is_op(at(nc, j - 1), ".", ":"):
                break  # the start of this target
            j -= 1
        j -= 1
    return count


def _names_in(nc: list[Token], a: int, b: int) -> tuple[set[str], set[str], set[str]]:
    """The variables read in nc[a:b]; those of them that can be the result as they are, or a field of
    theirs (`x` in `x.name or 1`, not in `x + 1` or `f(x)`); and those the size of the result depends on
    (`x` in `math.floor(x) + 1`, not in `T[x]`, `f(x)` or `math.min(x, 5)`)."""
    names: set[str] = set()
    direct: set[str] = set()
    sizes: set[str] = set()
    inside: list[bool] = []  # for each open bracket, whether the size still counts there
    for x in range(a, min(b, len(nc))):
        tok = nc[x]
        if is_op(tok, "(", "[", "{"):
            name = callee(nc, x) if is_op(tok, "(") else "table"
            sized = not name or name == "tonumber" or (name.startswith("math.") and name[5:] not in BOUND_FUNCS)
            inside.append(sized and all(inside[-1:]))
        elif is_op(tok, ")", "]", "}"):
            del inside[-1:]
        elif (tok.kind == "name" and not is_op(nc[x - 1], ".", ":")) or is_op(tok, "..."):
            names.add(tok.value)
            end = x + 1
            while end < b and is_op(nc[end], ".", ":", "["):
                end = (close_square(nc, end) or b) + 1 if is_op(nc[end], "[") else end + 2
            called = end < b and is_op(nc[end], "(")
            if not called and all(inside[-1:]):
                sizes.add(tok.value)
                counted = (x > a and is_op(nc[x - 1], *_ARITHMETIC)) or (end < b and is_op(nc[end], *_ARITHMETIC))
                if not inside and not counted:
                    direct.add(tok.value)
    return names, direct, sizes


def _is_set(nc: list[Token], k: int) -> bool:
    """The name at nc[k] gets a value there, or is a new variable of that name."""
    if is_op(at(nc, k - 1), ".", ":"):
        return False
    after = at(nc, k + 1)
    if shadows(nc, k) or _is_parameter(nc, k):
        return True
    target = is_op(after, *ASSIGN_OPS) or (
        is_op(after, ",") and (statement_here(nc, k) or is_op(at(nc, k - 1), ",")) and in_target_list(nc, k + 1)
    )
    return target and not cached(nc, ("in_table",), lambda: _in_table(nc))[k]


def _is_parameter(nc: list[Token], k: int) -> bool:
    """nc[k] is in the brackets of a `function (...)` header."""
    q = next(enclosing_parens(nc, k), 0) - 1
    while q >= 0 and (nc[q].kind == "name" or is_op(nc[q], ".", ":")):
        spend()
        q -= 1
    return q >= 0 and is_op(nc[q], "function")


def _in_table(nc: list[Token]) -> list[bool]:
    """For each token, whether it sits directly in a table constructor, not in a function written there."""
    spend(len(nc))
    inside: list[bool] = []
    stack = [""]
    for i, tok in enumerate(nc):
        inside.append(stack[-1] == "{")
        if is_op(tok, "(", "[", "{", "function", "do", "repeat") or (is_op(tok, "if") and stmt_if(nc, i)):
            stack.append(tok.value)
        elif is_op(tok, ")", "]", "}", "end", "until") and len(stack) > 1:
            stack.pop()
    return inside
