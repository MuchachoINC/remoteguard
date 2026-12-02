# RemoteGuard

RemoteGuard scans Roblox Luau source for server-side RemoteEvent and RemoteFunction handlers that trust client input.

Exploiters can fire any RemoteEvent with any arguments. RemoteGuard finds the handlers that believe them: unchecked types, unbounded numbers, client-picked Instances, client-chosen lookup keys and missing cooldowns. It runs offline with no dependencies and fits into CI.

![RemoteGuard scanning the example game and reporting 7 findings](docs/demo.png)

Tested on 8 open-source Roblox projects with no crashes and no false high-severity alarms.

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

Use Python 3.10 or newer. In a checkout, install locally with:

```sh
python -m pip install .
```

After a release is available on PyPI, install it with:

```sh
python -m pip install remoteguard
```

## Scan

```sh
remoteguard scan ./src
remoteguard scan ./src/server/Shop.server.luau
remoteguard scan . --format json --output findings.json
remoteguard scan ./src --format sarif --sarif-root . --output findings.sarif
remoteguard rules
```

The scanner reads local UTF-8 Lua and Luau source. It skips linked entries inside scanned folders and generated directories named `.git`, `node_modules`, `Packages`, `DevPackages`, or `_Index`. It warns on stderr for decoding errors, files at or above 5,000,000 bytes, and tokenizer warnings. Reports go to stdout unless you pass `--output`. Text uses color on a terminal and accepts `--no-color`.

The scanner warns and skips a handler when its body exceeds 500 nested blocks. It continues scanning other handlers in the same file.

The exit code is 0 when no reported finding meets the severity threshold, 1 when at least one does, and 2 on a usage or I/O error. The default threshold is `high`. Use `--fail-on low|medium|high|critical` to override it.

### Configuration and suppressions

Save `remoteguard.toml` in the scanned directory or next to a single file you scan.

```toml
ignore = ["RG005"]
exclude = ["tests/**", "generated/*.lua"]
fail_on = "high"
```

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

The first command records findings after config and inline suppressions. It still uses the usual exit threshold. The second reports and gates on findings absent from the baseline. A fingerprint survives line moves and whitespace changes. Use the same scan root when creating and applying a baseline.

## GitHub Actions

After an audited release is available, set `uses` to its full commit SHA and `version` to its published package version. This job scans the source after checkout.

```yaml
permissions:
  contents: read

jobs:
  scan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803 # v6.1.0
        with:
          persist-credentials: false
      - uses: MuchachoINC/remoteguard@RELEASE_COMMIT_SHA
        with:
          version: "0.1.0"
          path: "./src"
          fail-on: "high"
```

To upload SARIF to GitHub code scanning, set `upload-sarif: "true"` and grant the job `security-events: write` where code scanning is enabled. The action also exposes the local report path as `sarif-file`.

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

RemoteGuard follows token patterns within a file. It can miss indirect bindings, validation in other modules, and application-specific permissions or state invariants. Review each finding against the surrounding code and test the server's validation independently.

## License

[MIT](LICENSE)
