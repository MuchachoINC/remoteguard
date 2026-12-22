"""Guards that nearly match must not silence a finding, and the real ones must.

Every "near" row differs from a working guard by one detail: another value, a field with the same
name, the wrong order, or a branch that does not leave the handler.
"""

from __future__ import annotations

import pytest

from remoteguard.config import load_config
from remoteguard.scan import scan_path

SCRIPT = """local Bank = require(script.Bank)
local ITEMS = {{ sword = 1, bow = 2 }}
local remote = game.ReplicatedStorage.Buy
remote.OnServerEvent:Connect(function(player, id, other, part)
{body}
end)
"""
IS_NUMBER = 'if typeof(id) ~= "number" then return end\n'
TAGS = 'local Tags = game:GetService("CollectionService")\n'
GIVE = "\nBank.give(player, id)"
PAY = "\nplayer.leaderstats.Coins.Value += id"
POSITIVE = 'if typeof(id) ~= "number" or id <= 0 then return end\n'
DESTROY = "\npart:Destroy()"


def _rules(folder, body: str) -> set[str]:
    target = folder / "Shop.server.luau"
    target.write_text(SCRIPT.format(body=body), encoding="utf-8")
    return {f.rule for f in scan_path(target, load_config(folder)).findings}


NEAR_RG001 = [
    'if typeof(other) ~= "number" then return end' + GIVE,
    'if typeof(id.kind) ~= "number" then return end' + GIVE,
    'if typeof(player.id) ~= "number" then return end' + GIVE,
    'if typeof(id) ~= "number" then print("bad") end' + GIVE,
    'if typeof(id) ~= "number" then if other then return end end' + GIVE,
    'if typeof(id) ~= "number" then task.spawn(function() return end) end' + GIVE,
    'if typeof(id) ~= "number" then log.error("x") end' + GIVE,
    'if typeof(id) ~= "number" then log:error("x") end' + GIVE,
    'if typeof(id) ~= "number" then local error = 1 end' + GIVE,
    'if typeof(id) ~= "number" then local Kick = 1 end' + GIVE,
    'if typeof(id) ~= "number" then player.id = 0 end' + GIVE,
    'if typeof(id) ~= "number" then other = 0 end' + GIVE,
    GIVE + '\nif typeof(id) ~= "number" then return end',
    'if typeof(id) == "number" then print(1) end' + GIVE,
    'if "typeof(id)" ~= "number" then return end' + GIVE,
    'assert(typeof(other) == "number")' + GIVE,
    GIVE + '\nassert(typeof(id) == "number")',
    'if not t.number(other) then return end' + GIVE,
    'player.id = tonumber(id)' + GIVE,
    'other = tonumber(id)' + GIVE,
    GIVE + '\nid = tonumber(id)',
    'if not table.find(ITEMS, other) then return end' + GIVE,
    'if not table.find(ITEMS, other.id) then return end' + GIVE,
    'if id == nil then return end' + GIVE,
    'local item = ITEMS[other]\nif not item then return end' + GIVE,
    'local item = ITEMS[id]\nif not other then return end' + GIVE,
    'local item = ITEMS[id]\nif item ~= nil then return end' + GIVE,
    'local item = ITEMS[id]\nif item == other then return end' + GIVE,
    'local item = ITEMS["id"]\nif not item then return end' + GIVE,
    'local item = ITEMS[id].cost\nif not item then return end' + GIVE,
    'item = ITEMS[id]\nif not item then return end' + GIVE,
    'local item = ITEMS[id]\nif not item and other then return end' + GIVE,
    'local item = ITEMS[id]\nif not item then return else print(1) end' + GIVE,
    'local item = ITEMS[id]\nwhile not item do return end' + GIVE,
]
REAL_RG001 = [
    'if typeof(id) ~= "number" then return end' + GIVE,
    'if typeof(id) ~= "number" then error("bad") end' + GIVE,
    'if typeof(id) ~= "number" then player:Kick("bad") return end' + GIVE,
    'if typeof(id) ~= "number" then _G.error("bad") end' + GIVE,
    'if typeof(id) ~= "number" then id = 0 end' + GIVE,
    'if other then if typeof(id) ~= "number" then return end' + GIVE + ' end',
    'local item = ITEMS[id]\nif not item then return end' + GIVE,
    'local item = ITEMS[id]\nif item == nil then return end' + GIVE,
    'local item = ITEMS[id]\nif nil == item then return end' + GIVE,
    'if not t.number(id) then return end' + GIVE,
    'id = tonumber(id)' + GIVE,
    'id = if other then tostring(id) else ""' + GIVE,
    'if not (typeof(id) == "number") then return end' + GIVE,
    'if table.find(ITEMS, id) == nil then return end' + GIVE,
]

NEAR_RG002 = [
    'if typeof(id) ~= "number" then return end' + PAY,
    'if typeof(id) ~= "number" or other < 1 or other > 5 then return end' + PAY,
    'if typeof(id) ~= "number" or player.id > 5 then return end' + PAY,
    'if typeof(id) ~= "number" then return end\nother = math.clamp(id, 1, 5)' + PAY,
    'if typeof(id) ~= "number" then return end' + PAY + '\nid = math.clamp(id, 1, 5)',
    # only zero and negative numbers are stopped
    POSITIVE + PAY,
    'if typeof(id) ~= "number" or id ~= id or 1 > id or id % 1 ~= 0 then return end' + PAY,
    'if typeof(id) == "number" and id > 0 then' + PAY + ' end',
    'assert(typeof(id) == "number" and id >= 1)' + PAY,
    'if typeof(id) ~= "number" then return end\nif id < 0 then id = math.abs(id) end' + PAY,
    POSITIVE + 'id = math.floor(id * 2)' + PAY,
    POSITIVE + 'if player.leaderstats.Coins.Value <= 0 then return end' + PAY,
    POSITIVE + 'if other == 1 then print(1) end' + PAY,
    'if typeof(id) ~= "number" then return end\nlocal pay = id * 5\nif pay <= 0 then return end\n'
    'player.leaderstats.Coins.Value += pay',
]
REAL_RG002 = [
    'if typeof(id) ~= "number" or id < 1 or id > 5 then return end' + PAY,
    'if typeof(id) ~= "number" or 1 > id or 5 < id then return end' + PAY,
    'if typeof(id) ~= "number" then return end\nif id > 5 then id = 5 end' + PAY,
    'if typeof(id) ~= "number" then return end\nid = math.clamp(id, 1, 5)' + PAY,
    # anything else that tests the value, or something worked out from it, may be the limit
    POSITIVE + 'if id > 100 then return end' + PAY,
    POSITIVE + 'if id > 100 then id = 100 end' + PAY,
    POSITIVE + 'if player.leaderstats.Coins.Value < id then return end' + PAY,
    POSITIVE + 'if player.leaderstats.Coins.Value - id < 0 then return end' + PAY,
    POSITIVE + 'local cost = id * 5\nif coins < cost then return end' + PAY,
    POSITIVE + 'local cost\ncost = id * 5\nif coins < cost then return end' + PAY,
    POSITIVE + 'if not Bank.canAfford(player, id) then return end' + PAY,
    POSITIVE + 'local ok, why = Bank.pay(player, id)\nif why then return end' + PAY,
    POSITIVE + 'id = Bank.limit(id)' + PAY,
    POSITIVE + 'id = if id > 5 then 5 else id' + PAY,
    POSITIVE + 'id = id > 5 and 5 or id' + PAY,
    POSITIVE + 'id = Bank.limit { id }' + PAY,
    POSITIVE + 'id = 5' + PAY,
    POSITIVE + 'player.leaderstats.Coins.Value += math.min(id, 5)',
    'if typeof(id) == "number" and id > 0 and id <= 5 then' + PAY + ' end',
    'if typeof(id) == "number" and id > 0 then print(1) else' + PAY + ' end',
    'if typeof(id) == "number" and id <= 1 then' + PAY + ' end',
    'if typeof(id) ~= "number" or id < 0 or id > 1 then return end' + PAY,
]

NEAR_RG003 = [
    'if typeof(part) ~= "Instance" then return end' + DESTROY,
    'if typeof(part) ~= "Instance" or not other:IsDescendantOf(player.Character) then return end' + DESTROY,
    'if typeof(part) ~= "Instance" or not player.part:IsDescendantOf(workspace) then return end' + DESTROY,
    'if typeof(part) ~= "Instance" or part.Parent == nil then return end' + DESTROY,
    'if typeof(part) ~= "Instance" or nil == part.Parent then return end' + DESTROY,
    'if typeof(part) ~= "Instance" or part == nil then return end' + DESTROY,
    'if typeof(part) ~= "Instance" or nil == part then return end' + DESTROY,
    'if typeof(part) ~= "Instance" or part.Name ~= "x" then return end' + DESTROY,
]
REAL_RG003 = [
    'if typeof(part) ~= "Instance" or not part:IsDescendantOf(player.Character) then return end' + DESTROY,
    'if typeof(part) ~= "Instance" or part.Parent ~= player.Character then return end' + DESTROY,
    'if typeof(part) ~= "Instance" or part ~= player.Character then return end' + DESTROY,
    'if typeof(part) ~= "Instance" or player.Character ~= part then return end' + DESTROY,
    'assert(typeof(part) == "Instance" and part:IsDescendantOf(player.Character))' + DESTROY,
]


NEAR = [(rule, body) for rule, bodies in (("RG001", NEAR_RG001), ("RG002", NEAR_RG002), ("RG003", NEAR_RG003))
        for body in bodies]
REAL = [(rule, body) for rule, bodies in (("RG001", REAL_RG001), ("RG002", REAL_RG002), ("RG003", REAL_RG003))
        for body in bodies]


@pytest.mark.parametrize("rule, body", NEAR)
def test_a_near_miss_keeps_the_finding(rule, body, tmp_path):
    assert rule in _rules(tmp_path, body)


@pytest.mark.parametrize("rule, body", REAL)
def test_a_real_guard_clears_the_finding(rule, body, tmp_path):
    assert rule not in _rules(tmp_path, body)


@pytest.mark.parametrize("rule, body, reported", [
    ("RG002", IS_NUMBER + "stat.Value = id", True),
    ("RG002", IS_NUMBER + "local Value = id", False),
    ("RG002", IS_NUMBER + "coins = id", True),
    ("RG002", IS_NUMBER + "local coins = id", False),
    ("RG002", IS_NUMBER + 'store:SetAsync("k", id)', True),
    ("RG002", IS_NUMBER + "local cost = id * 2\nstat.Value = cost", True),
    ("RG002", IS_NUMBER + "local cost = id * 2\nmath.clamp(1, 2, 3)\nstat.Value = cost", True),
    ("RG002", IS_NUMBER + "local cost = math.clamp(id, 1, 2)\nstat.Value = cost", False),
    ("RG002", IS_NUMBER + "stat.Value = math.clamp(id, 1, 5)", False),
    ("RG002", IS_NUMBER + "stat.Value = math.clamp(other, 1, 5) + id", True),
    ("RG003", TAGS + 'if Tags:HasTag(part, "Shop") then print(1) end', True),
    ("RG003", TAGS + "if Tags:HasTag(workspace, part) then print(1) end", False),
    ("RG003", TAGS + 'Tags:AddTag(part, "Shop")', False),
    ("RG003", 'local Tags = game:GetService("RunService")\nif Tags:HasTag(part, "x") then print(1) end', False),
    ("RG003", 'local Tags = Knit:GetService("CollectionService")\nif Tags:HasTag(part, "x") then print(1) end', False),
    ("RG003", 'if game.CollectionService:HasTag(part, "x") then print(1) end', True),
    ("RG003", 'if game.Other:HasTag(part, "x") then print(1) end', False),
    ("RG004", "Instance.new(id, workspace)", True),
    ("RG004", 'Instance.new("Part", id)', False),
    ("RG004", "print(game[id])", True),
    ("RG004", "print(ITEMS[id])", False),
    ("RG005", "print(os.clock())", False),
    ("RG005", "print(os.date())", True),
    ("RG005", "print(sim.clock())", True),
    ("RG005", "print(tick())", False),
    ("RG005", "print(sim.tick())", True),
    ("RG005", "local tick = 1", True),
    ("RG006", "other:InvokeClient(player)", True),
    ("RG006", "other.InvokeClient(player)", False),
    ("RG006", "print(other.InvokeClient)", False),
])
def test_where_each_rule_starts_and_stops(rule, body, reported, tmp_path):
    assert (rule in _rules(tmp_path, body)) is reported


@pytest.mark.parametrize("helper, call, reported", [
    ('if typeof(x) ~= "number" then return end store(x)', "save(player, id)", False),
    ('if typeof(player) ~= "number" then return end store(x)', "save(player, id)", True),
    ('if typeof(x) ~= "number" then return end store(player)', "save(id, 1)", True),
])
def test_a_helper_must_check_the_parameter_that_receives_the_value(helper, call, reported, tmp_path):
    target = tmp_path / "Shop.server.luau"
    target.write_text(f"local function save(player, x) {helper} end\n"
                      f"remote.OnServerEvent:Connect(function(player, id)\n{call}\nend)\n", encoding="utf-8")
    rules = {f.rule for f in scan_path(target, load_config(tmp_path)).findings}
    assert ("RG001" in rules) is reported


FIXED = "local ITEMS = { sword = 1, bow = 2 }"
FIXED_TABLES = [
    (FIXED, ''),
    ('local ITEMS = { ["sword"] = 1 }', ''),
    ('local ITEMS: {[string]: number} = { sword = 1 }', ''),
    (FIXED, 'print(ITEMS.sword)'),
    (FIXED, 'print(ITEMS["sword"])'),
    (FIXED, 'x.ITEMS = 1'),
]
OPEN_TABLES = [
    ('ITEMS = { sword = 1 }', ''),
    ('local ITEMS = { "sword" }', ''),
    ('local ITEMS = { [1] = 2 }', ''),
    ('local ITEMS = { [k] = 2 }', ''),
    ('local ITEMS = { sword = 1, 5 }', ''),
    ('local ITEMS = {}', ''),
    ('local ITEMS = make({ sword = 1 })', ''),
    ('local ITEMS = { sword = 1 } or other', ''),
    ('local ITEMS = other and { sword = 1 }', ''),
    ('local ITEMS = setmetatable({ sword = 1 }, m)', ''),
    ('local ITEMS, B = { sword = 1 }, 2', ''),
    (FIXED, 'ITEMS.gun = 1'),
    (FIXED, 'ITEMS["gun"] = 1'),
    (FIXED, 'ITEMS[k] = 1'),
    (FIXED, 'ITEMS.gun += 1'),
    (FIXED, 'ITEMS.gun, b = 1, 2'),
    (FIXED, 'b, ITEMS.gun = 1, 2'),
    (FIXED, 'b, ITEMS[k] = 1, 2'),
    (FIXED, 'ITEMS = other'),
    (FIXED, 'fill(ITEMS)'),
    (FIXED, 'local t = ITEMS'),
    (FIXED, 'setmetatable(ITEMS, m)'),
    (FIXED, 'ITEMS:Add(1)'),
    (FIXED, 'local ITEMS = other'),
    (FIXED, 'for k, v in ITEMS do end'),
    (FIXED, 't = { ITEMS }'),
    (FIXED, 'return ITEMS'),
    (FIXED, 't = { a = ITEMS }'),
]


@pytest.mark.parametrize("table, other_use, reported",
                         [(*row, False) for row in FIXED_TABLES] + [(*row, True) for row in OPEN_TABLES])
def test_a_lookup_only_counts_in_a_table_nothing_else_can_change(table, other_use, reported, tmp_path):
    target = tmp_path / "Shop.server.luau"
    target.write_text(f"{table}\nlocal remote = game.R.Buy\n{other_use}\n"
                      "remote.OnServerEvent:Connect(function(player, id)\n"
                      "local item = ITEMS[id]\nif not item then return end\nBank.give(player, id)\nend)\n",
                      encoding="utf-8")
    rules = {f.rule for f in scan_path(target, load_config(tmp_path)).findings}
    assert ("RG001" in rules) is reported


def test_a_folder_pattern_excludes_the_folder_and_a_file_pattern_the_file(tmp_path):
    for name in ("generated/Shop.lua", "src/Shop.lua", "src/Old.lua"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(SCRIPT.format(body="print(id)"), encoding="utf-8")
    (tmp_path / "remoteguard.toml").write_text('exclude = ["generated/", "src/Old.lua"]\n', encoding="utf-8")
    result = scan_path(tmp_path, load_config(tmp_path))
    assert result.files_scanned == 1
    assert {f.path for f in result.findings} == {"src/Shop.lua"}


def test_a_bound_on_the_parameters_own_field_of_the_same_name_counts(tmp_path):
    path = tmp_path / "field.luau"
    path.write_text(
        "R.OnServerEvent:Connect(function(player, amount)\n"
        '  if typeof(amount.amount) ~= "number" or amount.amount < 1 or amount.amount > 5 then return end\n'
        "  stats.Coins.Value += amount.amount\nend)\n", encoding="utf-8")
    assert "RG002" not in {f.rule for f in scan_path(path, load_config(tmp_path)).findings}


def test_the_message_says_which_limit_is_missing(tmp_path):
    def message(body):
        target = tmp_path / "Shop.server.luau"
        target.write_text(SCRIPT.format(body=body), encoding="utf-8")
        return next(f.message for f in scan_path(target, load_config(tmp_path)).findings if f.rule == "RG002")

    assert message(IS_NUMBER + PAY) == "Client number 'id' reaches .Value without a range check."
    assert message(POSITIVE + PAY) == "Client number 'id' reaches .Value with no upper limit."
    assert message(POSITIVE + "local pay = id * 5\nplayer.leaderstats.Coins.Value += pay") == (
        "Client number 'id' reaches .Value with no upper limit.")
