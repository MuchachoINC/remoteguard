from __future__ import annotations

from pathlib import Path

import pytest


def test_group_walk_charges_actual_token_work():
    from remoteguard.handlers import AnalysisLimit, _skip_group, analysis_budget
    from remoteguard.tokenizer import tokenize

    tokens = tokenize("(string, number)")
    with analysis_budget(len(tokens) - 1), pytest.raises(AnalysisLimit):
        _skip_group(tokens, 0, "(", ")")
    with analysis_budget(len(tokens)):
        assert _skip_group(tokens, 0, "(", ")") == len(tokens) - 1


def test_named_lookup_charges_each_scope_visited():
    from remoteguard.handlers import AnalysisLimit, _Scope, _visible_function, analysis_budget

    scopes = [_Scope("file"), _Scope("if"), _Scope("do")]
    with analysis_budget(2), pytest.raises(AnalysisLimit):
        _visible_function("handle", scopes)
    with analysis_budget(3):
        assert _visible_function("handle", scopes) is None

from remoteguard.baseline import fingerprint
from remoteguard.config import Config
from remoteguard.handlers import find_handlers, match_block_end
from remoteguard.scan import scan_path
from remoteguard.tokenizer import tokenize


def find(src, path="a.lua"):
    return find_handlers(tokenize(src), path)


def body_text(h):
    return " ".join(t.value for t in h.body if t.kind != "comment")


def test_inline_connect():
    hs = find("Remotes.Buy.OnServerEvent:Connect(function(plr, a)\n  print(a)\nend)")
    assert len(hs) == 1
    h = hs[0]
    assert (h.remote, h.kind, h.params, h.line, h.path) == (
        "Remotes.Buy", "event", ["plr", "a"], 1, "a.lua")
    assert body_text(h) == "print ( a )"


def test_once_and_connect_parallel():
    hs = find("r.OnServerEvent:Once(function(p) end)\nr.OnServerEvent:ConnectParallel(function(p) end)")
    assert [h.kind for h in hs] == ["event", "event"]
    assert [h.line for h in hs] == [1, 2]


@pytest.mark.parametrize("value", [
    "if a then 1 else if b then 2 else 3",
    "if a then if b then 1 else 2 else 3",
    "if if a then b else c then 1 else 2",
    "if a then 1 elseif if b then a else c then 2 else 3",
    "if a then function() if b then return end end else if b then 2 else 3",
    "f(if a then 1 else if b then 2 else 3)",
])
def test_an_if_inside_an_if_expression_does_not_move_the_handler_end(value):
    (h,) = find(f"r.OnServerEvent:Connect(function(p, a)\nif a then\nlocal x = {value}\nend\nend)\nafter()\nif q then\nend")
    assert body_text(h).split() == [t.value for t in tokenize(f"if a then local x = {value} end")]


def test_old_lowercase_connect_is_read():
    hs = find("r.OnServerEvent:connect(function(p, a) end)\nr.OnServerEvent:connect(buy)")
    assert [(h.remote, h.kind, h.params) for h in hs] == [("r", "event", ["p", "a"])]
    assert find("r.OnServerEvent:once(function(p) end)") == []  # never existed, so it never runs
    assert len(_handlers("local S = Knit.CreateService {}\nS.Client.OnServerEvent:connect(function(p, a) end)\n")) == 1


def test_bracket_access_and_service_chain():
    hs = find('Remotes["Buy"].OnServerEvent:Connect(function(p) end)')
    assert hs[0].remote == 'Remotes["Buy"]'
    hs = find('game:GetService("ReplicatedStorage").Remotes.Buy.OnServerEvent:Connect(function(p) end)')
    assert hs[0].remote == 'game:GetService("ReplicatedStorage").Remotes.Buy'
    hs = find("script.Parent.Fire.OnServerEvent:Connect(function(p) end)")
    assert hs[0].remote == "script.Parent.Fire"


def test_on_server_invoke():
    hs = find("local x = 1\nrf.OnServerInvoke = function(player, item)\n  return 1\nend")
    assert len(hs) == 1
    assert (hs[0].kind, hs[0].remote, hs[0].params, hs[0].line) == ("invoke", "rf", ["player", "item"], 2)
    assert body_text(hs[0]) == "return 1"


def test_named_function_above_binding():
    src = "local function h(p, x)\n  print(x)\nend\nr.OnServerEvent:Connect(h)"
    hs = find(src)
    assert len(hs) == 1
    assert hs[0].params == ["p", "x"]
    assert body_text(hs[0]) == "print ( x )"
    assert hs[0].line == 4


def test_named_function_below_binding_is_out_of_scope():
    src = "r.OnServerInvoke = h\nlocal function h(p, x)\n  print(x)\nend"
    assert find(src) == []


def test_named_functions_follow_shadowing_and_restore_outer_definition():
    src = """local function h(player) return "outer" end
do
    local function h(player) return "inner" end
    a.OnServerInvoke = h
end
b.OnServerInvoke = h
local function h(player) return "newer" end
c.OnServerInvoke = h
"""
    assert [(h.remote, body_text(h)) for h in find(src)] == [
        ("a", 'return "inner"'),
        ("b", 'return "outer"'),
        ("c", 'return "newer"'),
    ]


def test_definition_from_sibling_branch_is_not_visible():
    src = """if ready then
    local function h(player) end
else
    r.OnServerInvoke = h
end
"""
    assert find(src) == []


def test_if_expression_does_not_clear_enclosing_branch_locals():
    src = """if ready then
    local function h(player) end
    local size = if compact then 1 elseif small then 2 else if wide then 3 else 4
    r.OnServerInvoke = h
end
"""
    assert [h.remote for h in find(src)] == ["r"]


def test_non_function_local_and_parameter_shadow_handler_name():
    src = """local function h(player) end
do
    local keep, h = 1, nil
    a.OnServerInvoke = h
end
local function setup(h)
    b.OnServerInvoke = h
end
c.OnServerInvoke = h
"""
    assert [h.remote for h in find(src)] == ["c"]


def test_named_variants():
    src = "function h(p) end\nr.OnServerEvent:Connect(h)"
    assert len(find(src)) == 1
    src = "local h = function(p, a) end\nr.OnServerEvent:Connect(h)"
    assert find(src)[0].params == ["p", "a"]
    src = "function Module.onBuy(p, a) end\nr.OnServerEvent:Connect(Module.onBuy)"
    assert find(src)[0].params == ["p", "a"]
    src = "function Module:onBuy(p, a) end\nr.OnServerEvent:Connect(Module.onBuy)"
    assert find(src)[0].params == ["p", "a"]


def test_unresolved_is_skipped():
    assert find("r.OnServerEvent:Connect(missing)") == []
    assert find("r.OnServerEvent:Connect(Mod.missing)") == []
    assert find("r.OnServerEvent:Connect(") == []


def test_nested_blocks_balance():
    src = """r.OnServerEvent:Connect(function(p, n)
  if n then return end
  for i = 1, n do
    while true do
      repeat n -= 1 until n < 0
      if a then x() elseif b then y() else z() end
    end
  end
  local f = function() return 1 end
  do print(1) end
end)
after()"""
    hs = find(src)
    assert body_text(hs[0]).endswith("do print ( 1 ) end")
    assert "after" not in body_text(hs[0])


def test_typed_params_and_return_type():
    src = "r.OnServerEvent:Connect(function(player: Player, amount: number?, t: {[string]: number}, ...: any): number\n  return 1\nend)"
    h = find(src)[0]
    assert h.params == ["player", "amount", "t", "..."]
    assert body_text(h) == "return 1"


def test_generics_and_function_type_return():
    src = "local function h<T>(p: Player, cb: (a: number) -> T): (number) -> string\n  return f\nend\nr.OnServerEvent:Connect(h)"
    h = find(src)[0]
    assert h.params == ["p", "cb"]
    assert body_text(h) == "return f"


def test_if_expression_has_no_end():
    src = "r.OnServerEvent:Connect(function(p)\n  local v = if p then 1 else 2\n  return v\nend)\nnext()"
    h = find(src)[0]
    assert body_text(h) == "local v = if p then 1 else 2 return v"


def test_comments_kept_in_body():
    src = "r.OnServerEvent:Connect(function(p)\n  -- note\n  x()\nend)"
    assert any(t.kind == "comment" for t in find(src)[0].body)


def test_nested_handler_in_loop():
    src = "for _, r in remotes do\n  r.OnServerEvent:Connect(function(p)\n    x()\n  end)\nend"
    hs = find(src)
    assert len(hs) == 1 and hs[0].remote == "r" and hs[0].line == 2


def test_no_bindings():
    assert find("local x = 1\nprint(x)") == []
    assert find("") == []


def test_match_block_end():
    toks = tokenize("function f() if a then return end end x")
    assert toks[match_block_end(toks, 0)].value == "end"
    assert match_block_end(toks, 0) == len(toks) - 2
    toks = tokenize("repeat x() until y z")
    assert toks[match_block_end(toks, 0)].value == "until"
    toks = tokenize("for i = 1, 2 do if a then end end")
    assert match_block_end(toks, 0) == len(toks) - 1
    toks = tokenize("function f() if a then")
    assert match_block_end(toks, 0) == len(toks) - 1


def test_loop_variable_shadows_handler_name_only_in_loop_body():
    src = """local function h(player) end
for _, h in callbacks do
    a.OnServerInvoke = h
end
b.OnServerInvoke = h
"""
    assert [h.remote for h in find(src)] == ["b"]


def test_named_handler_depth_limit_keeps_the_boundary():
    for depth, expected_handlers in [(500, 1), (501, 0)]:
        src = (
            "local function callback(player)\n"
            + "if ready then\n" * depth
            + "end\n" * depth
            + "end\n"
            + "remote.OnServerInvoke = callback\n"
        )
        assert len(find(src)) == expected_handlers


KNIT_SERVICE = (
    'local Knit = require(game:GetService("ReplicatedStorage").Packages.Knit)\n'
    "local ShopService = Knit.CreateService {\n"
    '  Name = "ShopService",\n'
    "  Client = { Refund = Knit.CreateSignal() },\n"
    "}\n"
    "function ShopService.Client:Buy(player, itemId, amount)\n"
    "  player.leaderstats.Coins.Value -= amount\n"
    "end\n"
    "function ShopService.Client.Gift(self, player, amount: number)\n"
    "  player.leaderstats.Coins.Value += amount\n"
    "end\n"
    "function ShopService:AddCoins(player, amount)\n"
    "  player.leaderstats.Coins.Value += amount\n"
    "end\n"
    "function ShopService:KnitStart()\n"
    "  self.Client.Refund:Connect(function(player, orderId)\n"
    "    self.Orders[orderId] = nil\n"
    "  end)\n"
    "end\n"
    "return ShopService\n"
)


def _handlers(src: str):
    from remoteguard.handlers import find_handlers
    from remoteguard.tokenizer import tokenize

    return find_handlers(tokenize(src), "ShopService.luau")


def test_knit_client_methods_and_signals_are_handlers():
    found = {h.remote: h for h in _handlers(KNIT_SERVICE)}
    assert set(found) == {"ShopService.Client:Buy", "ShopService.Client.Gift", "self.Client.Refund"}
    assert found["ShopService.Client:Buy"].params == ["player", "itemId", "amount"]
    assert found["ShopService.Client:Buy"].kind == "invoke"
    # The dot form names the service table first; the player comes second.
    assert found["ShopService.Client.Gift"].params == ["player", "amount"]
    assert found["ShopService.Client.Gift"].types == {"amount": "number"}
    assert found["self.Client.Refund"].params == ["player", "orderId"]
    assert found["self.Client.Refund"].kind == "event"


def test_client_tables_are_ignored_without_a_knit_service():
    src = KNIT_SERVICE.replace("Knit.CreateService {", "{").replace("Knit.CreateSignal()", "Signal.new()")
    assert _handlers(src) == []


def test_knit_method_shapes_that_are_not_client_methods():
    for definition in (
        "function Client:Buy(player, amount)",
        "function ShopService.Client.Helpers.Buy(self, player, amount)",
        "function ShopService:Client(player, amount)",
        "function Other.Client:Buy(player, amount)",
    ):
        src = "local ShopService = Knit.CreateService {}\n" + definition + "\n  store.Value = amount\nend\n"
        assert _handlers(src) == [], definition


def test_knit_dot_method_without_parameters_is_still_a_handler():
    src = "local S = Knit.CreateService {}\nfunction S.Client.Ping()\n  return 1\nend\n"
    (handler,) = _handlers(src)
    assert handler.remote == "S.Client.Ping" and handler.params == []


def test_knit_assigned_client_function_is_a_handler():
    src = (
        "local S = Knit.CreateService({ Name = 'S' })\n"
        "S.Client.Buy = function(self, player, amount)\n  store.Value = amount\nend\n"
    )
    (handler,) = _handlers(src)
    assert (handler.remote, handler.kind, handler.params) == ("S.Client.Buy", "invoke", ["player", "amount"])


def test_knit_matching_needs_a_service_made_by_a_create_service_call():
    # A local signal object or a home-made CreateService must not be read as Knit.
    local_signal = (
        "local S = Knit.CreateService {}\n"
        "Session.Client.Changed:Connect(function(player, value)\n  store.Value = value\nend)\n"
    )
    assert _handlers(local_signal) == []
    own_factory = (
        "local function CreateService() end\nlocal S = {}\n"
        "function S.Client:Buy(player, amount)\n  store.Value = amount\nend\n"
    )
    assert _handlers(own_factory) == []


def test_direct_remote_under_a_client_table_is_counted_once_in_a_knit_file():
    src = (
        "local S = Knit.CreateService {}\n"
        "S.Client.OnServerEvent:Connect(function(player, amount)\n  store.Value = amount\nend)\n"
    )
    assert len(_handlers(src)) == 1


def test_optional_return_type_does_not_cut_the_handler_body_short():
    for header in (
        "local S = Knit.CreateService {}\nfunction S.Client:Buy(player, amount): number?",
        "R.OnServerInvoke = function(player, amount): number?",
    ):
        src = header + "\n  if amount then\n    print(1)\n  end\n  store.Value = amount\nend\n"
        (handler,) = _handlers(src)
        assert any(t.value == "store" for t in handler.body), header


def test_knit_services_are_scanned_end_to_end(tmp_path):
    from remoteguard.config import load_config
    from remoteguard.scan import scan_path

    (tmp_path / "ShopService.luau").write_text(KNIT_SERVICE, encoding="utf-8")
    result = scan_path(tmp_path, load_config(tmp_path))
    assert result.handlers == 3
    by_remote = {(f.remote, f.rule) for f in result.findings}
    assert ("ShopService.Client:Buy", "RG001") in by_remote
    assert ("ShopService.Client:Buy", "RG002") in by_remote
    assert ("ShopService.Client.Gift", "RG002") in by_remote
    assert ("self.Client.Refund", "RG005") in by_remote
    assert not any(remote.startswith("ShopService:AddCoins") for remote, _ in by_remote)


def test_knit_service_names_survive_annotations_require_and_casts():
    for creation in (
        "local S: any = Knit.CreateService {}",
        "local S: Knit.Service = Knit.CreateService {}",
        "local S: Base & Api = Knit.CreateService {}",
        "local S: A | B = Knit.CreateService {}",
        "local S = require(Packages.Knit).CreateService {}",
        "local S = (Knit.CreateService({}) :: any)",
    ):
        src = creation + "\nfunction S.Client:Buy(player, amount)\n  store.Value = amount\nend\n"
        (handler,) = _handlers(src)
        assert handler.remote == "S.Client:Buy", creation


def test_generic_return_type_does_not_cut_the_handler_body_short():
    for header in (
        "local S = Knit.CreateService {}\nfunction S.Client:Buy(player, amount): Result<number?>",
        "R.OnServerInvoke = function(player, amount): Array<number>",
    ):
        src = header + "\n  if amount then\n    print(1)\n  end\n  store.Value = amount\nend\n"
        (handler,) = _handlers(src)
        assert any(t.value == "store" for t in handler.body), header


def test_self_client_signal_is_found_in_any_method_shape():
    connect = "  self.Client.Refund:Connect(function(player, value)\n    store.Value = value\n  end)\n"
    for start in (
        "function S:KnitStart()\n  local function helper()\n    return 1\n  end\n",
        "S.KnitStart = function(self)\n",
    ):
        src = "local S = Knit.CreateService {}\n" + start + connect + "end\n"
        (handler,) = _handlers(src)
        assert handler.remote == "self.Client.Refund", start


def test_knit_service_assigned_after_other_locals_keeps_its_own_name():
    src = (
        "local S\nlocal inventory\nS = Knit.CreateService {}\n"
        "function S.Client:Buy(player, amount)\n  store.Value = amount\nend\n"
    )
    (handler,) = _handlers(src)
    assert handler.remote == "S.Client:Buy"


def test_create_service_on_another_call_result_is_not_knit():
    src = (
        "local S = getWidgetFactory().CreateService()\n"
        "function S.Client:Buy(player, amount)\n  store.Value = amount\nend\n"
    )
    assert _handlers(src) == []


def test_knit_client_functions_inside_the_service_table_are_handlers():
    src = (
        "local S = Knit.CreateService {\n"
        '  Name = "S",\n'
        "  Client = {\n"
        "    Changed = Knit.CreateSignal(),\n"
        "    Buy = function(self, player, amount)\n      store.Value = amount\n    end,\n"
        '    ["Sell"] = function(self, player, n) store.Value = n end;\n'
        "    Nested = { Deep = function(self, player, x) end },\n"
        "  },\n"
        "  Helpers = { Run = function(self, player, x) end },\n"
        "}\n"
        'local T = Knit.CreateService({ Name = "T", Client = { Ping = function(self, player) end } })\n'
    )
    found = {h.remote: h.params for h in _handlers(src)}
    assert found == {"S.Client.Buy": ["player", "amount"], "S.Client.Sell": ["player", "n"], "T.Client.Ping": ["player"]}


def test_knit_client_bracket_assignment_is_a_handler():
    src = (
        "local S = Knit.CreateService {}\n"
        'S.Client["Buy"] = function(self, player, amount)\n  store.Value = amount\nend\n'
        'S.Client["not a name"] = function(self, player) end\n'
        'S.Client["\'Buy\'"] = function(self, player) end\n'
        'Other.Client["Buy"] = function(self, player) end\n'
    )
    (handler,) = _handlers(src)
    assert (handler.remote, handler.params) == ("S.Client.Buy", ["player", "amount"])


def test_client_tables_outside_create_service_are_not_handlers():
    for src in (
        "local S = Other.Make { Client = { Buy = function(self, player, a) end } }\nlocal K = Knit.CreateService {}\n",
        "local K = Knit.CreateService {}\nlocal T = { Client = { Buy = function(self, player, a) end } }\n",
        "local S = Knit.CreateService { Settings = { Client = { Buy = function(self, player, a) end } } }\n",
    ):
        assert _handlers(src) == [], src


def test_many_table_functions_in_a_knit_file_stay_within_the_work_limit():
    from remoteguard.config import Config
    from remoteguard.scan import scan_path
    import tempfile

    entries = ",\n".join(f"  f{i} = function(self, player, x) return x end" for i in range(3_000))
    src = "local S = Knit.CreateService {}\nlocal M = {\n" + entries + "\n}\n" + \
        "local T = Knit.CreateService { Client = {\n" + entries + "\n} }\n"
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "M.luau"
        path.write_text(src, encoding="utf-8")
        result = scan_path(path, Config())
    assert not result.warnings
    assert result.handlers == 3_000


@pytest.mark.parametrize("returns", ["", ": Array<number>", ": Map<string, number>", ": (number) -> ()"])
def test_functions_inside_a_client_function_body_are_not_handlers(returns):
    src = (
        "local S = Knit.CreateService { Client = {\n"
        f"  Buy = function(self, player){returns}\n    if player then print(1) end\n"
        "    local helper; helper = function(self, player, amount)\n"
        "      store.Value = amount\n    end\n  end,\n"
        "  [\"'Odd'\"] = function(self, player) end,\n"
        "  Sell = function(self, player, n) end,\n} }\n"
    )
    assert [h.remote for h in _handlers(src)] == ["S.Client.Buy", "S.Client.Sell"]


@pytest.mark.parametrize("knit", [False, True])
@pytest.mark.parametrize("before_if", [
    "local function helper(): Array<number>\n{IF}\nreturn {} end",
    "local function helper(): Map<string, Array<number>>\n{IF}\nreturn {} end",
    "local function helper(): Types.List<{ [string]: number? }> --[[ note ]]\n{IF}\nreturn {} end",
    "local function helper(): Array<(number, string) -> typeof(1 + 2)>\n{IF}\nreturn {} end",
    "local function helper<T...>(...: T...): T...\n{IF}\nreturn ... end",
    "local list: Array<number>\n{IF}",
    "local list = {} :: Array<number>\n{IF}",
    "local list: Array<number>?\n{IF}",
    "type List = Array<number>\n{IF}",
    "export type List<K, V...> = Types.Map<K, V...>\n{IF}",
    "local list: nil | Types.Array<number>\n{IF}",
    "local a, b = ...\n{IF}",
    "local n = 1 > if vip then 1 else 2",
    "local n = 1 > (if vip then 1 else 2)",
    "local n = a < b and b > if vip then 1 else 2",
    "print(a < b, c > if vip then 1 else 2)",
    "local n = a < b > if vip then 1 else 2",
    "local n = a.b < c.d > if vip then 1 else 2",
    "local t = { a < b, c > if vip then 1 else 2 }",
    "n = a < b, c > if vip then 1 else 2",
])
def test_an_if_after_a_type_does_not_end_the_handler_early(before_if, knit, tmp_path):
    from remoteguard.config import Config
    from remoteguard.scan import scan_path

    body = before_if.replace("{IF}", "if vip then print(1) end") + \
        "\nlocal inner; inner = function(self, player, n) store.Value = n end\nstore.Value = amount\nend"
    src = (f"local S = Knit.CreateService {{ Client = {{\nBuy = function(self, player, amount, ...)\n{body},\n}} }}\n" if knit
           else f"Buy.OnServerEvent:Connect(function(player, amount, ...)\n{body})\n")
    path = tmp_path / "Shop.luau"
    path.write_text(src, encoding="utf-8")
    result = scan_path(path, Config())
    line = src.split("\n").index("store.Value = amount") + 1
    assert result.handlers == 1
    assert {"RG001", "RG002"} <= {f.rule for f in result.findings if f.line == line}


def test_generic_types_before_many_ifs_stay_within_the_work_limit():
    from remoteguard.handlers import analysis_budget

    src = "R.OnServerEvent:Connect(function(player, amount)\n" + \
        "local x: Map<string, Array<number>>\nif amount then print(1) end\n" * 3_000 + "end)\n"
    with analysis_budget(4_000_000):
        (handler,) = _handlers(src)
    assert handler.body[-1].value == "end"


def test_two_comparisons_before_an_if_expression_do_not_run_the_handler_into_the_next_function(tmp_path):
    from remoteguard.config import Config
    from remoteguard.scan import scan_path

    path = tmp_path / "Shop.luau"
    path.write_text(
        "local lastFired = {}\nA.OnServerEvent:Connect(function(player, amount)\n"
        "  if lastFired[player] then return end\n  lastFired[player] = os.clock()\n"
        "  print(x < y, z > if c then 1 else 0)\nend)\n"
        "local Shop = {}\nfunction Shop.reset()\n  store.Value = amount\nend\n", encoding="utf-8")
    result = scan_path(path, Config())
    assert (result.handlers, result.findings) == (1, [])


@pytest.mark.parametrize("returns", ["", ": Array<number>"])
@pytest.mark.parametrize("assign", ["local Client; Client = ", "local Client\n    Client = ", "t = 1; Client = "])
def test_a_client_table_built_inside_a_service_function_is_not_the_services(assign, returns):
    src = (
        "local S = Knit.CreateService {\n"
        f"  Make = function(){returns}\n    if ready then print(1) end\n    {assign}"
        "{ Fake = function(self, player, amount) store.Value = amount end }\n    return Client\n  end,\n"
        "  Client = { Buy = function(self, player, amount) store.Value = amount end },\n}\n"
    )
    assert [h.remote for h in _handlers(src)] == ["S.Client.Buy"]


_BUY = "function S.Client:Buy(player, amount)\n  store.Value = amount\nend\n"
_SIGNAL = "  self.Client.{}:Connect(function(player, value)\n    store.Value = value\n  end)\n"


@pytest.mark.parametrize("header", [
    "local S = Knit.CreateService {}\nfunction S.Client:Buy(",
    "R.OnServerInvoke = function(",
])
def test_comparison_inside_a_typeof_type_does_not_end_the_header(header):
    src = header + "player, check: typeof(function(e) return e > 1 end), n: number)\n  store.Value = n\nend\n"
    (handler,) = _handlers(src)
    assert handler.params == ["player", "check", "n"] and handler.types == {"n": "number"}
    assert handler.body[0].value == "store"


@pytest.mark.parametrize("name", ["OnServerEvent", "OnServerInvoke"])
def test_knit_signals_named_like_remotes_keep_their_full_name(name):
    src = "local S = Knit.CreateService {}\nfunction S:KnitStart()\n" + _SIGNAL.format(name) + "end\n"
    assert [h.remote for h in _handlers(src)] == [f"self.Client.{name}"]


def test_a_file_cut_off_before_the_final_end_keeps_its_last_token():
    (handler,) = _handlers("R.OnServerEvent:Connect(function(player, amount)\n  store.Value = amount")
    assert handler.body[-1].value == "amount"


def test_an_annotated_local_before_a_field_assignment_is_not_the_service():
    src = "local cached: (Cache?)\nRegistry.Shop = Knit.CreateService {}\n"
    assert _handlers(src + _BUY.replace("S.Client", "cached.Client")) == []
    for annotation in ("Result<K, V>", "Result<K, Map<string, number>>", "typeof(Base)", "{ [string]: any }", "Result<typeof(2 > 1)>", "Result<K, typeof(f(a > b))>?"):
        assert len(_handlers(f"local S: {annotation} = Knit.CreateService {{}}\n" + _BUY)) == 1, annotation


_GO = "() self.Client.Buy:Connect(function(player, n) store.Value = n end) end\n"


@pytest.mark.parametrize("src", [
    'local def = { Name = "S", Client = {} }\nfunction def:KnitStart' + _GO + "local S = Knit.CreateService(def)\n",
    "local S = Knit.CreateService {}\nlocal W = {}\nfunction W:Bind" + _GO + "function S:KnitStart() W.Bind(S) end\n",
    "local S = Knit.CreateService {}\nlocal W = {}\nfunction W:Bind() self = S; local go = function" + _GO + "end\n",
    "local S = Knit.CreateService {}\nlocal W = {}\nfunction W:Bind() bind(nil, S, function(_, self) "
    "self.Client.Buy:Connect(function(player, n) store.Value = n end) end) end\n",
    "local build = require(script.Factory)\nlocal function CreateService(t) return build(t) end\n"
    "local S = CreateService {}\nfunction S:KnitStart" + _GO,
])
def test_self_client_is_checked_wherever_self_may_be_the_service(src):
    assert [h.remote for h in _handlers(src)] == ["self.Client.Buy"]


def test_an_unclosed_typeof_in_a_header_does_not_lose_the_handler():
    src = "R.OnServerEvent:Connect(function(player, a: typeof(b, n)\n  store.Value = n\nend)\n"
    assert len(_handlers(src)) == 1


# --- `function remote.OnServerInvoke(player, ...)` ---------------------------------------


def _reported(folder, source):
    target = folder / "Shop.server.luau"
    target.write_text(source, encoding="utf-8")
    return [(f.rule, f.severity, f.line, f.remote, f.message, fingerprint(f)) for f in scan_path(target, Config()).findings]


@pytest.mark.parametrize("remote", ["remote", "Remotes.Buy", "self.remote", "game.ReplicatedStorage.Remotes.Buy"])
def test_a_function_definition_is_the_same_handler_as_an_assignment(remote, tmp_path):
    body = "(player: Player, itemId: string, count: number): number?\n  data[player].coins += count\n  give(itemId.name)\n  return 1\nend\n"
    defined = _reported(tmp_path, f"function {remote}.OnServerInvoke{body}")
    assert defined == _reported(tmp_path, f"{remote}.OnServerInvoke = function{body}")
    assert {(rule, found) for rule, _, _, found, _, _ in defined} == {("RG001", remote), ("RG002", remote)}


def test_a_generic_definition_is_a_handler_too(tmp_path):
    body = "<T, U...>(player: Player, itemId: T, ...: U...)\n  Bank.give(player, itemId.name)\nend\n"
    defined = _reported(tmp_path, f"function remote.OnServerInvoke{body}")
    assert defined == _reported(tmp_path, f"remote.OnServerInvoke = function{body}")
    assert {rule for rule, *_ in defined} == {"RG001"}


def test_a_defined_handler_ends_at_its_own_end():
    (h,) = find("function r.OnServerInvoke(plr, a: T, ...): Array<T>\n  if a then use(a) end\nend\nafter()")
    assert (h.remote, h.kind, h.params, h.line) == ("r", "invoke", ["plr", "a", "..."], 1)
    assert body_text(h) == "if a then use ( a ) end"


def test_a_call_or_another_name_is_not_a_defined_handler():
    assert find("print(remote.OnServerInvoke(player, 1))\nfunction r.OnServerInvoked(p, a) end\nfunction OnServerInvoke(p, a) end") == []
    assert find("function r.OnClientInvoke(a) end\nfunction r.OnServerEvent(p, a) end\nfunction r:OnServerInvoke(p, a) end") == []


@pytest.mark.parametrize("source", [
    "local Net = {}\nfunction Net.OnServerInvoke(name, callback) end",
    "local Net = {}\nfunction Net.OnServerInvoke() end",
    "local Net = setmetatable({}, {})\nfunction Net.OnServerInvoke(name, callback) end",
    "local Net: { [string]: any } = {}\nfunction Net.OnServerInvoke(name: string, callback) end",
    "local Net = { Server = {} }\nfunction Net.Server.OnServerInvoke(name, callback) end",
    "local Net = { Shared = { 1, { 2 } }, Server = {} }\nfunction Net.Server.OnServerInvoke(name, callback) end",
    "local Net = { Shared = Shared, Server = {} }\nfunction Net.Server.OnServerInvoke(name, callback) end",
    "local Net = {}\nNet.Server = {}\nfunction Net.Server.OnServerInvoke(name, callback) end",
])
def test_a_function_that_registers_handlers_is_not_one(source):
    assert find(source) == []  # it is called as `Net.OnServerInvoke("Buy", function(player, id) ... end)`


@pytest.mark.parametrize("source", [
    "local Net = {}\nfunction Net.OnServerInvoke(player, id) end",
    "local Net = {}\nfunction Net.OnServerInvoke(_, id) end",
    "local Net = {}\nfunction Net.Buy.OnServerInvoke(from, id) end",
    "local Buy = Remotes.Buy\nfunction Buy.OnServerInvoke(from, id) end",
    "Net.OnServerInvoke = function(from, id) end\nNet = {}",
    "local Net = {}\nlocal Prices = { Buy = {} }\nfunction Net.Buy.OnServerInvoke(from, id) end",
    "local Prices = {}\nPrices.Buy = {}\nlocal Buy = Remotes.Buy\nfunction Buy.OnServerInvoke(from, id) end",
    "local Net = { { Buy = {} } }\nfunction Net.Buy.OnServerInvoke(from, id) end",
    "local function f()\nlocal Buy = {}\nend\nlocal Buy = Remotes.Buy\nfunction Buy.OnServerInvoke(from, id) end",
    "local function f()\nlocal Buy = {}\nend\nlocal Buy: RemoteFunction = Remotes.Buy\nfunction Buy.OnServerInvoke(from, id) end",
    "local Net = { Buy = {} }\nNet.Buy = Remotes.Buy\nfunction Net.Buy.OnServerInvoke(from, id) end",
    "local Net = {}\nNet = Remotes\nfunction Net.OnServerInvoke(from, id) end",
    "local r = {}\nr, _ = Instance.new('RemoteFunction')\nfunction r.OnServerInvoke(from, id) end",
    "local r, f = {}, 1\nr, f = Remotes.Buy, 2\nfunction r.OnServerInvoke(from, id) end",
    "local a, r = {}, Remotes.Buy\nfunction r.OnServerInvoke(from, id) end",
    "local r = {}\nf, r = 2, Remotes.Buy\nfunction r.OnServerInvoke(from, id) end",
    "local r = {}\nfunction f()\nlocal a: number, r, _: any = 1, Remotes.Buy\nfunction r.OnServerInvoke(from, id) end\nend",
    "local Buy = Remotes[{}]\nfunction Buy.OnServerInvoke(from, id) end",
    "local Buy = find({ name = 'Buy' })\nfunction Buy.OnServerInvoke(from, id) end",
    "if Buy == {} then end\nfunction Buy.OnServerInvoke(from, id) end",
])
def test_any_other_definition_is_a_handler(source):
    assert len(find(source)) == 1


def test_a_knit_method_with_this_name_is_found_once():
    src = "local S = Knit.CreateService {}\nfunction S.Client:OnServerInvoke(player, id) end\nfunction r.OnServerInvoke(player, id) end\n"
    assert [(h.remote, h.params) for h in _handlers(src)] == [("S.Client:OnServerInvoke", ["player", "id"]), ("r", ["player", "id"])]


def test_many_registering_functions_stay_within_the_work_limit(tmp_path):
    source = "local M = {}\n" + "".join(f"function M.OnServerInvoke(name, f)\n  local a{n} = f\nend\n" for n in range(3000))
    target = tmp_path / "Shop.server.luau"
    target.write_text(source, encoding="utf-8")
    assert scan_path(target, Config()).warnings == []


def test_a_long_chain_of_calls_stays_within_the_work_limit(tmp_path):
    source = "r.OnServerInvoke = function(player, id) id.Parent = nil end\nx" + ".OnServerInvoke()" * 3000 + "\n"
    target = tmp_path / "Shop.server.luau"
    target.write_text(source, encoding="utf-8")
    result = scan_path(target, Config())
    assert result.warnings == [] and result.handlers == 1
