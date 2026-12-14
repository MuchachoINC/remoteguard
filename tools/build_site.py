"""Assemble the online checker: the page, a wheel built from this checkout, and the example game.

Usage: python tools/build_site.py <wheel directory> <output directory>
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "vulnerable-game"
MARKER = ".remoteguard-site"


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    wheels = sorted(Path(argv[1]).glob("remoteguard-*.whl"))
    if len(wheels) != 1:
        print(f"expected exactly one remoteguard wheel in {argv[1]}", file=sys.stderr)
        return 1
    out = Path(argv[2])
    if out.exists():
        # Only replace a folder this script built before.
        if not (out / MARKER).is_file():
            print(f"{out} exists and was not built by this script; pick an empty path", file=sys.stderr)
            return 1
        shutil.rmtree(out)
    shutil.copytree(ROOT / "web", out, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(wheels[0], out / "remoteguard.whl")
    example = {
        path.relative_to(EXAMPLE).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(EXAMPLE.rglob("*.luau"))
    }
    (out / "example.json").write_text(json.dumps(example), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    (out / MARKER).write_text("Built by tools/build_site.py\n", encoding="utf-8")
    print(f"built {out} with {wheels[0].name} and {len(example)} example files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
