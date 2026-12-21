from __future__ import annotations

import json
from dataclasses import replace
from hashlib import sha256

import pytest

from remoteguard.rules import Finding


FINDING = Finding("RG001", "high", "src/Shop.luau", 2, "Shop", "", "", "local x = value")


def test_fingerprint_ignores_line_movement_and_collapses_whitespace():
    from remoteguard.baseline import fingerprint

    moved = replace(FINDING, line=12, snippet="  local x  =\tvalue ")
    expected = sha256(b"RG001|src/Shop.luau|Shop|local x = value").hexdigest()
    assert fingerprint(FINDING) == fingerprint(moved) == expected


def test_fingerprint_keeps_backslash_in_file_names():
    from remoteguard.baseline import fingerprint

    # Finding paths are slash-separated on every platform, so a backslash is a name character.
    assert fingerprint(replace(FINDING, path=r"src\Shop.luau")) != fingerprint(FINDING)


def test_baseline_round_trip_leaves_new_finding(tmp_path):
    from remoteguard.baseline import apply_baseline, fingerprint, load_baseline, write_baseline

    path = tmp_path / "baseline.json"
    other = replace(FINDING, remote="Trade")
    write_baseline(path, [FINDING, other, FINDING])
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw == {"version": 2, "fingerprints": {fingerprint(FINDING): 2, fingerprint(other): 1}}

    previous = load_baseline(path)
    moved = replace(FINDING, line=20)
    new = replace(FINDING, remote="Admin")
    assert apply_baseline([moved, new, other], previous) == [new]


def test_baseline_reports_extra_copies_of_a_recorded_finding(tmp_path):
    from remoteguard.baseline import apply_baseline, load_baseline, write_baseline

    path = tmp_path / "baseline.json"
    write_baseline(path, [FINDING])
    copies = [replace(FINDING, line=line) for line in (2, 9, 14)]
    assert apply_baseline(copies, load_baseline(path)) == copies[1:]


def test_version_1_baseline_still_covers_every_copy(tmp_path):
    from remoteguard.baseline import apply_baseline, fingerprint, load_baseline

    path = tmp_path / "baseline.json"
    path.write_text(json.dumps({"version": 1, "fingerprints": [fingerprint(FINDING)]}), encoding="utf-8")
    copies = [replace(FINDING, line=line) for line in (2, 9)]
    assert apply_baseline(copies, load_baseline(path)) == []


def test_version_1_baseline_still_covers_a_backslash_file_name(tmp_path):
    from remoteguard.baseline import apply_baseline, fingerprint, load_baseline, write_baseline

    odd = replace(FINDING, path=r"src\Shop.luau")
    path = tmp_path / "baseline.json"
    # A version 1 baseline stored this file under the slash form of its name.
    path.write_text(json.dumps({"version": 1, "fingerprints": [fingerprint(FINDING)]}), encoding="utf-8")
    assert apply_baseline([odd], load_baseline(path)) == []

    write_baseline(path, [FINDING])
    assert apply_baseline([odd], load_baseline(path)) == [odd]


def test_version_2_list_baseline_counts_repeats(tmp_path):
    from remoteguard.baseline import apply_baseline, fingerprint, load_baseline

    path = tmp_path / "baseline.json"
    # Development builds between 0.2.0 and 0.3.0 repeated a fingerprint once per finding.
    path.write_text(json.dumps({"version": 2, "fingerprints": [fingerprint(FINDING)] * 2}), encoding="utf-8")
    copies = [replace(FINDING, line=line) for line in (2, 9, 14)]
    assert apply_baseline(copies, load_baseline(path)) == copies[2:]


def test_baseline_size_follows_distinct_findings_not_copies(tmp_path):
    from remoteguard.baseline import apply_baseline, load_baseline, write_baseline

    path = tmp_path / "baseline.json"
    copies = [FINDING] * 100_000  # as a list, this passed the 5,000,000 byte limit
    write_baseline(path, copies)
    assert path.stat().st_size < 200
    assert apply_baseline(copies + [FINDING], load_baseline(path)) == [FINDING]


def test_baseline_fits_as_many_distinct_findings_as_the_list_form(tmp_path):
    from remoteguard.baseline import load_baseline, write_baseline

    path = tmp_path / "baseline.json"
    distinct = [replace(FINDING, remote=f"Remote{number}") for number in range(69_000)]
    write_baseline(path, distinct)  # the list form held 69,444 entries within the limit
    assert len(load_baseline(path)) == 69_000
    assert path.read_text(encoding="utf-8").count("\n") == 69_000 + 5


def test_empty_baseline_keeps_everything():
    from remoteguard.baseline import apply_baseline

    assert apply_baseline([FINDING], {}) == [FINDING]


@pytest.mark.parametrize("body", ["[", "[]", '{"version": true, "fingerprints": []}',
                                   '{"version": 1, "fingerprints": ["bad"]}',
                                   '{"version": 3, "fingerprints": []}',
                                   '{"version": 1, "fingerprints": {"%s": 1}}' % ("a" * 64),
                                   '{"version": 2, "fingerprints": {"bad": 1}}',
                                   '{"version": 2, "fingerprints": {"%s": 0}}' % ("a" * 64),
                                   '{"version": 2, "fingerprints": {"%s": true}}' % ("a" * 64),
                                   '{"version": 2, "fingerprints": {"%s": 1.5}}' % ("a" * 64),
                                   '{"version": 2, "fingerprints": {"%s": 1, "%s": 2}}' % ("a" * 64, "a" * 64),
                                   '{"version": 2, "version": 1, "fingerprints": []}'])
def test_invalid_baseline_fails_with_path(tmp_path, body):
    from remoteguard.baseline import load_baseline

    path = tmp_path / "invalid.json"
    path.write_text(body, encoding="utf-8")
    with pytest.raises(ValueError, match="invalid.json"):
        load_baseline(path)


def test_baseline_rejects_oversized_input(tmp_path):
    from remoteguard.baseline import load_baseline

    path = tmp_path / "baseline.json"
    with path.open("wb") as handle:
        handle.write(b'{"version":1,"fingerprints":[]}' + b" " * 5_000_000)
    with pytest.raises(ValueError, match="size exceeds"):
        load_baseline(path)
