"""Small scripts modelled on patterns found in open-source Roblox games.

Each file starts with `-- expect: RULE@LINE:SEVERITY ...` (or `-- expect: none`) and the
scan must report exactly those findings, so false alarms, misses and severity changes fail.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from remoteguard.config import load_config
from remoteguard.scan import scan_path

FIXTURES = Path(__file__).parent / "fixtures" / "realworld"


def _expected(path: Path) -> set[tuple[str, int, str]]:
    first = path.read_text(encoding="utf-8").splitlines()[0]
    assert first.startswith("-- expect:"), path.name
    words = first.removeprefix("-- expect:").split()
    if words == ["none"]:
        return set()
    out = set()
    for word in words:
        rule, rest = word.split("@")
        line, severity = rest.split(":")
        out.add((rule, int(line), severity))
    return out


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.luau")), ids=lambda p: p.stem)
def test_realworld_pattern(path, tmp_path):
    target = tmp_path / path.name
    target.write_bytes(path.read_bytes())
    result = scan_path(target, load_config(tmp_path))
    assert result.handlers, f"no handler found in {path.name}"
    assert {(f.rule, f.line, f.severity) for f in result.findings} == _expected(path)


def _handlers(src: str):
    from remoteguard.handlers import find_handlers
    from remoteguard.tokenizer import tokenize

    return find_handlers(tokenize(src), "x.luau")


def test_late_binding_skips_ambiguous_tables_and_fields():
    body = "\n  store.Value = amount\nend\n"
    for src in (
        # The inner table reuses the outer name, so `M.buy` could be either one.
        "local M = {}\nfunction M.init()\n  R.OnServerInvoke = M.buy\nend\n"
        "do\n  local M = {}\n  function M.buy(player, amount)" + body + "end\n",
        # The field is replaced after its definition.
        "local M = {}\nfunction M.init()\n  R.OnServerInvoke = M.buy\nend\n"
        "function M.buy(player, amount)" + body + "M.buy = other\n",
        # A colon method would receive the player as self.
        "local M = {}\nfunction M.init()\n  R.OnServerInvoke = M.buy\nend\n"
        "function M:buy(player, amount)" + body,
        # The field is replaced through a string key.
        "local M = {}\nfunction M.init()\n  R.OnServerInvoke = M.buy\nend\n"
        "function M.buy(player, amount)" + body + "M[\"buy\"] = other\n",
        "local M = {}\nfunction M.init()\n  R.OnServerInvoke = M.buy\nend\n"
        "function M.buy(player, amount)" + body + "M['buy'] = other\n",
        # The table name is assigned again, here in a multiple assignment.
        "local M = {}\nfunction M.init()\n  R.OnServerInvoke = M.buy\nend\n"
        "function M.buy(player, amount)" + body + "local a\na, M = 1, {}\n",
        # The same reassignments inside a function stored in a table are still reassignments.
        "local M = {}\nfunction M.init()\n  R.OnServerInvoke = M.buy\nend\n"
        "function M.buy(player, amount)" + body + "local hooks = { reset = function() g(); M = {} end }\n",
        "local M = {}\nfunction M.init()\n  R.OnServerInvoke = M.buy\nend\n"
        "function M.buy(player, amount)" + body + "local hooks = { function() if x then a, M = 1, {} end end }\n",
        # An if-expression in a table has no `end`, so the table still closes at its brace.
        "local M = {}\nfunction M.init()\n  R.OnServerInvoke = M.buy\nend\n"
        "function M.buy(player, amount)" + body + "x = { v = if a then 1 else 2 }\ng(); M = {}\n",
    ):
        assert _handlers(src) == [], src


def test_late_binding_survives_table_keys_and_other_string_keys():
    body = "\n  store.Value = amount\nend\n"
    start = "local M = {}\nfunction M.init()\n  R.OnServerInvoke = M.buy\nend\nfunction M.buy(player, amount)" + body
    for tail in (
        "local Registry = { M = M }\n",  # a key named M is not a second table M
        "local Registry = { other = 1, M = M; N = M }\n",
        "return { M = M }\n",
        "M[\"sell\"] = other\n",  # a different field
        "local t = {}\nt[\"buy\"] = other\n",  # a different table
        "M[\"buy.extra\"] = other\n",  # a literal key with a dot is not the field
        "local hooks = { run = function() for _, v in t do f(v) end end, M = M }\n",
        "local opts = { v = if a then 1 else 2, M = M }\n",
        "local opts = { run = function() local v = if a then 1 else 2 end, M = M }\n",
    ):
        found = _handlers(start + tail)
        assert [h.remote for h in found] == ["R"], tail


def test_nested_instance_new_calls_stay_within_the_work_limit():
    import time

    from remoteguard.config import Config
    from remoteguard.scan import scan_path

    # The client value sits in every call's argument list, which once took minutes.
    nested = "Instance.new('P', x, " * 600 + "1" + ")" * 600
    src = "R.OnServerEvent:Connect(function(player, x)\n  local a = " + nested + "\nend)\n"
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "deep.luau"
        path.write_text(src, encoding="utf-8")
        started = time.monotonic()
        scan_path(path, Config())
        assert time.monotonic() - started < 20


def test_deeply_parenthesised_parents_stay_within_the_work_limit():
    from remoteguard.config import Config
    from remoteguard.scan import scan_path
    import tempfile

    parent = "(" * 100 + "parent" + ")" * 100
    handler = (
        "R{i}.OnServerEvent:Connect(function(player, parent)\n"
        "  if typeof(parent) ~= 'Instance' then return end\n"
        "  Instance.new('Attachment', " + parent + ")\nend)\n"
    )
    src = "".join(handler.replace("{i}", str(i)) for i in range(400))
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "parens.luau"
        path.write_text(src, encoding="utf-8")
        result = scan_path(path, Config())
    assert not result.warnings
    assert sum(f.rule == "RG003" and f.severity == "medium" for f in result.findings) == 400


def test_repeated_casts_outside_a_call_stay_within_the_work_limit():
    from remoteguard.config import Config
    from remoteguard.scan import scan_path
    import tempfile

    casts = "  value = parent :: Instance\n" * 400
    src = "R.OnServerEvent:Connect(function(player, parent)\n  if typeof(parent) ~= 'Instance' then return end\n" + casts + "end)\n"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "casts.luau"
        path.write_text(src, encoding="utf-8")
        result = scan_path(path, Config())
    assert not result.warnings


def test_tag_service_aliases_need_the_service_alone():
    from remoteguard.rules import tag_services_for_file
    from remoteguard.tokenizer import tokenize

    service = 'game:GetService("CollectionService")'
    src = "\n".join([
        f"local A = {service}",
        f"local B: CollectionService = {service} :: CollectionService;",
        "local C = game.CollectionService",
        "@native",
        "local function fast() end",
        f"local D = {service}, nil",
        f"local E = {service} and custom",
        f"local F = {service}:GetTagged('V')[1]",
        f"local G = {service} .. ''",
        f"local H = other.{service}",
        f"-- local I = {service}",
    ])
    assert tag_services_for_file(tokenize(src)) == {"CollectionService", "A", "B", "C", "D"}


def test_tag_service_lookup_is_paid_once_per_file():
    from remoteguard.config import Config
    from remoteguard.scan import scan_path
    import tempfile

    handler = (
        "R{i}.OnServerEvent:Connect(function(player, chest)\n"
        "  if typeof(chest) ~= 'Instance' then return end\n"
        "  if Tags:HasTag(chest, 'Chest') then rewards.give(player) end\nend)\n"
    )
    padding = "local filler = {" + ", ".join(f"'{n}'" for n in range(150_000)) + "}\n"
    src = (
        "local Tags = game:GetService('CollectionService')\n" + padding
        + "".join(handler.replace("{i}", str(i)) for i in range(40))
        + "Last.OnServerEvent:Connect(function(player, obj)\n  obj.Parent = nil\nend)\n"
    )
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "big.luau"
        path.write_text(src, encoding="utf-8")
        result = scan_path(path, Config())
    assert not result.warnings
    assert result.handlers == 41
    assert ("RG003", "high", "Last") in {(f.rule, f.severity, f.remote) for f in result.findings}


def test_long_line_of_typed_locals_scans_quickly():
    import time

    from remoteguard.config import Config
    from remoteguard.scan import scan_path
    import tempfile

    src = "local x: " * 12_000 + "\nR.OnServerEvent:Connect(function(player, chest)\n  Tags:HasTag(chest, 'T')\nend)\n"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "line.luau"
        path.write_text(src, encoding="utf-8")
        started = time.monotonic()
        scan_path(path, Config())
        assert time.monotonic() - started < 10


def test_many_fixed_tables_stay_within_the_work_limit():
    from remoteguard.config import Config
    from remoteguard.scan import scan_path
    import tempfile

    tables = "".join(f"local T{i} = {{ a = 1 }}\nlocal v{i} = T{i}.a\n" for i in range(5_000))
    src = tables + "R.OnServerInvoke = function(player, id)\n  local item = T1[id]\n  if not item then return end\n  return id .. 'x'\nend\n"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "tables.luau"
        path.write_text(src, encoding="utf-8")
        result = scan_path(path, Config())
    assert not result.warnings
    assert result.handlers == 1 and not [f for f in result.findings if f.rule == "RG001"]


def test_long_lists_of_table_reads_stay_within_the_work_limit():
    from remoteguard.config import Config
    from remoteguard.scan import scan_path
    import tempfile

    reads = ", ".join(['T["Speed"]'] * 3_000)
    src = (
        "local T = { Speed = 1 }\nlocal values = { " + reads + " }\n"
        "R.OnServerInvoke = function(player, id)\n  local item = T[id]\n  if not item then return end\n  return id .. 'x'\nend\n"
        "S.OnServerEvent:Connect(function(player, amount)\n  store.Value = amount\nend)\n"
    )
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "reads.luau"
        path.write_text(src, encoding="utf-8")
        result = scan_path(path, Config())
    assert not result.warnings
    assert result.handlers == 2
    assert ("RG001", "S") in {(f.rule, f.remote) for f in result.findings}


def test_many_checked_attribute_reads_stay_within_the_work_limit():
    from remoteguard.config import Config
    from remoteguard.scan import scan_path
    import tempfile

    reads = "".join(f"  local a{i} = chest:GetAttribute('A{i}')\n" for i in range(70))
    src = (
        "A.OnServerEvent:Connect(function(player, chest)\n"
        "  if typeof(chest) ~= 'Instance' or not chest:IsA('Model') then return end\n" + reads + "end)\n"
        "B.OnServerEvent:Connect(function(player, amount)\n  store.Value = amount\nend)\n"
    )
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "reads.luau"
        path.write_text(src, encoding="utf-8")
        result = scan_path(path, Config())
    assert not result.warnings
    assert ("RG001", "high") in {(f.rule, f.severity) for f in result.findings}



def test_assignment_check_reads_a_long_line_once():
    from remoteguard.guards import _assigned_after
    from remoteguard.tokenizer import tokenize
    import time

    nc = [t for t in tokenize("print(p); " * 5_000 + "\nx = 1\n") if t.kind != "comment"]
    start = time.perf_counter()
    assert not _assigned_after(nc, "p", 0)
    assert time.perf_counter() - start < 5
    same_line = [t for t in tokenize("print(p); p = 2\n") if t.kind != "comment"]
    assert _assigned_after(same_line, "p", 0)
    field = [t for t in tokenize("print(t.p)\nt.p = 2\n") if t.kind != "comment"]
    assert not _assigned_after(field, "p", 0)


def test_long_parent_fallbacks_stay_within_the_work_limit():
    from remoteguard.config import Config
    from remoteguard.scan import scan_path
    import tempfile

    tail = " or ".join(["workspace"] * 3_000)
    src = (
        "R.OnServerEvent:Connect(function(player, parent)\n"
        f"  Instance.new(\"Part\", parent or {tail})\n"
        "end)\n"
    )
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "fallback.luau"
        path.write_text(src, encoding="utf-8")
        result = scan_path(path, Config())
    assert not result.warnings
    assert ("RG003", 2) in {(f.rule, f.line) for f in result.findings}


def test_many_reads_of_one_value_stay_within_the_work_limit():
    from remoteguard.config import Config
    from remoteguard.scan import scan_path
    import tempfile

    reads = "\n".join("  foo(id, 1)\n  local x = id .. \"a\"\n  player:GetAttribute(id)" for _ in range(1_000))
    checked = 'R.OnServerEvent:Connect(function(player, id)\n  if typeof(id) ~= "string" then return end\n' + reads + "\nend)\n"
    unchecked = "S.OnServerEvent:Connect(function(player, id)\n" + reads + "\nend)\n"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "reads.luau"
        path.write_text(checked + unchecked, encoding="utf-8")
        result = scan_path(path, Config())
    assert not result.warnings
    assert result.handlers == 2
    assert {(f.rule, f.remote) for f in result.findings if f.rule == "RG001"} == {("RG001", "S")}


def test_enclosing_parens_matches_a_backward_scan():
    from remoteguard.tokenizer import tokenize
    from remoteguard.tokutil import enclosing_parens, is_op

    def backward(nc, u):
        depth, found = 0, []
        for k in range(u - 1, -1, -1):
            if is_op(nc[k], ")"):
                depth += 1
            elif is_op(nc[k], "("):
                if depth == 0:
                    found.append(k)
                else:
                    depth -= 1
        return found

    for src in ("f(a, g(b, (c)), d)", "a ) ( b ( c", "((x)) y ( z", "f(", ")", "f(a)(b)", "x"):
        nc = [t for t in tokenize(src) if t.kind != "comment"]
        for u in range(len(nc) + 1):
            assert list(enclosing_parens(nc, u)) == backward(nc, u), (src, u)


@pytest.mark.parametrize("body", [
    "\n".join("  if p end" for _ in range(12_000)),
    "  if " + " and ".join(["p"] * 20_000) + " then return end\n" + "\n".join("  foo(p)" for _ in range(3_000)),
    '  if typeof(p) == "number" then foo(p)\n'
    + "\n".join(f"  elseif x == {i} then foo(1)" for i in range(8_000))
    + "\n  else\n" + "\n".join("    foo(p)" for _ in range(8_000)) + "\n  end",
], ids=["if-without-then", "long-condition", "long-elseif-chain"])
def test_pathological_if_shapes_stop_quickly(body):
    from remoteguard.config import Config
    from remoteguard.scan import scan_path
    import tempfile
    import time

    src = "R.OnServerEvent:Connect(function(player, p)\n" + body + "\nend)\n"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "shapes.luau"
        path.write_text(src, encoding="utf-8")
        start = time.perf_counter()
        scan_path(path, Config())
        assert time.perf_counter() - start < 10
