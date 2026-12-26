"""The viruses here are made up: they copy how a script hides, and do nothing."""
import random
import time

import pytest

from remoteguard.planted import look_at


def signs(source, parent="Folder"):
    return {(one.level, one.sign) for one in look_at(source, parent)}


def escaped(word):
    return "".join(f"\\{ord(letter)}" for letter in word)


@pytest.mark.parametrize("source", [
    f'getfenv()["{escaped("require")}"](123)',
    'local f = getfenv()["\\x72\\x65\\x71\\x75\\x69\\x72\\x65"]',
    'local f = getfenv()["\\u{72}equire"]',
    'local f = getfenv()["req" .. "uire"]',
    'local f = env[("req" .. "ui") .. "re"]',
    'local f = getfenv()[string.char(114, 101, 113, 117, 105, 114, 101)]',
    'local f = getfenv()[("eriuqer"):reverse()]',
    'local f = getfenv()[string.reverse("eriuqer")]',
    'local f = getfenv()["\\z\n   \\114equire"]',
    "local f = getfenv()['load' .. 'string']",
])
def test_a_hidden_word_is_strong(source):
    assert ("strong", "hidden-word") in signs(source)


@pytest.mark.parametrize("source", [
    "require(tonumber('123456789'))(owner)",
    "require(123456789 + 5)",
    "require(0x75BCD15)",
    "require(math.sqrt(15241578750190521))",
    "require(bit32.bxor(5, 9))",
    "local r = require r(tonumber(id))",
    "require(script.Value.Value * 2)",
])
def test_a_worked_out_require_is_strong(source):
    assert ("strong", "worked-out-require") in signs(source)


@pytest.mark.parametrize("source", [
    'local a = "req" local b = "uire" getfenv()[a .. b](1)',
    "getfenv()[decode('cmVxdWlyZQ==')](1)",
    "local f = getfenv(0)[name]",
    "local env = getfenv() env[decode(x)](1)",
    "(getfenv())[a .. b](1)",
    "getfenv()[`{a}uire`](1)",
    "rawget(getfenv(), a .. b)(1)",
    "local env = getfenv() rawget(env, x)(1)",
    "local g = getfenv g()[a .. b](1)",
    "local t = { e = getfenv() } t.e[x](1)",
    "t.e = getfenv() t.e[x](1)",
    "for name, f in getfenv() do if #name == 7 then f(1) end end",
    "for name, f in pairs(getfenv(0)) do end",
    "for name, f in next, getfenv() do end",
])
def test_a_function_looked_up_by_a_worked_out_name_is_strong(source):
    assert ("strong", "worked-out-name") in signs(source)


@pytest.mark.parametrize("source", [
    "local id = tonumber(text) require(id)()",
    "local id = 100000000 + 23456789 require(id)()",
    "local id = script:GetAttribute('v') require(id)()",
    "require(script:GetAttribute('v'))()",
    "task.spawn(require, tonumber(text))",
    "local t = { r = require } t.r(tonumber(text))",
])
def test_a_worked_out_number_on_its_way_to_require_is_strong(source):
    assert ("strong", "worked-out-require") in signs(source)


@pytest.mark.parametrize("source", [
    "local id = 123456789 require(id)()", "pcall(require, 123456789)", "local id = 123456789 pcall(require, id)",
    "task.spawn(require, 123456789)", "xpcall(require, warn, 123456789)", "task.delay(5, require, 123456789)",
    "local t = { r = require } t.r(123456789)", "t.r = require t.r(123456789)"])
def test_a_plain_number_reaches_require_in_other_ways(source):
    assert signs(source) == {("look", "outside-module")}


@pytest.mark.parametrize("before", ["local a = 1", "local a = 1\n", "--[[ a\nb ]]", "if a then\n    b()\n", ""])
@pytest.mark.parametrize("space", [" " * 300, "\t" * 150])
def test_code_pushed_out_of_sight_is_strong(before, space):
    assert ("strong", "out-of-sight") in signs(before + space + "require(123456789)")


@pytest.mark.parametrize("source", [
    "loadstring(game:GetService('HttpService'):GetAsync(url))()",
    "loadstring(game:HttpGet('https://example.com/a'))()",
    "local run = loadstring run(http:GetAsync(url))()",
    "local set = http:JSONDecode(http:GetAsync(url)) loadstring(set.patch)()",
])
def test_running_downloaded_code_is_strong(source):
    assert ("strong", "runs-download") in signs(source)


@pytest.mark.parametrize("source", [
    "local text = data:gsub('%x%x', function(h) return string.char(tonumber(h, 16)) end) loadstring(text)()",
    "local text = data:gsub('..', function(h)\n\treturn string.char(tonumber(h, 16))\nend)\nlocal f = loadstring(text)",
    "loadstring((data:gsub('.', function(c) return string.char(c:byte() - 1) end)))()",
])
def test_running_decoded_code_is_strong(source):
    assert ("strong", "runs-decoded") in signs(source)


@pytest.mark.parametrize("source", [
    "remote.OnServerEvent:Connect(function(_, a) local f = loadstring(a) f() end)",
    "remote.OnServerInvoke = function(player, code) return loadstring(code)() end",
])
def test_running_what_a_player_sends_is_strong(source):
    assert ("strong", "runs-player-text") in signs(source)


@pytest.mark.parametrize("source", [
    "local q = getfenv().require q(tonumber(a))",
    "getfenv().require(tonumber(a))",
])
def test_follows_require_out_of_getfenv(source):
    assert ("strong", "worked-out-require") in signs(source)


def test_code_written_into_a_new_script_is_read_too():
    [one] = [one for one in look_at("local s = new()\ns.Source = 'getfenv()[\"\\\\114equire\"](1)'", "Folder")
             if one.sign == "hidden-word"]
    assert (one.line, one.level) == (2, "strong")


@pytest.mark.parametrize("source, level, sign", [
    ("local Import, Color = require, Color3.new(1, 2, 3) Import(123456789)", "look", "outside-module"),
    ("local Util = { get = require } Util['get'](123456789)", "look", "outside-module"),
    ("local env, a, b = getfenv(), 'x', 'y' env[a .. b](1)", "strong", "worked-out-name"),
    ("(getfenv() :: any)[name](1)", "strong", "worked-out-name"),
    ("local text = '' for _, n in t do text ..= string.char(n) end loadstring(text)()", "strong", "runs-decoded"),
    ("local ok, body = pcall(http.GetAsync, http, url)\nlocal set = http:JSONDecode(body)\nrequire(set.id)()",
     "strong", "worked-out-require"),
    ("e.OnServerEvent:Connect(function(player, pet, id) require(id).equip(player) end)", "look", "player-module"),
])
def test_follows_names(source, level, sign):
    assert (level, sign) in signs(source)


@pytest.mark.parametrize("source, sign", [
    ("local Assets = { Load = require, Mesh = 123456789 } Assets.Load(Assets.Mesh)", "outside-module"),
    ("require(123456789)", "outside-module"),
    ("local r = require r(123456789)", "outside-module"),
    ("loadstring(decode(blob))()", "runs-text"),
    ("game:GetService('InsertService'):LoadAsset(123456789)", "outside-model"),
])
def test_ordinary_loading_from_outside_is_only_worth_a_look(source, sign):
    assert signs(source) == {("look", sign)}


@pytest.mark.parametrize("source", [
    "",
    "local m = require(script.Parent.Module)",
    "local m = require(game.ReplicatedStorage['My Module'])",
    "local m = require('./Module')",
    "local m = require(modules[1])",
    "local m = require(modules[i + 1])",
    "local m = require(if a then b else c)",
    f"-- {escaped('require')}\n--[[ require(tonumber('1')) ]]",
    'print("please " .. "require" .. " this")',
    'print("we require a \\"key\\"\\n")',
    'local star = "\\226\\152\\133"',
    'local text = "hello " .. "world"',
    "local x = 1" + " " * 300 + "-- far away comment",
    "local text = [[" + " " * 300 + "x]]",
    "".join(" " * k + "f(\n" for k in range(0, 400, 40)),
    " " * 300 + "-- far away comment",
    "local function require(x) end",
    "t.require(5 + 5)",
    "require(Dict.tonumber)(Dict)",
    "getfenv()['print']('hi')",
    "getfenv().script = nil",
    "getfenv()[name] = value",
    "local env = getfenv() env[name] = value",
    "local env = getfenv() return env.print",
    "local count = tonumber(text) print(count)",
    "local id = script.Module require(id)",
    "pcall(require, script.Module)",
    "local env = {} print(env[name])",
    "rawget(getfenv(), 'print')",
    "rawget(cache, a .. b)",
    "setmetatable({}, { __index = getfenv() })",
    "local ok, m = xpcall(require, warn, script.Module)",
    "local speed = script:GetAttribute('Speed') + 5 print(speed)",
    "local t = { load = require } t.load(script.Module)",
    "loadstring('return 1')()",
    "loadstring(script.Code.Value)()",
    "local letter = string.char(65) print(letter)",
    "local function run(code) return loadstring(code)() end",
    "s.Source = 'print(1)'",
    "local m = require(tostring(path))",
    "local m = require(names.main)",
    "e.OnServerEvent:Connect(function(player, pet) require(script.Pets).equip(player, pet) end)",
    "e.OnServerEvent:Connect(function(player, pet) require(script.Pets[pet]).equip(player) end)",
    "local a, b = require, nil a(script.Module)",
    "local a, b = require(script.A), 123456789 a(b)",
    "local ok = loadstring(source)",
    'local s = string.char(72, 105)',
])
def test_ordinary_code_has_no_sign(source):
    assert signs(source) == set()


def test_says_the_line_and_what_it_found():
    [one] = look_at(f'local a\nlocal b = "{escaped("require")}"\n', "Folder")
    assert (one.line, one.level) == (2, "strong") and "require" in one.message


def test_the_same_sign_is_told_once_for_each_line():
    assert len(look_at("require(tonumber(a)) require(tonumber(b))\nrequire(tonumber(c))", "Folder")) == 2


@pytest.mark.parametrize("source, level, sign", [
    ("require(123456789 :: any)", "look", "outside-module"),
    ("require((123456789))", "look", "outside-module"),
    ("require((tonumber(x)))", "strong", "worked-out-require"),
    ("local id: number = 123456789 require(id)", "look", "outside-module"),
    ("local id: number? = tonumber(x) require(id)", "strong", "worked-out-require"),
    ("local r: any = require r(tonumber(x))", "strong", "worked-out-require"),
    ("(require)(tonumber(x))", "strong", "worked-out-require"),
    ("local r: string = http:GetAsync(u)\nloadstring(r)()", "strong", "runs-download"),
    ("local r =\n http:GetAsync(u)\nloadstring(r)()", "strong", "runs-download"),
    ("local function get(path: string): string return http:GetAsync(path) end loadstring(get('a'))()", "strong",
     "runs-download"),
    ("e.OnServerEvent:Connect(function(p: Player, id: number) require(id) end)", "look", "player-module"),
    ("local x = `{loadstring(game:HttpGet('https://x'))()}`", "strong", "runs-download"),
    ("local x = `a{require(123456789)}b`", "look", "outside-module"),
    ("local s = `{[[`]]}`\nrequire(tonumber(x))", "strong", "worked-out-require"),
    ("local s = `{`{'}'}`}`\nrequire(tonumber(x))", "strong", "worked-out-require"),
    ("local id = 123456789 game:GetService('InsertService'):LoadAsset(id)", "look", "outside-model"),
    ("InsertService:LoadAsset((123456789))", "look", "outside-model"),
    ("InsertService:LoadAsset(tonumber(x))", "look", "outside-model"),
    ("pcall(InsertService.LoadAsset, InsertService, 123456789)", "look", "outside-model"),
    ("AssetService:LoadAssetAsync(123456789)", "look", "outside-model"),
    ("game:GetObjects('rbxassetid://123456789')", "look", "outside-model"),
    ("local out = {} for i, v in t do out[i] = string.char(v - 1) end loadstring(table.concat(out))()", "strong",
     "runs-decoded"),
    ("p.Chatted:Connect(function(m) local f = loadstring(m:sub(5)) f() end)", "strong", "runs-player-text"),
    ("p.Chatted:Connect(function(m) loadstring(m:sub(5))() end)", "strong", "runs-player-text"),
    ("local id = tonumber(x) if a then id = script.A end require(id)", "strong", "worked-out-require"),
    ("local r = require do local r = print end r(tonumber(x))", "strong", "worked-out-require"),
    ("getfenv()['loadstring'](game:HttpGet(url))()", "strong", "runs-download"),
    ("require(http:JSONDecode(http:GetAsync(url)).id)", "strong", "worked-out-require"),
    ("function remote.OnServerInvoke(player, code) return loadstring(code)() end", "strong", "runs-player-text"),
    ("local function run(player, code) loadstring(code)() end remote.OnServerEvent:Connect(run)", "strong",
     "runs-player-text"),
    ("local run = function(player, code) loadstring(code)() end remote.OnServerEvent:Connect(run)", "strong",
     "runs-player-text"),
    ("function A.run(player, code) loadstring(code)() end remote.OnServerEvent:Connect(A.run)",
     "strong", "runs-player-text"),
    ("function A.run(player, code) loadstring(code)() end remote.OnServerInvoke = A.run print(1)",
     "strong", "runs-player-text"),
    ("function A.run(player, code) loadstring(code)() end local B = A remote.OnServerEvent:Connect(B.run)",
     "strong", "runs-player-text"),
    ("function A.run(player, code) loadstring(code)() end local run = A.run remote.OnServerEvent:Connect(run)",
     "strong", "runs-player-text"),
    ("A.run = function(player, code) loadstring(code)() end remote.OnServerEvent:Connect(A.run)",
     "strong", "runs-player-text"),
    ("local A = {run = function(player, code) loadstring(code)() end} remote.OnServerEvent:Connect(A.run)",
     "strong", "runs-player-text"),
    ("local A = {on = {run = function(player, code) loadstring(code)() end}} remote.OnServerEvent:Connect(A.on.run)",
     "strong", "runs-player-text"),
    ("function A.on.run(player, code) loadstring(code)() end local on = A.on remote.OnServerEvent:Connect(on.run)",
     "strong", "runs-player-text"),
    ("function A.run(player, code) loadstring(code)() end function B.run() end B.run = A.run "
     "remote.OnServerEvent:Connect(B.run)", "strong", "runs-player-text"),
    ("function A.run(player, code) loadstring(code)() end function B.run() end B = A "
     "remote.OnServerEvent:Connect(B.run)", "strong", "runs-player-text"),
    ("return {run = function(player, code) loadstring(code)() end, "
     "go = function(self) e.OnServerEvent:Connect(self.run) end}",
     "strong", "runs-player-text"),
    ("local function run(player, code) loadstring(code)() end remote.OnServerInvoke = run", "strong",
     "runs-player-text"),
    ("function M.run(player, code) loadstring(code)() end remote.OnServerEvent:Once(M.run)", "strong",
     "runs-player-text"),
    ("local base = 123456789 local id = base + 1 require(id)", "strong", "worked-out-require"),
    ("local env = getfenv() env.require(123456789)", "look", "outside-module"),
    ("local env = getfenv() local load = env.require load(123456789)", "look", "outside-module"),
    ("e.OnServerEvent:Connect(function(p, m) local code = 'return ' .. m loadstring(code)() end)", "strong",
     "runs-player-text"),
    ("e.OnServerEvent:Connect(function(p, m) local code = m:sub(5) loadstring(code)() end)", "strong",
     "runs-player-text"),
    ("local t = { a = { id = tonumber(x) } } require(t.a.id)", "strong", "worked-out-require"),
    ("Config.id = tonumber(x) require(Config.id)", "strong", "worked-out-require"),
    ("local s = `{\"a\\z\nb\"}` -- \" }\nrequire(123 + 4)\n--`", "strong", "worked-out-require"),
])
def test_other_ways_to_write_the_same(source, level, sign):
    assert (level, sign) in signs(source)


@pytest.mark.parametrize("source", [
    "local v = tonumber(text)\nprint(v)\nfor _, v in folder:GetChildren() do require(v) end",
    "local function f() local module = tonumber(text) return module end\nlocal module = script.Module\nrequire(module)",
    "function f(p) local data = store:GetAsync(p) end\nfunction g(data) return require(data.Module) end",
    "local mod = part:GetAttribute('Mod')\nlocal function g(mod) return require(mod) end",
    "local id = tonumber(x) require(defs.id)",
    "function f() local env = getfenv() end function g(env, k) return env[k] end",
    "local id = tonumber(x) id = script.Module require(id)",
    "e.OnServerEvent:Connect(function(player, tool)\nlocal tool = Tools:FindFirstChild(tool)\n"
    "if tool then require(tool).use(player) end\nend)",
    "e.OnServerEvent:Connect(function(player, tool)\ntool = Tools:FindFirstChild(tool)\nrequire(tool)\nend)",
    "R.OnServerInvoke = function(player, item)\nlocal n = if item then 1 else 2\nreturn n\nend\n"
    "for _, item in script:GetChildren() do\nrequire(item)\nend",
    "type A = B<string>?\nif a then local id = 1 end\nlocal id = script.M require(id)",
    "local settings = { Main = tonumber('2') } require(script.Main)",
    "settings.Main = tonumber('2') require(script.Main)",
    "local n = #list + 1 require(list[n])",
    "require(Modules[store:GetAsync(key)])",
    "require(Modules:FindFirstChild(store:GetAsync(key)))",
    "local function run(player, code) loadstring('return 1')() end remote.OnServerEvent:Connect(run)",
    "function A.run(player, code) loadstring(code)() end function B.run(player, code) print(code) end "
    "remote.OnServerEvent:Connect(B.run)",
    "local A = {run = function(player, code) loadstring(code)() end} local B = {run = function(player, code) end} "
    "remote.OnServerInvoke = B.run",
    "function A.run(player, code) loadstring(code)() end local function run(player, code) end "
    "remote.OnServerEvent:Connect(run)",
    "local function make(player, code) loadstring(code)() return function(player, value) end end "
    "remote.OnServerInvoke = make(nil, 'return 1')",
    "function A.make(player, code) loadstring(code)() end remote.OnServerInvoke = A.make 'return 1'",
    "function A.make(player, code) loadstring(code)() end remote.OnServerInvoke = A.make {}",
    "e.OnServerEvent:Connect(function(p, name) local tool = Tools:FindFirstChild('a' .. name) require(tool) end)",
    "local t = { run = function() local id = tonumber(x); id = script.A; require(id) end }",
    "getfenv()[`print`]('hi')",
    "local s = `{a} and {b}`",
])
def test_names_hold_their_value_only_where_they_do(source):
    assert signs(source) == set()


def test_tells_when_the_rest_may_not_be_read():
    warnings = []
    look_at("--[[ never closed\nrequire(tonumber(x))", "Folder", warnings)
    assert len(warnings) == 1 and "unterminated" in warnings[0]


@pytest.mark.parametrize("piece", [
    'x = "a" .. ', "x = y ", "require(", "f(require, ", "a.", "(", "string.char(", "x = require ", "getfenv()[",
    "r.OnServerInvoke = function(p, a) ", "OnServerEvent:Connect(function(p, a) loadstring(a)", '("a"):reverse()',
    "((getfenv())", "if ", "{", "1,", "loadstring(", "s.Source = '", "x = (", "in pairs(getfenv())", "a=", "a, b = ", "local a: {", "`{", "f(function() x = ", "if a then ", "a.b[", "((", "::",
    "e.OnServerEvent:Connect(a.", "e.OnServerInvoke = a.b ", "function a.b() ", "a = {b = {", "a = {b = function() ",
    "e.OnServerEvent:Connect(function(a", "e.OnServerEvent:Connect(function(p, m) end) require(m) ", ":reverse()",
])
def test_long_or_broken_input_stays_fast(piece):
    started = time.perf_counter()
    look_at(piece * 30_000 + " string.char(1) GetAsync()", "Folder")
    assert time.perf_counter() - started < 15


@pytest.mark.parametrize("source", [
    'local s = "' + "\\114equire " * 40_000 + '"',
    "do " * 40_000 + "x=1 " * 40_000 + "end " * 40_000,
    "do " * 40_000 + "local x = y " * 40_000,
    "local t = { " + "a = 1, " * 60_000 + "}",
    "local " + "a, " * 60_000 + "b = 1",
    "f(" + "a, " * 60_000 + "b)",
    "local x = " + "a.b" + ".c" * 60_000 + " require(x)",
    "local x = " + "a + " * 60_000 + "1 require(x)",
    "local x = " + "if a then b else " * 30_000 + "c",
    "a" * 300_000 + " = {" + "b = 1, " * 60_000 + "}",
], ids=range(10))
def test_large_scripts_stay_fast(source):
    started = time.perf_counter()
    look_at(source, "Folder")
    assert time.perf_counter() - started < 15


def test_messages_stay_short():
    found = look_at("local id = " + "0" * 50_000 + "123\n" + "require(id)\n" * 50, "Folder")
    assert len(found) == 50 and all(len(one.message) < 150 for one in found)


@pytest.mark.parametrize("depth", [3, 20, 21, 40])
def test_deep_interpolated_strings_are_read_or_told(depth):
    warnings = []
    found = look_at("local x = " + "`{" * depth + "require(1+2)" + "}`" * depth, "Folder", warnings)
    assert found or "nested too deeply" in warnings[0]


def test_random_pieces_never_break_it():
    pieces = ("require loadstring getfenv ( ) [ ] { } , . : = .. + 5 0x5 'a' \"\\114equire\" `b` x string char reverse "
              "function end in pairs next rawget Source OnServerEvent Connect OnServerInvoke tonumber GetAttribute "
              "Value pcall LoadAsset GetAsync if repeat until \n -- [[ ]] ' \\").split(" ")
    chance = random.Random(1)
    for _ in range(4000):
        look_at(" ".join(chance.choices(pieces, k=chance.randrange(40))), "Folder")
