from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile


def run(command, workdir, *, expect=0):
    environment = {key: value for key, value in os.environ.items()
                   if key.upper() not in {"PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE"}}
    result = subprocess.run(command, cwd=workdir, env=environment, capture_output=True, encoding="utf-8", check=False)
    if result.returncode != expect:
        raise SystemExit(f"Expected exit {expect}, got {result.returncode}\n{result.stdout}{result.stderr}")
    return result.stdout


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
        print(f"RemoteGuard {version} passed clean offline installation, Rojo coverage, and strict scan checks.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Smoke-test the built RemoteGuard wheel in a clean environment.")
    parser.add_argument("dist", type=Path)
    smoke(parser.parse_args().dist)
