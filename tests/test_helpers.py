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


@pytest.mark.parametrize("save, expected", [
    ("first, second) data.item = second", "high"),
    ("first, second) data.item = first", "high"),
    ("first, ...) data.item = first", "high"),
    ("first, ...) data.item = ...", "high"),
    ("first, second) Mod.run(second)", "low"),
    (") data.item = 1", None),
])
def test_varargs_fill_every_parameter_left(save, expected, tmp_path):
    helpers = f"local function save({save} end\nlocal function relay(...) save(...) end"
    target = tmp_path / "Shop.server.luau"
    target.write_text(f"{helpers}\nremote.OnServerInvoke = function(player, ...)\nrelay(...)\nend\n", encoding="utf-8")
    found = {f.severity for f in scan_path(target, load_config(tmp_path)).findings if f.rule == "RG001"}
    assert found == ({expected} if expected else set())


def test_an_argument_can_land_in_the_varargs(tmp_path):
    for body, expected in (("Mod.run(...)", "low"), ("data.item = ...", "high")):
        assert severity(tmp_path, f"local function save(first, ...) {body} end", "save(1, 2, id)") == expected


@pytest.mark.parametrize("first", [
    "function() return 1, 2 end", "function(a, b) if a then return b, 1 end return a, b end", "{ 1, 2 }", "add(1, 2)",
])
def test_commas_inside_an_argument_do_not_count(first, tmp_path):
    helpers = "local function save(callback, value, unused) data.item = value end"
    assert severity(tmp_path, helpers, f"save({first}, id)") == "high"


def test_a_function_in_the_file_is_read_whatever_its_name(tmp_path):
    raw = "local Ops = {}\nfunction Ops.select(v) data.item = v end"
    assert severity(tmp_path, raw, "Ops.select(id)") == "high"
    assert severity(tmp_path, f"{raw}\nlocal function relay(v) Ops.select(v) end", "relay(id)") == "high"
    assert severity(tmp_path, "", "print(select(2, id))") is None


@pytest.mark.parametrize("body, expected", [("data.item = v", "high"), (f"{GUARD} data.item = v", None)])
def test_functions_written_in_a_table_are_read(body, expected, tmp_path):
    function = f"function(v) {body} end"
    for helpers, call in [
        (f"local Ops = {{ put = {function} }}", "Ops.put(id)"),
        (f"local Ops: Types.Ops = {{\n on = true,\n put = {function},\n}}", "Ops.put(id)"),
        (f"local Ops = {{ sub = {{ put = {function} }} }}", "Ops.sub.put(id)"),
        (f"local M = {{}}\nM.Ops = {{ get = function() return {{ 1 }} end; put = {function} }}", "M.Ops.put(id)"),
    ]:
        assert severity(tmp_path, f"{helpers}\nlocal function relay(v) {call.replace('id', 'v')} end", "relay(id)") == expected
        assert severity(tmp_path, helpers, call) == expected


def test_a_key_in_a_table_without_a_name_is_not_a_function_name(tmp_path):
    assert severity(tmp_path, f"register({{ put = function(v) {GUARD} data.item = v end }})", "put(id)") == "low"


@pytest.mark.parametrize("handler", [
    "local use = Lib.use\nuse(id)", "local a, use = 1, Lib.use\nuse(id)", "for _, use in list do use(id) end",
    "each(function(use) use(id) end)",
])
def test_a_local_with_the_name_of_a_function_is_not_that_function(handler, tmp_path):
    checked = f"local function use(v) {GUARD} data.item = v end"
    assert severity(tmp_path, checked, handler) == "low"
    assert severity(tmp_path, checked, "local use = function(v) data.item = v end\nuse(id)") == "high"


def test_a_parameter_with_the_name_of_a_function_is_not_that_function(tmp_path):
    helpers = f"local function save(v) {GUARD} data.item = v end\nlocal function run(save, v) save(v) end"
    assert severity(tmp_path, helpers, "run(Lib.save, id)") == "low"


@pytest.mark.parametrize("body, expected", [("data.item = v", "high"), (f"{GUARD} data.item = v", None), ("Mod.run(v)", "low")])
def test_a_method_called_on_self_is_read(body, expected, tmp_path):
    helpers = f"function Shop:b(v) {body} end\nfunction Shop:a(v) self:b(v) end"
    assert severity(tmp_path, helpers, "Shop:a(id)") == expected
    assert severity(tmp_path, helpers, "self:b(id)") == expected
    dotted = helpers.replace("Shop:b(v)", "Shop.b(self, v)")
    assert severity(tmp_path, dotted, "Shop:a(id)") == expected


def test_the_second_name_does_not_get_the_first_value(tmp_path):
    helpers = f"local a, b = function(v) {GUARD} data.item = v end, Lib.b"
    assert severity(tmp_path, helpers, "b(id)") == "low"


@pytest.mark.parametrize("call", [
    "TweenService:Create(v, info, goal)", "BadgeService:AwardBadge(player.UserId, v)", "humanoid:ChangeState(v)",
    "Market:PromptProductPurchase(player, v)", "Market:PromptGamePassPurchase(player, v)", "Players:GetPlayerByUserId(v)",
    "Http:JSONDecode(v)", "game:GetService(v)", "workspace:Raycast(origin, v)", "workspace:GetPartBoundsInRadius(v, 5)",
])
def test_more_engine_calls_in_a_helper_stay_high(call, tmp_path):
    assert severity(tmp_path, f"local function run(player, v) {call} end", "run(player, id)") == "high"


def test_a_low_finding_names_the_call_it_could_not_follow(tmp_path):
    target = tmp_path / "Shop.server.luau"
    target.write_text("local function c(v) Inventory.add(v) end\nlocal function b(v) c(v) end\n"
                      "remote.OnServerEvent:Connect(function(player, id, name)\nb(id)\nInventory.find(name)\nend)\n", encoding="utf-8")
    found = [f.message for f in scan_path(target, load_config(tmp_path)).findings if f.rule == "RG001"]
    assert found == [
        "'id' is passed through b() to Inventory.add(), so I can't see whether it is validated.",
        "'name' is passed to Inventory.find(), so I can't see whether it is validated.",
    ]


def test_a_file_with_one_name_a_thousand_times_is_read_to_the_end(tmp_path):
    for body, high in (("data.item = v", 1000), (f"{GUARD} data.item = v", 0)):
        block = (f"do local function save(v) {body} end "
                 "remotes[i].OnServerInvoke = function(player, v) save(v) end end\n")
        target = tmp_path / "Shop.server.luau"
        target.write_text(block * 1000, encoding="utf-8")
        result = scan_path(target, load_config(tmp_path))
        assert result.handlers == 1000 and not result.warnings
        assert sum(f.rule == "RG001" and f.severity == "high" for f in result.findings) == high


def test_self_in_a_plain_function_can_be_another_object(tmp_path):
    helpers = f"function Shop:save(v) {GUARD} data.item = v end\nlocal function go(self, v) self:save(v) end"
    assert severity(tmp_path, helpers, "go(Other, id)") == "low"
    assert severity(tmp_path, helpers, "local function run(self) self:save(id) end\nrun(Other)") == "low"
    assert severity(tmp_path, helpers, "self:save(id)") is None
    assert severity(tmp_path, f"{helpers}\nfunction Shop.go(self, v) self:save(v) end", "Shop:go(id)") is None


@pytest.mark.parametrize("handler", ["use(id)\nlocal use = Lib.use", "do local use = Lib.use end\nuse(id)", "local use = Lib.use\nuse(id)"])
def test_a_local_with_the_name_of_a_function_never_hides_a_raw_use(handler, tmp_path):
    assert severity(tmp_path, "local function use(v) v:Destroy() end", handler) == "high"


@pytest.mark.parametrize("call, save, expected", [
    ("save(..., 1)", "first, second) data.item = second", None),
    ("save(..., 1)", "first, second) data.item = first", "high"),
    ("save(1, ...)", "first, second) data.item = first", None),
    ("save(1, ...)", "first, second) data.item = second", "high"),
    ("relay(player, ...)", "sender, ...) data.item = ...", "high"),
    ("pass(player, ...)", "sender, first) data.item = sender", None),
    ("pass(player, ...)", "sender, first) data.item = first", "high"),
    ("Shop.buy(...)", "v) data.item = 1", "high"),
    ("pass(player, ...)", f"sender, v) assert(sender) {GUARD} data.item = v", None),
])
def test_varargs_fill_only_the_parameters_they_reach(call, save, expected, tmp_path):
    target = tmp_path / "Shop.server.luau"
    target.write_text(f"local function save({save} end\nlocal function relay(sender, ...) save(sender, ...) end\n"
                      "local function pass(...) save(...) end\nfunction Shop:buy(v) end\n"
                      f"remote.OnServerInvoke = function(player, ...)\n{call}\nend\n", encoding="utf-8")
    found = {f.severity for f in scan_path(target, load_config(tmp_path)).findings if f.rule == "RG001"}
    assert found == ({expected} if expected else set())


def test_functions_in_a_typed_table_are_read(tmp_path):
    for kind in ("{ [string]: (any) -> () }", "Types.Map<string>", "Ops?", "typeof(Base)", "{\n put: any,\n}"):
        assert severity(tmp_path, f"local Ops: {kind} = {{ put = function(v) data.item = v end }}", "Ops.put(id)") == "high"
    other = "local Ops: { x: number }\nlist[1] = { put = function(v) data.item = v end }"
    assert severity(tmp_path, other, "Ops.put(id)") == "low"


def test_a_tween_made_on_the_service_directly_stays_high(tmp_path):
    call = 'game:GetService("TweenService"):Create(v, info, goal):Play()'
    assert severity(tmp_path, f"local function run(v) {call} end", "run(id)") == "high"
    assert severity(tmp_path, "local function run(v) shops():Create(v) end", "run(id)") == "low"


def test_asserting_that_a_value_exists_is_not_a_use(tmp_path):
    assert severity(tmp_path, "", 'assert(id, "missing")\nassert(id)') is None
    assert severity(tmp_path, "", "data.item = assert(id)") == "low"
    helper = "local function save(v) assert(v) data.item = v end"
    assert severity(tmp_path, helper, "save(id)") == "high"
