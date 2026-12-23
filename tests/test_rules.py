from __future__ import annotations

from pathlib import Path

import pytest

from remoteguard.config import load_config
from remoteguard.guards import is_guarded
from remoteguard.handlers import find_handlers
from remoteguard.rules import RULES, Finding, analyze
from remoteguard.scan import scan_path
from remoteguard.tokenizer import tokenize

FIXTURES = Path(__file__).parent / "fixtures" / "rules"


def run(src: str) -> list[Finding]:
    handlers = find_handlers(tokenize(src), "x.luau")
    lines = src.splitlines()
    return [f for h in handlers for f in analyze(h, lines)]


def run_file(path: Path) -> list[Finding]:
    src = path.read_text(encoding="utf-8")
    handlers = find_handlers(tokenize(src), path.name)
    assert handlers, f"no handler found in {path.name}"
    lines = src.splitlines()
    return [f for h in handlers for f in analyze(h, lines)]


def fixture_files():
    return sorted(FIXTURES.glob("RG00?_*.luau"))


def test_every_rule_has_enough_fixtures():
    names = [p.name for p in fixture_files()]
    for rule in RULES:
        assert sum(n.startswith(f"{rule}_unsafe_") for n in names) >= 3, rule
        assert sum(n.startswith(f"{rule}_safe_") for n in names) >= 3, rule


@pytest.mark.parametrize("path", fixture_files(), ids=lambda p: p.name)
def test_rule_fixtures(path):
    rule, kind = path.name.split("_")[:2]
    found = {f.rule for f in run_file(path)}
    if kind == "unsafe":
        assert found == {rule}
    else:
        assert rule not in found


def test_rules_table():
    assert {k: v[0] for k, v in RULES.items()} == {
        "RG001": "high", "RG002": "high", "RG003": "high", "RG004": "critical",
        "RG005": "medium", "RG006": "medium", "RG007": "low"}


def test_type_annotation_is_not_validation():
    src = (
        "local lastUsed = {}\n"
        "R.OnServerEvent:Connect(function(player: Player, amount: number)\n"
        "  if lastUsed[player] then return end\n"
        "  player.Character.Humanoid:TakeDamage(amount)\n"
        "end)\n"
    )
    findings = run(src)
    assert {f.rule for f in findings} == {"RG001", "RG002"}
    rg002 = next(f for f in findings if f.rule == "RG002")
    assert rg002.message.startswith("Client value 'amount'")


def test_rg002_says_client_number_when_typeof_checked():
    src = (
        "local lastUsed = {}\n"
        "R.OnServerEvent:Connect(function(player, amount)\n"
        "  if lastUsed[player] then return end\n"
        "  if typeof(amount) ~= \"number\" then return end\n"
        "  player.Character.Humanoid:TakeDamage(amount)\n"
        "end)\n"
    )
    (f,) = run(src)
    assert f.rule == "RG002"
    assert f.message.startswith("Client number 'amount'")


def test_rg002_recognizes_a_number_check_with_the_literal_first():
    src = (
        "local lastUsed = {}\n"
        "R.OnServerEvent:Connect(function(player, amount)\n"
        "  if lastUsed[player] then return end\n"
        "  if \"number\" ~= typeof(amount) then return end\n"
        "  player.Character.Humanoid:TakeDamage(amount)\n"
        "end)\n"
    )
    (f,) = run(src)
    assert f.rule == "RG002"
    assert f.message.startswith("Client number 'amount'")


def test_rg002_ignores_a_number_check_after_the_sink():
    src = (
        "local lastUsed = {}\n"
        "R.OnServerEvent:Connect(function(player, amount)\n"
        "  if lastUsed[player] then return end\n"
        "  player.Character.Humanoid:TakeDamage(amount)\n"
        "  if typeof(amount) ~= \"number\" then return end\n"
        "end)\n"
    )
    rg002 = next(f for f in run(src) if f.rule == "RG002")
    assert rg002.message.startswith("Client value 'amount'")


@pytest.mark.parametrize("check", [
    'if "nil" == type(amount) then return end',
    'if "string" == typeof(amount) then return end',
    'warn(typeof(amount), "number")',
])
def test_rg002_wording_needs_a_real_number_comparison(check):
    src = (
        "local lastUsed = {}\n"
        "R.OnServerEvent:Connect(function(player, amount)\n"
        "  if lastUsed[player] then return end\n"
        f"  {check}\n"
        "  player.Character.Humanoid:TakeDamage(amount)\n"
        "end)\n"
    )
    messages = [f.message for f in run(src) if f.rule == "RG002"]
    if check.startswith("warn"):
        assert messages, "RG002 must still fire"
    assert all(message.startswith("Client value 'amount'") for message in messages)


def test_rg002_still_reports_after_a_literal_first_non_number_check():
    src = (
        "local lastUsed = {}\n"
        "R.OnServerEvent:Connect(function(player, amount)\n"
        "  if lastUsed[player] then return end\n"
        "  if \"nil\" == type(amount) then return end\n"
        "  player.Character.Humanoid:TakeDamage(amount)\n"
        "end)\n"
    )
    assert "RG002" in {f.rule for f in run(src)}


def _rg001_hint(header: str, use: str = "store.Value = value") -> str:
    src = f"R.OnServerEvent:Connect(function({header})\n  {use}\nend)\n"
    return next(f for f in run(src) if f.rule == "RG001").hint


def test_rg001_hint_names_the_annotated_type():
    assert '~= "number"' in _rg001_hint("player, value: number", "stats.Value = value")
    assert '~= "string"' in _rg001_hint("player: Player, value: string")
    assert '~= "Vector3"' in _rg001_hint("player, other: number, value: Vector3")
    assert '~= "boolean"' in _rg001_hint("player, value: boolean, other: string")


def test_rg001_hint_keeps_the_placeholder_when_the_type_is_not_certain():
    for header in (
        "player, value",
        "player, value: number?",
        "player, value: number | string",
        "player, value: Part",
        "player, value: {number}",
        "player, value: (number) -> number",
        "player, value: Types.number",
        "player, value: Array<number>",
        "player, value: vector",
    ):
        assert '~= "expected"' in _rg001_hint(header), header


def test_rg001_hint_ignores_the_return_type():
    hint = _rg001_hint("player, value: number): (value: string) -> (")
    assert '~= "number"' in hint
    assert '~= "expected"' in _rg001_hint("player, value): (value: string) -> (")


def test_rg001_hint_skips_a_type_the_file_redefines():
    src = (
        "type Vector3 = { x: number }\n"
        "R.OnServerEvent:Connect(function(player, value: Vector3)\n"
        "  store.Value = value\n"
        "end)\n"
    )
    hint = next(f for f in run(src) if f.rule == "RG001").hint
    assert '~= "expected"' in hint


def test_rg001_hint_skips_a_generic_parameter_name():
    for src in (
        "local function onBuy<Vector3>(player, value: Vector3)\n  store.Value = value\nend\n"
        "R.OnServerEvent:Connect(onBuy)\n",
        "local function outer<string, T>()\n"
        "  R.OnServerEvent:Connect(function(player, value: string)\n    store.Value = value\n  end)\n"
        "end\n",
    ):
        hint = next(f for f in run(src) if f.rule == "RG001").hint
        assert '~= "expected"' in hint, src


def test_rg001_hint_survives_comparisons_elsewhere_in_the_file():
    src = (
        "local ok = a < b and c > d\n"
        "R.OnServerEvent:Connect(function(player, value: number)\n"
        "  store.Value = value\n"
        "end)\n"
    )
    hint = next(f for f in run(src) if f.rule == "RG001").hint
    assert '~= "number"' in hint


def test_rg001_hint_ignores_type_arguments_used_elsewhere():
    src = (
        "local items: List<number> = {}\n"
        "R.OnServerEvent:Connect(function(player, value: number)\n"
        "  store.Value = value\n"
        "end)\n"
    )
    hint = next(f for f in run(src) if f.rule == "RG001").hint
    assert '~= "number"' in hint


def test_rg001_hint_ignores_names_inside_a_generic_default():
    src = (
        "type Options<T = List<number>> = { value: T }\n"
        "R.OnServerEvent:Connect(function(player, value: number)\n"
        "  store.Value = value\n"
        "end)\n"
    )
    hint = next(f for f in run(src) if f.rule == "RG001").hint
    assert '~= "number"' in hint


@pytest.mark.parametrize("line", [
    "table.insert(flags, {score < cap, active})",
    "type F<T = typeof(if version < 20 then a else b)> = T",
])
def test_many_comparisons_do_not_use_up_the_analysis_budget(tmp_path, line):
    src = (line + "\n") * 900 + (
        "R.OnServerEvent:Connect(function(player, value: number)\n"
        "  store.Value = value\n"
        "end)\n"
    )
    (tmp_path / "Flags.server.luau").write_text(src, encoding="utf-8")
    result = scan_path(tmp_path, load_config(tmp_path))
    assert not result.warnings
    assert {f.rule for f in result.findings} >= {"RG001", "RG002", "RG005"}


def test_a_file_cut_off_inside_an_annotated_header_does_not_crash():
    for src in (
        "R.OnServerEvent:Connect(function(player, value: number",
        "R.OnServerEvent:Connect(function(player, value:",
        "R.OnServerEvent:Connect(function(player, value: number)",
    ):
        find_handlers(tokenize(src), "cut.server.luau")


def test_rg001_hint_reads_a_named_handler_function():
    src = (
        "local function onBuy(player, value: number)\n"
        "  stats.Value = value\n"
        "end\n"
        "R.OnServerEvent:Connect(onBuy)\n"
    )
    hint = next(f for f in run(src) if f.rule == "RG001").hint
    assert '~= "number"' in hint


def test_finding_fields_and_line():
    src = (
        "local cooldown = {}\n"
        "Remotes.Buy.OnServerEvent:Connect(function(player, qty)\n"
        "  cooldown[player] = os.clock()\n"
        "  local total = qty * 5\n"
        "end)\n"
    )
    (f,) = run(src)
    assert (f.rule, f.severity, f.path, f.line, f.remote) == ("RG001", "high", "x.luau", 4, "Remotes.Buy")
    assert f.snippet == "local total = qty * 5"
    assert "qty" in f.message and f.hint


def test_unknown_callee_is_low():
    src = (
        "local cooldown = {}\n"
        "R.OnServerEvent:Connect(function(player, item)\n"
        "  cooldown[player] = os.clock()\n"
        "  Inventory.add(player, item)\n"
        "end)\n"
    )
    (f,) = run(src)
    assert (f.rule, f.severity) == ("RG001", "low")


def test_local_function_callee_is_not_low():
    src = (
        "local cooldown = {}\n"
        "local function give(p, item) print(item:lower()) end\n"
        "R.OnServerEvent:Connect(function(player, item)\n"
        "  cooldown[player] = os.clock()\n"
        "  give(player, item)\n"
        "end)\n"
    )
    (f,) = run(src)
    assert (f.rule, f.severity) == ("RG001", "high")


def test_rg004_is_critical_and_not_exempted_by_guards():
    src = (
        "local cooldown = {}\n"
        "R.OnServerEvent:Connect(function(player, name)\n"
        "  cooldown[player] = os.clock()\n"
        "  if typeof(name) ~= 'string' then return end\n"
        "  require(game.ServerStorage[name])\n"
        "end)\n"
    )
    rg4 = [f for f in run(src) if f.rule == "RG004"]
    assert len(rg4) == 1 and rg4[0].severity == "critical" and rg4[0].line == 5


def test_one_finding_per_rule_and_param():
    src = (
        "local cooldown = {}\n"
        "R.OnServerEvent:Connect(function(player, n)\n"
        "  cooldown[player] = os.clock()\n"
        "  local a = n * 2\n"
        "  local b = n * 3\n"
        "end)\n"
    )
    assert len(run(src)) == 1


def test_shadowing_ends_tracking():
    src = (
        "local cooldown = {}\n"
        "R.OnServerEvent:Connect(function(player, n)\n"
        "  cooldown[player] = os.clock()\n"
        "  local n = 5\n"
        "  local a = n * 2\n"
        "end)\n"
    )
    assert run(src) == []


def test_comments_are_ignored():
    src = (
        "local cooldown = {}\n"
        "R.OnServerEvent:Connect(function(player, n)\n"
        "  cooldown[player] = os.clock()\n"
        "  -- n * 2 would be bad here\n"
        "end)\n"
    )
    assert run(src) == []


def test_rg005_line_is_binding_line_and_needs_client_param():
    src = "R.OnServerEvent:Connect(function(player, kind)\n  print(1)\nend)\n"
    (f,) = run(src)
    assert (f.rule, f.line, f.severity) == ("RG005", 1, "medium")
    assert run("R.OnServerEvent:Connect(function(player)\n  print(1)\nend)\n") == []


def test_rg006_line_is_call_line():
    src = "R.OnServerInvoke = function(player)\n  print(1)\n  return C:InvokeClient(player)\nend\n"
    (f,) = run(src)
    assert (f.rule, f.line) == ("RG006", 3)


def _body(src):
    (h,) = find_handlers(tokenize(src), "x.luau")
    return h.body


def test_is_guarded_api():
    body = _body(
        "R.OnServerEvent:Connect(function(player, n)\n"
        "  if typeof(n) ~= 'number' then return end\n"
        "  print(n * 2)\n"
        "end)\n")
    idx = [i for i, t in enumerate(body) if t.value == "n"][-1]
    assert is_guarded(body, "n", idx, "type") is True
    assert is_guarded(body, "n", idx, "bound") is False
    body = _body("R.OnServerEvent:Connect(function(player, n)\n  print(n * 2)\nend)\n")
    idx = [i for i, t in enumerate(body) if t.value == "n"][0]
    assert is_guarded(body, "n", idx, "type") is False


def test_guard_must_precede_use():
    src = (
        "local cooldown = {}\n"
        "R.OnServerEvent:Connect(function(player, n)\n"
        "  cooldown[player] = os.clock()\n"
        "  local a = n * 2\n"
        "  if typeof(n) ~= 'number' then return end\n"
        "end)\n"
    )
    assert [f.rule for f in run(src)] == ["RG001"]


def test_bounded_param_does_not_taint_derived_value():
    src = (
        "local lastUsed = {}\n"
        "R.OnServerEvent:Connect(function(player, itemName, amount)\n"
        "  lastUsed[player] = os.clock()\n"
        "  if type(itemName) ~= 'string' or type(amount) ~= 'number' then return end\n"
        "  if amount < 1 or amount > 99 then return end\n"
        "  local cost = Items[itemName].Price * amount\n"
        "  player.leaderstats.Coins.Value -= cost\n"
        "end)\n"
    )
    assert run(src) == []


def test_vararg_packing_is_not_a_use():
    src = (
        "local lastUsed = {}\n"
        "R.OnServerEvent:Connect(function(player, ...)\n"
        "  lastUsed[player] = os.clock()\n"
        "  local args = {...}\n"
        "end)\n"
    )
    assert run(src) == []


HELPER = (
    "local lastUsed = {}\n"
    "local function process(player, v)\n"
    "%s"
    "  print(v * 2)\n"
    "end\n"
    "R.OnServerEvent:Connect(function(player, v)\n"
    "  lastUsed[player] = os.clock()\n"
    "  process(player, v)\n"
    "end)\n"
)


def test_same_file_helper_with_guard_is_safe():
    assert run(HELPER % "  if typeof(v) ~= 'number' then return end\n") == []


def test_same_file_helper_without_guard_is_rg001_high():
    (f,) = run(HELPER % "")
    assert (f.rule, f.severity) == ("RG001", "high")


def test_same_file_method_helper_maps_args():
    src = (
        "local lastUsed = {}\n"
        "function Shop:buy(player, v)\n"
        "  if type(v) ~= 'number' then return end\n"
        "  print(v * 2)\n"
        "end\n"
        "R.OnServerEvent:Connect(function(player, v)\n"
        "  lastUsed[player] = os.clock()\n"
        "  Shop:buy(player, v)\n"
        "end)\n"
    )
    assert run(src) == []


def test_inverted_early_exit_is_not_a_guard():
    src = (
        "local lastUsed = {}\n"
        "R.OnServerEvent:Connect(function(player, v)\n"
        "  lastUsed[player] = os.clock()\n"
        "  if typeof(v) == 'number' then return end\n"
        "  print(v * 2)\n"
        "end)\n"
    )
    assert [f.rule for f in run(src)] == ["RG001"]
    ok = src.replace("== 'number'", "~= 'number'")
    assert run(ok) == []
    assert run(src.replace("typeof(v) == 'number'", "not (typeof(v) == 'number')")) == []
    assert [f.rule for f in run(src.replace("== 'number'", "== 'nil'"))] == ["RG001"]


def _ready_handler(body: str) -> str:
    return (
        "local lastUsed = {}\n"
        "Remote.OnServerEvent:Connect(function(player, ready, enabled)\n"
        "  if lastUsed[player] then return end\n" + body + "\nend)\n"
    )


@pytest.mark.parametrize("body", [
    "  if ready and enabled then print(1) end",
    "  if ready or enabled then print(1) end",
    "  if ready then print(1) elseif ready and enabled then print(2) end",
])
def test_last_operand_of_an_if_condition_is_only_tested(body):
    assert [f for f in run(_ready_handler(body)) if f.rule == "RG001"] == []


@pytest.mark.parametrize("body, names", [
    ("  if ready and enabled then x.Value = enabled end", {"enabled"}),
    ("  for i = 1, enabled do end", {"enabled"}),
    ("  local v = ready and enabled", {"enabled"}),
    ("  local v = ready or enabled", {"ready", "enabled"}),
])
def test_values_used_beyond_an_if_test_still_flag(body, names):
    found = {f.message.split("'")[1] for f in run(_ready_handler(body)) if f.rule == "RG001"}
    assert found == names
