from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Iterator

from remoteguard.config import Config, inline_suppressions, is_suppressed
from remoteguard.handlers import find_handlers
from remoteguard.rules import Finding, analyze
from remoteguard.tokenizer import tokenize_with_warnings


_SKIP_DIRS = {".git", "node_modules", "packages", "devpackages", "_index"}
SOURCE_EXTENSIONS = {".lua", ".luau"}
_SIZE_LIMIT = 5_000_000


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


def _linked(info: os.stat_result) -> bool:
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _raise_walk_error(exc: OSError) -> None:
    raise exc


def _sources(root: Path, patterns: list[str]) -> Iterator[tuple[Path, str]]:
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
            if not _linked(path.lstat()):
                descend.append(name)
        dirs[:] = descend
        for name in sorted(files):
            path = folder / name
            relative = path.relative_to(root).as_posix()
            if path.suffix.lower() in SOURCE_EXTENSIONS and not _excluded(relative, patterns):
                yield path, relative


def _read_source(path: Path, relative: str, warnings: list[str]) -> str | None:
    info = path.lstat()
    if _linked(info) or not stat.S_ISREG(info.st_mode):
        return None
    if info.st_size < _SIZE_LIMIT:
        with path.open("rb") as source:
            data = source.read(_SIZE_LIMIT)
        if len(data) < _SIZE_LIMIT:
            try:
                relative.encode("utf-8")
                return data.decode("utf-8-sig")
            except UnicodeError:
                warnings.append(f"{relative}: skipped because its name or contents are not UTF-8")
                return None
    warnings.append(f"{relative}: skipped because its size meets or exceeds {_SIZE_LIMIT:,} bytes")
    return None


def scan_path(root: Path, config: Config) -> ScanResult:
    result = ScanResult(findings=[], files_scanned=0, handlers=0, warnings=[])
    patterns = [pattern.replace("\\", "/").removeprefix("./") for pattern in config.exclude]
    for path, relative in _sources(root.resolve(strict=True), patterns):
        source = _read_source(path, relative, result.warnings)
        if source is None:
            continue
        tokens, warnings = tokenize_with_warnings(source)
        source_lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        result.files_scanned += 1
        handlers = find_handlers(tokens, relative, warnings=warnings)
        result.warnings.extend(f"{relative}: {warning}" for warning in warnings)
        directives = inline_suppressions(tokens)
        seen: set[tuple[str, str, int, str, str]] = set()
        for handler in handlers:
            result.handlers += 1
            for finding in analyze(handler, source_lines):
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
