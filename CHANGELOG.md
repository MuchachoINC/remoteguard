# Changelog

## Unreleased

- Checked accuracy on eight open-source Roblox projects (docs/accuracy.md) and fixed what it found: `Instance.new` parent arguments are now a medium RG003 instead of RG004, `if x then` truthiness tests no longer count as RG001 uses, an attribute read followed by an `IsA` check no longer counts as RG003, a lookup in a fixed table followed by a missing-item return counts as a check, and `remote.OnServerInvoke = Module.fn` finds `fn` when it is defined once further down the file.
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
