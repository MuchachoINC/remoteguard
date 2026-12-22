"""A type check inside an expression covers exactly the parts that are skipped when it fails."""

from __future__ import annotations

import itertools
import random

import pytest

from remoteguard.config import load_config
from remoteguard.inline import inline_checked
from remoteguard.scan import scan_path
from remoteguard.tokenizer import tokenize
from remoteguard.tokutil import strip, uses


def _covered(source: str) -> str:
    """One letter per read of `id`, outside `typeof(id)` itself: Y when the check covers it."""
    nc = strip(tokenize(source))
    return "".join("Y" if inline_checked(nc, "id", u) else "n" for u in uses(nc, "id")
                   if nc[u - 2].value not in ("typeof", "type"))


@pytest.mark.parametrize("source, covered", [
    # the branch or operand the check leads to, and nothing else
    ('x = if type(id) == "number" then id else id', "Yn"),
    ('x = if typeof(id) ~= "number" then id else id', "nY"),
    ('x = type(id) == "table" and id or id', "Yn"),
    ('x = type(id) ~= "table" or id', "Y"),
    ('x = type(id) ~= "table" or id.a or id', "YY"),
    ('x = typeof(id) == "string" and if y or z then id else id', "YY"),
    ('x = "number" == type(id) and id + 1 or 0', "Y"),
    ('return if typeof(id) == "string" and LIST[id] then id else nil', "YY"),
    ('x = if typeof(id) == "number" and id > 0 then id elseif y then id else id', "YYnn"),
    ('x = if typeof(id) ~= "number" then id elseif id > 3 then id else id', "nYYY"),
    ('x = if y then id elseif typeof(id) == "number" then id else id', "nYn"),
    ('x = if typeof(id) == "string" then if y then id else id else id', "YYn"),
    ('x = if y then if typeof(id) == "string" then id else id else id', "Ynn"),
    ('x = if typeof(id) ~= "string" then if y then id else id else id', "nnY"),
    ('x = if typeof(id) == "string"\n\tthen id\n\telse id', "Yn"),
    ('f(typeof(id) == "number" and id, id)', "Yn"),
    ('x = { a = typeof(id) == "number" and id, b = id }', "Yn"),
    ('x = (typeof(id) == "number" and id) or id', "Yn"),
    ('x = typeof(id) == "number" and f(g(id), { id }, t[id])', "YYY"),
    # `or` beside the check, or a check that can be false for another reason
    ('x = if typeof(id) == "number" or y then id else id', "nn"),
    ('x = if typeof(id) ~= "number" or id < 0 then id else id', "YnY"),
    ('x = if typeof(id) ~= "number" and id < 0 then id else id', "nnn"),
    ('x = if (y or z) and typeof(id) == "string" then id else nil', "Y"),
    ('x = if y or typeof(id) == "string" then id else nil', "n"),
    ('x = if y or typeof(id) ~= "string" then id else id', "nY"),
    # `not` only turns the check around when it applies to the whole comparison
    ('x = if not (typeof(id) == "number" and id > 0) then id else id', "YnY"),
    ('x = not typeof(id) == "number" or id > 0', "n"),
    # part of a longer comparison, a call argument, another value, or no fixed type
    ('x = typeof(id) == "number" == y and id', "n"),
    ('x = "a" .. typeof(id) == "number" and id', "n"),
    ('x = f(typeof(id) == "number") and id', "n"),
    ('x = typeof(other) == "number" and id', "n"),
    ('x = typeof(id.kind) == "number" and id', "n"),
    ('x = typeof(id) == kind and id', "n"),
    ('x = typeof(id) == `{kind}` and id', "n"),
    ('x = typeof(id) == "nil" and id', "n"),
    # the expression ends where the next statement starts
    ('local ok = typeof(id) == "number" and ready\ngive(id)', "n"),
    ('local ok = typeof(id) == "number" and ready give(id)', "n"),
    ('local ok = typeof(id) == "number" and ready; give(id)', "n"),
    ('local ok = typeof(id) == "number" and ready if y then give(id) end', "n"),
    ('local ok = typeof(id) == "table" and id :: Array<string>\ngive(id)', "Yn"),
    ('local ok = typeof(id) == "table" and id :: string?\ngive(id)', "Yn"),
    ('local ok = typeof(id) == "table" and y :: Array<string> give(id)', "n"),
    ('local ok = typeof(id) == "number" and y >\nid', "n"),  # a `>` that ends a line may end a type
    ('local n = 0 if typeof(id) == "number" then n = 1 end give(id)', "n"),
    # a function can run later, after the value changed
    ('x = typeof(id) == "number" and function() give(id) end', "n"),
    ('x = typeof(id) == "number" and f(function() give(id) end)', "n"),
    ('id = type(id) == "table" and id or function() give(id) end\ngive(id)', "Ynn"),
    ('id = type(id) == "table" and id or f(function() end, id)\ngive(id)', "Ynn"),
    # the checked value replaces the raw one, until the block ends or it changes again
    ('id = type(id) == "table" and id or {}\ngive(id)', "YY"),
    ('id = if type(id) ~= "string" then nil else id\ngive(id)', "YY"),
    ('id = type(id) == "table" and id or {}\nlocal n = if y then 1 elseif z then 2 else 3\ngive(id)', "YY"),
    ('if y then id = type(id) == "table" and id or {} else give(id) end', "Yn"),
    ('if y then id = type(id) == "table" and id or {} n = if z then 1 else 2 else give(id) end', "Yn"),
    ('if y then id = type(id) == "table" and id or {} n = if z then if w then 1 else 2 else 3 else give(id) end', "Yn"),
    ('if y then id = type(id) == "table" and id or {} n = if z then 1 else if w then 2 else 3 else give(id) end', "Yn"),
    ('id = type(id) == "table" and id or id\ngive(id)', "Ynn"),
    ('id = type(id) == "table" and id.kind or {}\ngive(id)', "Yn"),
    ('id = if type(id) == "table" then (id).kind else {}\ngive(id)', "Yn"),
    ('id = if type(id) == "table" then ((id :: any))[1] else {}\ngive(id)', "Yn"),
    ('id = type(id) == "string" and id:lower() or ""\ngive(id)', "YY"),
    ('id = type(id) == "table" and id or {}\nid = raw\ngive(id)', "Yn"),
    ('defer(function()\nid = raw end)\nid = type(id) == "table" and id or {}\nwait()\ngive(id)', "Yn"),
    ('pcall(function()\nid = type(id) == "table" and id or {}\ngive(id) end)', "YY"),
    ('if y then id = type(id) == "table" and id or {} end\ngive(id)', "Yn"),
    ('give(id)\nid = type(id) == "table" and id or {}', "nY"),
    ('player.id = type(id) == "table" and id or {}\ngive(id)', "Yn"),
    ('player.\nid = type(id) == "table" and id or {}\ngive(id)', "Yn"),
])
def test_which_reads_a_check_covers(source, covered):
    assert _covered(source) == covered


def _expression(rng: random.Random, depth: int):
    """A random Luau expression as (kind, source, tree). In the tree a string is a `typeof(id)`
    comparison, None is a read of id and a number is some other value."""
    kind = rng.choice(["and", "or", "and", "or", "if", "not", "call"] if depth else ["check", "read", "other"])
    if kind == "check":
        op = rng.choice(["==", "~="])
        return kind, f'typeof(id) {op} "{rng.choice(["string", "table"])}"', op
    if kind == "read":
        return kind, "id", None
    if kind == "other":
        n = rng.randrange(3)
        return kind, "abc"[n], n
    parts = [_expression(rng, rng.randrange(depth)) for _ in range({"if": 3, "not": 1}.get(kind, 2))]
    needs = {"and": ("or", "if"), "or": ("if",), "not": ("and", "or", "if", "check")}.get(kind, ())
    text = [f"({s})" if k in needs or rng.random() < 0.2 else s for k, s, _ in parts]
    source = {"and": "{} and {}", "or": "{} or {}", "not": "not {}", "call": "f({}, {})",
              "if": "if {} then {} else {}"}[kind].format(*text)
    return kind, source, (kind, *(tree for _, _, tree in parts))


def _run(tree, values, truthy: bool, counter, reached: set[int], live: bool = True) -> bool:
    """Evaluate the tree as Luau would when typeof(id) is a type no check asks for. Every read of
    id gets a number in source order; `reached` collects the ones that really happen."""
    if tree is None:
        n = next(counter)
        if live:
            reached.add(n)
        return truthy
    if isinstance(tree, str):
        return tree == "~="
    if isinstance(tree, int):
        return values[tree]
    kind, first, *rest = tree
    a = _run(first, values, truthy, counter, reached, live)
    if kind == "not":
        return not a
    if kind == "if":
        b = _run(rest[0], values, truthy, counter, reached, live and a)
        c = _run(rest[1], values, truthy, counter, reached, live and not a)
        return b if a else c
    goes_on = kind == "call" or a == (kind == "and")
    b = _run(rest[0], values, truthy, counter, reached, live and goes_on)
    return True if kind == "call" else b if goes_on else a


def test_a_covered_read_is_never_reached_with_the_wrong_type():
    rng = random.Random(20261222)
    covered_reads = 0
    for _ in range(3000):
        _, source, tree = _expression(rng, 4)
        covered = _covered(f"x = {source}")
        reached: set[int] = set()
        for *values, truthy in itertools.product([False, True], repeat=4):
            _run(tree, values, truthy, itertools.count(), reached)
        wrong = [n for n, c in enumerate(covered) if c == "Y" and n in reached]
        assert not wrong, f"read {wrong} of id is reached with the wrong type in: {source}"
        covered_reads += covered.count("Y")
    assert covered_reads > 200  # the sample really holds covered reads


@pytest.mark.parametrize("body, lines", [
    ('local n = if type(id) == "number" then id else 0\nBank.give(player, n)', []),
    ('local n = if type(id) == "number" then id else 0\nBank.give(player, id)', [5]),
    ('id = type(id) == "table" and id or {}\nBank.give(player, id.item)', []),
])
def test_rg001_uses_the_check(body, lines, tmp_path):
    target = tmp_path / "Shop.server.luau"
    target.write_text("local Bank = require(script.Bank)\nlocal remote = game.ReplicatedStorage.Buy\n"
                      f"remote.OnServerEvent:Connect(function(player, id)\n{body}\nend)\n", encoding="utf-8")
    assert [f.line for f in scan_path(target, load_config(tmp_path)).findings if f.rule == "RG001"] == lines
