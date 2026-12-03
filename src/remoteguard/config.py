from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from remoteguard.fileio import read_regular
from remoteguard.handlers import find_handlers
from remoteguard.rules import RULES, Finding
from remoteguard.tokenizer import Token, tokenize

try:
    import tomllib
except ImportError:  # Python 3.9 and 3.10
    tomllib = None


SEVERITIES = ("low", "medium", "high", "critical")
_CONFIG_NAME = "remoteguard.toml"
_CONFIG_BYTES = 65_536
_KEYS = frozenset({"ignore", "exclude", "fail_on"})

# Flat TOML assignments with single-line strings and arrays of those strings.
_STRING = re.compile(r'''"(?:[^\x00-\x08\x0a-\x1f\x7f"\\]|\\(?:[btnfr"\\]|u[0-9a-fA-F]{4}|U[0-9a-fA-F]{8}))*"|'[^\x00-\x08\x0a-\x1f\x7f']*' ''', re.VERBOSE)
_ESCAPE = re.compile(r'\\(u[0-9a-fA-F]{4}|U[0-9a-fA-F]{8}|.)')
_ESCAPES = {"b": "\b", "t": "\t", "n": "\n", "f": "\f", "r": "\r", '"': '"', "\\": "\\"}
_GAP = re.compile(r"(?:[ \t\n]+|#[^\n]*)*")
_ASSIGNMENT = re.compile(r"([A-Za-z0-9_-]+)[ \t]*=[ \t]*")
_END = re.compile(r"[ \t]*(?:#[^\n]*)?(?:\n|\Z)")

_DIRECTIVE = re.compile(
    r"--[ \t]*remoteguard:[ \t]*ignore(?:[ \t]+(RG[0-9]{3}(?:[ \t]*,[ \t]*RG[0-9]{3})*))?[ \t]*"
)


@dataclass
class Config:
    ignore: set[str] = field(default_factory=set)
    exclude: list[str] = field(default_factory=list)
    fail_on: str = "high"


def _decode_escape(match: re.Match[str]) -> str:
    escape = match[1]
    if len(escape) == 1:
        return _ESCAPES[escape]
    codepoint = int(escape[1:], 16)
    if 0xD800 <= codepoint <= 0xDFFF:
        raise ValueError("invalid Unicode escape")
    return chr(codepoint)


def _read_string(text: str, pos: int) -> tuple[str, int]:
    match = _STRING.match(text, pos)
    if match is None:
        raise ValueError("expected a quoted string")
    raw = match[0]
    value = raw[1:-1]
    if raw.startswith('"'):
        value = _ESCAPE.sub(_decode_escape, value)
    return value, match.end()


def _read_array(text: str, pos: int) -> tuple[list[str], int]:
    items = []
    pos = _GAP.match(text, pos + 1).end()
    while text[pos:pos + 1] != "]":
        value, pos = _read_string(text, pos)
        items.append(value)
        pos = _GAP.match(text, pos).end()
        if text[pos:pos + 1] == "]":
            break
        if text[pos:pos + 1] != ",":
            raise ValueError("expected a comma or closing bracket")
        pos = _GAP.match(text, pos + 1).end()
    return items, pos + 1


def _parse_subset(text: str) -> dict[str, str | list[str]]:
    text = text.replace("\r\n", "\n")
    values = {}
    pos = _GAP.match(text).end()
    while pos < len(text):
        assignment = _ASSIGNMENT.match(text, pos)
        if assignment is None:
            raise ValueError("expected a key and equals sign")
        key = assignment[1]
        if key in values:
            raise ValueError(f"duplicate key {key!r}")
        pos = assignment.end()
        if text[pos:pos + 1] == "[":
            values[key], pos = _read_array(text, pos)
        else:
            values[key], pos = _read_string(text, pos)
        end = _END.match(text, pos)
        if end is None:
            raise ValueError("expected the end of the assignment")
        pos = _GAP.match(text, end.end()).end()
    return values


def _strings(key: str, value: object) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ValueError(f"{key} must be an array of strings")
    return value


def load_config(root: Path) -> Config:
    path = root / _CONFIG_NAME
    try:
        try:
            data = read_regular(path, _CONFIG_BYTES)
        except FileNotFoundError:
            return Config()
        text = data.decode("utf-8")
        values = tomllib.loads(text) if tomllib is not None else _parse_subset(text)
        unknown = values.keys() - _KEYS
        if unknown:
            raise ValueError(f"unknown key {min(unknown)!r}")
        ignore = set(_strings("ignore", values.get("ignore", [])))
        unknown = ignore - RULES.keys()
        if unknown:
            raise ValueError(f"unknown rule {min(unknown)!r}")
        exclude = _strings("exclude", values.get("exclude", []))
        fail_on = values.get("fail_on", "high")
        if fail_on not in SEVERITIES:
            raise ValueError("fail_on must be low, medium, high, or critical")
        return Config(ignore, exclude, fail_on)
    except (ValueError, RecursionError) as exc:
        raise ValueError(f"{path}: {exc}") from exc


def inline_suppressions(tokens: list[Token]) -> dict[int, frozenset[str]]:
    """Return directives by line. An empty set suppresses all rules on that binding."""
    directives = {}
    for token in tokens:
        if token.kind != "comment":
            continue
        match = _DIRECTIVE.fullmatch(token.value)
        if match:
            ids = match[1]
            directives[token.line] = frozenset(rule.strip() for rule in ids.split(",")) if ids else frozenset()
    return directives


def is_suppressed(
    finding: Finding,
    source_lines: list[str],
    *,
    binding_line: int | None = None,
    directives: dict[int, frozenset[str]] | None = None,
) -> bool:
    if binding_line is None or directives is None:
        tokens = tokenize("\n".join(source_lines))
        if directives is None:
            directives = inline_suppressions(tokens)
        if binding_line is None:
            for handler in find_handlers(tokens, finding.path):
                if handler.remote != finding.remote:
                    continue
                if handler.line == finding.line or (
                    handler.body and handler.body[0].line <= finding.line <= handler.body[-1].line
                ):
                    binding_line = handler.line
                    break
    line = finding.line if binding_line is None else binding_line
    return any(
        not directives[number] or finding.rule in directives[number]
        for number in (line - 1, line)
        if number in directives
    )
