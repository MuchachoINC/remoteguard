from __future__ import annotations

import json

import pytest

from remoteguard.cli import main


def write_map(root, *nodes):
    path = root / "sourcemap.json"
    path.write_text(json.dumps({"name": "Example", "className": "DataModel", "children": nodes}), encoding="utf-8")
    return path


def mapped(path, kind="Script"):
    return {"name": "Example", "className": kind, "filePaths": [path]}


def write_source(root, name, contents="return nil\n"):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(contents, encoding="utf-8")


def test_rojo_scan_uses_mapped_scripts_and_reports_coverage(tmp_path, capsys):
    for path in ("src/server.luau", "src/shared.lua", "src/view.client.luau", "src/other.lua", "old/unused.lua"):
        write_source(tmp_path, path)
    (tmp_path / "remoteguard.toml").write_text('exclude = ["old"]\n', encoding="utf-8")
    path = write_map(tmp_path, mapped("src/server.luau"), mapped("src/server.luau"),
                     mapped("src/shared.lua", "ModuleScript"), mapped("src/view.client.luau"),
                     mapped("old/unused.lua"))
    args = ["scan", str(tmp_path), "--rojo-sourcemap", str(path), "--strict"]

    assert main(args + ["--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["files_scanned"] == 2
    assert report["coverage"] == {
        "old/unused.lua": "skipped: configured exclusion",
        "src/server.luau": "scanned",
        "src/shared.lua": "scanned",
        "src/view.client.luau": "skipped: client script",
    }
    assert main(args) == 0
    assert "scanned src/shared.lua" in capsys.readouterr().out
    assert main(args + ["--format", "sarif"]) == 0
    assert json.loads(capsys.readouterr().out)["runs"][0]["properties"]["rojoCoverage"] == report["coverage"]


def test_rojo_incomplete_coverage_fails_strict_scan(tmp_path, capsys):
    write_source(tmp_path, "src/partial.luau", "local label = 'unfinished")
    path = write_map(tmp_path, mapped("src/partial.luau"), mapped("src/missing.luau"))
    assert main(["scan", str(tmp_path), "--rojo-sourcemap", str(path), "--strict", "--format", "json"]) == 2
    report = json.loads(capsys.readouterr().out)
    assert report["coverage"] == {
        "src/missing.luau": "skipped: file unavailable",
        "src/partial.luau": "partial: source warnings",
    }


def test_rojo_client_only_is_reported_in_strict_mode(tmp_path, capsys):
    path = write_map(tmp_path, mapped("view.lua", "LocalScript"))
    assert main(["scan", str(tmp_path), "--rojo-sourcemap", str(path), "--strict"]) == 2
    assert "no eligible" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["../other.lua", "/absolute.lua", "C:\\mapped.lua"])
def test_rojo_requires_project_relative_paths(tmp_path, capsys, name):
    path = write_map(tmp_path, mapped(name))
    assert main(["scan", str(tmp_path), "--rojo-sourcemap", str(path)]) == 2
    assert "project-relative" in capsys.readouterr().err


def test_rojo_map_is_a_protected_scan_input(tmp_path, capsys):
    write_source(tmp_path, "server.lua")
    path = write_map(tmp_path, mapped("server.lua"))
    original = path.read_bytes()
    assert main(["scan", str(tmp_path), "--rojo-sourcemap", str(path), "--output", str(path)]) == 2
    assert "overwrite" in capsys.readouterr().err
    assert path.read_bytes() == original


def test_rojo_limits_directory_depth(tmp_path, capsys):
    path = write_map(tmp_path, mapped("folder/" * 129 + "server.lua"))
    assert main(["scan", str(tmp_path), "--rojo-sourcemap", str(path)]) == 2
    assert "path is too deep" in capsys.readouterr().err


def test_rojo_reports_failed_read_and_continues_with_other_files(tmp_path, capsys, monkeypatch):
    import remoteguard.scan as scanner

    write_source(tmp_path, "first.lua")
    write_source(tmp_path, "second.lua")
    path = write_map(tmp_path, mapped("first.lua"), mapped("second.lua"))
    read = scanner.read_regular

    def read_with_unavailable_file(path, limit):
        if path.name == "first.lua":
            raise PermissionError("fixture file unavailable after discovery")
        return read(path, limit)

    monkeypatch.setattr(scanner, "read_regular", read_with_unavailable_file)
    assert main(["scan", str(tmp_path), "--rojo-sourcemap", str(path), "--strict", "--format", "json"]) == 2
    report = json.loads(capsys.readouterr().out)
    assert report["coverage"] == {"first.lua": "skipped: file unavailable", "second.lua": "scanned"}


def test_rojo_map_can_use_the_selected_projects_unresolved_spelling(tmp_path, capsys, monkeypatch):
    project = tmp_path / "expanded" / "project"
    project.mkdir(parents=True)
    path = write_map(project, mapped("server.lua"))
    write_source(project, "server.lua")
    alias = tmp_path / "short" / "project"
    original_lstat = type(project).lstat
    original_resolve = type(project).resolve

    def lstat(selected):
        return original_lstat(project if selected == alias else selected)

    def resolve(selected, *args, **kwargs):
        return original_resolve(project if selected == alias else selected, *args, **kwargs)

    monkeypatch.setattr(type(project), "lstat", lstat)
    monkeypatch.setattr(type(project), "resolve", resolve)
    assert main(["scan", str(alias), "--rojo-sourcemap", str(alias / path.name),
                 "--strict", "--format", "json"]) == 0
    assert json.loads(capsys.readouterr().out)["coverage"] == {"server.lua": "scanned"}
