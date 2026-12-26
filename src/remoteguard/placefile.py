"""Lists the scripts inside a Roblox place or model file (.rbxl, .rbxm, .rbxlx, .rbxmx). Nothing in it is run."""
from __future__ import annotations

import struct
from dataclasses import dataclass, field
from xml.parsers import expat

from remoteguard.unpack import ZSTD_MAGIC, Damaged, lz4_block, zstd_frame

PLACE_EXTENSIONS = (".rbxl", ".rbxm", ".rbxlx", ".rbxmx")
SCRIPT_KINDS = frozenset({"Script", "LocalScript", "ModuleScript"})
MAX_UNPACKED = 512 * 1024 * 1024
MAX_OBJECTS = 3_000_000
_MAX_PATH = 1000
_MAX_NAME = 200


class Unreadable(ValueError):
    """The file could not be read completely."""


@dataclass(frozen=True)
class PlacedScript:
    path: str  # names of the parents and the script, joined with "/"
    kind: str
    parent_kind: str  # "" at the top of the file
    source: str
    disabled: bool = False
    problem: str = ""  # why its source could not be read


@dataclass(slots=True)
class _Object:
    kind: str
    parent: _Object | None = None
    name: str = ""
    source: str | None = None
    disabled: bool = False
    problem: str = ""


def _is_script(kind: str) -> bool:
    return kind in SCRIPT_KINDS or kind.endswith("Script")  # CoreScript and other rare ones


def read_scripts(data: bytes) -> list[PlacedScript]:
    if not data:
        raise Unreadable("the file is empty")
    if data.startswith(b"version https://git-lfs"):
        raise Unreadable("this is only a Git LFS pointer, not the file itself")
    if data.startswith(b"<roblox!"):
        try:
            objects = _read_binary(data)
        except (Damaged, struct.error, IndexError) as exc:
            raise Unreadable(f"damaged Roblox file: {exc}") from None
    elif data.removeprefix(b"\xef\xbb\xbf").lstrip().startswith((b"<roblox", b"<?xml", b"<!DOCTYPE")):
        objects = _read_xml(data)
    else:
        raise Unreadable("not a Roblox place or model file")
    return [_placed(one) for one in objects
            if one.kind in SCRIPT_KINDS or (_is_script(one.kind) and (one.source is not None or one.problem))]


def _placed(script: _Object) -> PlacedScript:
    names, length, one = [script.name[:_MAX_NAME]], 0, script.parent
    while one is not None:
        length += min(len(one.name), _MAX_NAME) + 1
        if length > _MAX_PATH:  # also ends parents that form a ring
            names.append("...")
            break
        names.append(one.name[:_MAX_NAME])
        one = one.parent
    return PlacedScript("/".join(reversed(names)), script.kind, script.parent.kind if script.parent else "",
                        script.source or "", script.disabled,
                        script.problem or ("it has no Source" if script.source is None else ""))


# Binary files: https://dom.rojo.space/binary

def _read_binary(data: bytes) -> list[_Object]:
    objects: dict[int, _Object] = {}
    kinds: dict[int, tuple[str, list[_Object]]] = {}
    at, room, ended = 32, MAX_UNPACKED, False
    while not ended:
        if at + 16 > len(data):
            raise Damaged("it ends early")
        name, packed, size = struct.unpack_from("<4sII", data, at)
        start, at = at + 16, at + 16 + (packed or size)
        if at > len(data):
            raise Damaged("it ends early")
        ended = name == b"END\0"
        if name not in (b"INST", b"PROP", b"PRNT"):
            continue
        if size > room:
            raise Unreadable("the file is too large once unpacked")
        block = data[start:at]

        def unpack(upto: int | None = None) -> _Reader:
            if not packed:
                return _Reader(block)
            if block.startswith(ZSTD_MAGIC):
                return _Reader(zstd_frame(block, size, upto))
            return _Reader(lz4_block(block, size, upto))

        if name == b"PROP":
            try:
                start_of_it = unpack(256)
                room -= min(size, len(start_of_it.data))
                wanted = _wanted(start_of_it, kinds)
            except (struct.error, IndexError):
                wanted = True  # a very long name: read it all
            if not wanted:
                continue
        room -= size
        reader = unpack()
        if name == b"INST":
            number, kind = reader.number(), reader.text()
            reader.take(1)
            count = reader.count(4)
            if len(objects) + count > MAX_OBJECTS:
                raise Unreadable("the file holds too many objects")
            own = [_Object(kind) for _ in range(count)]
            before = len(objects)
            objects.update(zip(reader.references(count), own))
            if number in kinds or len(objects) != before + count:
                raise Damaged("two objects have the same number")
            kinds[number] = kind, own
        elif name == b"PROP":
            _property(reader, kinds)
        else:
            reader.take(1)
            count = reader.count(8)
            children, parents = reader.references(count), reader.references(count)
            for child, parent in zip(children, parents):
                if child in objects:
                    objects[child].parent = objects.get(parent)
    if at != len(data):
        raise Damaged("something follows its end")
    said = struct.unpack_from("<II", data, 16)
    if said != (len(kinds), len(objects)):
        raise Damaged(f"it says it holds {said[1]} objects of {said[0]} classes, "
                      f"but holds {len(objects)} of {len(kinds)}")
    return list(objects.values())


def _wanted(reader: _Reader, kinds: dict[int, tuple[str, list[_Object]]]) -> bool:
    kind, _ = _kind(reader, kinds)
    name = reader.text()
    return name == "Name" or (_is_script(kind) and name in ("Source", "Disabled"))


def _kind(reader: _Reader, kinds: dict[int, tuple[str, list[_Object]]]) -> tuple[str, list[_Object]]:
    number = reader.number()
    if number not in kinds:
        raise Damaged("a property belongs to an unknown class")
    return kinds[number]


def _property(reader: _Reader, kinds: dict[int, tuple[str, list[_Object]]]) -> None:
    kind, own = _kind(reader, kinds)
    name, form = reader.text(), reader.take(1)[0]
    if name == "Disabled" and form == 2:
        for one, value in zip(own, reader.take(len(own))):
            one.disabled = bool(value)
    elif name in ("Name", "Source") and form == 1:
        if name == "Source" and any(one.source is not None for one in own):
            raise Damaged("a script has two Sources")
        for one in own:
            setattr(one, name.lower(), reader.text())
        if reader.at != len(reader.data):
            raise Damaged("a property is longer than it should be")
    elif name == "Source" and _is_script(kind):
        for one in own:
            one.problem = f"its Source is stored in an unknown way ({form})"


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.data, self.at = data, 0

    def take(self, count: int) -> bytes:
        found = self.data[self.at:self.at + count]
        if len(found) != count:
            raise IndexError("a part ends early")
        self.at += count
        return found

    def number(self) -> int:
        return struct.unpack("<I", self.take(4))[0]

    def text(self) -> str:
        return self.take(self.number()).decode("utf-8", "replace")

    def count(self, width: int) -> int:
        """How many things follow, each at least `width` bytes long."""
        count = self.number()
        if count * width > len(self.data) - self.at:
            raise IndexError("a part ends early")
        return count

    def references(self, count: int) -> list[int]:
        data, value, found = self.take(count * 4), 0, []
        for a, b, c, d in zip(*(data[k * count:(k + 1) * count] for k in range(4))):
            step = a << 24 | b << 16 | c << 8 | d
            value = (value + (step >> 1 ^ -(step & 1)) + 0x80000000 & 0xFFFFFFFF) - 0x80000000
            found.append(value)
        return found


_INSIDE = {"": {"roblox"}, "roblox": {"Item", "Meta", "External", "SharedStrings"}, "Item": {"Item", "Properties"}}


@dataclass
class _Xml:
    objects: list[_Object] = field(default_factory=list)
    open: list[_Object] = field(default_factory=list)
    tags: list[str] = field(default_factory=lambda: [""])
    reading: str = ""
    text: list[str] = field(default_factory=list)

    def start(self, tag: str, attributes: dict[str, str]) -> None:
        parent = self.tags[-1]
        if tag not in _INSIDE.get(parent, {tag}):
            raise Unreadable(f"the XML has an unknown part <{tag[:_MAX_NAME]}>")
        if self.reading:
            raise Unreadable(f"a {self.reading} in the XML has other parts inside it")
        self.tags.append(tag)
        if tag == "Item" and parent in _INSIDE:
            if len(self.objects) >= MAX_OBJECTS:
                raise Unreadable("the file holds too many objects")
            one = _Object(attributes.get("class", ""), self.open[-1] if self.open else None)
            self.objects.append(one)
            self.open.append(one)
        name = attributes.get("name", "")
        if parent == "Properties" and self.open and name in ("Name", "Source", "Disabled"):
            if name == "Source":
                if not _is_script(self.open[-1].kind):
                    return
                if tag not in ("ProtectedString", "string"):
                    self.open[-1].problem = f"its Source is stored in an unknown way ({tag[:_MAX_NAME]})"
                    return
                if self.open[-1].source is not None:
                    self.open[-1].problem = "it has two Sources"
                    return
            self.reading, self.text = name, []

    def end(self, tag: str) -> None:
        self.tags.pop()
        if self.reading:
            value = "".join(self.text)
            if self.reading == "Disabled":
                self.open[-1].disabled = value.strip() == "true"
            else:
                setattr(self.open[-1], self.reading.lower(), value)
            self.reading = ""
        elif tag == "Item" and self.tags[-1] in _INSIDE:
            self.open.pop()

    def data(self, text: str) -> None:
        if self.reading:
            self.text.append(text)


def _read_xml(data: bytes) -> list[_Object]:
    def refuse(*_: object) -> None:
        raise Unreadable("the XML has a DOCTYPE, which Roblox never writes")

    found, parser = _Xml(), expat.ParserCreate()
    parser.buffer_text = True
    parser.StartDoctypeDeclHandler = refuse
    parser.StartElementHandler = found.start
    parser.EndElementHandler = found.end
    parser.CharacterDataHandler = found.data
    try:
        parser.Parse(data, True)
    except Unreadable:
        raise
    except (expat.ExpatError, ValueError, LookupError) as exc:  # the last two: an encoding Python doesn't read
        raise Unreadable(f"damaged XML: {exc}") from None
    return found.objects
