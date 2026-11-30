from __future__ import annotations

from remoteguard.cli import main


def test_version_flag(capsys):
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == "remoteguard 0.1.0"
