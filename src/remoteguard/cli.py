from __future__ import annotations

import argparse

from remoteguard import __version__


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="remoteguard",
        description="Scan Roblox Luau code for insecure RemoteEvent handlers.",
    )
    parser.add_argument(
        "--version", action="version", version=f"remoteguard {__version__}"
    )
    try:
        parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    return 0
