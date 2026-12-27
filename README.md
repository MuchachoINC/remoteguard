# RemoteGuard

[![PyPI](https://img.shields.io/pypi/v/remoteguard)](https://pypi.org/project/remoteguard/) [![CI](https://github.com/MuchachoINC/remoteguard/actions/workflows/ci.yml/badge.svg)](https://github.com/MuchachoINC/remoteguard/actions/workflows/ci.yml)

RemoteGuard is an offline linter for Roblox creators reviewing their own Luau server code. It flags common RemoteEvent and RemoteFunction patterns for review and emits text, JSON, or SARIF.

![RemoteGuard scanning an example Roblox game and reporting 7 findings](https://raw.githubusercontent.com/MuchachoINC/remoteguard/main/docs/scan.gif)

## Quick start

Needs Python 3.10 or newer. Installing downloads the package from PyPI; scanning itself runs offline with no other dependencies and nothing to configure.

```sh
python -m pip install remoteguard
remoteguard scan ./src
```

Each finding names the file, line, rule and remote, then shows the code and a suggested fix:

```text
src/server/Shop.server.luau:6: RG001 [high] Client-supplied 'amount' is used before any type check; a type annotation is not a runtime check. (Remotes.Shop)
  preview.Value = amount
  Add `if typeof(amount) ~= "expected" then return end` before using it.
```

To try it without your own game, clone this repo and run `remoteguard scan examples/vulnerable-game`.

RemoteGuard uses token patterns. Review each finding in context. It can flag safe code and miss unsafe code, including inside a recognized handler.

## Before and after

The offline shop fixture copies an unchecked amount into a local preview table.

```luau
preview.Value = amount
```

The hardened fixture checks the runtime type and accepts only whole numbers from 1 to 10. The full handler also enforces a per-player cooldown.

```luau
if typeof(amount) ~= "number" then
    return
end
if amount ~= amount or amount < 1 or amount > 10 or amount % 1 ~= 0 then
    return
end
preview.Value = amount
```

See the [offline fixtures](examples/vulnerable-game) and their [expected report](examples/vulnerable-game/expected.txt). The Rojo project leaves the fixture files unmounted.

## Install

Use Python 3.10 or newer. Install the published release from [PyPI](https://pypi.org/project/remoteguard/):

```sh
python -m pip install remoteguard
```

To work on RemoteGuard itself, install from a checkout with `python -m pip install .`.

Run `remoteguard --version` to confirm the install. If your shell cannot find the command, try `python -m remoteguard --version` with the same Python you used to install it. Substitute `python -m remoteguard` for `remoteguard` in the examples when needed.

## Scan

```sh
remoteguard scan ./src
remoteguard scan ./src --strict
remoteguard scan ./src/server/Shop.server.luau
remoteguard scan . --format json --output findings.json
remoteguard scan ./src --format sarif --sarif-root . --output findings.sarif
remoteguard rules
```

The scanner reads local UTF-8 Lua and Luau source. It skips linked entries inside scanned folders and generated directories named `.git`, `node_modules`, `Packages`, `DevPackages`, or `_Index`. It warns on stderr for decoding errors, files at or above 5,000,000 bytes, and tokenizer warnings. Reports go to stdout unless you pass `--output`. Text uses color on a terminal and accepts `--no-color`.

The scanner warns when an input cannot be fully checked, including when a nesting limit or the per-file analysis budget is reached. Use `--strict` to make those warnings fail CI. The analysis budget weighs file size, handler size, and repeated parser work. Split oversized scripts and scan the resulting files.

The exit code is 0 when no reported finding meets the severity threshold, 1 when at least one does, and 2 on a usage or I/O error or an incomplete strict scan. The default threshold is `high`. Use `--fail-on low|medium|high|critical` to override it.

Text and JSON reports include source snippets. SARIF includes relative paths, remote expressions, and diagnostics. Review reports before sharing or uploading them.

### Inspect Rojo coverage

From the project directory, generate a relative sourcemap and scan it:

```sh
rojo sourcemap default.project.json --output sourcemap.json
remoteguard scan . --rojo-sourcemap sourcemap.json --format json --strict
```

Rojo mode checks Lua and Luau files mapped as scripts or modules. Text output summarizes the scanned, partial, and skipped totals before listing each mapped Lua file. JSON reports the same per-file statuses for tooling. Files absent from the sourcemap are outside this scan. Modules can run on either side, so their inclusion describes scan scope and does not prove server execution. Keep the map and mapped paths inside the chosen project directory and regenerate the map as your Rojo tree changes.

### Look for planted scripts

```bash
remoteguard inspect free-model.rbxm
remoteguard inspect path/to/game
```

`inspect` is separate from `scan`. It reads place and model files (`.rbxl`, `.rbxm`, `.rbxlx`, `.rbxmx`) and Luau source files without Studio, runs nothing in them, and lists scripts that hide what they do, as backdoors in free models and plugins often do.

- `STRONG`: a function name written in escapes, backwards or in pieces, `require` with a worked-out number, code far off to the right, or downloaded, decoded or player-sent text that is run.
- `LOOK`: ordinary loading from outside the file, such as `require(123456789)`. Check who made the module.

The exit code is 1 when there is a strong sign. Without one, it is 2 if a file or script could not be read completely, and 0 otherwise. Honest code can have strong signs too, for example admin systems that build a sandbox. No sign doesn't prove that a file is safe. `--format json` gives the same as data.

### Configuration and suppressions

Save `remoteguard.toml` in the scanned directory or next to a single file you scan.
Config and baseline inputs must be regular files. Their limits are 64 KiB and 5,000,000 bytes respectively.

```toml
ignore = ["RG005"]
exclude = ["tests/**", "generated/*.lua"]
fail_on = "high"
```

Findings in test files are reported as low, because tests call handlers in ways a game doesn't. A test file is one named like `Shop.spec.luau` or `Shop.test.lua`, or one inside a lowercase `test`, `tests`, `spec`, `specs` or `__tests__` folder of the project you scan. With a Rojo sourcemap every mapped file keeps its severity, because the map lists what the game contains. Use `exclude` to leave tests out completely.

When the folder you scan has a Rojo project file at its top, findings in files that no project file maps are low as well, such as old copies, backups and benchmarks. They stay in the report, with the reason. Nothing changes when the project files don't settle what is in the game: one can't be read, a mapped folder is missing or linked, the game is built first (`darklua`, `tsconfig.json`, or a mapped `out`, `dist` or `build` folder), or no mapped file has a handler. To check such files at full severity, scan their folder on its own.

Exclusions are case-sensitive glob patterns matched against slash-separated paths relative to the scan root. Wildcards can span separators. To suppress a finding for one handler, place `-- remoteguard: ignore RG005` on the binding line or the line above. A comma-separated list suppresses those rules. Leaving the list empty suppresses every rule for that handler.

For an intentionally high-rate input remote, use a targeted suppression after verifying the server limits the work.

```luau
-- remoteguard: ignore RG005
inputRemote.OnServerEvent:Connect(handleInput)
```

### Baseline existing findings

```sh
remoteguard scan . --write-baseline baseline.json
remoteguard scan . --baseline baseline.json
```

The first command records findings after config and inline suppressions. It still uses the usual exit threshold. The second reports and gates on findings absent from the baseline. A fingerprint is the rule, file, remote and code line, so it survives line moves and whitespace changes. The baseline also records how many times each fingerprint occurred, so it enforces how many copies there are: a pasted copy of an already recorded finding is still reported. When copies match, report order (file, then line) decides which one is flagged. Baselines written by 0.2.0 or earlier cover every copy until you write them again. Use the same scan root when creating and applying a baseline.

## pre-commit

RemoteGuard ships a [pre-commit](https://pre-commit.com) hook from v0.2.0 onward. Add it to `.pre-commit-config.yaml`:

```yaml
repos:
  - repo: https://github.com/MuchachoINC/remoteguard
    rev: v0.3.0
    hooks:
      - id: remoteguard
```

Adding the entry only configures the hook. Run `pre-commit install` once in each clone to activate it, and `pre-commit run remoteguard --all-files` to check that it works.

When a commit touches a `.lua` or `.luau` file (any letter case), the hook runs `remoteguard scan --strict .` from the repository root. It blocks the commit when a finding meets the threshold or when an input could not be fully checked, the same as the GitHub Action. It scans the whole tree, not just the staged files, so `remoteguard.toml` at the root applies as it does on the command line. Override `args` to scan a subfolder, apply a baseline, or drop `--strict`:

```yaml
      - id: remoteguard
        args: [--strict, src, --baseline, baseline.json]
```

## GitHub Actions

Pin the action to a release commit and give the exact package version and the SHA-256 of its PyPI wheel. The values below are for v0.3.0. The action scans within the checkout and uses strict mode.

```yaml
name: RemoteGuard
on: [push, pull_request]

permissions:
  contents: read

jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: MuchachoINC/remoteguard@87448134717559c81d88bf4ef1e6db26390499f9 # v0.3.0
        with:
          version: "0.3.0"
          wheel-sha256: 5e666b2ae2bee89c42ec2a20743e1fafb3bcba49d9cb7c037c5323c4cd3bb9fc
          path: "./src"
          fail-on: "high"
```

To upload SARIF to GitHub code scanning, set `upload-sarif: "true"` and grant the job `security-events: write` where code scanning is enabled. The action also exposes the local report path as `sarif-file`.

To adopt the action in a game that already has findings, record them once from the repository root with the same path the action scans, commit the file, and pass it as `baseline` (v0.3.0 and later):

```
remoteguard scan ./src --write-baseline remoteguard-baseline.json
```

```yaml
          path: "./src"
          baseline: "remoteguard-baseline.json"
```

The baseline must be a file inside the checkout. Only findings that are not in it are reported, and those at or above `fail-on` fail the job. Strict mode still fails the job when an input could not be fully checked. Matching works as described in [Baseline existing findings](#baseline-existing-findings).

Config, baselines and inline suppressions can hide findings. Review changes to those inputs in pull requests. The action provides lint feedback alongside code review.

## Rules

| Rule | Severity | Checks for |
| --- | --- | --- |
| [RG001](docs/rules.md#rg001) | High | Client data used before a type check |
| [RG002](docs/rules.md#rg002) | High | A client number reaches a sensitive operation without bounds |
| [RG003](docs/rules.md#rg003) | High | A client Instance used without ownership or class checks |
| [RG004](docs/rules.md#rg004) | Critical | Client data selects a code or lookup target |
| [RG005](docs/rules.md#rg005) | Medium | An event handler has no recognized rate limit |
| [RG006](docs/rules.md#rg006) | Medium | The server waits on a client through `InvokeClient` |
| [RG007](docs/rules.md#rg007) | Low | A player-like parameter appears after the sender position |

## What it doesn't catch

RemoteGuard follows token patterns within a file. It sees direct `OnServerEvent` and `OnServerInvoke` bindings, including `function remote.OnServerInvoke(player, ...)`, and, for a service created with a Knit `CreateService` call in the same file, client methods and signals written as `function Service.Client:Method(...)`, `function Service.Client.Method(self, ...)`, `Service.Client.Method = function(self, ...)`, `Service.Client["Method"] = function(self, ...)`, functions written inside the `Client = { Method = function(self, ...) ... end }` table of the `CreateService` call, and `Service.Client.Signal:Connect(...)` (or `self.Client.Signal:Connect(...)`). Handlers registered through other networking libraries such as Blink are not checked. It can miss other indirect bindings, validation in other modules, and application-specific permissions or state invariants. Review each finding against the surrounding code and test the server's validation independently.

## License

[MIT](LICENSE)
