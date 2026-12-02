from __future__ import annotations

import json
from pathlib import Path

from remoteguard.cli import main


EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "vulnerable-game"


def test_inert_examples_match_expected_findings(capsys):
    assert main(["scan", str(EXAMPLE), "--no-color"]) == 1
    captured = capsys.readouterr()
    assert not captured.err
    assert captured.out == (EXAMPLE / "expected.txt").read_text(encoding="utf-8")


def test_examples_cover_the_intended_rule_groups(capsys):
    assert main(["scan", str(EXAMPLE), "--format", "json"]) == 1
    findings = json.loads(capsys.readouterr().out)["findings"]
    assert {item["rule"] for item in findings} == {f"RG{n:03}" for n in range(1, 7)}


def test_hardened_shop_has_no_findings(capsys):
    source = EXAMPLE / "src" / "server" / "SafeShop.server.luau"
    assert main(["scan", str(source), "--format", "json", "--fail-on", "low"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["handlers"] == 1
    assert report["findings"] == []


def test_rojo_project_does_not_mount_the_fixture_sources():
    project = json.loads((EXAMPLE / "default.project.json").read_text(encoding="utf-8"))
    assert project["tree"] == {"$className": "DataModel"}
