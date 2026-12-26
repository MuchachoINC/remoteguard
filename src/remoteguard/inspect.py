"""The `inspect` command: signs of planted scripts in place, model and source files."""
from __future__ import annotations

import codecs
import json
import os
from dataclasses import dataclass, field
from pathlib import Path

from remoteguard.fileio import is_link, read_regular
from remoteguard.placefile import PLACE_EXTENSIONS, read_scripts
from remoteguard.planted import Sign, look_at
from remoteguard.report import terminal_text
from remoteguard.rojo import SOURCE_EXTENSIONS

_MAX_FILE_BYTES = 256 * 1024 * 1024
_MAX_SOURCE = 2 * 1024 * 1024


@dataclass(frozen=True)
class PlacedSign:
    file: str
    script: str  # "" for a source file
    sign: Sign


@dataclass
class Inspection:
    files: int = 0
    scripts: int = 0
    signs: list[PlacedSign] = field(default_factory=list)
    unread: list[tuple[str, str]] = field(default_factory=list)


def inspect_path(target: Path) -> Inspection:
    result = Inspection()
    if is_link(target.lstat()):
        raise ValueError(f"{target}: expected a path without links")
    if target.is_dir():
        for path in _files(target, result):
            _inspect_file(path, path.relative_to(target).as_posix(), result)
    elif _checked(target):
        _inspect_file(target, target.name, result)
    else:
        raise ValueError(f"{target}: expected a Roblox place, model or Luau source file")
    return result


def _checked(path: Path) -> bool:
    return path.suffix.lower() in (*PLACE_EXTENSIONS, *SOURCE_EXTENSIONS)


def _files(root: Path, result: Inspection) -> list[Path]:
    found = []

    def failed(error: OSError) -> None:  # one bad folder must not hide what the others hold
        path = Path(error.filename) if error.filename else root
        shown = path.relative_to(root).as_posix() if path.is_relative_to(root) else str(path)
        result.unread.append((shown, error.strerror or str(error)))

    for current, folders, names in os.walk(root, onerror=failed):
        here = Path(current)
        for name in list(folders):
            path = here / name
            if name == ".git":
                folders.remove(name)
            elif is_link(path.lstat()):
                folders.remove(name)
                result.unread.append((path.relative_to(root).as_posix(), "a link, not followed"))
        for name in names:
            path = here / name
            if _checked(path):
                if is_link(path.lstat()):
                    result.unread.append((path.relative_to(root).as_posix(), "a link, not followed"))
                else:
                    found.append(path)
    return sorted(found)


def _inspect_file(path: Path, shown: str, result: Inspection) -> None:
    try:
        data = read_regular(path, _MAX_FILE_BYTES)
        if path.suffix.lower() in PLACE_EXTENSIONS:
            scripts = []
            for one in read_scripts(data):
                if one.problem:
                    result.unread.append((f"{shown} {one.path}", one.problem))
                else:
                    scripts.append((one.path, one.source, one.parent_kind))
        else:
            wide = data.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE))
            scripts = [("", data.decode("utf-16" if wide else "utf-8-sig", "replace"), "")]
    except (OSError, ValueError) as exc:  # one bad file must not hide what the others hold
        result.unread.append((shown, getattr(exc, "strerror", None) or str(exc)))
        return
    result.files += 1
    for script, source, parent in scripts:
        result.scripts += 1
        if len(source) > _MAX_SOURCE:
            result.unread.append((f"{shown} {script}".rstrip(), "the script is too long to check"))
            continue
        warnings: list[str] = []
        result.signs += (PlacedSign(shown, script, sign) for sign in look_at(source, parent, warnings))
        if warnings:
            result.unread.append((f"{shown} {script}".rstrip(), f"the rest may not be read right, {warnings[0]}"))


def _count(number: int, thing: str, things: str = "") -> str:
    return f"{number:,} {thing if number == 1 else things or thing + 's'}"


def render_inspection(result: Inspection) -> str:
    lines = []
    for level in ("strong", "look"):
        for one in result.signs:
            if one.sign.level == level:
                place = f"{one.file} > {one.script}" if one.script else one.file
                lines.append(f"{terminal_text(place)}:{one.sign.line}: {level.upper()} [{one.sign.sign}] "
                             f"{terminal_text(one.sign.message)}")
    strong = sum(one.sign.level == "strong" for one in result.signs)
    lines.append(f"Read {_count(result.scripts, 'script')} in {_count(result.files, 'file')}: "
                 f"{_count(strong, 'strong sign')}, {len(result.signs) - strong:,} worth a look.")
    if result.unread:
        lines.append(f"{_count(len(result.unread), 'file or script', 'files or scripts')} could not be read "
                     "completely, so anything in there may be missing here.")
    lines.append("This looks for known ways to hide code. It does not prove that a file is safe.")
    return "\n".join(lines) + "\n"


def render_inspection_json(result: Inspection) -> str:
    return json.dumps({
        "files": result.files,
        "scripts": result.scripts,
        "signs": [{"file": one.file, "script": one.script, "line": one.sign.line, "level": one.sign.level,
                   "sign": one.sign.sign, "message": one.sign.message} for one in result.signs],
        "unread": [{"file": path, "reason": reason} for path, reason in result.unread],
    }, indent=2) + "\n"
