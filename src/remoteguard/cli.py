from __future__ import annotations

import argparse
import os
import sys
from dataclasses import replace
from pathlib import Path

from remoteguard import __version__
from remoteguard.baseline import apply_baseline, load_baseline, write_baseline
from remoteguard.config import SEVERITIES, load_config
from remoteguard.fileio import destination_entry, is_link, replace_text
from remoteguard.inspect import inspect_path, render_inspection, render_inspection_json
from remoteguard.report import render_json, render_sarif, render_text, terminal_text
from remoteguard.rojo import SOURCE_EXTENSIONS, load_sourcemap
from remoteguard.rules import RULES
from remoteguard.scan import scan_path


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="remoteguard",
        description="Scan Roblox Luau code for insecure server remote handlers.",
    )
    parser.add_argument("--version", action="version", version=f"remoteguard {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser("scan", help="Scan a Luau source file or directory.")
    scan.add_argument("path", type=Path)
    scan.add_argument("--format", choices=("text", "json", "sarif"), default="text")
    scan.add_argument("--output", type=Path, metavar="FILE", help="Write the report to this file.")
    scan.add_argument("--fail-on", choices=SEVERITIES, metavar="SEV")
    scan.add_argument("--baseline", type=Path, metavar="FILE", help="Hide previously recorded findings.")
    scan.add_argument("--write-baseline", type=Path, metavar="FILE", help="Record all current findings.")
    scan.add_argument("--sarif-root", type=Path, metavar="PATH", help="Base directory for SARIF paths.")
    scan.add_argument("--no-color", action="store_true", help="Disable color in text output.")
    scan.add_argument("--strict", action="store_true", help="Fail if any source input could not be fully checked.")
    scan.add_argument("--rojo-sourcemap", type=Path, metavar="FILE", help="Scan and report coverage from a Rojo sourcemap.")
    inspect = commands.add_parser("inspect", help="Look for planted scripts in a place, model or source file, or a directory.")
    inspect.add_argument("path", type=Path)
    inspect.add_argument("--format", choices=("text", "json"), default="text")
    commands.add_parser("rules", help="List available rules.")
    return parser


def _check_destinations(args: argparse.Namespace, target: Path, root: Path,
                        sourcemap: Path | None = None) -> tuple[Path | None, Path | None]:
    protected = {root / "remoteguard.toml"}
    if sourcemap is not None:
        protected.add(sourcemap)
    if target.is_file():
        protected.add(target)
    def is_source_output(path: Path) -> bool:
        return target.is_dir() and path.is_relative_to(target) and path.suffix.lower() in SOURCE_EXTENSIONS

    baseline_output = destination_entry(args.write_baseline) if args.write_baseline is not None else None
    if baseline_output is not None and (baseline_output in protected or is_source_output(baseline_output)):
        raise ValueError("baseline output would overwrite a scan input")
    report_output = destination_entry(args.output) if args.output is not None else None
    if report_output is not None:
        if args.baseline is not None:
            protected.add(destination_entry(args.baseline))
        if report_output in protected or report_output == baseline_output or is_source_output(report_output):
            raise ValueError("report output would overwrite a scan input or baseline")
    return baseline_output, report_output


def _scan(args: argparse.Namespace) -> int:
    target = Path(os.path.abspath(args.path))
    selected_target = target
    sarif_root = None
    if args.sarif_root is not None:
        sarif_root = args.sarif_root.resolve(strict=True)
        if not sarif_root.is_dir():
            raise ValueError("SARIF root must be a directory")
        if not target.is_relative_to(sarif_root):
            raise ValueError("scan target is outside the declared SARIF root")
        entry = sarif_root
        for part in target.relative_to(sarif_root).parts:
            entry /= part
            if is_link(entry.lstat()):
                raise ValueError(f"{entry}: expected a source path without links")
    elif is_link(target.lstat()):
        raise ValueError(f"{target}: expected a source path without links")
    target = target.resolve(strict=True)
    if sarif_root is not None and not target.is_relative_to(sarif_root):
        raise ValueError("scan target is outside the declared SARIF root")
    root = target if target.is_dir() else target.parent
    sourcemap = mapped = None
    if args.rojo_sourcemap is not None:
        if not target.is_dir():
            raise ValueError("a Rojo sourcemap requires a directory scan")
        sourcemap, mapped = load_sourcemap(root, args.rojo_sourcemap, selected_root=selected_target)
    baseline_output, report_output = _check_destinations(args, target, root, sourcemap)
    config = load_config(root)
    baseline = load_baseline(args.baseline) if args.baseline is not None else {}
    result = scan_path(target, config, mapped=mapped)
    if baseline:
        active = replace(result, findings=apply_baseline(result.findings, baseline))
    else:
        active = result

    if args.format == "json":
        report = render_json(active)
    elif args.format == "sarif":
        if sarif_root is None:
            report = render_sarif(active, root)
        else:
            report = render_sarif(active, sarif_root, source_root=root)
    else:
        color = args.output is None and not args.no_color and sys.stdout.isatty()
        report = render_text(active, color)

    for warning in result.warnings:
        print(f"warning: {terminal_text(warning)}", file=sys.stderr)
    if baseline_output is not None and not (args.strict and result.warnings):
        write_baseline(baseline_output, result.findings)
    if report_output is None:
        sys.stdout.write(report)
    else:
        replace_text(report_output, report)

    if args.strict and result.warnings:
        return 2

    threshold = SEVERITIES.index(args.fail_on or config.fail_on)
    return int(any(SEVERITIES.index(finding.severity) >= threshold for finding in active.findings))


def _inspect(args: argparse.Namespace) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")  # names in the file can hold any letter
    result = inspect_path(args.path)
    for path, reason in result.unread:
        print(f"warning: {terminal_text(f'{path}: {reason}')}", file=sys.stderr)
    sys.stdout.write(render_inspection_json(result) if args.format == "json" else render_inspection(result))
    if any(one.sign.level == "strong" for one in result.signs):
        return 1
    return 2 if result.unread else 0


def main(argv: list[str] | None = None) -> int:
    try:
        args = _parser().parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 2
    if args.command == "rules":
        for rule, (severity, title) in RULES.items():
            print(f"{rule} [{severity}] {title}")
        return 0
    try:
        return _inspect(args) if args.command == "inspect" else _scan(args)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"remoteguard: {terminal_text(str(exc))}", file=sys.stderr)
        return 2
