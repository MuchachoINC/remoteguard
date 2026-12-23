# Changelog

## Unreleased

Upgrading: handlers connected with lowercase `:connect` or written as `function remote.OnServerInvoke(player, ...)` are checked for the first time, so older games can get new findings.

### Added

- `remoteguard inspect` looks for planted scripts in place, model and source files: code that hides what it does, or loads something from outside. It is separate from `scan`, whose findings don't change.

### Findings that were missed

- Code after an interpolated string with a backtick inside its braces, and after a string continued with `\z` at the end of a line, is read. Before, such strings seemed to end too early.
- Handlers written as `function remote.OnServerInvoke(player, ...) ... end` are checked like `remote.OnServerInvoke = function(player, ...) ... end`.
- Handlers connected with the old lowercase spelling, `remote.OnServerEvent:connect(...)`, are checked like `:Connect`. Roblox still runs them.
- An `if` expression directly inside another, such as `local n = if a then 1 else if b then 2 else 3`, is read as part of the value. Before, the inner `if` was taken for a statement, so the handler seemed to end too late and a check could seem to cover code it doesn't.
- A condition counts as a check only when it proves something about the value. `if ready and typeof(id) ~= "string" then return end`, `if not id == "a" then return end`, `if id == "admin" then return end` and a comparison with another value the client sent, or with a copy of one, used to silence every use below. So did `player:Kick()` without a `return`, a checked value that is later replaced by another client value, and `id = merge(id, tostring(n))`.
- A check counts only for code that runs after it. One inside `if action == "buy" then`, a loop or `task.spawn` used to cover the `elseif` branches and everything below as well, so unchecked uses there were missed by every rule that looks for a check. A check in every branch of an `if`, or inside `if id ~= nil then`, still covers the code after it.
- A call is recognized when the line above it ends in a name. After `local a = b`, the call `require(name)` on the next line was read as `brequire(name)`, so RG004 missed it.
- A method called on `self`, such as `self:Equip(player, item)`, is read when the file defines it, and so is a function written in a table, `local Ops = { put = function(v) ... end }`. When it uses the value without a check, the finding is high instead of low. Values sent on with `...` are followed too.
- When a file has two functions with the same name, both must check the value. Before, only the first one was read. A check inside a function is not trusted when a local or parameter has the same name, as in `local use = Lib.use`.
- A function in the file is read even when its name is one RG001 ignores, such as `Ops.select`.

### False alarms removed

- RG001 follows a value through functions in the same file, up to three deep instead of one. When the last one checks it, or looks it up in a fixed table, there is no finding. When a value is only passed on to another file, the finding is low instead of high, and it names the call that leaves the file.
- RG001 and RG003 read whole conditions, with `and`, `or`, `not`, `elseif` and results kept in a local: `local ok = typeof(id) == "string"` and then `if not ok then return end`. A number held between two limits counts as checked too, as in `if id < 1 or id > #LIST then return end`. After `if not PRICES[id] then return end` with a fixed table, every later use of `id` is fine, not only `PRICES[id]`.
- Searching a list for the value is a check: `found` starts as `nil` or `false`, is set only inside `if item.id == id then`, and `if not found then return end` follows.
- `assert(id, "missing")` on its own only tests that the value exists, so it no longer counts as a use.
- RG001 points at the line that uses a field, not at one that only tests it, such as `if data.kind == "open" then` or `if direction.Magnitude > 0 then`. A value that only goes back to the player who sent it, as in `remote:FireClient(player, { id = id })`, is no finding.
- Findings in test files are reported as low instead of their usual severity, so they no longer fail CI at the default threshold. A test file is one named like `Shop.spec.luau` or `Shop.test.lua`, or one inside a lowercase `test`, `tests`, `spec`, `specs` or `__tests__` folder. Files mapped by a Rojo sourcemap keep their severity.
- Findings in files that no Rojo project file maps, such as old copies and backups, are low instead of their usual severity. The scanned folder needs a project file at its top, and nothing changes when it isn't clear what the game contains.
- RG001 follows a type check inside the expression that uses the value: `if type(x) == "number" then x else 0`, `type(x) == "table" and x or {}`, `typeof(x) ~= "string" or x == ""`, over several lines too. Only the part that is skipped when the check fails is covered. A use in the other branch, a check joined with `or`, and code after the expression keep the finding.

### Changed

- The RG002 hint suggests `if not (amount >= 1 and amount <= LIMIT) then return end`. That form also stops NaN, which `math.clamp` lets through.

## 0.3.0 (2026-12-22)

Upgrading: this version finds problems 0.2.0 missed, so a clean project can get new findings. A baseline written by 0.3.0 cannot be read by 0.2.0; upgrade every pinned action, pre-commit hook and local install before committing a rewritten one. Baselines from 0.2.0 still load.

### New

- The GitHub Action takes a `baseline` input, so a game with existing findings can fail CI only on findings not recorded in it. The file must be inside the checkout.
- Knit client functions written inside the `Client = { Buy = function(self, player, ...) ... end }` table of a `CreateService` call, or assigned as `Service.Client["Buy"] = function(self, player, ...)`, are now checked like `function Service.Client.Buy`. A `Client` table outside the `CreateService` call, nested tables inside `Client`, and keys such as `[K]` or `["Buy Item"]` are left alone.
- Knit signals named `OnServerInvoke` are checked, and one named `OnServerEvent` is reported under its full name.
- RG003 covers `CollectionService:HasTag(obj, ...)` and `CollectionService:GetTags(obj)` on a client-chosen object, including through a local assigned from `game:GetService("CollectionService")` or `game.CollectionService`, and with either written inline, the same medium finding as `obj:HasTag(...)`. A class and ownership check before the read keeps it quiet.

### Findings that were missed

- Findings below an `if` statement that follows a generic type or `...` are no longer lost. An `if` right after `local function helper(): Array<number>`, `local list: Array<number>` or `local a, b = ...` was read as an `if` expression, so the handler seemed to end early and nothing after that point was checked.
- Three checks no longer count as guards when they check something else: a logger call such as `Log.error("bad")` does not stop the handler, `item.price > 5` does not bound a parameter named `price`, and `table.find(LIST, item.id)` does not check a parameter named `id`.
- RG003 reports a client-chosen parent with a fallback, `Instance.new("Part", parent or workspace)`, including with casts or parentheses around it. The fallback only applies when the client sends nothing, so the client still chooses the parent. `workspace or parent` stays quiet, since that parent is never used.
- RG003 reports a client-chosen `Instance.new` parent written with extra parentheses or casts, such as `Instance.new("Attachment", (parent :: Part))`. Before, the parentheses hid it after a `typeof` check.
- A `tostring`, `tonumber`, `math.clamp`, `math.min` or `math.max` counts as converting or bounding a reassigned value only inside that assignment. Before, one later on the same line, as in `amount = amount + 1; wallet.balance = amount; local cap = math.clamp(0, 0, 10)`, hid RG001 or RG002.
- Late-bound handlers (`remote.OnServerInvoke = M.buy` with `function M.buy` further down) are found when the file also builds a table with a key named like the module, such as `{ M = M }`. A later `M["buy"] = other` now counts as replacing the field, so the old body is no longer checked as the handler.
- Handlers are read correctly when a parameter type is `typeof(function(e) return e > 1 end)`; the `>` used to end the parameter list early. A file that stops before a handler's closing `end` keeps its last token.
- Handlers that read the same value hundreds of times are now checked in full instead of being skipped with the analysis budget warning. The guard checks work out each handler's checks once rather than rereading the handler for every use, so 1,000 reads of a value take less time than 200 did before. A handler with tens of thousands of lines can still reach the budget.
- RG001 checks a few exact if-chain shapes more closely. Every other shape keeps the earlier answer. A use in the `else` of a plain `if typeof(x) == "T"` is reported, and so is a use in an `elseif` whose conditions don't mention `x`. A chain of plain checks such as `if not x then return elseif typeof(x) ~= "number" then return end`, and `if typeof(x) == "number" then ... else return end`, now covers the code after it, in the same block, until the value is assigned again. A part counts as exiting only when its last statement is `return` or `error(...)`. A use inside `print`, `warn` or `error`, or one where the type is also read elsewhere, keeps the earlier answer.

### False alarms removed

- RG001 trusts a lookup in a fixed table: `local item = ITEMS[id]` followed directly by `if not item then return end` (or `item == nil`) covers later uses of `id` in the same block, when `ITEMS` is a local built with only string keys and is only ever read by key. Writing to the table, passing it on, a metatable, a positional or computed key, or any statement between the lookup and the check keeps the finding.
- RG001 no longer reports the last operand of an `if` or `elseif` condition joined with `and` or `or`, such as `enabled` in `if ready and enabled then`, because the value is only tested there. A later real use is still reported.
- An annotated local that only stands before a Knit service's assignment, such as `local cached: (Cache?)` above `Registry.Shop = Knit.CreateService {}`, is no longer taken for the service.

### Baselines

- Baselines record how many times each finding occurred (baseline version 2), so a pasted copy of a recorded finding is reported instead of hidden. Version 1 baselines still load and keep covering every copy until they are written again. RemoteGuard 0.2.0 and older cannot read version 2, so upgrade a pinned action or pre-commit version before committing a rewritten baseline.
- Baseline fingerprints keep a backslash in a file name as part of the name, so `net\handlers.luau` and `net/handlers.luau` on Linux or macOS no longer share a fingerprint. Paths were already slash-separated on Windows. Version 1 baselines still match such files the old way.

## 0.2.0 (2026-12-14)

- Checked accuracy on eight open-source Roblox projects (docs/accuracy.md) and fixed what it found: `Instance.new` parent arguments are now a medium RG003 instead of RG004, `if x then` truthiness tests no longer count as RG001 uses, attribute reads on a client Instance are a medium RG003 instead of high, and `remote.OnServerInvoke = Module.fn` finds `fn` when it is defined once further down the file.
- Added an experimental in-browser checker in `web/` (Pyodide). It is built in CI but not published yet.
- Knit services are scanned: for a service created with `CreateService` in the same file, `function Service.Client:Method(...)` methods, `Service.Client.Method = function(self, ...)` assignments and `Service.Client.Signal:Connect(...)` handlers are checked like direct remote bindings.
- Fixed handlers with an optional or generic return type (`): number?`, `): Array<number>`) losing findings after their first `if` block.
- RG001 fix hints name the expected type when the parameter has a plain type annotation (for example `amount: number`) instead of the `"expected"` placeholder.
- RG002 now says "Client value" until a `typeof` or `type` number check has run before the sink, including one written with the literal first (`"number" ~= typeof(x)`).
- Added a pre-commit hook (`id: remoteguard`) that scans the repository when a commit touches Lua or Luau files.
- Hardened the GitHub workflows: a seven-day Dependabot cooldown, per-job write permissions for CodeQL, cancelling superseded pull request runs, and a zizmor workflow audit in the security checks.
- Documented how to check a release's PyPI provenance in SECURITY.md.

## 0.1.0 (2026-12-05)

- Added a local scanner for server-side Luau remote handlers with rules RG001 through RG007.
- Added text, JSON, and SARIF reports, configurable severity thresholds, inline suppressions, and baselines.
- Added offline examples, a rule reference, and a GitHub composite action.
- Added strict mode for incomplete scans, bounded regular-file reads, and atomic report writes.
- Added wheel hash verification in the composite action and required exact public-main CI checks before publishing.
- Added optional Rojo sourcemap coverage and hosted clean-wheel smoke tests on Linux and Windows.
