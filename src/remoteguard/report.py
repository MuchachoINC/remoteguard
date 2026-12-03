from __future__ import annotations

import json
from collections import Counter
from dataclasses import asdict
from os.path import relpath
from pathlib import Path
from string import ascii_letters, digits

from remoteguard import __version__
from remoteguard.rules import RULES
from remoteguard.scan import ScanResult


_COLORS = {"critical": "1;31", "high": "31", "medium": "33", "low": "36"}
_LEVELS = {"critical": "error", "high": "error", "medium": "warning", "low": "note"}
_URI_BYTES = frozenset((ascii_letters + digits + "-._~/").encode("ascii"))


def terminal_text(value: str) -> str:
    return "".join(char if char.isprintable() else ascii(char)[1:-1] for char in value)


def render_text(result: ScanResult, color: bool) -> str:
    if not result.handlers and result.coverage is None:
        return "No remote handlers found.\n"
    lines = []
    for finding in result.findings:
        path = terminal_text(finding.path.replace("\\", "/"))
        remote = terminal_text(finding.remote)
        label = f"{finding.rule} [{finding.severity}]"
        if color:
            label = f"\x1b[{_COLORS[finding.severity]}m{label}\x1b[0m"
        lines.append(f"{path}:{finding.line}: {label} {terminal_text(finding.message)} ({remote})")
        if finding.snippet:
            lines.append(f"  {terminal_text(finding.snippet)}")
        lines.append(f"  {terminal_text(finding.hint)}")
    lines.append(
        f"{len(result.findings)} findings in {result.handlers} remote handlers "
        f"across {result.files_scanned} scanned files."
    )
    if result.coverage is not None:
        totals = Counter(status.partition(":")[0] for status in result.coverage.values())
        lines.append(
            f"Rojo coverage ({totals['scanned']} scanned, {totals['partial']} partial, "
            f"{totals['skipped']} skipped)"
        )
        lines.extend(f"  {reason} {terminal_text(path)}" for path, reason in result.coverage.items())
    return "\n".join(lines) + "\n"


def render_json(result: ScanResult) -> str:
    data = asdict(result)
    if result.coverage is None:
        del data["coverage"]
    for item in data["findings"]:
        item["path"] = item["path"].replace("\\", "/")
    return json.dumps(data, indent=2) + "\n"


def _artifact_uri(path: str, root: Path, source_root: Path | None) -> str:
    file = Path(path)
    if file.is_absolute() or source_root is not None:
        absolute = file if file.is_absolute() else source_root / file
        file = Path(relpath(absolute, root))
    if file.is_absolute() or ".." in file.parts:
        raise ValueError("report location is outside the declared SARIF root")
    normalized = file.as_posix()
    return "".join(
        chr(byte) if byte in _URI_BYTES else f"%{byte:02X}" for byte in normalized.encode("utf-8")
    )


def render_sarif(result: ScanResult, root: Path, *, source_root: Path | None = None) -> str:
    rules = [
        {
            "id": rule,
            "shortDescription": {"text": title},
            "defaultConfiguration": {"level": _LEVELS[severity]},
            "properties": {"severity": severity},
        }
        for rule, (severity, title) in RULES.items()
    ]
    findings = [
        {
            "ruleId": finding.rule,
            "level": _LEVELS[finding.severity],
            "message": {"text": f"{finding.message} {finding.hint}".strip()},
            "locations": [{
                "physicalLocation": {
                    "artifactLocation": {
                        "uri": _artifact_uri(finding.path, root, source_root),
                        "uriBaseId": "%SRCROOT%",
                    },
                    "region": {"startLine": finding.line},
                },
            }],
            "properties": {"remote": finding.remote, "severity": finding.severity},
        }
        for finding in result.findings
    ]
    data = {
        "version": "2.1.0",
        "runs": [{
            "tool": {"driver": {"name": "remoteguard", "version": __version__, "rules": rules}},
            "results": findings,
        }],
    }
    if result.coverage is not None:
        data["runs"][0]["properties"] = {"rojoCoverage": result.coverage}
    return json.dumps(data, indent=2) + "\n"
