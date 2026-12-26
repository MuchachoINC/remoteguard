import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from place_files import binary, item, xml

from remoteguard.cli import main

SOURCE = Path(__file__).parents[1] / "src"
BAD = item("Weld", "Weld", item("Script", "Fix", Source='getfenv()["\\114equire"](1)'))
GOOD = item("Folder", "Tools", item("Script", "Main", Source="print(1)"))


def test_a_planted_script_fails_the_check(tmp_path, capsys):
    (tmp_path / "car.rbxm").write_bytes(binary(BAD, GOOD))
    assert main(["inspect", str(tmp_path / "car.rbxm")]) == 1
    out = capsys.readouterr().out
    assert "car.rbxm" in out and "Weld/Fix:1" in out and "STRONG" in out
    assert "2 scripts" in out and "Tools/Main" not in out


def test_a_folder_reads_game_files_and_source_files(tmp_path, capsys):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "car.rbxmx").write_bytes(xml(GOOD))
    (tmp_path / "b.luau").write_text('require(tonumber("1"))\n')
    (tmp_path / "notes.txt").write_text('require(tonumber("1"))\n')
    assert main(["inspect", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "b.luau:1" in out and "2 files" in out and "2 scripts" in out


def test_nothing_found_is_not_called_clean(tmp_path, capsys):
    (tmp_path / "car.rbxm").write_bytes(binary(GOOD))
    assert main(["inspect", str(tmp_path)]) == 0
    out = capsys.readouterr().out.lower()
    assert "clean" not in out and "does not prove" in out


def test_something_worth_a_look_does_not_fail(tmp_path, capsys):
    (tmp_path / "a.luau").write_text("require(123456789)")
    assert main(["inspect", str(tmp_path)]) == 0
    assert "LOOK" in capsys.readouterr().out


def test_a_file_that_could_not_be_read_is_told_and_fails(tmp_path, capsys):
    (tmp_path / "car.rbxl").write_bytes(b"version https://git-lfs.github.com/spec/v1\n")
    assert main(["inspect", str(tmp_path)]) == 2
    got = capsys.readouterr()
    assert "Git LFS" in got.err and "1 file or script could not be read" in got.out


def test_a_planted_script_counts_before_an_unread_file(tmp_path):
    (tmp_path / "car.rbxl").write_bytes(b"")
    (tmp_path / "car.rbxm").write_bytes(binary(BAD))
    assert main(["inspect", str(tmp_path)]) == 1


def test_json(tmp_path, capsys):
    (tmp_path / "car.rbxm").write_bytes(binary(BAD, GOOD))
    assert main(["inspect", str(tmp_path), "--format", "json"]) == 1
    report = json.loads(capsys.readouterr().out)
    assert report["files"] == 1 and report["scripts"] == 2 and report["unread"] == []
    [one] = report["signs"]
    assert (one["file"], one["script"], one["line"], one["level"], one["sign"]) == (
        "car.rbxm", "Weld/Fix", 1, "strong", "hidden-word")


def test_names_from_the_file_cannot_control_the_terminal(tmp_path, capsys):
    (tmp_path / "a.rbxmx").write_bytes(xml(item("Script", "x\u202ey", Source="require(tonumber(a))")))
    main(["inspect", str(tmp_path)])
    assert "\u202e" not in capsys.readouterr().out


@pytest.mark.parametrize("name", ["missing.rbxm", "notes.txt"])
def test_a_wrong_target_is_an_error(tmp_path, name, capsys):
    (tmp_path / "notes.txt").write_text("x")
    assert main(["inspect", str(tmp_path / name)]) == 2
    assert capsys.readouterr().err


def test_a_linked_file_is_not_followed(tmp_path, capsys):
    (tmp_path / "in").mkdir()
    (tmp_path / "car.rbxm").write_bytes(binary(BAD))
    try:
        (tmp_path / "in" / "car.rbxm").symlink_to(tmp_path / "car.rbxm")
    except OSError:
        pytest.skip("links are not allowed here")
    assert main(["inspect", str(tmp_path / "in")]) == 2
    assert "link" in capsys.readouterr().err


def test_a_utf16_source_file_is_read(tmp_path):
    (tmp_path / "a.lua").write_bytes('require(tonumber("1"))'.encode("utf-16"))
    assert main(["inspect", str(tmp_path)]) == 1


def test_one_unreadable_file_does_not_hide_the_others(tmp_path, monkeypatch, capsys):
    from remoteguard import inspect

    read = inspect.read_regular

    def locked(path, limit):
        if path.name == "b.lua":
            raise PermissionError(13, "Permission denied")
        return read(path, limit)

    monkeypatch.setattr(inspect, "read_regular", locked)
    (tmp_path / "a.lua").write_text('require(tonumber("1"))')
    (tmp_path / "b.lua").write_text("x()")
    assert main(["inspect", str(tmp_path)]) == 1
    got = capsys.readouterr()
    assert "a.lua:1" in got.out and "b.lua: Permission denied" in got.err


def test_a_text_that_never_ends_is_told(tmp_path, capsys):
    (tmp_path / "a.lua").write_text("--[[ never closed\nrequire(tonumber(x))")
    assert main(["inspect", str(tmp_path)]) == 2
    assert "unterminated" in capsys.readouterr().err


def test_names_the_output_cannot_show_do_not_stop_it(tmp_path):
    (tmp_path / "a.rbxmx").write_bytes(xml(item("Script", "Сейф", Source="require(tonumber(a))")))
    done = subprocess.run([sys.executable, "-m", "remoteguard", "inspect", str(tmp_path)], capture_output=True,
                          env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONPATH": str(SOURCE)})
    assert done.returncode == 1 and b"worked-out-require" in done.stdout


def test_a_script_without_source_does_not_hide_the_others(tmp_path, capsys):
    data = xml(item("Script", "Empty"), item("Script", "Evil", Source="require(1+2)"))
    (tmp_path / "a.rbxmx").write_bytes(data)
    assert main(["inspect", str(tmp_path)]) == 1
    got = capsys.readouterr()
    assert "Evil:1: STRONG" in got.out and "Empty" in got.err and "1 script in" in got.out


def test_an_unreadable_folder_does_not_hide_the_others(tmp_path, monkeypatch, capsys):
    (tmp_path / "a.lua").write_text("require(1+2)")
    (tmp_path / "locked").mkdir()
    scandir = os.scandir

    def locked(path):
        if str(path).endswith("locked"):
            raise PermissionError(13, "Access is denied", str(path))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", locked)
    assert main(["inspect", str(tmp_path)]) == 1
    got = capsys.readouterr()
    assert "a.lua:1" in got.out and "locked: Access is denied" in got.err
