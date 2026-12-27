from __future__ import annotations

import os
import re
import stat
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Iterator

from remoteguard.config import Config, inline_suppressions, is_suppressed
from remoteguard.fileio import InputTooLarge, is_link, read_regular
from remoteguard.handlers import AnalysisLimit, analysis_budget, find_handlers, spend, uses_knit
from remoteguard.project import left_out
from remoteguard.rojo import SOURCE_EXTENSIONS, project_entry
from remoteguard.guards import fixed_tables_for_file
from remoteguard.rules import Finding, analyze, functions_for_file, tag_services_for_file
from remoteguard.tokenizer import Token, tokenize_with_warnings


_SKIP_DIRS = {".git", "node_modules", "packages", "devpackages", "_index"}
# Test files by the usual names: Shop.spec.luau, Shop.test.lua, and lowercase test folders. A
# folder called "Tests" is more likely part of a game copied out of Studio.
_TEST_PATH = re.compile(r"(?:^|/)(?:__tests__|tests?|specs?)/|\.(?:spec|test)(?:\.server|\.client)?\.luau?$")
_SIZE_LIMIT = 5_000_000
_MAX_FILE_ANALYSIS_WORK = 4_000_000


@dataclass
class ScanResult:
    findings: list[Finding]
    files_scanned: int
    handlers: int
    warnings: list[str]
    coverage: dict[str, str] | None = None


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


def _mapped_sources(root: Path, patterns: list[str], mapped: dict[str, str | None],
                    coverage: dict[str, str], warnings: list[str]) -> Iterator[tuple[Path, str]]:
    for name, reason in sorted(mapped.items()):
        relative = Path(name)
        if reason is not None:
            coverage[name] = reason
            continue
        if any(part.lower() in _SKIP_DIRS for part in relative.parts[:-1]):
            coverage[name] = "skipped: generated directory"
            continue
        if patterns and (
            _excluded(name, patterns) or any(
                _excluded(parent.as_posix(), patterns, directory=True)
                for parent in relative.parents if parent != Path(".")
            )
        ):
            coverage[name] = "skipped: configured exclusion"
            continue
        try:
            entry = project_entry(root, root / relative)
        except ValueError as exc:
            coverage[name] = "skipped: linked or out-of-scope path"
            warnings.append(f"{name}: {exc}")
        except OSError:
            coverage[name] = "skipped: file unavailable"
            warnings.append(f"{name}: mapped source file is unavailable")
        else:
            yield entry, name


def scan_path(root: Path, config: Config, *, mapped: dict[str, str | None] | None = None) -> ScanResult:
    result = ScanResult(findings=[], files_scanned=0, handlers=0, warnings=[])
    if is_link(root.lstat()):
        raise ValueError(f"{root}: expected a source path without links")
    root = root.resolve(strict=True)
    patterns = [pattern.replace("\\", "/").removeprefix("./") for pattern in config.exclude]
    coverage: dict[str, str] | None = None
    if mapped is None:
        sources = _sources(root, patterns, result.warnings)
    else:
        coverage = result.coverage = {}
        sources = _mapped_sources(root, patterns, mapped, coverage, result.warnings)
        if not any(reason is None for reason in mapped.values()):
            result.warnings.append("Rojo sourcemap has no eligible server or shared Lua scripts")
    in_use: set[str] = set()  # files with handlers, tests aside
    for path, relative in sources:
        handlers = result.handlers
        try:
            source = _read_source(path, relative, result.warnings)
        except (OSError, ValueError):
            if coverage is None:
                raise
            result.warnings.append(f"{relative}: mapped source file could not be read")
            coverage[relative] = "skipped: file unavailable"
            continue
        if source is None:
            if coverage is not None:
                coverage[relative] = "skipped: source could not be read"
            continue
        tokens, warnings = tokenize_with_warnings(source)
        source_lines = source.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        result.files_scanned += 1
        bindings = sum(token.kind == "name" and token.value in {"OnServerEvent", "OnServerInvoke"} for token in tokens)
        bindings = bindings or uses_knit(tokens)
        try:
            with analysis_budget(_MAX_FILE_ANALYSIS_WORK):
                if bindings:
                    # A sourcemap lists what the built game contains, so nothing mapped is only a test.
                    in_test = mapped is None and _TEST_PATH.search(relative) is not None
                    _analyze_source(result, config, relative, source_lines, tokens, warnings, in_test)
        except AnalysisLimit:
            warnings.append("skipped remaining handlers because the file exceeds the analysis budget")
        if result.handlers > handlers and _TEST_PATH.search(relative) is None:
            in_use.add(relative)
        result.warnings.extend(f"{relative}: {warning}" for warning in warnings)
        if coverage is not None:
            coverage[relative] = "partial: source warnings" if warnings else "scanned"
    if mapped is None and root.is_dir():
        outside = left_out(root, {finding.path for finding in result.findings if finding.severity != "low"}, in_use)
        result.findings = [
            _lowered(finding, "no Rojo project file maps this file") if finding.path in outside else finding
            for finding in result.findings]
    result.findings.sort(key=lambda item: (item.path, item.line, item.rule, item.remote))
    return result


def _lowered(finding: Finding, why: str) -> Finding:
    if finding.severity == "low":
        return finding
    return replace(finding, severity="low", message=f"{finding.message} Low because {why}.")


def _analyze_source(result: ScanResult, config: Config, relative: str, source_lines: list[str],
                    tokens: list[Token], warnings: list[str], in_test: bool) -> None:
    spend(len(tokens))
    handlers = find_handlers(tokens, relative, warnings=warnings)
    if not handlers:
        return
    directives = inline_suppressions(tokens)
    local_functions = functions_for_file(tokens)
    tag_services = tag_services_for_file(tokens)
    fixed_tables = fixed_tables_for_file(tokens)
    seen: set[tuple[str, str, int, str, str]] = set()
    for handler in handlers:
        findings = analyze(handler, source_lines, local_functions=local_functions, tag_services=tag_services,
                            fixed_tables=fixed_tables)
        result.handlers += 1
        for finding in findings:
            if finding.rule in config.ignore or is_suppressed(
                finding, source_lines, binding_line=handler.line, directives=directives
            ):
                continue
            if in_test:
                finding = _lowered(finding, "this is a test file")
            key = (finding.rule, finding.path, finding.line, finding.remote, finding.message)
            if key not in seen:
                seen.add(key)
                result.findings.append(finding)
