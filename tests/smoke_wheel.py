from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


UNCHECKED = """local remote = game.ReplicatedStorage.Remotes.GiveCoins
remote.OnServerEvent:Connect(function(player, amount)
	player.leaderstats.Coins.Value += amount
end)
"""
CHECKED = """local remote = game.ReplicatedStorage.Remotes.GiveCoins
local last = {}
remote.OnServerEvent:Connect(function(player, amount)
	if typeof(amount) ~= "number" or amount ~= amount or amount < 1 or amount > 10 then
		return
	end
	if last[player] and os.clock() - last[player] < 1 then
		return
	end
	last[player] = os.clock()
	player.leaderstats.Coins.Value += amount
end)
"""


def run(command, workdir, *, expect=0):
    environment = {key: value for key, value in os.environ.items()
                   if key.upper() not in {"PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE"}}
    result = subprocess.run(command, cwd=workdir, env=environment, capture_output=True, encoding="utf-8", check=False)
    if result.returncode != expect:
        raise SystemExit(f"Expected exit {expect}, got {result.returncode}\n{result.stdout}{result.stderr}")
    return result.stdout


def journey(command: str, root: Path) -> None:
    """What a new user does: scan, record what is there, add a remote, then fix it."""
    game = root / "journey"
    game.mkdir()
    (game / "Coins.server.luau").write_text(UNCHECKED, encoding="utf-8")

    def rules(*options, expect):
        report = json.loads(run([command, "scan", ".", "--strict", "--format", "json", *options], game, expect=expect))
        return {(item["path"], item["line"], item["rule"]) for item in report["findings"]}

    def check(step, found, wanted):
        if found != wanted:
            raise SystemExit(f"{step}: expected {sorted(wanted)}, got {sorted(found)}")

    old = {("Coins.server.luau", 3, "RG001"), ("Coins.server.luau", 3, "RG002"), ("Coins.server.luau", 2, "RG005")}
    check("First scan", rules(expect=1), old)
    check("Recording a baseline", rules("--write-baseline", "baseline.json", expect=1), old)
    check("Scan with the baseline", rules("--baseline", "baseline.json", expect=0), set())
    (game / "Gems.server.luau").write_text(UNCHECKED, encoding="utf-8")
    new = {("Gems.server.luau", line, rule) for _, line, rule in old}
    check("Adding an unchecked remote", rules("--baseline", "baseline.json", expect=1), new)
    (game / "Gems.server.luau").write_text(CHECKED, encoding="utf-8")
    check("Fixing the new remote", rules("--baseline", "baseline.json", expect=0), set())
    (game / "Coins.server.luau").write_text(CHECKED, encoding="utf-8")
    check("Fixing everything", rules(expect=0), set())


def smoke(dist: Path) -> None:
    wheels = list(dist.resolve().glob("remoteguard-*.whl"))
    if len(wheels) != 1:
        raise SystemExit("Expected exactly one RemoteGuard wheel")
    wheel = wheels[0]
    version = wheel.name.split("-")[1]
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory(prefix="remoteguard-wheel-") as folder:
        root = Path(folder)
        workspace = root / "example project"
        workspace.mkdir()
        (workspace / "Server.luau").write_text("local greeting = 'hello'\n", encoding="utf-8")
        (workspace / "Client.client.luau").write_text("local greeting = 'hello'\n", encoding="utf-8")
        (workspace / "sourcemap.json").write_text(json.dumps({
            "name": "Example",
            "className": "DataModel",
            "children": [
                {"name": "Server", "className": "Script", "filePaths": ["Server.luau"]},
                {"name": "Client", "className": "LocalScript", "filePaths": ["Client.client.luau"]},
            ],
        }), encoding="utf-8")

        venv = root / "venv"
        run([sys.executable, "-I", "-m", "venv", str(venv)], root)
        binaries = venv / ("Scripts" if os.name == "nt" else "bin")
        suffix = ".exe" if os.name == "nt" else ""
        python = str(binaries / f"python{suffix}")
        command = str(binaries / f"remoteguard{suffix}")
        requirements = root / "requirements.txt"
        requirements.write_text(f"remoteguard=={version} --hash=sha256:{digest}\n", encoding="utf-8")
        run([
            python, "-I", "-m", "pip", "--isolated", "install", "--no-index", "--only-binary=:all:",
            "--require-hashes", "--no-deps", "--find-links", str(wheel.parent), "-r", str(requirements),
        ], root)
        if run([command, "--version"], workspace).strip() != f"remoteguard {version}":
            raise SystemExit("Installed command reported an unexpected version")
        args = [command, "scan", ".", "--rojo-sourcemap", "sourcemap.json", "--strict", "--format", "json"]
        report = json.loads(run(args, workspace))
        if report["findings"] or report["files_scanned"] != 1 or report["coverage"] != {
            "Client.client.luau": "skipped: client script",
            "Server.luau": "scanned",
        }:
            raise SystemExit("Installed command reported unexpected Rojo coverage")
        summary = run([*args[:-1], "text"], workspace)
        if "Rojo coverage (1 scanned, 0 partial, 1 skipped)" not in summary.splitlines():
            raise SystemExit("Installed command reported unexpected coverage totals")
        (workspace / "Server.luau").unlink()
        report = json.loads(run(args, workspace, expect=2))
        if report["coverage"]["Server.luau"] != "skipped: file unavailable":
            raise SystemExit("Installed command did not report the missing mapped file")
        journey(command, root)
        print(f"RemoteGuard {version} passed clean offline installation, Rojo coverage, strict scan and first-use checks.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Smoke-test the built RemoteGuard wheel in a clean environment.")
    parser.add_argument("dist", type=Path)
    smoke(parser.parse_args().dist)
