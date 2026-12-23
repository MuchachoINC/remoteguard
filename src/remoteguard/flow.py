"""Which code has run before which: the block structure of a comment-free token list."""
from __future__ import annotations

from bisect import bisect_left

from remoteguard.handlers import spend
from remoteguard.tokenizer import Token
from remoteguard.tokutil import at, is_op, statement_here, stmt_if

_tables: list[tuple[list[Token], dict]] = []  # (token list, facts about it), newest first


def table(nc: list[Token]) -> dict:
    """Facts about one token list. A few recent lists are kept, so a rule that looks at a
    helper's body in the middle of a handler does not throw the handler's facts away."""
    for n, (seen, facts) in enumerate(_tables):
        if seen is nc:
            if n:
                _tables.insert(0, _tables.pop(n))
            return facts
    facts = {}
    _tables.insert(0, (nc, facts))
    del _tables[4:]
    return facts


def cached(nc: list[Token], key: tuple, build):
    """A fact about nc worked out once per token list (see table)."""
    facts = table(nc)
    if key not in facts:
        facts[key] = build()
    return facts[key]


def places(nc: list[Token], name: str) -> list[int]:
    """Where a name (or `...`) stands in nc, as a variable, a field or a key."""
    def look() -> dict[str, list[int]]:
        spend(len(nc))
        found: dict[str, list[int]] = {}
        for k, tok in enumerate(nc):
            if tok.kind == "name" or is_op(tok, "..."):
                found.setdefault(tok.value, []).append(k)
        return found

    return cached(nc, ("places",), look).get(name, [])


def _stops(nc: list[Token], i: int) -> bool:
    """nc[i] is a statement nothing in its block runs after. `player:Kick()` is not: the code goes on."""
    tok = nc[i]
    if tok.kind == "keyword" and tok.value in ("return", "break", "continue"):
        return True
    if tok.value != "error" or tok.kind != "name" or not is_op(at(nc, i + 1), "("):
        return False
    first = i - 2 if i >= 2 and is_op(nc[i - 1], ".") and nc[i - 2].value == "_G" else i
    return not is_op(at(nc, first - 1), ".", ":") and statement_here(nc, first)


def outline(nc: list[Token]) -> list[tuple[int, str, bool]]:
    """(index, what happens there, does the `if` branch that closes there leave) for every token
    that opens, switches or closes a block.

    "open" starts a function, a loop body or a `repeat`, "do" a plain `do`. "if", "then", "elseif" and
    "else" are statements only, never an `if` expression.
    """
    return cached(nc, ("outline",), lambda: _outline(nc))


def _outline(nc: list[Token]) -> list[tuple[int, str, bool]]:
    spend(len(nc))
    steps: list[tuple[int, str, bool]] = []
    # one entry per open block: [kind, `if` expressions waiting for `then`, for `else`, leaves]
    stack: list[list] = [["open", 0, 0, False]]
    for i, tok in enumerate(nc):
        top = stack[-1]
        if tok.kind != "keyword" or tok.value in ("return", "break", "continue"):
            top[3] = top[3] or _stops(nc, i)
            continue
        word = tok.value
        if word in ("function", "repeat"):
            stack.append(["open", 0, 0, False])
            steps.append((i, "open", False))
        elif word in ("for", "while"):
            stack.append(["header", 0, 0, False])
        elif word == "do":
            if top[0] == "header":
                stack[-1] = ["open", 0, 0, False]
                steps.append((i, "open", False))
            else:
                stack.append(["do", 0, 0, False])
                steps.append((i, "do", False))
        elif word == "if":
            if stmt_if(nc, i):
                stack.append(["if", 0, 0, False])
                steps.append((i, "if", False))
            else:
                top[1] += 1
                top[2] += 1
        elif word == "then":
            if top[1]:
                top[1] -= 1
            elif top[0] == "if":
                stack[-1] = ["branch", 0, 0, False]
                steps.append((i, "then", False))
        elif word == "elseif":
            if top[2]:
                top[1] += 1
            elif top[0] == "branch":
                stack[-1] = ["if", 0, 0, False]
                steps.append((i, "elseif", top[3]))
        elif word == "else":
            if top[2]:
                top[2] -= 1
            elif top[0] == "branch":
                stack[-1] = ["branch", 0, 0, False]
                steps.append((i, "else", top[3]))
        elif word in ("end", "until") and len(stack) > 1:
            stack.pop()
            if top[0] != "header":  # `for x in y end`: broken code
                steps.append((i, "end", top[3]))
    return steps


def branches(nc: list[Token]) -> list[list[tuple[int, int, int, bool]]]:
    """Every `if` statement as its branches: (start of the condition, `then`, end, does it leave).

    The condition runs from just after the first index to the `then`. For an `else` both are the `else`.
    """
    return cached(nc, ("branches",), lambda: _branches(nc))


def _branches(nc: list[Token]) -> list[list[tuple[int, int, int, bool]]]:
    found: list[list[tuple[int, int, int, bool]]] = []
    stack: list[list] = []  # [the `if`'s branches, start of the condition, `then`]; the first is None for other blocks
    for i, what, left in outline(nc):
        if what in ("open", "do"):
            stack.append([None, i, i])
        elif what == "if":
            stack.append([[], i, None])
            found.append(stack[-1][0])
        elif what == "then":
            stack[-1][2] = i
        else:
            chain, start, then = stack[-1]
            if chain is not None and then is not None:
                chain.append((start, then, i, left))
            stack[-1][1:] = [i, i if what == "else" else None]
            if what == "end":
                stack.pop()
    return found


def block_end(nc: list[Token], k: int) -> int:
    """Where the block around nc[k] ends, or its `if` branch: the length of nc when nothing closes it."""
    return cached(nc, ("block ends",), lambda: _block_ends(nc))[bisect_left(outline(nc), (k + 1,))]


def _block_ends(nc: list[Token]) -> list[int]:
    """For the code before each step of the outline, and after the last one, where its block ends."""
    steps = outline(nc)
    spend(len(steps))
    words = [what for _, what, _ in steps]
    unclosed = sum(what in ("open", "do", "if") for what in words) - words.count("end")
    ends = [len(nc)] * (unclosed + 1)
    found = [len(nc)]
    for i, what, _ in reversed(steps):
        if what == "end":
            ends.append(i)
        elif what in ("elseif", "else"):
            ends[-1] = i
        elif what != "then":
            ends.pop()
        found.append(ends[-1])
    return found[::-1]


def covered(nc: list[Token], checks: list[int], falls: set[int], resets: list[int]) -> tuple[list[int], list[bool]]:
    """Where a check has run on every way to a token: (indices, whether it has from there on).

    `checks` are the places where one has just been made, `falls` every `then` whose condition is only
    false for a checked value, and at `resets` the value is replaced by an unchecked one. A check covers
    the rest of its own block and the blocks inside it. After an `if` it still holds when every branch
    that goes on made one; after a loop or a function it does not, because the body may not have run.
    """
    at_index, holds = [-1], [False]
    now = False
    # one entry per open block: what held before it; for an `if` also what holds where no condition
    # so far was true, what held at the end of each branch, and whether it has an `else`
    stack: list[list] = []
    # a check made before a loop may be gone when its body, with a reset in it, runs again
    lost = {start for starts in loops_around(nc, resets).values() for start in starts}
    steps = [(i, 0, what, left) for i, what, left in outline(nc)]
    steps += [(i, 1, "check", False) for i in checks] + [(i, 1, "reset", False) for i in resets]
    spend(len(steps))
    for i, _, what, left in sorted(steps):
        if what in ("check", "reset"):
            now = what == "check"
        elif what == "if":
            stack.append(["if", now, now, [], False])
        elif what in ("open", "do"):
            now = now and i not in lost
            stack.append([what, now])
            if nc[i].value == "function" and resets and i < max(resets):
                now = False  # it can run after the reset further down
        elif what == "then":
            stack[-1][2] = now or i in falls
        else:
            block = stack[-1]
            if block[0] == "if":
                if not left:
                    block[3].append(now)
                block[4] = block[4] or what == "else"
                now = block[2]
                if what == "end":
                    ends = block[3] if block[4] else [*block[3], now]
                    now = all(ends) if ends else block[1]
            elif block[0] == "open":
                now = block[1]
            if what == "end":
                stack.pop()
        if now != holds[-1]:
            at_index.append(i)
            holds.append(now)
    return at_index, holds


def loops_around(nc: list[Token], places: list[int]) -> dict[int, list[int]]:
    """Where the loops and functions around each place start, outermost first."""
    found: dict[int, list[int]] = {}
    around: list[tuple[str, int]] = []
    waiting = sorted(places, reverse=True)
    for i, what, _ in outline(nc) if places else ():
        while waiting and waiting[-1] < i:
            found[waiting.pop()] = [k for word, k in around if word == "open"]
            spend(len(around))
        if what in ("open", "do", "if"):
            around.append((what, i))
        elif what == "end":
            around.pop()
    return {**{k: [] for k in waiting}, **found}
