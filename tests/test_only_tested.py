"""A field of a client value that is only tested, and a value that only goes back to its sender, are no findings."""

import pytest

from remoteguard.config import load_config
from remoteguard.scan import scan_path


def report(tmp_path, body, params="player, data, other"):
    target = tmp_path / "Shop.server.luau"
    target.write_text(f"remote.OnServerEvent:Connect(function({params})\n{body}\nend)\n", encoding="utf-8")
    return [(f.line, f.severity) for f in scan_path(target, load_config(tmp_path)).findings
            if f.rule == "RG001" and "'data'" in f.message]


@pytest.mark.parametrize("body", [
    'if data.kind == "open" then open() end',
    'if data[KIND] == "open" then open() end',
    'if data["kind"] == "open" then open() end',
    'if data[Keys.Kind] ~= "open" then return end',
    'if "open" == data.kind then open() end',
    "if data.kind == Kinds.Open then open() end",
    "if data.request.kind == 1 then open() end",
    "if data.Magnitude > 0 then open() end",
    "if data.count <= LIMIT and ready then open() end",
    "if 5 < data.count then open() end",
    "if data.count >= 1 then open() end",
    "if data.ready then open() end",
    "if data.ready and ready then open() end",
    "if data.ready or ready then open() end",
    "if ready and data.ready then open() end",
    "if ready or data.ready then open() end",
    "if ready then open() elseif data.ready and other then open() end",
    "while data.ready and ready do task.wait() end",
    "if ready then open() elseif data.ready then open() end",
    "if not data.ready then return end",
    "if (data.kind == 1 or data.kind == 2) and ready then open() end",
    "local ready = data.ready == true",
    'names[1] = data.kind == "open"',
    "while data.ready do task.wait() end",
    "while ready or data.ready do task.wait() end",
    "while ready and (1 < 2) and data.ready do task.wait() end",
    "for i = 1, 5 do\nwhile ready and data.ready do task.wait() end\nend",
])
def test_a_field_that_is_only_tested_is_no_use(body, tmp_path):
    assert report(tmp_path, body) == []


@pytest.mark.parametrize("body, line", [
    ("names[1] = data.kind", 2),
    ("names[1] = data.kind or 1", 2),
    ("names[1] = ready and data.kind", 2),
    ("names[1] = data.ready and data.kind", 2),
    ("names[1] = data.kind == 1 and data.name or 1", 2),
    ("if data.kind == 1 then\nnames[1] = data.name\nend", 3),
    ("if data.kind == 1 then\nnames[1] = data\nend", 3),
    ("if data.count + 1 > 5 then open() end", 2),
    ("if price * data.count > 5 then open() end", 2),
    ("if data.items:find(1) == 1 then open() end", 2),
    ("if data[find(1)] == 1 then open() end", 2),
    ("if data.items[1](2) then open() end", 2),
    ("if #data > 5 then open() end", 2),
    ("if #data.items > 5 then open() end", 2),
    ("data.kind = 1", 2),
    ("data.count += 1", 2),
    ("for _, item in data.items do open(item) end", 2),
    ("if give(data.kind) == 1 then open() end", 2),
    # the client says how long these run, or what they go through
    ("for i = 1, ready and data.count do open() end", 2),
    ("for i = 1, limit or data.count do open() end", 2),
    ("for _, item in cached or data.list do open(item) end", 2),
    ("for _, item in ready and data.list do open(item) end", 2),
    ("for _, item in find(function() while ready do end end) or data.list do open(item) end", 2),
    ("while ready do\nfor i = 1, ready and data.count do open() end\nend", 3),
])
def test_any_other_use_of_a_field_counts(body, line, tmp_path):
    assert report(tmp_path, body) == [(line, "high")]


@pytest.mark.parametrize("body", [
    "result:FireClient(player, data)",
    "result:FireClient(player, { value = data })",
    "Remotes.Result:FireClient(player, false, { data, 1, value = { data } })",
])
def test_a_value_that_only_goes_back_to_its_sender_is_no_use(body, tmp_path):
    assert report(tmp_path, body) == []


@pytest.mark.parametrize("body", [
    "result:FireClient(other, { value = data })",
    "result:FireClient(target.player, { value = data })",
    "result:FireAllClients({ value = data })",
    "result:Fire(player, { value = data })",
    "result:FireClient(player, { value = data.name:upper() })\nnames[1] = data",
    "local sent = { value = data }\nresult:FireClient(player, sent)",
    "other.player = 1\nlocal function f(player)\nresult:FireClient(player, { value = data })\nend",
    "player = Players:GetPlayers()[1]\nresult:FireClient(player, { value = data })",
    "if ready then player = other end\nresult:FireClient(player, { value = data })",
    "ready, player = true, other\nresult:FireClient(player, { value = data })",
    "result:FireClient(player, { wrap{ value = data } })",
    "result:FireClient(player, { wrap { ok = true, value = data } })",
    "result:FireClient(player, { value = list[{ value = data }] })",
    "result:FireClient(player, { value = make().call{ value = data } })",
    "result:FireClient(player, { value = make(){ value = data } })",
    "result:FireClient(player, { value = list[1]{ value = data } })",
    "result:FireClient(player, { value = make{ list[1], { 1 }, value = data } })",
])
def test_a_value_for_anyone_else_counts(body, tmp_path):
    assert "high" in {severity for _, severity in report(tmp_path, body)}


@pytest.mark.parametrize("body", [
    "result:FireClient(player, { value = data })",
    "result:FireClient(player, { ok = true, sent = { { data } } })",
    'result:FireClient(player, { ["value"] = data })',
    'result:FireClient(player, { ["sent"] = { value = data } })',
    "result:FireClient(player, { { value = data }, 1 })",
    "result:FireClient(player, { 1; { value = data } })",
    "result:FireClient(player, { 1; data; 2 })",
    "result:FireClient(player, { all = { 1 }, first = list[1], count = size(list), value = data })",
    "result:FireClient(player, { sent = ready and { value = data } or nil })",
    "result:FireClient(player, { sent = found or { value = data } })",
    "result:FireClient(player, { sent = if ready then { value = data } else { sent = data } })",
])
def test_a_value_deeper_in_the_table_still_goes_back(body, tmp_path):
    assert report(tmp_path, body) == []


@pytest.mark.parametrize("body", [
    "if 0 < data.ready{} then return end",
    "if 0 < data.ready() then return end",
    'if 0 < data.ready"now" then return end',
    "if 0 < data.list[1]{ 2 } then return end",
    'if "opened" < data.kind .. "ed" then return end',
    'if "is " .. data.kind == "is open" then return end',
    "if 0 < data.list:Count() then return end",
    "if data[find{ 1 }] == 2 then return end",
    'if data[find"x"] == 2 then return end',
    "if data[(find){ 1 }] == 2 then return end",
])
def test_a_call_is_no_test(body, tmp_path):
    assert [severity for _, severity in report(tmp_path, body)] == ["high"]


def test_a_function_that_sends_to_the_player_it_is_given_is_no_reply(tmp_path):
    target = tmp_path / "Shop.server.luau"
    target.write_text("local function send(player, value)\nresult:FireClient(player, { value = value, ok = true })\nend\n"
                      "remote.OnServerEvent:Connect(function(player, data)\nsend(player.Partner.Value, data)\nend)\n", encoding="utf-8")
    assert [f.severity for f in scan_path(target, load_config(tmp_path)).findings if f.rule == "RG001"] == ["high"]
