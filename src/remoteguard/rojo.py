from __future__ import annotations

import json
import ntpath
import os
from pathlib import Path, PurePosixPath, PureWindowsPath

from remoteguard.fileio import is_link, read_regular


SOURCE_EXTENSIONS = frozenset({".lua", ".luau"})
_MAP_LIMIT = 5_000_000



def _is_reserved(part: str) -> bool:
    """Windows device names such as CON or NUL. ntpath.isreserved replaces the deprecated PurePath API."""
    check = getattr(ntpath, "isreserved", None)
    return check(part) if check else PureWindowsPath(part).is_reserved()

def project_entry(root: Path, path: Path) -> Path:
    """Check each path component before entering it, relative to a project root."""
    if not path.is_relative_to(root):
        raise ValueError("expected a path within the selected Rojo project root")
    relative = path.relative_to(root).parts
    if ".." in relative:
        raise ValueError("expected a path within the selected Rojo project root")
    current = root
    for part in relative:
        current /= part
        if is_link(current.lstat()):
            raise ValueError("linked paths are outside Rojo scan scope")
    return current


def _project_relative(name: str) -> PurePosixPath:
    if len(name) > 4096:
        raise ValueError("Rojo sourcemap path is too long")
    path = PurePosixPath(name.replace("\\", "/"))
    if len(path.parts) > 128:
        raise ValueError("Rojo sourcemap path is too deep")
    if (path.is_absolute() or not path.parts or any(
        part == ".." or ":" in part or part.rstrip(" .") != part
        or "\x00" in part or _is_reserved(part) for part in path.parts
    )):
        raise ValueError("Rojo sourcemap file paths must be project-relative paths without traversal")
    return path


def load_sourcemap(root: Path, path: Path, *, selected_root: Path) -> tuple[Path, dict[str, str | None]]:
    """Return the checked map entry and Lua file scope from a Rojo sourcemap."""
    entry = Path(os.path.abspath(path))
    if entry.is_relative_to(selected_root):
        entry = root / entry.relative_to(selected_root)
    entry = project_entry(root, entry)
    try:
        data = json.loads(read_regular(entry, _MAP_LIMIT).decode("utf-8-sig"))
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"invalid Rojo sourcemap: {exc}") from exc

    files: dict[str, str | None] = {}
    pending = [data]
    while pending:
        node = pending.pop()
        if not isinstance(node, dict) or not isinstance(node.get("className"), str):
            raise ValueError("invalid Rojo sourcemap node")
        kind = node["className"]
        children = node.get("children", [])
        paths = node.get("filePaths", [])
        if not isinstance(children, list) or not isinstance(paths, list):
            raise ValueError("invalid Rojo sourcemap children or filePaths")
        pending.extend(children)
        for name in paths:
            if not isinstance(name, str):
                raise ValueError("invalid Rojo sourcemap file path")
            source = _project_relative(name)
            if source.suffix.lower() not in SOURCE_EXTENSIONS:
                continue
            relative = source.as_posix()
            if kind == "LocalScript" or source.name.lower().endswith((".client.lua", ".client.luau")):
                files.setdefault(relative, "skipped: client script")
            elif kind in {"Script", "ModuleScript"}:
                files[relative] = None
            else:
                files.setdefault(relative, "skipped: unsupported Rojo class")
    return entry, files
