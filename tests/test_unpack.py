import random
from pathlib import Path

import pytest

from remoteguard.unpack import Damaged, lz4_block, zstd_frame

PACKED = Path(__file__).parent / "fixtures" / "zstd"


def content(name: str) -> bytes:
    if name == "code":
        return b"".join(b"local value%d = part.Size.X * %d -- step\n" % (k * 7919 % 1000, k * k) for k in range(4000))
    if name == "letters":
        return bytes(random.Random(5).choices(b"etaoin shrdlu", (30, 20, 15, 9, 8, 7, 6, 5, 4, 3, 2, 1, 1), k=9000))
    if name == "same":
        return b"x" * 200_000
    return b"hello"


@pytest.mark.parametrize("file", sorted(PACKED.glob("*.zst")), ids=lambda file: file.stem)
def test_reads_what_the_official_library_packed(file):
    expected = content(file.stem.split("-")[0])
    assert zstd_frame(file.read_bytes(), len(expected)) == expected


def test_the_packed_examples_are_there():
    assert len(list(PACKED.glob("*.zst"))) == 8


def test_reads_only_the_beginning():
    data = (PACKED / "code-19.zst").read_bytes()
    start = zstd_frame(data, len(content("code")), upto=10)
    assert 10 <= len(start) < len(content("code")) and content("code").startswith(start)


def test_never_goes_past_the_stated_size():
    data = (PACKED / "same-3.zst").read_bytes()
    with pytest.raises(Damaged):
        zstd_frame(data, 1000)


@pytest.mark.parametrize("name", ["code-3", "code-19", "letters-3", "hello-3"])
def test_damaged_zstandard_data_raises_only_damaged(name):
    data, size = (PACKED / f"{name}.zst").read_bytes(), len(content(name.split("-")[0]))
    chance = random.Random(name)
    for _ in range(60):
        broken = bytearray(data[:chance.randrange(len(data) + 1)])
        if broken:
            broken[chance.randrange(len(broken))] = chance.randrange(256)
        try:
            assert len(zstd_frame(bytes(broken), size)) == size
        except Damaged:
            pass


def test_lz4_copies_and_repeats():
    assert lz4_block(b"\x35abc\x03\x00\x10!", 13) == b"abcabcabcabc!"


@pytest.mark.parametrize("data", [b"\x35abc\x04\x00", b"\x35abc\x00\x00", b"\xf0", b"\x50abc", b"\x35abc\x03", b""])
def test_damaged_lz4_raises_damaged(data):
    with pytest.raises(Damaged):
        lz4_block(data, 12)
