from __future__ import annotations

import json
import re
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Iterable

from remoteguard.rules import Finding


_HEX_DIGEST = re.compile(r"[0-9a-f]{64}")


def fingerprint(finding: Finding) -> str:
    path = finding.path.replace("\\", "/")
    snippet = " ".join(finding.snippet.split())
    key = f"{finding.rule}|{path}|{finding.remote}|{snippet}"
    return sha256(key.encode("utf-8")).hexdigest()


def load_baseline(path: Path) -> set[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] != 1:
            raise ValueError("expected a version 1 baseline")
        values = data.get("fingerprints")
        if not isinstance(values, list) or not all(
            isinstance(value, str) and _HEX_DIGEST.fullmatch(value) for value in values
        ):
            raise ValueError("expected SHA-256 fingerprints")
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{path}: {exc}") from exc
    return set(values)


def write_baseline(path: Path, findings: Iterable[Finding]) -> None:
    data = {"version": 1, "fingerprints": sorted({fingerprint(finding) for finding in findings})}
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(data, handle, indent=2)
            handle.write("\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
