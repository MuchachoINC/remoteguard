"""Edits that do not change what a script does must not change what the scan reports.

Every fixture is scanned again after each edit. The fixtures already pin the findings themselves.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from remoteguard.config import load_config
from remoteguard.scan import scan_path
from remoteguard.tokenizer import tokenize

FIXTURES = sorted((Path(__file__).parent / "fixtures").glob("*/*.luau"))


def _between_tokens(source: str, gap: str) -> str:
    """The same tokens on the same lines, with `gap` in front of each one."""
    out, line = [], 1
    for token in tokenize(source):
        out.append("\n" * (token.line - line) + gap + token.value)
        line = token.line + token.value.count("\n")
    return "".join(out)


EDITS = {
    "windows line endings": lambda source: source.replace("\n", "\r\n"),
    "trailing spaces": lambda source: source.replace("\n", "  \n"),
    "one space between tokens": lambda source: _between_tokens(source, " "),
    "comment between tokens": lambda source: _between_tokens(source, " --[[ note ]] "),
    "inside a do block": lambda source: f"do {source}\nend",
}


def _scan(folder: Path, source: str):
    target = folder / "Shop.server.luau"
    target.write_bytes(source.encode("utf-8"))
    return scan_path(target, load_config(folder))


def _findings(folder: Path, source: str) -> list[tuple[str, int, str, str]]:
    return [(f.rule, f.line, f.severity, f.remote) for f in _scan(folder, source).findings]


@pytest.mark.parametrize("edit", EDITS)
def test_layout_does_not_change_the_findings(edit, tmp_path):
    assert FIXTURES
    for path in FIXTURES:
        source = path.read_text(encoding="utf-8")
        edited = EDITS[edit](source)
        assert edited != source, path.name
        assert _findings(tmp_path, edited) == _findings(tmp_path, source), path.name


def test_blank_lines_above_a_script_only_move_the_findings(tmp_path):
    for path in FIXTURES:
        source = path.read_text(encoding="utf-8")
        moved = [(rule, line + 3, severity, remote) for rule, line, severity, remote in _findings(tmp_path, source)]
        assert _findings(tmp_path, "\n\n\n" + source) == moved, path.name


def test_a_script_cut_off_anywhere_is_still_scanned(tmp_path):
    for path in FIXTURES:
        source = path.read_text(encoding="utf-8")
        for end in range(0, len(source), 53):
            assert _scan(tmp_path, source[:end]).files_scanned == 1, (path.name, end)
