from __future__ import annotations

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

from remoteguard.handlers import find_handlers, match_block_end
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
