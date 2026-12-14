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
_CONFIG = "remoteguard.toml"


def _safe_relative(name: str) -> PurePosixPath | None:
    path = PurePosixPath(name)
    if "\\" in name or path.is_absolute() or not path.parts:
        return None
    if any(part in ("", ".", "..") for part in path.parts):
        return None
    if path.suffix.lower() not in _EXTENSIONS and path.as_posix() != _CONFIG:
        return None
    return path


def check(files: dict[str, bytes], skipped: list[str] | None = None) -> str:
    """Scan {relative path: file bytes} the way `remoteguard scan --format json` does.

    The bytes go to disk unchanged, so size limits, UTF-8 checks, skipped folders
    and a top-level remoteguard.toml behave exactly as they do in the CLI.
    """
    warnings = list(skipped or [])
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        for name, data in files.items():
            relative = _safe_relative(name)
            if relative is None:
                warnings.append(f"{name}: skipped because the name is not a plain relative path")
                continue
            target = root.joinpath(*relative.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(bytes(data))
        try:
            config = load_config(root)
        except ValueError as exc:
            message = str(exc).replace(str(root / _CONFIG) + ": ", "").replace(str(root), ".")
            return json.dumps({"error": f"{_CONFIG}: {message}", "version": __version__})
        result = scan_path(root, config)
    data = json.loads(render_json(result))
    data["warnings"] = warnings + data["warnings"]
    data["version"] = __version__
    return json.dumps(data)
