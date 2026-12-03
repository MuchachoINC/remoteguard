from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Iterator

from remoteguard.config import Config, inline_suppressions, is_suppressed
from remoteguard.fileio import InputTooLarge, is_link, read_regular
from remoteguard.handlers import find_handlers
from remoteguard.rules import AnalysisBudget, AnalysisLimit, Finding, analyze, functions_for_file
from remoteguard.tokenizer import tokenize_with_warnings


_SKIP_DIRS = {".git", "node_modules", "packages", "devpackages", "_index"}
SOURCE_EXTENSIONS = {".lua", ".luau"}
_SIZE_LIMIT = 5_000_000
_MAX_FILE_ANALYSIS_WORK = 4_000_000


@dataclass
class ScanResult:
    findings: list[Finding]
    files_scanned: int
    handlers: int
    warnings: list[str]


def _excluded(relative: str, patterns: list[str], *, directory: bool = False) -> bool:
    for pattern in patterns:
        if fnmatchcase(relative, pattern) or (directory and fnmatchcase(f"{relative}/", pattern)):
            return True
    return False


def _raise_walk_error(exc: OSError) -> None:
    raise exc


def _sources(root: Path, patterns: list[str], warnings: list[str]) -> Iterator[tuple[Path, str]]:
    if root.is_file():
        if root.suffix.lower() not in SOURCE_EXTENSIONS:
            raise ValueError(f"{root}: expected a .lua or .luau source file")
        if not _excluded(root.name, patterns):
            yield root, root.name
        return
    if not root.is_dir():
        raise ValueError(f"{root}: expected a source file or directory")

    for current, dirs, files in os.walk(root, onerror=_raise_walk_error):
        folder = Path(current)
        descend = []
        for name in sorted(dirs):
            path = folder / name
            relative = path.relative_to(root).as_posix()
            if name.lower() in _SKIP_DIRS or _excluded(relative, patterns, directory=True):
                continue
            if is_link(path.lstat()):
                warnings.append(f"{relative}: skipped linked directory")
            else:
                descend.append(name)
        dirs[:] = descend
        for name in sorted(files):
            path = folder / name
            relative = path.relative_to(root).as_posix()
            if path.suffix.lower() in SOURCE_EXTENSIONS and not _excluded(relative, patterns):
                yield path, relative


def _read_source(path: Path, relative: str, warnings: list[str]) -> str | None:
    info = path.lstat()
    if is_link(info) or not stat.S_ISREG(info.st_mode):
        warnings.append(f"{relative}: skipped because it is not a regular file without links")
        return None
    try:
        data = read_regular(path, _SIZE_LIMIT - 1)
        relative.encode("utf-8")
        return data.decode("utf-8-sig")
    except InputTooLarge:
        warnings.append(f"{relative}: skipped because its size meets or exceeds {_SIZE_LIMIT:,} bytes")
    except UnicodeError:
        warnings.append(f"{relative}: skipped because its name or contents are not UTF-8")
    return None


def scan_path(root: Path, config: Config) -> ScanResult:
    result = ScanResult(findings=[], files_scanned=0, handlers=0, warnings=[])
    if is_link(root.lstat()):
        raise ValueError(f"{root}: expected a source path without links")
    patterns = [pattern.replace("\\", "/").removeprefix("./") for pattern in config.exclude]
    for path, relative in _sources(root.resolve(strict=True), patterns, result.warnings):
        source = _read_source(path, relative, result.warnings)
        if source is None:
            continue
        tokens, warnings = tokenize_with_warnings(source)
        source_lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        result.files_scanned += 1
        bindings = sum(token.kind == "name" and token.value in {"OnServerEvent", "OnServerInvoke"} for token in tokens)
        definitions = sum(token.kind == "keyword" and token.value == "function" for token in tokens) if bindings else 0
        upfront = len(tokens) * (bindings + definitions + 1) if bindings else 0
        budget = AnalysisBudget(_MAX_FILE_ANALYSIS_WORK - upfront)
        handlers = find_handlers(tokens, relative, warnings=warnings) if bindings and budget.remaining >= 0 else []
        if budget.remaining < 0:
            warnings.append("skipped handlers because the file exceeds the analysis budget")
        result.warnings.extend(f"{relative}: {warning}" for warning in warnings)
        if not handlers:
            continue
        directives = inline_suppressions(tokens)
        local_functions = functions_for_file(tokens)
        seen: set[tuple[str, str, int, str, str]] = set()
        for handler in handlers:
            try:
                findings = analyze(handler, source_lines, local_functions=local_functions, budget=budget)
            except AnalysisLimit:
                result.warnings.append(f"{relative}: skipped remaining handlers because the file exceeds the analysis budget")
                break
            result.handlers += 1
            for finding in findings:
                if finding.rule in config.ignore or is_suppressed(
                    finding, source_lines, binding_line=handler.line, directives=directives
                ):
                    continue
                key = (finding.rule, finding.path, finding.line, finding.remote, finding.message)
                if key not in seen:
                    seen.add(key)
                    result.findings.append(finding)
    result.findings.sort(key=lambda item: (item.path, item.line, item.rule, item.remote))
    return result
