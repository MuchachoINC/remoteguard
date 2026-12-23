"""Findings in test files are reported as low, and nothing is left out."""

from __future__ import annotations

import json

import pytest

from remoteguard.cli import main
from remoteguard.config import Config
from remoteguard.scan import scan_path

UNSAFE = "local r = game.R\nr.OnServerEvent:Connect(function(player, item)\n\titem:Destroy()\nend)\n"


def _write(root, name):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(UNSAFE, encoding="utf-8")
    return path


@pytest.mark.parametrize("name, in_test", [
    ("src/Shop.spec.luau", True),
    ("src/Shop.test.lua", True),
    ("src/Shop.spec.server.luau", True),
    ("tests/Shop.server.luau", True),
    ("packages-src/shop/test/server/Shop.luau", True),
    ("src/__tests__/Shop.luau", True),
    ("src/specs/Shop.luau", True),
    ("src/Shop.server.luau", False),
    ("src/Tests/Shop.server.luau", False),  # a folder name from Studio
    ("src/Spectest.luau", False),
    ("src/latest/Shop.luau", False),
    ("src/test.luau", False),
    ("src/Shop.spec/init.luau", False),
])
def test_findings_in_test_files_are_low(name, in_test, tmp_path):
    _write(tmp_path, name)
    findings = scan_path(tmp_path, Config()).findings
    assert {"RG001", "RG003"} & {f.rule for f in findings}
    assert ({f.severity for f in findings} == {"low"}) is in_test
    assert all(f.message.endswith("Low because this is a test file.") is in_test for f in findings)


def test_test_files_do_not_fail_the_default_threshold(tmp_path, capsys):
    _write(tmp_path, "tests/Shop.server.luau")
    assert main(["scan", str(tmp_path)]) == 0
    assert "test file" in capsys.readouterr().out
    assert main(["scan", str(tmp_path), "--fail-on", "low"]) == 1


def test_only_folders_inside_the_scanned_path_count(tmp_path):
    path = _write(tmp_path, "tests/Shop.server.luau")
    for scanned in (path, path.parent):  # asked for directly
        assert "high" in {f.severity for f in scan_path(scanned, Config()).findings}


def test_the_lower_severity_does_not_change_the_baseline_fingerprint(tmp_path):
    from remoteguard.baseline import fingerprint

    _write(tmp_path, "tests/Shop.server.luau")
    low = scan_path(tmp_path, Config()).findings
    full = scan_path(tmp_path, Config(), mapped={"tests/Shop.server.luau": None}).findings
    assert {f.severity for f in low} == {"low"} and "high" in {f.severity for f in full}
    assert [fingerprint(f) for f in low] == [fingerprint(f) for f in full]


def test_mapped_files_keep_their_severity(tmp_path, capsys):
    _write(tmp_path, "tests/Shop.server.luau")
    (tmp_path / "sourcemap.json").write_text(json.dumps({"name": "Game", "className": "DataModel", "children": [
        {"name": "Shop", "className": "Script", "filePaths": ["tests/Shop.server.luau"]}]}), encoding="utf-8")
    assert main(["scan", str(tmp_path), "--rojo-sourcemap", str(tmp_path / "sourcemap.json")]) == 1
    assert "[high]" in capsys.readouterr().out
