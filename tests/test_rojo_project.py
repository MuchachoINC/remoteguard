"""Findings in files that no Rojo project file maps are reported as low, and nothing is left out."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from remoteguard.cli import main
from remoteguard.config import Config
from remoteguard.scan import scan_path

UNSAFE = "local r = game.R\nr.OnServerEvent:Connect(function(player, item)\n\titem:Destroy()\nend)\n"
NOTE = "Low because no Rojo project file maps this file."
GAME = "src/server/Shop.server.luau"
COPY = "old/server/Shop.server.luau"


def _write(root, *names, text=UNSAFE):
    for name in names:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _project(root, *paths, name="default.project.json"):
    """Write a project file that maps each path to a service of its own."""
    tree = {"$className": "DataModel", **{f"Part{n}": {"$path": path} for n, path in enumerate(paths)}}
    _write(root, name, text=json.dumps({"name": "Game", "tree": tree}))


def _lowered(root, config=None):
    """Return the files whose findings are lowered, and check that the note is on exactly those."""
    findings = scan_path(root, config or Config()).findings
    lowered = {f.path for f in findings if f.message.endswith(NOTE)}
    assert {f.path for f in findings if f.path not in lowered and f.severity == "high"} == {
        f.path for f in findings} - lowered
    assert all(f.severity == "low" for f in findings if f.path in lowered)
    return lowered


def test_findings_outside_the_mapped_folders_are_low(tmp_path, capsys):
    _write(tmp_path, GAME, COPY)
    before = scan_path(tmp_path, Config())
    _project(tmp_path, "src")
    after = scan_path(tmp_path, Config())
    assert _lowered(tmp_path) == {COPY}
    assert [(f.path, f.line, f.rule) for f in after.findings] == [(f.path, f.line, f.rule) for f in before.findings]
    assert after.warnings == [] and after.handlers == before.handlers == 2
    assert main(["scan", str(tmp_path / "old")]) == 1  # asked for directly
    assert "[low]" not in capsys.readouterr().out


@pytest.mark.parametrize("path, inside", [
    ("src", True),
    ("./src/", True),
    (".", True),
    ("src/server", True),
    ("src\\server", True),
    ("SRC/Server", True),  # names differ only by case on Windows and macOS
    ("other/../src", True),
    (GAME, True),
    ({"optional": "src"}, True),
    ("src/client", False),
    ("src/serv", False),
    ("src/server/Shop", False),
    ("../src", False),
])
def test_what_a_path_maps(path, inside, tmp_path):
    root = tmp_path / "game"
    _write(root, GAME, "main/Main.server.luau")
    _write(root, "src/client/View.luau", "src/serv/View.luau", "src/server/Shop/View.luau", "other/a.txt", "../src/a.txt", text="")
    if path == "SRC/Server" and not (root / "SRC").exists():
        _write(root, "SRC/Server/View.luau", text="")
    _project(root, path, "main")
    assert _lowered(root) == (set() if inside else {GAME})


def test_a_path_can_go_out_of_the_scanned_folder_and_back(tmp_path):
    root = tmp_path / "game"
    _write(root, GAME, COPY)
    _project(root, "../game/src")
    assert _lowered(root) == {COPY}


def test_the_whole_tree_can_be_one_path(tmp_path):
    _write(tmp_path, GAME, COPY)
    _write(tmp_path, "default.project.json", text='{"name": "Game", "tree": {"$path": "src"}}')
    assert _lowered(tmp_path) == {COPY}


@pytest.mark.parametrize("other", [
    "dev.project.json",
    "dev.project.jsonc",
    "places/lobby/default.project.json",
    "packages/lobby/default.project.json",
    "excluded/default.project.json",
])
def test_any_project_file_in_the_repository_counts(other, tmp_path):
    _write(tmp_path, GAME, "lobby/Lobby.server.luau", COPY)
    _project(tmp_path, "src")
    config = Config(exclude=["excluded/**"])
    assert _lowered(tmp_path, config) == {"lobby/Lobby.server.luau", COPY}
    _project(tmp_path, "../" * other.count("/") + "lobby", name=other)
    assert _lowered(tmp_path, config) == {COPY}


def test_a_project_file_can_map_another_one(tmp_path):
    _write(tmp_path, "places/lobby/src/Shop.server.luau", COPY)
    _project(tmp_path, "places/lobby/default.project.json")
    _project(tmp_path, "src", name="places/lobby/default.project.json")
    assert _lowered(tmp_path) == {COPY}


def test_files_the_project_ignores_still_count_as_mapped(tmp_path):
    _write(tmp_path, GAME, COPY)
    _write(tmp_path, "default.project.json", text=json.dumps(
        {"name": "Game", "globIgnorePaths": ["src/server/**"], "tree": {"$path": "src"}}))
    assert _lowered(tmp_path) == {COPY}


def test_a_scanned_folder_without_a_project_file_of_its_own_is_unchanged(tmp_path):
    _write(tmp_path, GAME, COPY)
    assert _lowered(tmp_path) == set()
    _project(tmp_path, "../src", name="tools/default.project.json")
    assert _lowered(tmp_path) == set()


def test_a_project_that_maps_no_handler_lowers_nothing(tmp_path):
    _write(tmp_path, "game/Shop.server.luau")
    _write(tmp_path, "assets/Icons.luau", text="return {}\n")
    _project(tmp_path, "assets")
    assert _lowered(tmp_path) == set()


def test_a_project_that_only_maps_tests_lowers_nothing(tmp_path):
    _write(tmp_path, GAME, "tests/Shop.server.luau")
    _project(tmp_path, "tests")
    findings = scan_path(tmp_path, Config()).findings
    assert {f.path for f in findings if f.severity == "high"} == {GAME}
    assert not any(f.message.endswith(NOTE) for f in findings)


def test_a_mapped_game_without_findings_still_counts(tmp_path):
    _write(tmp_path, GAME, text="game.R.OnServerInvoke = function(player)\n\treturn 1\nend\n")
    _write(tmp_path, COPY)
    _project(tmp_path, "src")
    assert _lowered(tmp_path) == {COPY}


@pytest.mark.parametrize("missing", [
    "Packages", "ServerPackages", "node_modules/@rbxts", {"optional": "DevPackages"},
    "src/StarterGui",  # an empty folder, which git doesn't keep
    pytest.param("node_modules" + "/a" * 2_000_000, id="very long"),
])
def test_missing_folders_that_leave_no_doubt(missing, tmp_path):
    _write(tmp_path, GAME, COPY)
    _project(tmp_path, "src/server", missing)
    assert _lowered(tmp_path) == {COPY}


@pytest.mark.parametrize("path, extra", [
    ("compiled", None),  # only there after a build
    ("compiled/server", None),
    ("out/server", "out/server/Shop.server.luau"),
    ("build", "build/Shop.server.luau"),
    ("game/dist", "game/dist/Shop.server.luau"),
    ({"optional": "out"}, None),
    ({"optional": "extra"}, None),
    ("src/compiled", None),  # made from src/server, which isn't mapped
    ("game", ".darklua.json"),
    ("game", "tools/build.darklua.json5"),
    ("game", "tsconfig.json"),
    ("game", "ts/tsconfig.server.json"),
])
def test_a_game_that_is_built_first_lowers_nothing(path, extra, tmp_path):
    _write(tmp_path, "game/Main.server.luau", GAME)
    _project(tmp_path, "game", path)
    if extra is not None:
        _write(tmp_path, extra, text=UNSAFE if extra.endswith("luau") else "{}")
    assert _lowered(tmp_path) == set()


def _link(path, target, directory=False):
    try:
        path.symlink_to(Path(target), target_is_directory=directory)  # Windows can't follow a text with `/` in it
    except (OSError, NotImplementedError):
        pytest.skip("links are not available here")


@pytest.mark.parametrize("link, target, directory", [
    ("src/shared", "../common", True),
    ("game", "common", True),
    ("src/Shop.server.luau", "../common/Shop.server.luau", False),
])
def test_links_can_put_other_folders_in_the_game(link, target, directory, tmp_path):
    _write(tmp_path, GAME, "common/Shop.server.luau")
    _project(tmp_path, "src", *(["game"] if link == "game" else []))
    _link(tmp_path / link, target, directory)
    assert _lowered(tmp_path) == set()


def test_a_linked_package_can_be_a_folder_of_the_repository(tmp_path):
    _write(tmp_path, GAME, "library/Shop.server.luau")
    _project(tmp_path, "src", "Packages")
    (tmp_path / "Packages").mkdir()
    _link(tmp_path / "Packages/Library", "../library", True)
    assert _lowered(tmp_path) == set()


@pytest.mark.parametrize("text", [
    "\ufeff" + '{"tree": {"$path": "src"}}',
    '// the game\n{"tree": {/* all of it */ "$path": "src", /* old */},}\n',
    '{"name": "https://example.com/*", "tree": {"$path": "src", "$id": "*/ \\" // ,}"}}',
    '{"tree": {"$className": "DataModel", "S": {"$properties": {"$path": "old"}, "U": {"$path": "src"}}}}',
], ids=["mark", "comments", "strings", "deeper"])
def test_project_files_as_rojo_reads_them(text, tmp_path):
    _write(tmp_path, GAME, COPY, "bench/Bench.server.luau")
    _write(tmp_path, "default.project.json", text=text)
    assert _lowered(tmp_path) == {"bench/Bench.server.luau", COPY}


@pytest.mark.parametrize("name", ["default.project.json", "places/lobby.project.json"])
@pytest.mark.parametrize("data", [
    b"",
    b'{"tree": {"$path": "src"}',
    b"\xff\xfe{}",
    b"[]",
    b'{"name": "no tree"}',
    b'{"tree": {"$path": 1}}',
    b'{"tree": {"$path": "src", "T": []}}',
    b'{"tree": {"$path": {"optional": ["src"]}}}',
    b'{"tree": {"$path": "\\u0000"}}',
    b'{"tree": {"$path": "\\ud800"}}',
    b'{"tree": {"$path": "' + b"a/" * 200 + b'"}}',
    b'{"tree": {"$path": "' + b"a" * 5000 + b'"}}',
    b'{"tree": ' * 100_000,
    b'{"tree": {}}' + b" " * 5_000_000,
    b'\\"' * 300_000,
    b"/*" * 300_000,
], ids=["empty", "cut", "encoding", "list", "treeless", "number", "child", "optional", "null", "surrogate", "deep", "long",
        "nested", "large", "quotes", "stars"])
def test_an_unreadable_project_file_lowers_nothing(name, data, tmp_path):
    _write(tmp_path, GAME, COPY)
    _project(tmp_path, "src")
    (tmp_path / name).parent.mkdir(exist_ok=True)
    (tmp_path / name).write_bytes(data)
    assert _lowered(tmp_path) == set()
    assert scan_path(tmp_path, Config()).warnings == []


def test_a_linked_project_file_is_not_read(tmp_path):
    root = tmp_path / "game"
    _write(root, GAME, COPY)
    _project(tmp_path, "game/src", name="outside.project.json")
    _link(root / "default.project.json", "../outside.project.json")
    assert _lowered(root) == set()


def test_a_sourcemap_decides_on_its_own(tmp_path, capsys):
    _write(tmp_path, GAME, COPY)
    _project(tmp_path, "src")
    _write(tmp_path, "sourcemap.json", text=json.dumps({"name": "Game", "className": "DataModel", "children": [
        {"name": "Shop", "className": "Script", "filePaths": [COPY]}]}))
    assert main(["scan", str(tmp_path), "--rojo-sourcemap", str(tmp_path / "sourcemap.json")]) == 1
    assert "[high]" in capsys.readouterr().out


def test_a_test_file_has_one_note(tmp_path):
    _write(tmp_path, GAME, "tests/Shop.server.luau")
    _project(tmp_path, "src")
    notes = {f.message.partition("Low because ")[2] for f in scan_path(tmp_path, Config()).findings if f.severity == "low"}
    assert notes == {"this is a test file."}


def test_a_name_that_rojo_keeps_for_itself_is_in_the_game_too(tmp_path):
    """Rojo warns about `$Shop`, and builds it."""
    _write(tmp_path, GAME, "shop/Shop.server.luau", COPY)
    tree = {"$className": "DataModel", "$id": "Game", "$ignoreUnknownInstances": True, "$properties": {"Name": "x"},
            "$attributes": {"Kind": {"$path": "old"}}, "Src": {"$path": "src"}, "$Shop": {"$path": "shop"}}
    _write(tmp_path, "default.project.json", text=json.dumps({"name": "Game", "tree": tree}))
    assert _lowered(tmp_path) == {COPY}


@pytest.mark.parametrize("path, there", [
    ("_index/lobby.project.json", "_index/lobby.project.json"),
    ("node_modules/lobby", "node_modules/lobby/default.project.json"),
    ("_index/one.project.json", "_index/one.project.json"),
])
def test_a_project_file_in_a_folder_that_is_not_searched(path, there, tmp_path):
    _write(tmp_path, GAME, "lobby/Lobby.server.luau", COPY)
    _project(tmp_path, "src", path)
    up = "../" * there.count("/")
    if "one" in path:  # it maps a second one, which maps the first again
        _project(tmp_path, "two.project.json", name=there)
        _project(tmp_path, up + "lobby", "one.project.json", name="_index/two.project.json")
    else:
        _project(tmp_path, up + "lobby", name=there)
    assert _lowered(tmp_path) == {COPY}


@pytest.mark.parametrize("folder", ["node_modules", "Packages/_index"])
@pytest.mark.parametrize("mapped", ["", "/@us/library", "/@us/library/src"])
def test_a_link_in_a_folder_that_is_not_searched(folder, mapped, tmp_path):
    """Package managers put links there, and some lead to a folder of the repository."""
    _write(tmp_path, GAME, "library/src/Shop.server.luau")
    _project(tmp_path, "src", folder + mapped)
    (tmp_path / folder / "@us").mkdir(parents=True)
    _link(tmp_path / folder / "@us/library", "../" * (folder.count("/") + 2) + "library", True)
    assert _lowered(tmp_path) == set()


@pytest.mark.parametrize("mapped", ["node_modules/@us/library", "node_modules/@us/library/src", "Packages/_index/@us/library/a/b"])
def test_a_broken_link_on_the_way_to_a_package(mapped, tmp_path):
    """The package may be the folder of the repository, so nothing is certain."""
    _write(tmp_path, GAME, "library/src/Shop.server.luau")
    _project(tmp_path, "src", mapped)
    link = tmp_path / mapped.partition("/library")[0] / "library"
    link.parent.mkdir(parents=True)
    _link(link, "gone", True)
    assert _lowered(tmp_path) == set()


def test_a_package_that_is_not_installed_changes_nothing(tmp_path):
    _write(tmp_path, GAME, COPY)
    _project(tmp_path, "src", "node_modules/@us/library/src")
    (tmp_path / "node_modules/@us").mkdir(parents=True)
    assert _lowered(tmp_path) == {COPY}


def test_a_link_among_packages_that_are_not_mapped(tmp_path):
    _write(tmp_path, GAME, COPY, "library/Shop.server.luau")
    _project(tmp_path, "src")
    (tmp_path / "node_modules/@us").mkdir(parents=True)
    _link(tmp_path / "node_modules/@us/library", "../../library", True)
    assert _lowered(tmp_path) == {COPY, "library/Shop.server.luau"}


@pytest.mark.parametrize("name", [".darklua.json", "tsconfig.json", "default.project.json"])
def test_how_a_package_is_built_leaves_no_doubt(name, tmp_path):
    _write(tmp_path, GAME, COPY)
    _write(tmp_path, f"Packages/_index/us_library/library/{name}", text="{")
    _project(tmp_path, "src", "Packages")
    assert _lowered(tmp_path) == {COPY}
