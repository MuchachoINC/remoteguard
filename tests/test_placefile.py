import struct

import pytest
from place_files import _references, _text, binary, chunk, item, lz4_literals, xml

from remoteguard import placefile
from remoteguard.placefile import Unreadable, read_scripts

PLACE = (
    item("Workspace", "Workspace",
         item("Model", "Car",
              item("Script", "Drive", Source="print('go')\n", Disabled=True),
              item("Part", "Wheel"))),
    item("ServerScriptService", "ServerScriptService",
         item("ModuleScript", "Data", Source="return { 1 }"),
         item("Script", "Main", Source="local é = 1", Disabled=False)),
)


@pytest.mark.parametrize("data", [binary(*PLACE), binary(*PLACE, pack=lz4_literals), xml(*PLACE),
                                  b'<?xml version="1.0"?>\n' + xml(*PLACE)], ids=["raw", "lz4", "xml", "xml header"])
def test_lists_every_script_with_its_place_and_source(data):
    found = sorted((one.path, one.kind, one.parent_kind, one.source, one.disabled) for one in read_scripts(data))
    assert found == [
        ("ServerScriptService/Data", "ModuleScript", "ServerScriptService", "return { 1 }", False),
        ("ServerScriptService/Main", "Script", "ServerScriptService", "local é = 1", False),
        ("Workspace/Car/Drive", "Script", "Model", "print('go')\n", True),
    ]


def test_a_file_without_scripts_has_none():
    assert read_scripts(binary(item("Part", "Wheel"))) == []


def test_a_script_at_the_top_has_no_parent():
    [one] = read_scripts(xml(item("LocalScript", "Gui", Source="x()")))
    assert (one.path, one.parent_kind) == ("Gui", "")


@pytest.mark.parametrize("data, reason", [
    (b"", "empty"),
    (b"version https://git-lfs.github.com/spec/v1\noid sha256:1", "Git LFS"),
    (b"hello", "not a Roblox"),
    (binary(*PLACE)[:-40], "ends early"),
    (binary(*PLACE)[:200], "ends early"),
    (xml(*PLACE)[:-20], "XML"),
    (b'<!DOCTYPE a [<!ENTITY b "c">]>' + xml(*PLACE), "DOCTYPE"),
])
def test_says_why_a_file_could_not_be_read(data, reason):
    with pytest.raises(Unreadable, match=reason):
        read_scripts(data)


def test_a_source_of_an_unknown_kind_is_not_passed_over():
    data = binary(item("Script", "A", Source="x()")).replace(b"Source\x01", b"Source\x1c")
    [one] = read_scripts(data)
    assert "unknown way" in one.problem


def test_a_chunk_that_claims_a_huge_size_is_refused(monkeypatch):
    monkeypatch.setattr(placefile, "MAX_UNPACKED", 1000)
    data = binary() [:32] + chunk(b"INST", b"\0" * 2000)
    with pytest.raises(Unreadable, match="too large"):
        read_scripts(data)


def test_parents_that_form_a_ring_end():
    data = bytearray(binary(item("Folder", "A", item("Script", "B", Source="x()"))))
    at = data.index(b"PRNT") + 16 + 5 + 8
    data[at:at + 8] = bytes([0, 0, 0, 0, 0, 0, 2, 1])  # A's parent becomes B
    [one] = read_scripts(bytes(data))
    assert one.source == "x()"


def test_every_cut_or_changed_file_is_read_or_refused():
    whole = binary(*PLACE)
    for k in range(32, len(whole)):
        for data in (whole[:k], whole[:k] + b"\xff" + whole[k + 1:]):
            try:
                read_scripts(data)
            except Unreadable:
                pass


def test_counts_in_the_file_are_not_trusted():
    data = binary()[:32] + chunk(b"INST", struct.pack("<I", 0) + b"\x06\0\0\0Script\0" + struct.pack("<I", 1 << 31))
    with pytest.raises(Unreadable):
        read_scripts(data)


def _kinds(*parts):
    classes = sum(part.startswith(b"INST") for part in parts)
    objects = sum(part.count(b"\0Script\0") for part in parts)
    return binary()[:16] + struct.pack("<II8x", classes, objects or 1) + b"".join(parts) + chunk(b"END\0", b"</roblox>")


def _inst(number, kind, numbers):
    return chunk(b"INST", struct.pack("<I", number) + _text(kind) + b"\0" + struct.pack("<I", len(numbers))
                 + _references(numbers))


def _source(number, *sources, more=b""):
    return chunk(b"PROP", struct.pack("<I", number) + _text("Source") + b"\x01" + b"".join(map(_text, sources)) + more)


@pytest.mark.parametrize("data", [
    _kinds(_inst(0, "Script", [0]), _inst(1, "Folder", [0]), _source(0, "x()")),
    _kinds(_inst(0, "Script", [0, 0]), _source(0, "x()", "y()")),
    _kinds(_source(0, "x()"), _inst(0, "Script", [0])),
    _kinds(_inst(0, "Script", [0]), _inst(0, "Folder", [1]), _source(0, "x()")),
    _kinds(_inst(0, "Script", [0]), _source(0, "x()"), _source(0, "print()")),
    _kinds(_inst(0, "Script", [0]), _source(0, "x()", more=b"hidden")),
    _kinds(_inst(0, "Script", [0]), _source(0, "x()")) + b"more",
], ids=["same number", "same number twice", "source first", "same class", "two sources", "more text",
        "more after the end"])
def test_a_file_that_could_hide_a_script_is_refused(data):
    with pytest.raises(Unreadable):
        read_scripts(data)


@pytest.mark.parametrize("inside", [
    '<SharedString name="Source">bWQ1</SharedString>',
    '<BinaryString name="Source">cHJpbnQoKQ==</BinaryString>',
    '<ProtectedString name="Source">x()</ProtectedString><ProtectedString name="Source">print()</ProtectedString>',
    '<SharedString name="Source">bWQ1</SharedString><ProtectedString name="Source">print()</ProtectedString>',
    "",
])
def test_an_xml_script_without_one_clear_source_has_a_problem_and_the_others_are_read(inside):
    data = (f'<roblox><Item class="Script"><Properties>{inside}</Properties></Item>'
            '<Item class="Script"><Properties><string name="Source">x()</string></Properties></Item></roblox>')
    first, second = read_scripts(data.encode())
    assert "Source" in first.problem and (second.source, second.problem) == ("x()", "")


def test_a_binary_script_without_source_has_a_problem():
    [one] = read_scripts(_kinds(_inst(0, "Script", [0])))
    assert "Source" in one.problem


def test_an_xml_source_with_parts_inside_is_refused():
    with pytest.raises(Unreadable):
        read_scripts(b'<roblox><Item class="Script"><Properties><ProtectedString name="Source">x()<b/>'
                     b'</ProtectedString></Properties></Item></roblox>')


@pytest.mark.parametrize("tag", ["item", "r:Item", "Folder"])
def test_an_unknown_xml_part_is_refused(tag):
    with pytest.raises(Unreadable, match="unknown part"):
        read_scripts(f'<roblox><{tag} class="Script"></{tag}></roblox>'.encode())


@pytest.mark.parametrize("encoding", ["foo", "hex", "shift_jis", "idna"])
def test_an_unknown_xml_encoding_is_refused(encoding):
    with pytest.raises(Unreadable):
        read_scripts(f'<?xml version="1.0" encoding="{encoding}"?><roblox></roblox>'.encode())


def test_an_xml_source_may_be_cdata():
    [one] = read_scripts(b'<roblox><Item class="Script"><Properties><ProtectedString name="Source">'
                         b'<![CDATA[if a < b then end]]></ProtectedString></Properties></Item></roblox>')
    assert one.source == "if a < b then end"


def test_very_long_names_are_cut_in_paths():
    [one] = read_scripts(xml(item("Folder", "a" * 100_000, item("Script", "B", Source="x()"))))
    assert len(one.path) < 1500 and one.path.endswith("/B")


def test_too_many_objects_are_refused(monkeypatch):
    monkeypatch.setattr(placefile, "MAX_OBJECTS", 3)
    for data in (binary(*PLACE), xml(*PLACE)):
        with pytest.raises(Unreadable, match="too many"):
            read_scripts(data)


def test_a_file_with_its_middle_cut_out_is_refused():
    data = binary(item("Script", "Run", Source="require(1+2)"))
    with pytest.raises(Unreadable, match="says it holds"):
        read_scripts(data[:32] + data[-25:])
