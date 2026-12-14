"""Glue between the online checker page and remoteguard. Runs inside Pyodide."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path, PurePosixPath

from remoteguard import __version__
from remoteguard.config import load_config
from remoteguard.report import render_json
from remoteguard.scan import scan_path

_EXTENSIONS = (".lua", ".luau")


def _safe_relative(name: str) -> PurePosixPath | None:
    path = PurePosixPath(name.replace("\\", "/"))
    if path.is_absolute() or not path.parts or any(part in ("", ".", "..") for part in path.parts):
        return None
    if path.suffix.lower() not in _EXTENSIONS:
        return None
    return path


def check(files: dict[str, str]) -> str:
    """Scan {relative path: source} and return the same JSON the CLI's --format json prints."""
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for name, source in files.items():
            relative = _safe_relative(name)
            if relative is None:
                continue
            target = root.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(source, encoding="utf-8", newline="")
        result = scan_path(root, load_config(root))
    data = json.loads(render_json(result))
    data["version"] = __version__
    return json.dumps(data)
