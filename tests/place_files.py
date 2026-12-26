"""Builds small Roblox files for the tests. Every script in them is made up."""
from __future__ import annotations

import struct
from xml.sax.saxutils import escape

Item = tuple[str, str, dict, list]  # class, name, properties, children


def item(kind: str, name: str, *children: Item, **properties: object) -> Item:
    return kind, name, properties, list(children)


def _text(value: str) -> bytes:
    data = value.encode()
    return struct.pack("<I", len(data)) + data


def _references(values: list[int]) -> bytes:
    before, packed = 0, []
    for value in values:
        step, before = value - before, value
        packed.append(struct.pack(">I", (step << 1 ^ step >> 31) & 0xFFFFFFFF))
    return b"".join(bytes(one[k] for one in packed) for k in range(4))


def lz4_literals(data: bytes) -> bytes:
    if len(data) < 15:
        return bytes([len(data) << 4]) + data
    rest = len(data) - 15
    return b"\xf0" + b"\xff" * (rest // 255) + bytes([rest % 255]) + data


def chunk(name: bytes, data: bytes, pack=None) -> bytes:
    packed = pack(data) if pack else data
    return struct.pack("<4sIII", name, len(packed) if pack else 0, len(data), 0) + packed


def binary(*roots: Item, pack=None) -> bytes:
    rows: list[tuple[int, int, Item]] = []

    def walk(one: Item, parent: int) -> None:
        number = len(rows)
        rows.append((number, parent, one))
        for child in one[3]:
            walk(child, number)

    for root in roots:
        walk(root, -1)
    kinds = sorted({row[2][0] for row in rows})
    out = [b"<roblox!\x89\xff\x0d\x0a\x1a\x0a\0\0" + struct.pack("<II8x", len(kinds), len(rows))]
    for number, kind in enumerate(kinds):
        own = [row for row in rows if row[2][0] == kind]
        out.append(chunk(b"INST", struct.pack("<I", number) + _text(kind) + b"\0" + struct.pack("<I", len(own))
                         + _references([row[0] for row in own]), pack))
    for number, kind in enumerate(kinds):
        own = [row[2] for row in rows if row[2][0] == kind]
        head = struct.pack("<I", number)
        out.append(chunk(b"PROP", head + _text("Name") + b"\x01" + b"".join(_text(one[1]) for one in own), pack))
        for name in sorted({key for one in own for key in one[2]}):
            values = [one[2].get(name, "") for one in own]
            if isinstance(values[0], bool):
                data = b"\x02" + bytes(values)
            else:
                data = b"\x01" + b"".join(_text(value) for value in values)
            out.append(chunk(b"PROP", head + _text(name) + data, pack))
    out.append(chunk(b"PRNT", b"\0" + struct.pack("<I", len(rows)) + _references([row[0] for row in rows])
                     + _references([row[1] for row in rows]), pack))
    return b"".join([*out, chunk(b"END\0", b"</roblox>")])


def xml(*roots: Item) -> bytes:
    def one(row: Item) -> str:
        kind, name, properties, children = row
        inside = f'<string name="Name">{escape(name)}</string>'
        for key, value in properties.items():
            if isinstance(value, bool):
                inside += f'<bool name="{key}">{str(value).lower()}</bool>'
            else:
                inside += f'<ProtectedString name="{key}">{escape(value)}</ProtectedString>'
        return (f'<Item class="{kind}" referent="R"><Properties>{inside}</Properties>'
                + "".join(one(child) for child in children) + "</Item>")

    return ('<roblox version="4">' + "".join(one(root) for root in roots) + "</roblox>").encode()
