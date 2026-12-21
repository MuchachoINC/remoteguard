from __future__ import annotations

import json
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path
from typing import Iterable

from remoteguard.fileio import read_regular, replace_text
from remoteguard.rules import Finding


_HEX_DIGEST = re.compile(r"[0-9a-f]{64}")
_BASELINE_BYTES = 5_000_000


def fingerprint(finding: Finding) -> str:
    # Finding paths are already slash-separated; a backslash is part of a POSIX file name.
    return _digest(finding, finding.path)


def _legacy_fingerprint(finding: Finding) -> str:
    # Version 1 baselines were written with backslashes turned into slashes.
    return _digest(finding, finding.path.replace("\\", "/"))


def _digest(finding: Finding, path: str) -> str:
    snippet = " ".join(finding.snippet.split())
    key = f"{finding.rule}|{path}|{finding.remote}|{snippet}"
    return sha256(key.encode("utf-8")).hexdigest()


def _no_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("a key is repeated")
    return data


def load_baseline(path: Path) -> dict[str, int | None]:
    """Map each recorded fingerprint to how many findings it covers.

    Version 1 files kept one entry per fingerprint, so their entries (None) cover every
    matching finding. Version 2 files map each fingerprint to its count; a list that
    repeats a fingerprint once per finding is read the same way.
    """
    try:
        data = json.loads(read_regular(path, _BASELINE_BYTES).decode("utf-8"), object_pairs_hook=_no_duplicate_keys)
        if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] not in (1, 2):
            raise ValueError("expected a version 1 or 2 baseline")
        values = data.get("fingerprints")
        counted = isinstance(values, dict) and data["version"] == 2
        if not (isinstance(values, list) or counted) or not all(
            isinstance(value, str) and _HEX_DIGEST.fullmatch(value) for value in values
        ):
            raise ValueError("expected SHA-256 fingerprints")
        if counted and not all(type(count) is int and count > 0 for count in values.values()):
            raise ValueError("expected a positive count for each fingerprint")
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{path}: {exc}") from exc
    if data["version"] == 1:
        return dict.fromkeys(values)
    return dict(values) if counted else dict(Counter(values))


def apply_baseline(findings: Iterable[Finding], baseline: dict[str, int | None]) -> list[Finding]:
    """Drop findings the baseline covers, in order, and keep any beyond the recorded count."""
    remaining = dict(baseline)
    kept = []
    for finding in findings:
        key = fingerprint(finding)
        if key not in remaining and "\\" in finding.path:
            legacy = _legacy_fingerprint(finding)
            if legacy in remaining and remaining[legacy] is None:
                key = legacy
        if key not in remaining:
            kept.append(finding)
            continue
        left = remaining[key]
        if left is None:
            continue
        if left > 0:
            remaining[key] = left - 1
        else:
            kept.append(finding)
    return kept


def write_baseline(path: Path, findings: Iterable[Finding]) -> None:
    counts = Counter(fingerprint(finding) for finding in findings)
    data = {"version": 2, "fingerprints": dict(sorted(counts.items()))}
    # One entry per line keeps diffs readable; no indent keeps an entry shorter than the old list form.
    text = json.dumps(data, indent=0) + "\n"
    if len(text) > _BASELINE_BYTES:
        raise ValueError(f"{path}: baseline size exceeds {_BASELINE_BYTES:,} bytes")
    replace_text(path, text)
