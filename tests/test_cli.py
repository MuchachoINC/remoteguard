from __future__ import annotations

import json
import os
import re
from pathlib import Path
from time import perf_counter

import pytest

from remoteguard.cli import main


HANDLER = """Menu.OnServerEvent:Connect(function(player, selection)
    local nextSelection = selection + 1
end)
"""


@pytest.mark.parametrize(("options", "code"), [([], 1), (["--fail-on", "critical"], 0)])


def test_scan_exit_depends_on_unfiltered_findings(tmp_path, capsys, options, code):
    (tmp_path / "Menu.luau").write_text(HANDLER, encoding="utf-8")

    assert main(["scan", str(tmp_path), *options]) == code
    assert "Menu.luau:2" in capsys.readouterr().out


def test_scan_missing_path_is_an_io_error(tmp_path, capsys):
    assert main(["scan", str(tmp_path / "missing")]) == 2
    captured = capsys.readouterr()
    assert not captured.out
    assert "missing" in captured.err


def test_scan_requires_path(capsys):
    assert main(["scan"]) == 2
    assert "usage:" in capsys.readouterr().err


def test_empty_folder(tmp_path, capsys):
    assert main(["scan", str(tmp_path)]) == 0
    assert capsys.readouterr().out.strip() == "No remote handlers found."


def test_scan_skips_bad_utf8_and_large_files(tmp_path, capsys):
    (tmp_path / "Bad.luau").write_bytes(b"\xff")
    with (tmp_path / "Large.lua").open("wb") as handle:
        handle.truncate(5_000_000)
    (tmp_path / "Parse.luau").write_text("local name = 'unfinished", encoding="utf-8")

    assert main(["scan", str(tmp_path), "--format", "json"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["files_scanned"] == 1
    assert "Bad.luau" in captured.err and "UTF-8" in captured.err
    assert "Large.lua" in captured.err and "size" in captured.err
    assert "Parse.luau: line 1: unterminated string" in captured.err


def test_scan_excludes_generated_dirs_and_config_globs(tmp_path, capsys):
    for name in [".git", "node_modules", "Packages", "DevPackages", "_Index", "tests", "src"]:
        folder = tmp_path / name / "nested"
        folder.mkdir(parents=True)
        (folder / "Menu.lua").write_text(HANDLER, encoding="utf-8")

    (tmp_path / "src" / "native.txt").write_text(HANDLER, encoding="utf-8")
    (tmp_path / "remoteguard.toml").write_text(
        'exclude = ["tests/**"]\nignore = ["RG001"]\nfail_on = "medium"\n', encoding="utf-8"
    )

    assert main(["scan", str(tmp_path), "--format", "json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["files_scanned"] == report["handlers"] == 1
    assert [(row["path"], row["rule"]) for row in report["findings"]] == [
        ("src/nested/Menu.lua", "RG005")
    ]


def test_single_file_scan_uses_binding_suppressions_and_parent_config(tmp_path, capsys):
    source = tmp_path / "Menu.luau"
    source.write_bytes(("-- remoteguard: ignore RG001\n" + HANDLER).replace("\n", "\r\n").encode())
    (tmp_path / "remoteguard.toml").write_text('fail_on = "medium"\n', encoding="utf-8")

    assert main(["scan", str(source), "--format", "json"]) == 1
    findings = json.loads(capsys.readouterr().out)["findings"]
    assert [(row["path"], row["rule"], row["line"]) for row in findings] == [
        ("Menu.luau", "RG005", 2)
    ]


def test_output_file_receives_report_without_stdout(tmp_path, capsys):
    source = tmp_path / "Menu.luau"
    source.write_text(HANDLER, encoding="utf-8")
    output = tmp_path / "audit.sarif"

    assert main(["scan", str(source), "--format", "sarif", "--output", str(output)]) == 1
    assert not capsys.readouterr().out
    assert json.loads(output.read_text(encoding="utf-8"))["version"] == "2.1.0"
    assert {path.name for path in tmp_path.iterdir()} == {"Menu.luau", "audit.sarif"}


def test_output_cannot_overwrite_the_scan_input(tmp_path, capsys):
    source = tmp_path / "Menu.luau"
    source.write_text(HANDLER, encoding="utf-8")

    assert main(["scan", str(source), "--output", str(source)]) == 2
    assert source.read_text(encoding="utf-8") == HANDLER
    assert capsys.readouterr().err


def test_baseline_is_applied_before_exit_threshold(tmp_path, capsys):
    source = tmp_path / "Menu.luau"
    source.write_text(HANDLER, encoding="utf-8")
    baseline = tmp_path / "baseline.json"

    assert main(["scan", str(source), "--write-baseline", str(baseline)]) == 1
    capsys.readouterr()
    source.write_text("\n" * 10 + HANDLER, encoding="utf-8")
    assert main(["scan", str(source), "--baseline", str(baseline), "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["findings"] == []

    source.write_text(HANDLER + HANDLER.replace("Menu", "Map"), encoding="utf-8")
    assert main(["scan", str(source), "--baseline", str(baseline), "--format", "json"]) == 1
    rows = json.loads(capsys.readouterr().out)["findings"]
    assert {row["remote"] for row in rows} == {"Map"}


def test_baseline_reports_a_pasted_copy_of_a_recorded_handler(tmp_path, capsys):
    source = tmp_path / "Menu.luau"
    source.write_text(HANDLER, encoding="utf-8")
    baseline = tmp_path / "baseline.json"

    assert main(["scan", str(source), "--write-baseline", str(baseline)]) == 1
    recorded = sum(json.loads(baseline.read_text(encoding="utf-8"))["fingerprints"].values())
    capsys.readouterr()
    source.write_text(HANDLER + "\n" + HANDLER, encoding="utf-8")
    assert main(["scan", str(source), "--baseline", str(baseline), "--format", "json"]) == 1
    assert len(json.loads(capsys.readouterr().out)["findings"]) == recorded


def test_invalid_config_does_not_create_output(tmp_path, capsys):
    (tmp_path / "remoteguard.toml").write_text('fail_on = "urgent"', encoding="utf-8")
    output = tmp_path / "report.json"

    assert main(["scan", str(tmp_path), "--output", str(output)]) == 2
    assert not output.exists()
    assert "remoteguard.toml" in capsys.readouterr().err


def test_rules_lists_every_rule(capsys):
    assert main(["rules"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split()[0] for line in lines] == [f"RG{n:03}" for n in range(1, 8)]


def test_directory_scan_cannot_overwrite_an_existing_source(tmp_path, capsys):
    source = tmp_path / "Menu.luau"
    source.write_text(HANDLER, encoding="utf-8")

    assert main(["scan", str(tmp_path), "--output", str(source)]) == 2
    assert source.read_text(encoding="utf-8") == HANDLER
    assert "overwrite" in capsys.readouterr().err


def test_sarif_root_rebases_results_to_the_checkout(tmp_path, capsys):
    source_root = tmp_path / "project"
    source_root.mkdir()
    (source_root / "Menu.luau").write_text(HANDLER, encoding="utf-8")

    assert main([
        "scan", str(source_root), "--format", "sarif", "--sarif-root", str(tmp_path),
    ]) == 1
    result = json.loads(capsys.readouterr().out)["runs"][0]["results"][0]
    location = result["locations"][0]["physicalLocation"]["artifactLocation"]
    assert location["uri"] == "project/Menu.luau"


def test_sarif_scan_rejects_a_source_outside_the_declared_root(tmp_path, capsys):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    source = tmp_path / "Outside.luau"
    source.write_text("-- ordinary source\n", encoding="utf-8")

    assert main(["scan", str(source), "--format", "sarif", "--sarif-root", str(workspace)]) == 2
    assert "outside" in capsys.readouterr().err


def test_sarif_scan_does_not_enter_a_linked_directory(tmp_path, capsys):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    other = tmp_path / "other"
    other.mkdir()
    (other / "Menu.luau").write_text("-- ordinary source\n", encoding="utf-8")
    alias = workspace / "alias"
    try:
        alias.symlink_to(other, target_is_directory=True)
    except OSError as exc:
        pytest.skip(f"symbolic links unavailable: {exc}")

    assert main(["scan", str(alias / "Menu.luau"), "--format", "sarif",
                 "--sarif-root", str(workspace)]) == 2
    assert "without links" in capsys.readouterr().err


def test_report_replaces_the_destination_entry_without_altering_its_linked_file(tmp_path):
    original = tmp_path / "original.txt"
    original.write_text("retain this text", encoding="utf-8")
    report = tmp_path / "report.txt"
    try:
        os.link(original, report)
    except OSError as exc:
        pytest.skip(f"hard links unavailable: {exc}")
    source = tmp_path / "Menu.luau"
    source.write_text("-- ordinary source\n", encoding="utf-8")

    assert main(["scan", str(source), "--output", str(report)]) == 0
    assert original.read_text(encoding="utf-8") == "retain this text"
    assert report.read_text(encoding="utf-8") == "No remote handlers found.\n"


def test_strict_scan_exits_two_when_a_file_was_skipped(tmp_path, capsys):
    (tmp_path / "Bad.luau").write_bytes(b"\xff")

    assert main(["scan", str(tmp_path), "--strict"]) == 2
    assert "UTF-8" in capsys.readouterr().err


def test_file_work_budget_reports_incomplete_analysis(tmp_path, capsys, monkeypatch):
    import remoteguard.scan as scanner

    monkeypatch.setattr(scanner, "_MAX_FILE_ANALYSIS_WORK", 5, raising=False)
    (tmp_path / "Ordinary.luau").write_text(HANDLER, encoding="utf-8")
    assert main(["scan", str(tmp_path), "--strict", "--format", "json"]) == 2
    assert "analysis budget" in capsys.readouterr().err


def test_named_handler_uses_the_definition_in_its_branch(tmp_path, capsys):
    source = tmp_path / "Branches.luau"
    source.write_text(
        '''if first then
    local function OnServerInvoke(player, choice)
        return "first"
    end
    menu.OnServerInvoke = OnServerInvoke
elseif second then
    local function OnServerInvoke(player, choice)
        return choice + 1
    end
    menu.OnServerInvoke = OnServerInvoke
else
    local function OnServerInvoke(player, choice)
        return "third"
    end
    menu.OnServerInvoke = OnServerInvoke
end
''',
        encoding="utf-8",
    )

    assert main(["scan", str(source), "--format", "json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["handlers"] == 3
    assert [(f["rule"], f["line"], f["remote"]) for f in report["findings"]] == [
        ("RG001", 8, "menu"),
    ]


def test_repeated_bindings_dedupe_only_identical_findings(tmp_path, capsys):
    source = tmp_path / "Repeat.luau"
    source.write_text(
        """local function handle(player, first, second)
    return first + second
end
menu.OnServerInvoke = handle
menu.OnServerInvoke = handle
other.OnServerInvoke = handle
""",
        encoding="utf-8",
    )

    assert main(["scan", str(source), "--format", "json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["handlers"] == 3
    findings = report["findings"]
    assert [(f["rule"], f["path"], f["line"], f["remote"]) for f in findings] == [
        ("RG001", "Repeat.luau", 2, "menu"),
        ("RG001", "Repeat.luau", 2, "menu"),
        ("RG001", "Repeat.luau", 2, "other"),
        ("RG001", "Repeat.luau", 2, "other"),
    ]
    assert len({f["message"] for f in findings}) == 2


def test_scan_skips_a_3000_deep_handler_and_continues(tmp_path, capsys):
    source = tmp_path / "Deep.luau"
    source.write_text(
        "deep.OnServerInvoke = function(player, choice)\n"
        + "if choice then\n" * 3000
        + 'return "preview"\n'
        + "end\n" * 3000
        + 'end\n'
        + "other.OnServerInvoke = function(player, selection)\n"
        + "    return selection + 1\n"
        + "end\n",
        encoding="utf-8",
    )

    started = perf_counter()
    code = main(["scan", str(source), "--format", "json"])
    elapsed = perf_counter() - started

    assert elapsed < 2, f"3,000 nested blocks took {elapsed:.3f} seconds"
    assert code == 1
    captured = capsys.readouterr()
    warning = "Deep.luau: line 1: skipped remote handler because block nesting exceeds 500"
    assert f"warning: {warning}" in captured.err
    report = json.loads(captured.out)
    assert report["warnings"] == [warning]
    assert report["handlers"] == 1
    assert [(f["rule"], f["remote"]) for f in report["findings"]] == [("RG001", "other")]


def test_pre_commit_hook_runs_a_real_cli_command(tmp_path, capsys):
    hooks = (Path(__file__).resolve().parents[1] / ".pre-commit-hooks.yaml").read_text(encoding="utf-8")
    fields = dict(
        line.strip().removeprefix("- ").split(": ", 1) for line in hooks.splitlines() if ": " in line
    )
    assert fields["id"] == "remoteguard"
    assert fields["language"] == "python"
    assert fields["pass_filenames"] == "false"
    assert re.search(fields["files"], "src/Shop.server.LUAU")
    assert re.search(fields["files"], "init.lua")
    assert not re.search(fields["files"], "notes.luaux")
    prog, *command = fields["entry"].split()
    assert prog == "remoteguard"
    (tmp_path / "Shop.server.luau").write_text(
        "R.OnServerEvent:Connect(function(player, amount)\n  player.leaderstats.Coins.Value = amount\nend)\n",
        encoding="utf-8",
    )
    args = json.loads(fields["args"])
    assert args == ["--strict", "."]
    assert main([*command, *args[:-1], str(tmp_path)]) == 1
    assert "RG001" in capsys.readouterr().out
