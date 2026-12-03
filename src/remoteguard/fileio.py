from __future__ import annotations

import os
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile


def is_link(info: os.stat_result) -> bool:
    attributes = getattr(info, "st_file_attributes", 0)
    return stat.S_ISLNK(info.st_mode) or bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


class InputTooLarge(ValueError):
    """A read would exceed the documented byte limit."""


def read_regular(path: Path, max_bytes: int) -> bytes:
    before = path.lstat()
    if is_link(before) or not stat.S_ISREG(before.st_mode):
        raise ValueError(f"{path}: expected a regular file without links")
    if before.st_size > max_bytes:
        raise InputTooLarge(f"{path}: size exceeds {max_bytes:,} bytes")

    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as handle:
        opened = os.fstat(handle.fileno())
        current = path.lstat()
        if (not stat.S_ISREG(opened.st_mode) or is_link(current)
                or not os.path.samestat(before, opened) or not os.path.samestat(opened, current)):
            raise ValueError(f"{path}: file changed during input validation")
        data = handle.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise InputTooLarge(f"{path}: size exceeds {max_bytes:,} bytes")
    return data


def destination_entry(path: Path) -> Path:
    """Resolve the parent without following the final output entry."""
    return path.parent.resolve(strict=True) / path.name


def replace_text(path: Path, text: str) -> None:
    """Replace the directory entry without writing through an existing link."""
    destination = destination_entry(path)
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=destination.parent, delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(text)
        temporary.replace(destination)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
