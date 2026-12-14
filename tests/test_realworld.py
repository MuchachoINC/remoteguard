"""Small scripts modelled on patterns found in open-source Roblox games.

Each file starts with `-- expect: RULE@LINE ...` (or `-- expect: none`) and the scan must
report exactly those findings, so false alarms and misses both fail the test.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from remoteguard.config import load_config
from remoteguard.scan import scan_path

FIXTURES = Path(__file__).parent / "fixtures" / "realworld"


def _expected(path: Path) -> set[tuple[str, int]]:
    first = path.read_text(encoding="utf-8").splitlines()[0]
    assert first.startswith("-- expect:"), path.name
    words = first.removeprefix("-- expect:").split()
    if words == ["none"]:
        return set()
    return {(rule, int(line)) for rule, line in (word.split("@") for word in words)}


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.luau")), ids=lambda p: p.stem)
def test_realworld_pattern(path, tmp_path):
    target = tmp_path / path.name
    target.write_bytes(path.read_bytes())
    result = scan_path(target, load_config(tmp_path))
    assert result.handlers, f"no handler found in {path.name}"
    assert {(f.rule, f.line) for f in result.findings} == _expected(path)
