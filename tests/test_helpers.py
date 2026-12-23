"""RG001 follows a client value through functions in the same file."""
import pytest

from remoteguard.config import load_config
from remoteguard.scan import scan_path

GUARD = 'if typeof(v) ~= "string" then return end'


def severity(tmp_path, helpers, handler, param="id"):
    """RG001's severity for `param`, or None when it is quiet."""
    target = tmp_path / "Shop.server.luau"
    target.write_text(f"local ITEMS = {{ sword = 1, bow = 2 }}\n{helpers}\n"
                      f"remote.OnServerInvoke = function(player, id)\n{handler}\nend\n", encoding="utf-8")
    found = {f.severity for f in scan_path(target, load_config(tmp_path)).findings
             if f.rule == "RG001" and f"'{param}'" in f.message}
    assert len(found) < 2
    return found.pop() if found else None


@pytest.mark.parametrize("body, expected", [
    (f"{GUARD} data.item = v", None),
    ("local item = ITEMS[v]\nif not item then return end\ndata.item = v", None),
    ("Inventory.add(player, v)", "low"),
    ("Inventory.add(player, v) data.item = v", "high"),
    ("data.item = v", "high"),
    ("return v.name", "high"),
])
def test_a_helper_is_read_like_the_handler(body, expected, tmp_path):
    for call in ("equip(player, id)", "return equip(player, id)", "local ok = equip(player, id)"):
        assert severity(tmp_path, f"local function equip(player, v) {body} end", call) == expected


@pytest.mark.parametrize("end, expected", [
    (f"{GUARD} data.item = v", None), ("Inventory.add(v)", "low"), ("data.item = v", "high"),
])
def test_a_value_is_followed_through_three_functions(end, expected, tmp_path):
    helpers = (f"local function c(v) {end} end\nlocal function b(x, v) c(v) end\n"
               "function Shop:a(v) b(1, v) end")
    assert severity(tmp_path, helpers, "Shop:a(id)") == expected
    deeper = helpers + "\nlocal function z(v) Shop:a(v) end"
    assert severity(tmp_path, deeper, "z(id)") == "high", "a fourth function is not read"


def test_functions_that_call_each_other_end(tmp_path):
    helpers = "local a, b\nfunction a(v) b(v) end\nfunction b(v) a(v) end"
    assert severity(tmp_path, helpers, "a(id)") == "high"


@pytest.mark.parametrize("call", [
    "humanoid:TakeDamage(v)", 'store:SetAsync("key", v)', "part:PivotTo(v)", "TeleportService:TeleportAsync(1, { player }, v)",
    "Debris:AddItem(v, 3)", "require(v)", "loadstring(v)()", 'Instance.new("Part", v)', "for k in pairs(v) do print(k) end",
    "table.insert(list, v)", "root.CFrame = CFrame.new(v)", "wallet.coins = add(v)",
])
def test_a_helper_that_acts_on_the_value_stays_high(call, tmp_path):
    assert severity(tmp_path, f"local function run(player, v) {call} end", "run(player, id)") == "high"


def test_two_functions_with_one_name_must_both_check(tmp_path):
    checked, raw = f"local function save(v) {GUARD} data.item = v end", "local function save(v) data.item = v end"
    assert severity(tmp_path, f"{checked}\n{checked}", "save(id)") is None
    assert severity(tmp_path, f"{checked}\n{raw}", "save(id)") == "high"
    assert severity(tmp_path, f"{raw}\n{checked}", "save(id)") == "high"


def test_a_call_name_starts_on_its_own_line(tmp_path):
    raw = "local function save(v) data.item = v end"
    assert severity(tmp_path, raw, "local a = b\nsave(id)") == "high"
    target = tmp_path / "Load.server.luau"
    target.write_text("remote.OnServerEvent:Connect(function(player, name, amount)\n"
                      "local a = b\nrequire(name)\nlocal c = d.e\nhumanoid:TakeDamage(amount)\nend)\n", encoding="utf-8")
    found = {(f.rule, f.line) for f in scan_path(target, load_config(tmp_path)).findings}
    assert {("RG004", 3), ("RG002", 5)} <= found


def test_many_calls_between_helpers_stay_within_the_budget(tmp_path):
    helpers = "local function d(v) data.item = v end\n" + "\n".join(
        f"local function {name}(v) if typeof(v) ~= 'string' then return end {f'{inner}(v) ' * 400}end"
        for name, inner in (("c", "d"), ("b", "c"), ("a", "b")))
    assert severity(tmp_path, helpers, "a(id)") is None
    raw = "\n".join(f"local function {name}(v) {f'{inner}(v) ' * 400}end"
                    for name, inner in (("c", "Mod.run"), ("b", "c"), ("a", "b")))
    assert severity(tmp_path, raw, "a(id)") == "low"
