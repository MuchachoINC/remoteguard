"""Files that are in the repository but not in the game, by its Rojo project files."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Iterator

from remoteguard.fileio import is_link, read_regular

_PROJECT_NAMES = (".project.json", ".project.jsonc")
_SIZE_LIMIT = 5_000_000
_PACKAGES = frozenset({"node_modules", "_index"})
# any other key is a child, even one that Rojo warns about, such as `$Shop`
_SETTINGS = frozenset({"$className", "$path", "$properties", "$attributes", "$ignoreUnknownInstances", "$id"})
# the game is made from other files first, so what a project file maps isn't where the source is
_BUILD_CONFIG = re.compile(r"(?:.*\.)?darklua\.json5?|tsconfig.*\.json")
_BUILD_FOLDERS = frozenset({"out", "dist", "build"})
_COMMENT = re.compile(r'("(?:[^"\\]|\\.)*"?)|//[^\n]*|/\*(?:(?!\*/).)*(?:\*/)?', re.DOTALL)
_LAST_COMMA = re.compile(r'("(?:[^"\\]|\\.)*"?)|,(?=\s*[}\]])', re.DOTALL)


class _Unsure(ValueError):
    """The project files don't settle what is in the game."""


def left_out(root: Path, reported: set[str], in_use: set[str]) -> set[str]:
    """The files of `reported` that no Rojo project file under root maps. `in_use` are the files that have
    handlers and are no tests.

    Empty when that isn't certain: without a project file at the top of root, when one can't be read, when a
    mapped folder is missing or linked, when the game is built from other files first, and when the mapped
    folders hold none of the files in use.
    """
    try:
        if not reported or not any(name.endswith(_PROJECT_NAMES) for name in os.listdir(root)):
            return set()
        projects, links, packages = _look_around(root)
        mapped = _all_mapped(projects, set(packages))
        above = {folder for path in mapped for folder in _up(path)}
        for key, folder in packages.items():
            if key in above or _inside(key, mapped):
                links.update(_links_in(folder))
        if any(_inside(link, mapped) for link in links) or any(_inside(path, links) for path in mapped):
            return set()
    except (OSError, ValueError, RecursionError):
        return set()

    def in_game(name: str) -> bool:
        return _inside(_key(os.path.join(root, name)), mapped)

    return {name for name in reported if not in_game(name)} if any(map(in_game, in_use)) else set()


def _look_around(root: Path) -> tuple[list[str], set[str], dict[str, str]]:
    """Every project file and every link under root, and the folders of packages, which are not searched."""
    projects, links, packages, folders = [], set(), {}, [str(root)]
    while folders:
        with os.scandir(folders.pop()) as entries:
            for entry in entries:
                if is_link(entry.stat(follow_symlinks=False)):
                    if entry.name.endswith(_PROJECT_NAMES):
                        raise _Unsure
                    links.add(_key(entry.path))
                elif entry.is_dir(follow_symlinks=False):
                    if entry.name in _PACKAGES:
                        packages[_key(entry.path)] = entry.path
                    elif entry.name != ".git":
                        folders.append(entry.path)
                elif entry.name.endswith(_PROJECT_NAMES):
                    projects.append(entry.path)
                elif _BUILD_CONFIG.fullmatch(entry.name):
                    raise _Unsure
    return projects, links, packages


def _links_in(folder: str) -> Iterator[str]:
    folders = [folder]
    while folders:
        with os.scandir(folders.pop()) as entries:
            for entry in entries:
                if is_link(entry.stat(follow_symlinks=False)):
                    yield _key(entry.path)
                elif entry.is_dir(follow_symlinks=False):
                    folders.append(entry.path)


def _all_mapped(projects: list[str], packages: set[str]) -> set[str]:
    """What the project files map, with those they map in a folder of packages."""
    mapped = set()
    pending = [os.path.normpath(project) for project in projects]
    known = set(pending)
    while pending:
        for path in _mapped_paths(pending.pop()):
            key = _key(path)
            if key in mapped:
                continue
            mapped.add(key)
            if _inside(key, packages):
                inner = {path} if path.endswith(_PROJECT_NAMES) else {
                    os.path.join(path, "default" + end) for end in _PROJECT_NAMES}
                pending += filter(os.path.lexists, inner - known)
                known |= inner
    return mapped


def _mapped_paths(project: str) -> list[str]:
    """The full path of every `$path` in a project file, if there is something at that path."""
    text = read_regular(Path(project), _SIZE_LIMIT).decode("utf-8-sig")
    try:
        data = json.loads(text)
    except ValueError:
        data = json.loads(_LAST_COMMA.sub(r"\1", _COMMENT.sub(r"\1", text)))
    folder = os.path.dirname(project)
    found, missing = [], []
    pending = [data.get("tree") if isinstance(data, dict) else None]
    while pending:
        node = pending.pop()
        if not isinstance(node, dict):
            raise _Unsure
        pending.extend(child for name, child in node.items() if name not in _SETTINGS)
        if "$path" in node:
            name = _path_of(node["$path"])
            path = os.path.normpath(os.path.join(folder, name))
            there = os.path.lexists(path)
            if not there and _behind_link(path):
                raise _Unsure
            there = there or _of_packages(name)
            (found if there else missing).append(path)
    # git doesn't keep empty folders. Any other missing folder may only be there after a build.
    known = {os.path.dirname(path) for path in found} - {folder}
    if not known.issuperset(map(os.path.dirname, missing)):
        raise _Unsure
    return [path for path in found if os.path.lexists(path)]


def _behind_link(path: str) -> bool:
    """The last thing on the way to path that is there is a link, so path may be missing because the link is broken."""
    there = Path(path).anchor
    for part in Path(path).parts[1 if there else 0:]:
        step = os.path.join(there, part)
        if not os.path.lexists(step):
            break
        there = step
    return there != "" and is_link(os.lstat(there))


def _path_of(value: object) -> str:
    """`src` in `"$path": "src"` and in `"$path": { "optional": "src" }`."""
    name = value.get("optional") if isinstance(value, dict) else value
    if not isinstance(name, str):
        raise _Unsure
    name = name.replace("\\", "/")
    if not _BUILD_FOLDERS.isdisjoint(name.lower().split("/")):
        raise _Unsure
    return name


def _of_packages(name: str) -> bool:
    return any(part == "node_modules" or part.endswith("packages") for part in name.lower().split("/"))


def _key(path: str) -> str:
    return os.path.normpath(path).replace("\\", "/").casefold().rstrip("/")


def _inside(path: str, folders: set[str]) -> bool:
    """path is one of the folders or is in one."""
    return not folders.isdisjoint(_up(path))


def _up(path: str) -> Iterator[str]:
    """path and every folder around it."""
    yield path
    while "/" in path:
        path = path.rpartition("/")[0]
        yield path
