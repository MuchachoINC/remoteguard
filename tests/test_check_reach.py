"""A check covers the code that runs after it, not every line written below it."""
import pytest

from remoteguard.config import load_config
from remoteguard.scan import scan_path

CHECK = 'if typeof(id) ~= "string" then return end'


def rules(tmp_path, handler):
    target = tmp_path / "Shop.server.luau"
    target.write_text(f"remote.OnServerEvent:Connect(function(player, id, mode)\n{handler}\nend)\n", encoding="utf-8")
    return {f.rule for f in scan_path(target, load_config(tmp_path)).findings
            if f.rule in ("RG001", "RG002") and "'id'" in f.message}


@pytest.mark.parametrize("before", [
    f"if ready then {CHECK} end",
    f"if ready then\n{CHECK}\nend",
    'if ready then assert(typeof(id) == "string") end',
    "if ready then if not isValid(id) then return end end",
    "if ready then id = tostring(id) end",
    f"if ready then {CHECK} else log() end",
    f"if ready then log() elseif late then {CHECK} else return end",
    "if ready then log() elseif isValid(id) then log() end",
    f"while ready do {CHECK} end",
    f"for i = 1, 3 do {CHECK} end",
    'for i = 1, 3 do if typeof(id) ~= "string" then break end end',
    f"task.spawn(function() {CHECK} end)",
    f"local function later() {CHECK} end",
    f"local n = if ready then 1 else 2 if ready then {CHECK} end",
])
def test_a_check_that_may_not_have_run_does_not_cover_later_code(before, tmp_path):
    assert rules(tmp_path, f"{before}\nnames[1] = id") == {"RG001"}


def test_a_check_in_one_branch_does_not_cover_the_others(tmp_path):
    for other in ('elseif mode == "sell" then', "else"):
        assert rules(tmp_path, f'if mode == "buy" then\n{CHECK}\n{other}\nnames[1] = id\nend') == {"RG001"}


def test_an_amount_check_in_one_branch_does_not_cover_later_code(tmp_path):
    handler = ('if typeof(id) ~= "number" then return end\n'
               "if ready then if id < 0 or id > 10 then return end end\nstats.Coins.Value += id")
    assert rules(tmp_path, handler) == {"RG002"}


@pytest.mark.parametrize("before", [
    CHECK,
    f"do {CHECK} end",
    f"do do {CHECK} end end",
    f"if ready then {CHECK} else {CHECK} end",
    f'if ready then {CHECK} elseif late then assert(typeof(id) == "string") else return end',
    f"if not ready then return else {CHECK} end",
    f'if ready then {CHECK} else error("not ready") end',
    f"if id then {CHECK} end",
    f"if id ~= nil then {CHECK} end",
    f"if nil ~= id then {CHECK} end",
    "for _, name in find(isValid(id)) do log(name) end",
    f"local n = if ready then 1 else 2 {CHECK}",
    f"for i = 1, 3 do log(i) end {CHECK}",
])
def test_a_check_that_always_ran_covers_later_code(before, tmp_path):
    assert rules(tmp_path, f"{before}\nnames[1] = id") == set()


@pytest.mark.parametrize("inside", [
    "names[1] = id",
    "if ready then names[1] = id end",
    "for i = 1, 3 do names[i] = id end",
    "task.spawn(function() names[1] = id end)",
])
def test_a_check_covers_the_rest_of_its_own_block(inside, tmp_path):
    for block in ("if ready then", "while ready do", "for i = 1, 3 do"):
        assert rules(tmp_path, f"{block}\n{CHECK}\n{inside}\nend") == set()


SEARCH = "local found = nil\nfor _, item in ipairs(ITEMS) do if item.id == id then found = item break end end\n"


@pytest.mark.parametrize("before", [
    SEARCH + "if not found then return end",
    SEARCH + "log(found)\nif found == nil then return end",
    SEARCH + "if nil == found then return end",
    SEARCH + "if not found and id ~= nil then return end",
    SEARCH + 'if not found then return elseif late then log() end',
    SEARCH.replace(" = nil", " = false").replace("= item break", "= true") + "if not found then return end",
    SEARCH.replace(" = nil", "") + "if not found then return end",
    SEARCH.replace("item.id == id", "item.on and id == item.id") + "if not found then return end",
    SEARCH.replace("item.id == id", "(item.id == id)") + "if not found then return end",
    SEARCH.replace("item.id == id", "not item.off and item.id == id and (a or b)") + "if not found then return end",
    SEARCH.replace(" = nil", ": Item? = nil") + "if not found then return end",
    SEARCH.replace(" = nil", ": Item?") + "if not found then return end",
    SEARCH.replace(" = nil", " = nil;") + "if not found then return end",
    SEARCH + "send(player, found, 1)\nsend({ found = 1, on = true, found = found }, found)\nif not found then return end",
    SEARCH + "if not found then return end\nowned[id] = true\nsend({ id = id, on = 1 })",
    SEARCH + "send({\nitem,\nfound,\non = 1,\n})\nif not found then return end",
    SEARCH + "send({\nitem,\nfound = found,\n})\nif not found then return end",
    SEARCH.replace("found = item", "if item.on then found = item end") + "if not found then return end",
])
def test_a_value_found_in_a_list_is_checked(before, tmp_path):
    assert rules(tmp_path, f"{before}\nnames[1] = id") == set()


@pytest.mark.parametrize("use", [
    "if found then names[1] = id end",
    "if found and ready then names[1] = id end",
    "if found and (ready or late) then names[1] = id end",
    "if not found then log() else names[1] = id end",
    'if found then log() else return false, "unknown " .. id end',
    'if not found then warn("unknown " .. id) return end',
    'if not found then error("unknown " .. id) end',
])
def test_a_value_found_in_a_list_is_checked_where_the_result_is_known(use, tmp_path):
    assert rules(tmp_path, SEARCH + use) == set()


@pytest.mark.parametrize("use", ["if found then names[1] = id end", "if not found then log() else names[1] = id end"])
def test_a_search_result_covers_only_the_branch_that_has_it(use, tmp_path):
    assert rules(tmp_path, f"{SEARCH}{use}\nnames[2] = id") == {"RG001"}


@pytest.mark.parametrize("before", [
    SEARCH,
    SEARCH + "if not found then log() end",
    SEARCH + "if not found then names[2] = id end",
    SEARCH + "if found then return end",
    SEARCH + "if not found and ready then return end",
    SEARCH + "found = 1\nif not found then return end",
    SEARCH + "found, n = 1, 2\nif not found then return end",
    SEARCH + "n, found = 1, 2\nif not found then return end",
    SEARCH + "found, n.x = 1, 2\nif not found then return end",
    SEARCH + "local found = 1\nif not found then return end",
    SEARCH + "local found\nif not found then return end",
    SEARCH + "local n, found = 1, 2\nif not found then return end",
    SEARCH + "if not found or ready then log() else return end",
    SEARCH + "if found or ready then names[2] = id end",
    SEARCH + "each(function(found) if not found then return end names[2] = id end)",
    SEARCH + "id = other\nif not found then return end",
    SEARCH.replace("found = nil", "found = first") + "if not found then return end",
    SEARCH.replace("item.id == id", "item.id ~= id") + "if not found then return end",
    SEARCH.replace("item.id == id", "(item.id == id or late)") + "if not found then return end",
    SEARCH.replace("local found = nil", "") + "if not found then return end",
    SEARCH.replace("item.id == id", "not (item.id == id)") + "if not found then return end",
    SEARCH.replace("item.id == id", "item.on or item.id == id") + "if not found then return end",
    SEARCH.replace("item.id == id", "item.id == id.x") + "if not found then return end",
    SEARCH.replace("item.id == id", "#id == 3") + "if not found then return end",
    SEARCH.replace("break end end", "else found = 1 end end") + "if not found then return end",
])
def test_a_search_that_proves_nothing_is_not_a_check(before, tmp_path):
    assert rules(tmp_path, f"{before}\nnames[1] = id") == {"RG001"}


@pytest.mark.parametrize("handler", [
    'if mode == 1 then log() elseif mode == 2 and typeof(id) == "string" then names[1] = id end',
    'if mode == 1 then log() elseif typeof(id) == "string" then names[1] = id end',
    'if mode == 1 then log() elseif (type(id) == "string") and (ready or late) then names[1] = id end',
    'if mode == 1 then return elseif typeof(id) ~= "string" then return end names[1] = id',
    'if mode == 1 then log() elseif typeof(id) ~= "string" then return else names[1] = id end',
    'if mode == 1 then log() elseif not id or typeof(id) ~= "string" then return else names[1] = id end',
    'if mode == 1 then log() elseif not (typeof(id) == "string" and ready) then return else names[1] = id end',
    'if mode == 1 then log() elseif id == "a" or id == "b" then names[1] = id end',
    'if mode == 1 then log() elseif table.find(LIST, id) then names[1] = id end',
    'if mode == 1 then log() elseif table.find(LIST, id) == nil then return else names[1] = id end',
    'if mode == 1 then log() elseif id:IsA("Tool") then names[1] = id end',
    'if mode == 1 then log() elseif isValid(id) then names[1] = id end',
    'if mode == 1 then log() elseif not id or id < 1 or id > #LIST then return else names[1] = id end',
    'if mode == 1 then log() elseif not id or typeof(id) ~= "string" then warn("bad " .. id) return end',
])
def test_a_check_in_an_elseif_covers_what_it_leads_to(handler, tmp_path):
    assert rules(tmp_path, handler) == set()


@pytest.mark.parametrize("handler", [
    'if mode == 1 then log() elseif typeof(id) == "string" then log() end names[1] = id',
    'if mode == 1 then log() elseif typeof(id) == "string" then log() else names[1] = id end',
    'if mode == 1 then log() elseif typeof(id) == "string" or ready then names[1] = id end',
    'if mode == 1 then log() elseif typeof(id) ~= "string" then names[1] = id end',
    'if mode == 1 then log() elseif typeof(id) ~= "string" and ready then return else names[1] = id end',
    'if mode == 1 then names[1] = id elseif typeof(id) == "string" then log() end',
    'if mode == 1 then log() elseif id == "a" or ready then names[1] = id end',
    'if mode == 1 then log() elseif not id then return else names[1] = id end',
    'if mode == 1 then log() elseif typeof(id) == "nil" then return else names[1] = id end',
    'if mode == 1 then log() elseif typeof(id.x) == "string" then names[1] = id end',
])
def test_an_elseif_that_proves_nothing_here_is_not_a_check(handler, tmp_path):
    assert rules(tmp_path, handler) == {"RG001"}


@pytest.mark.parametrize("handler", [
    'local ok = typeof(id) == "string"\nif not ok then return end\nnames[1] = id',
    'local ok = typeof(id) == "string" and ready\nif not ok or late then return end\nnames[1] = id',
    'local ok = typeof(id) == "string"\nif ok and ready then names[1] = id end',
    'local ok: boolean = typeof(id) == "string"\nif mode == 1 then log() elseif ok then names[1] = id end',
    'local bad = typeof(id) ~= "string"\nif bad then return end\nnames[1] = id',
    'local ok = typeof(id) == "string"\nassert(ok, "bad id")\nnames[1] = id',
    'local ok = typeof(id) == "string"\nlocal fine = ok and ready\nif not fine then return end\nnames[1] = id',
    'local at = table.find(LIST, id)\nif at == nil then return end\nnames[1] = id',
    'local item = typeof(id) == "string" and ITEMS[id] or nil\nif item == nil then return end\nnames[1] = id',
    'local kind = typeof(id)\nif kind ~= "string" then return end\nnames[1] = id',
    'if isValid(id) == false then return end\nnames[1] = id',
])
def test_the_stored_result_of_a_check_counts(handler, tmp_path):
    assert rules(tmp_path, handler) == set()


@pytest.mark.parametrize("handler", [
    'local ok = typeof(id) == "string"\nnames[1] = id',
    'local ok = typeof(id) == "string"\nok = true\nif not ok then return end\nnames[1] = id',
    'local ok = typeof(id) == "string" or ready\nif not ok then return end\nnames[1] = id',
    'local ok = typeof(id) == "string"\nif ok then return end\nnames[1] = id',
    'local ok, n = typeof(id) == "string", 1\nlocal ok = 1\nif not ok then return end\nnames[1] = id',
    'local ok = typeof(id) == "string"\nif not ok then log() end\nnames[1] = id',
    'local ok = typeof(id) == "string"\nid = other.id\nif not ok then return end\nnames[1] = id',
    'local n, ok = typeof(id) == "string", ready\nif not ok then return end\nnames[1] = id',
    'do local ok = isValid(id) end\nnames[1] = id',
    "do " + SEARCH + "end\nif not found then return end\nnames[1] = id",
    # `false` is not nil
    'local ok = typeof(id) == "string"\nif ok == nil then return end\nnames[1] = id',
    'local ok = typeof(id) == "string"\nif ok ~= nil then names[1] = id end',
    'local item = typeof(id) == "string" and ITEMS[id]\nif item == nil then return end\nnames[1] = id',
    SEARCH.replace(" = nil", " = false") + "if found == nil then return end\nnames[1] = id",
])
def test_a_stored_result_that_proves_nothing_is_not_a_check(handler, tmp_path):
    assert rules(tmp_path, handler) == {"RG001"}


@pytest.mark.parametrize("handler", [
    "if not id or id < 1 or id > #LIST then return end\nnames[1] = id",
    "if id >= 1 and #LIST >= id then names[1] = id end",
    "if id > -1 and 10 > id then names[1] = id end",
    "if ready or id < 1 or 10 < id then return end\nnames[1] = id",
    "local ok = id >= 1 and id <= 10\nif not ok then return end\nnames[1] = id",
    "if id < 1 then return end\nif id > 10 then return end\nnames[1] = id",
    "if id < 1 then return elseif id > #a.LIST then return end\nnames[1] = id",
    "assert(id >= 1 and id <= 10)\nnames[1] = id",
])
def test_a_number_kept_between_two_limits_is_checked(handler, tmp_path):
    # `"5" < 1` and `{} < 1` are errors in Luau, so the code after it only runs for a number.
    assert rules(tmp_path, handler) == set()


@pytest.mark.parametrize("handler", [
    "if id < 1 then return end\nnames[1] = id",
    "if id > 1 then return end\nnames[1] = id",
    "if id < 1 or id < 5 then return end\nnames[1] = id",
    "if id < 1 or id > other then return end\nnames[1] = id",
    "if id < 1 and id > 10 then return end\nnames[1] = id",
    "if id.x < 1 or id.x > 10 then return end\nnames[1] = id",
    "if #id < 1 or #id > 10 then return end\nnames[1] = id",
    "if ready then if id < 1 or id > 10 then return end end\nnames[1] = id",
    "if ready and (id < 1 or id > 10) then return end\nnames[1] = id",
    "if id >= 1 or id <= 10 then names[1] = id end",
    "if id + n < 1 or id + n > 10 then return end\nnames[1] = id",
    "if n + id < 1 or n + id > 10 then return end\nnames[1] = id",
    "if 1 > id + n or 10 < id + n then return end\nnames[1] = id",
])
def test_one_limit_or_a_limit_on_something_else_is_not_a_check(handler, tmp_path):
    assert rules(tmp_path, handler) == {"RG001"}


@pytest.mark.parametrize("handler", [
    "if id then names[1] = id return end",
    "if id ~= nil then names[1] = id return end",
    "if mode == 1 then log() elseif id then names[1] = id return end",
    "local has = id ~= nil\nif has then names[1] = id return end",
    "local gone = id == nil\nif not gone then names[1] = id return end",
    "if id and ready then names[1] = id return end",
    "if id or ready then names[1] = id return end",
])
def test_a_value_that_is_only_there_is_not_checked(handler, tmp_path):
    assert rules(tmp_path, handler) == {"RG001"}


def test_an_instance_that_is_only_there_is_not_checked(tmp_path):
    source = "remote.OnServerEvent:Connect(function(player, part)\nif part then part:Destroy() return end\nend)\n"
    target = tmp_path / "Shop.server.luau"
    target.write_text(source, encoding="utf-8")
    assert "RG003" in {f.rule for f in scan_path(target, load_config(tmp_path)).findings}


@pytest.mark.parametrize("handler", [
    'if ready then log() elseif player:IsInGroup(1) then player:Kick() else names[1] = id end',
    'if typeof(id) == "string" then log() else player:Kick("bad") end\nnames[1] = id',
    'if typeof(id) == "string" then log() else local n = strict and error("bad") end\nnames[1] = id',
])
def test_code_after_a_kick_or_a_conditional_error_still_runs(handler, tmp_path):
    assert rules(tmp_path, handler) == {"RG001"}


OTHER = "remote.OnServerEvent:Connect(function(player, id, other, mode)\n"


@pytest.mark.parametrize("between, reported", [
    ("id = other", True),
    ("id = other.id", True),
    ('id = other or "none"', True),
    ("id, n = other, 1", True),
    ("n, id = 1, other", True),
    ("id, other = other, id", True),
    ("for i = 1, 3 do names[i] = id id = other end", True),
    ("task.defer(function() names[1] = id end) id = other", True),
    ("n, id = other, id:lower()", False),
    ('id = "none"', False),
    ("id = id:lower()", False),
    ("id = clean(other)", False),
    ("id = NAMES[other]", False),
    ("id = root.Position - other", False),
    ("id = other + 1", False),
    ("other = id", False),
])
def test_a_check_ends_where_the_value_becomes_another_client_value(between, reported, tmp_path):
    path = tmp_path / "Shop.server.luau"
    path.write_text(f"{OTHER}{CHECK}\n{between}\nnames[1] = id\nend)\n", encoding="utf-8")
    found = {f.rule for f in scan_path(path, load_config(tmp_path)).findings if "'id'" in f.message}
    assert ("RG001" in found) == reported


@pytest.mark.parametrize("handler, reported", [
    ('if typeof(id) ~= "string" then id = "none" end', False),
    ('if typeof(id) ~= "string" then id = settings.name end', False),
    ('if not id or typeof(id) ~= "string" then id = "none" end', False),
    ("if not isValid(id) then id = nil end", False),
    ('if typeof(id) == "string" then log() else id = "none" end', False),
    ('if typeof(id) ~= "string" then id = other end', True),
    ('if not id then id = "none" end', True),
    ('if ready then id = "none" end', True),
    ("if ready then id = settings.name end", True),
    ("id = settings.name", True),
])
def test_a_bad_value_replaced_by_a_default_is_checked(handler, reported, tmp_path):
    path = tmp_path / "Shop.server.luau"
    path.write_text(f"{OTHER}{handler}\nnames[1] = id\nend)\n", encoding="utf-8")
    found = {f.rule for f in scan_path(path, load_config(tmp_path)).findings if "'id'" in f.message}
    assert ("RG001" in found) == reported


@pytest.mark.parametrize("handler", [
    "if not id:IsDescendantOf(workspace) or id:GetAttribute(1) ~= 5 then return end",
    'if typeof(id) == "Instance" and id.Name == "a" then log() end',
    "if not isValid(id) or save(id) then return end",
    "local ok = isValid(id) and save(id)",
    "assert(isValid(id) and save(id))",
])
def test_a_check_covers_the_rest_of_its_own_condition(handler, tmp_path):
    assert rules(tmp_path, handler) == set()


@pytest.mark.parametrize("handler", [
    "if id:GetAttribute(1) ~= 5 or not id:IsDescendantOf(workspace) then return end",
    "if isValid(id) or save(id) then return end",
    "if not isValid(id) and save(id) then return end",
    'if typeof(id) ~= "string" then names[1] = id return end',
    'if typeof(id) ~= "string" then save(id, 1) return end',
])
def test_what_runs_for_a_bad_value_is_not_covered(handler, tmp_path):
    assert rules(tmp_path, handler) == {"RG001"}


@pytest.mark.parametrize("handler", [
    "if id ~= other then return end",
    "if other.id ~= id then return end",
    "if id == other then names[1] = id end",
    "if id ~= id then return end",
    "if typeof(id) ~= other then return end",
    "local kind = typeof(id) if other.kind ~= kind then return end",
    "if not table.find(other, id) then return end",
    "if not table.find(other.list, id) then return end",
    "local found = table.find(other, id) if found == nil then return end",
])
def test_another_client_value_proves_nothing(handler, tmp_path):
    path = tmp_path / "Shop.server.luau"
    path.write_text(f"{OTHER}{handler}\nnames[1] = id\nend)\n", encoding="utf-8")
    found = {f.rule for f in scan_path(path, load_config(tmp_path)).findings if "'id'" in f.message}
    assert "RG001" in found


@pytest.mark.parametrize("handler", [
    "if id ~= NAMES[other] then return end",
    "if id ~= nameOf(other) then return end",
    "if not table.find(NAMES[other], id) then return end",
    "if id ~= player.Name then return end",
])
def test_a_server_value_picked_by_the_client_is_a_check(handler, tmp_path):
    path = tmp_path / "Shop.server.luau"
    path.write_text(f"{OTHER}{handler}\nnames[1] = id\nend)\n", encoding="utf-8")
    found = {f.rule for f in scan_path(path, load_config(tmp_path)).findings if "'id'" in f.message}
    assert "RG001" not in found


COINS = """remote.OnServerEvent:Connect(function(player, amount, times)
if typeof(amount) ~= "number" or typeof(times) ~= "number" then return end
if not (amount >= 1 and amount <= 10) then return end
"""


@pytest.mark.parametrize("change, reported", [
    ("amount = times", True),
    ("amount = times * 2", True),
    ("amount = math.floor(times)", True),
    ("amount = amount * times", True),
    ("amount *= times", True),
    ("amount = (times + 1) / 2", True),
    ("amount = math.clamp(times, 1, 5)", False),
    ("amount = amount * math.clamp(times, 1, 5)", False),
    ("amount = PRICES[times]", False),
    ("amount = priceOf(times)", False),
    ("amount = amount * 2", False),
    ("amount = math.floor(amount)", False),
])
def test_limits_end_where_another_client_number_comes_in(change, reported, tmp_path):
    path = tmp_path / "Shop.server.luau"
    path.write_text(f"{COINS}{change}\nplayer.leaderstats.Coins.Value += amount\nend)\n", encoding="utf-8")
    found = {f.rule for f in scan_path(path, load_config(tmp_path)).findings if "'amount'" in f.message}
    assert ("RG002" in found) == reported


@pytest.mark.parametrize("change, reported", [
    ("id = tostring(id)", False),
    ("id = tostring(id):lower()", False),
    ("id = string.sub(tostring(id), 1, 20)", False),
    ("id = tonumber(id) or 0", False),
    ('id = id and tostring(id) or "none"', False),
    ('id = tostring(id or "none")', False),
    ("id = math.floor(tonumber(id) or 0)", False),
    ("id = id[tostring(player.UserId)]", True),
    ("id = merge(id, tostring(player.UserId))", True),
    ("id = { raw = id, at = tostring(1) }", True),
    ("id = ready and tostring(id) or id", True),
    ("id = tostring(Store:register(id))", True),
])
def test_a_conversion_counts_when_it_is_what_is_kept(change, reported, tmp_path):
    assert rules(tmp_path, change) == ({"RG001"} if reported else set())


@pytest.mark.parametrize("line", [
    'if typeof(id) == "string" and ready then names[1] = id end',
    'local ok = typeof(id) == "string" if ok then names[1] = id end',
    "id = mode if not isValid(id) then return end names[1] = id",
    'if typeof(id) ~= "string" then id = "none" end names[1] = id',
    "for i = 1, 3 do local ok = isValid(id) if ok then names[1] = id end end",
    'if typeof(id) ~= "string" then return false, "bad " .. id end',
])
def test_many_checks_stay_within_the_work_limit(line, tmp_path):
    path = tmp_path / "Shop.server.luau"
    lines = "\n".join([line] * 1200)
    path.write_text(f"remote.OnServerEvent:Connect(function(player, id, mode)\n{lines}\neval(id)\nend)\n", encoding="utf-8")
    assert scan_path(path, load_config(tmp_path)).warnings == []


LOOP = "local found = false\nfor {0} do if {1} then found = true end end\nif not found then return end"


@pytest.mark.parametrize("before", [
    LOOP.format("_, v in mode", "v == id"),
    LOOP.format("_, v in pairs(mode)", "v == id"),
    LOOP.format("_, v in ipairs(mode.items)", "v.name == id"),
    LOOP.format("name in mode", "name == id"),
    LOOP.format("name in next, mode", "name == id"),
    "local list = mode.items\n" + LOOP.format("_, v in list", "v == id"),
    "local found = nil\nfor _, v in mode do if v.name == id then found = v end end\nif not found then return end",
    "local wanted = mode\nif id ~= wanted then return end",
    "local wanted = mode\nif typeof(id) ~= wanted then return end",
    "local first = mode.name\nlocal wanted = first\nif id ~= wanted then return end",
    "local list = mode\nif not table.find(list, id) then return end",
    "if typeof(id) ~= `{mode}` then return end",
    "if typeof(id) ~= `{mode.kind}` then return end",
    "local wanted = `{mode}`\nif typeof(id) ~= wanted then return end",
    "local v = mode\nfor v = 1, 3 do log(v) end\nif id ~= v then return end",
    "local v = mode\nfor _, v in LIST do log(v) end\nif id ~= v then return end",
    "local v = mode\ndo local v = 1 end\nif id ~= v then return end",
    "local a, v = 1, mode\nif id ~= v then return end",
])
def test_being_equal_to_a_copy_of_another_client_value_proves_nothing(before, tmp_path):
    assert rules(tmp_path, f"{before}\nnames[1] = id") == {"RG001"}


@pytest.mark.parametrize("before", [
    LOOP.format("_, v in LIST", "v == id"),
    LOOP.format("_, v in Shop:GetItems(mode)", "v.name == id"),
    "for _, v in mode do log(v) end\n" + LOOP.format("_, v in LIST", "v == id"),
    "do local v = mode end\nlocal v = LIST[1]\nif id ~= v then return end",
    "local item = ITEMS[mode]\nif item.name ~= id then return end",
    "if typeof(id) ~= `{KIND}` then return end",
    "if id ~= `{player.UserId}` then return end",
    "if typeof(id) ~= `string` then return end",
])
def test_being_equal_to_a_value_the_server_has_is_a_check(before, tmp_path):
    assert rules(tmp_path, f"{before}\nnames[1] = id") == set()


@pytest.mark.parametrize("value", ["nil", "mode", '"x"'])
@pytest.mark.parametrize("after", [
    'local n = typeof(id) == "number" and reset() and (id + 1)',
    'local n = typeof(id) ~= "number" or reset() and (id + 1)',
    'local ok = typeof(id) == "number"\nif ok and reset() then\nnames[1] = id + 1\nend',
])
def test_a_function_that_sets_the_value_ends_a_check_kept_in_an_expression(value, after, tmp_path):
    assert rules(tmp_path, f"local function reset()\nid = {value}\nreturn true\nend\n{after}") == {"RG001"}


def test_a_function_with_its_own_variable_of_that_name_changes_nothing(tmp_path):
    before = "local function reset()\nlocal id = 1\nid = 2\nreturn true\nend\n"
    assert rules(tmp_path, before + 'local n = typeof(id) == "number" and reset() and (id + 1)') == set()


def amounts(tmp_path, handler):
    pay = "stats.Coins.Value += "
    handler = handler.replace("PAY ", pay) if "PAY " in handler else f"{handler}\n{pay}id"
    return rules(tmp_path, f'if typeof(id) ~= "number" then return end\n{handler}')


@pytest.mark.parametrize("handler", [
    'if id > 5 then warn("x") end',
    "if id > 100 then achieve(player) end",
    "if id > 5 then log() else log() end",
    "if id > 5 then log() elseif id < 0 then log() end",
    "if id < 0 or id > 5 then log() end",
    "if id > 5 and ready then return end",
    "if ready then if id > 5 then return end end",
    'local big = id > 5\nif big then warn("x") end',
    'local total = id * 2\nif total > 5 then warn("x") end\nPAY total',
    "if id > 0 and id < 5 then log() else PAY id end",
])
def test_an_amount_is_only_limited_where_the_comparison_decides_what_runs(handler, tmp_path):
    assert amounts(tmp_path, handler) == {"RG002"}


@pytest.mark.parametrize("handler", [
    "if id > 5 then return end",
    "if 5 < id then return end",
    "if id < 0 or id > 5 then return end",
    "if not (id >= 1 and id <= LIMIT) then return end",
    "if id > 0 and id < 5 then PAY id end",
    "if id > 5 then return elseif id < 0 then log() end",
    "if id > 5 then log() return else log() end",
    "local fine = id > 0 and id < 5\nif not fine then return end",
    "local total = id * 2\nif total < 0 or total > 5 then return end\nPAY total",
    "if id > 5 then id = 5 end",
    "id = math.clamp(id, 0, 5)",
])
def test_an_amount_with_a_limit_is_not_reported(handler, tmp_path):
    assert amounts(tmp_path, handler) == set()


@pytest.mark.parametrize("handler", [
    'if typeof(id) ~= "string" and ready then return else names[1] = id end',
    'if typeof(id) ~= "string" and ready then\nreturn\nelse\nnames[1] = id\nend',
    'if typeof(id) ~= "string" and ready then return elseif late then names[1] = id end',
    'if typeof(id) ~= "string" and ready then return; else names[1] = id end',
    'if typeof(id) ~= "string" and ready then if late then return end else names[1] = id end',
])
def test_a_return_without_a_value_does_not_cover_the_next_branch(handler, tmp_path):
    assert rules(tmp_path, handler) == {"RG001"}


def test_a_return_without_a_value_does_not_cover_a_payout_in_the_next_branch(tmp_path):
    assert amounts(tmp_path, "if id >= 100 and ready then return else PAY id end") == {"RG002"}
