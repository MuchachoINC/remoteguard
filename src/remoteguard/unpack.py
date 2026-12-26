"""LZ4 blocks and Zstandard frames, the two ways Roblox packs its binary files. Python has no LZ4 and Zstandard only
from 3.14 on, so both are read here. Every function stops at the size it is given."""
from __future__ import annotations

ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"


class Damaged(ValueError):
    """The packed data doesn't follow its format."""


def lz4_block(data: bytes, size: int, upto: int | None = None) -> bytes:
    """The content of one block, or only its beginning: at least `upto` bytes."""
    out, i, n = bytearray(), 0, len(data)
    while i < n and (upto is None or len(out) < upto):
        token = data[i]
        i += 1
        length = token >> 4
        if length == 15:
            more = 255
            while more == 255:
                if i >= n:
                    raise Damaged("LZ4 data ends early")
                more = data[i]
                i += 1
                length += more
        if i + length > n:
            raise Damaged("LZ4 data ends early")
        out += data[i:i + length]
        i += length
        if len(out) > size:
            raise Damaged("LZ4 data is longer than it says")
        if i == n:
            break
        if i + 2 > n:
            raise Damaged("LZ4 data ends early")
        offset = data[i] | data[i + 1] << 8
        i += 2
        length = (token & 15) + 4
        if length == 19:
            more = 255
            while more == 255:
                if i >= n:
                    raise Damaged("LZ4 data ends early")
                more = data[i]
                i += 1
                length += more
        _copy(out, offset, length, size)
    if len(out) != size and (upto is None or len(out) < upto):
        raise Damaged("LZ4 data is shorter than it says")
    return bytes(out)


def _copy(out: bytearray, offset: int, length: int, size: int) -> None:
    start = len(out) - offset
    if not offset or start < 0 or len(out) + length > size:
        raise Damaged("a copy points outside the data")
    if offset >= length:
        out += out[start:start + length]
    else:
        out += (bytes(out[start:]) * (length // offset + 1))[:length]


def zstd_frame(data: bytes, size: int, upto: int | None = None) -> bytes:
    """The content of one frame, or only its beginning: at least `upto` bytes."""
    try:
        return _Frame(data, size).read(upto)
    except IndexError:
        raise Damaged("Zstandard data ends early") from None


# (extra bits, first value) for each code, RFC 8878 section 3.1.1.3.2.1.1
def _codes(first: int, bits: list[int], start: int) -> list[tuple[int, int]]:
    found = [(0, start + k) for k in range(first)]
    value = start + first
    for extra in bits:
        found.append((extra, value))
        value += 1 << extra
    return found


_LITERALS = _codes(16, [1, 1, 1, 1, 2, 2, 3, 3, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16], 0)
_MATCHES = _codes(32, [1, 1, 1, 1, 2, 2, 3, 3, 4, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16], 3)
_OFFSETS = [(k, 1 << k) for k in range(32)]
_USUAL = (
    (6, [4, 3, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 2, 1, 1, 1, 2, 2, 2, 2, 2, 2, 2, 2, 2, 3, 2, 1, 1, 1, 1, 1, -1, -1, -1, -1]),
    (5, [1, 1, 1, 1, 1, 1, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, -1, -1, -1, -1, -1]),
    (6, [1, 4, 3, 2, 2, 2, 2, 2, 2, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1, 1,
         1, 1, 1, 1, 1, 1, 1, -1, -1, -1, -1, -1, -1, -1]),
)
Table = list[tuple[int, int, int]]  # (symbol, bits to read, first next state) for each state


class _Back:
    """Bits of data[start:end], read from the end. Zeros follow after the beginning."""

    def __init__(self, data: bytes, start: int, end: int) -> None:
        if start >= end or not data[end - 1]:
            raise Damaged("a bit stream has no end mark")
        self.data = data[start:end]
        self.left = (end - start - 1) * 8 + data[end - 1].bit_length() - 1

    def read(self, count: int) -> int:
        left = self.left = self.left - count
        if left >= 0:
            first = left >> 3
            return (int.from_bytes(self.data[first:first + 8], "little") >> (left & 7)) & ((1 << count) - 1)
        if left <= -count:
            return 0
        return (int.from_bytes(self.data[:8], "little") & ((1 << (left + count)) - 1)) << -left


def _table(accuracy: int, shares: list[int]) -> Table:
    size = 1 << accuracy
    symbols, high = [0] * size, size - 1
    for symbol, share in enumerate(shares):
        if share == -1:
            symbols[high] = symbol
            high -= 1
    place, step = 0, (size >> 1) + (size >> 3) + 3
    for symbol, share in enumerate(shares):
        for _ in range(share):
            symbols[place] = symbol
            place = (place + step) & (size - 1)
            while place > high:
                place = (place + step) & (size - 1)
    following = [abs(share) for share in shares]
    found = []
    for symbol in symbols:
        state = following[symbol]
        following[symbol] += 1
        bits = accuracy - state.bit_length() + 1
        found.append((symbol, bits, (state << bits) - size))
    return found


def _read_table(data: bytes, at: int, most_accuracy: int, most_symbols: int) -> tuple[Table, int]:
    bits = int.from_bytes(data[at:at + 512], "little")
    accuracy, used = (bits & 15) + 5, 4
    if accuracy > most_accuracy:
        raise Damaged("a table is too large")
    left, shares = 1 << accuracy, []
    while left > 0:
        width = (left + 1).bit_length()
        value = (bits >> used) & ((1 << width) - 1)
        low = (1 << (width - 1)) - 1
        limit = (1 << width) - 2 - left
        if value & low < limit:
            value &= low
            used += width - 1
        else:
            if value > low:
                value -= limit
            used += width
        shares.append(value - 1)
        left -= abs(value - 1)
        if value == 1:
            more = 3
            while more == 3:
                more = (bits >> used) & 3
                used += 2
                shares += [0] * more
                if len(shares) > most_symbols:
                    raise Damaged("a table has too many symbols")
        if len(shares) > most_symbols:
            raise Damaged("a table has too many symbols")
    if left < 0:
        raise Damaged("a table doesn't add up")
    return _table(accuracy, shares), at + (used + 7) // 8


class _Frame:
    def __init__(self, data: bytes, size: int) -> None:
        self.data, self.size, self.out = data, size, bytearray()
        self.offsets = [1, 4, 8]
        self.huffman: tuple[int, list[tuple[int, int]]] | None = None
        self.tables: list[Table | None] = [None, None, None]

    def read(self, upto: int | None) -> bytes:
        data = self.data
        if data[:4] != ZSTD_MAGIC:
            raise Damaged("not Zstandard data")
        head = data[4]
        single = head >> 5 & 1
        i = 5 + (not single) + (0, 1, 2, 4)[head & 3] + ((single, 2, 4, 8)[head >> 6])
        last = 0
        while not last and (upto is None or len(self.out) < upto):
            if i + 3 > len(data):
                raise Damaged("Zstandard data ends early")
            header = int.from_bytes(data[i:i + 3], "little")
            i += 3
            last, kind, length = header & 1, header >> 1 & 3, header >> 3
            end = i + (1 if kind == 1 else length)
            if length > 1 << 17:
                raise Damaged("a Zstandard block is too large")
            if end > len(data) or kind == 3 or (kind != 2 and len(self.out) + length > self.size):
                raise Damaged("a Zstandard block is wrong")
            if kind == 0:
                self.out += data[i:end]
            elif kind == 1:
                self.out += data[i:end] * length
            else:
                self._block(i, end)
            i = end
        if len(self.out) > self.size or (last and len(self.out) != self.size):
            raise Damaged("Zstandard data has another size than it says")
        return bytes(self.out)

    def _block(self, i: int, end: int) -> None:
        literals, i = self._read_literals(i, end)
        data = self.data
        count = data[i]
        i += 1
        if count >= 128:
            if count == 255:
                count = data[i] + (data[i + 1] << 8) + 0x7F00
                i += 2
            else:
                count = (count - 128 << 8) + data[i]
                i += 1
        if not count:
            if len(self.out) + len(literals) > self.size:
                raise Damaged("Zstandard data is longer than it says")
            self.out += literals
            return
        modes = data[i]
        i += 1
        for k, (accuracy, symbols) in enumerate(((9, 36), (8, 32), (9, 53))):
            mode = modes >> (6 - 2 * k) & 3
            if mode == 0:
                self.tables[k] = _table(*_USUAL[k])
            elif mode == 1:
                if data[i] >= symbols:
                    raise Damaged("a table has an unknown symbol")
                self.tables[k] = [(data[i], 0, 0)]
                i += 1
            elif mode == 2:
                self.tables[k], i = _read_table(data, i, accuracy, symbols)
            elif self.tables[k] is None:
                raise Damaged("a table is used before it is given")
        self._sequences(count, literals, _Back(data, i, end))

    def _sequences(self, count: int, literals: bytes, bits: _Back) -> None:
        by_literal, by_offset, by_match = self.tables
        read, out, offsets, size, used = bits.read, self.out, self.offsets, self.size, 0
        a, b, c = (read(len(table).bit_length() - 1) for table in (by_literal, by_offset, by_match))
        for left in range(count - 1, -1, -1):
            literal, bits_a, next_a = by_literal[a]
            offset, bits_b, next_b = by_offset[b]
            match, bits_c, next_c = by_match[c]
            value = (1 << offset) + (read(offset) if offset else 0)
            extra, length = _MATCHES[match]
            if extra:
                length += read(extra)
            extra, before = _LITERALS[literal]
            if extra:
                before += read(extra)
            if value > 3:
                offsets[:] = value - 3, offsets[0], offsets[1]
            else:
                which = value - 1 + (before == 0)
                if which == 3:
                    offsets[:] = offsets[0] - 1, offsets[0], offsets[1]
                elif which:
                    offsets.insert(0, offsets.pop(which))
            if left:
                a = next_a + (read(bits_a) if bits_a else 0)
                c = next_c + (read(bits_c) if bits_c else 0)
                b = next_b + (read(bits_b) if bits_b else 0)
            if bits.left < 0 or used + before > len(literals) or len(out) + before > size:
                raise Damaged("a Zstandard block is wrong")
            out += literals[used:used + before]
            used += before
            _copy(out, offsets[0], length, size)
        if bits.left or len(out) + len(literals) - used > size:
            raise Damaged("a Zstandard block is wrong")
        out += literals[used:]

    def _read_literals(self, i: int, end: int) -> tuple[bytes, int]:
        data = self.data
        kind, form = data[i] & 3, data[i] >> 2 & 3
        if kind < 2:
            head = 1 if form in (0, 2) else 2 if form == 1 else 3
            size = int.from_bytes(data[i:i + head], "little") >> (3 if head == 1 else 4)
            i += head
            stop = i + (1 if kind else size)
            if stop > end or size > 1 << 17:
                raise Damaged("a Zstandard block is wrong")
            return (data[i:stop] * size if kind else data[i:stop]), stop
        head, width = ((3, 10), (3, 10), (4, 14), (5, 18))[form]
        value = int.from_bytes(data[i:i + head], "little") >> 4
        size, packed = value & ((1 << width) - 1), value >> width
        i += head
        stop = i + packed
        if stop > end or size > 1 << 17:
            raise Damaged("a Zstandard block is wrong")
        if kind == 2:
            i = self._read_huffman(i, stop)
        if self.huffman is None:
            raise Damaged("a table is used before it is given")
        if not form:
            return self._huffman(i, stop, size), stop
        starts = [i + 6]
        for k in range(3):
            starts.append(starts[-1] + int.from_bytes(data[i + 2 * k:i + 2 * k + 2], "little"))
        part = (size + 3) // 4
        if starts[3] >= stop or size < 3 * part:
            raise Damaged("a Zstandard block is wrong")
        return b"".join(self._huffman(start, until, part if k < 3 else size - 3 * part)
                        for k, (start, until) in enumerate(zip(starts, [*starts[1:], stop]))), stop

    def _read_huffman(self, i: int, end: int) -> int:
        data, head = self.data, self.data[i]
        i += 1
        if head >= 128:
            count = head - 127
            stop = i + (count + 1) // 2
            weights = [data[i + k // 2] >> (0 if k & 1 else 4) & 15 for k in range(count)]
        else:
            stop = i + head
            if stop > end:
                raise Damaged("a Zstandard block is wrong")
            table, start = _read_table(data, i, 6, 256)
            bits, weights = _Back(data, start, stop), []
            width = len(table).bit_length() - 1
            states = [bits.read(width), bits.read(width)]
            turn = 0
            while True:  # two states take turns until the bits run out
                symbol, count, following = table[states[turn]]
                weights.append(symbol)
                if bits.left < count:
                    weights.append(table[states[1 - turn]][0])
                    break
                states[turn] = following + bits.read(count)
                turn = 1 - turn
                if len(weights) > 254:
                    raise Damaged("a table has too many symbols")
        if stop > end:
            raise Damaged("a Zstandard block is wrong")
        total = sum(1 << weight - 1 for weight in weights if weight)
        width = total.bit_length()
        rest = (1 << width) - total
        if not total or width > 11 or rest & (rest - 1):
            raise Damaged("a table doesn't add up")
        weights.append(rest.bit_length())
        table = []
        for weight in range(1, width + 1):
            for symbol, own in enumerate(weights):
                if own == weight:
                    table += [(symbol, width + 1 - weight)] * (1 << weight - 1)
        if len(table) != 1 << width:
            raise Damaged("a table doesn't add up")
        self.huffman = width, table
        return stop

    def _huffman(self, start: int, end: int, size: int) -> bytes:
        width, table = self.huffman
        bits = _Back(self.data, start, end)
        data, left, out = bytes(8) + bits.data, bits.left + 64, bytearray(size)  # zeros before the beginning
        mask, stock, have = (1 << width) - 1, 0, 0
        for k in range(size):
            if have < width:  # take the next 48 bits or so at once
                take = min(48, left)
                left -= take
                first = left >> 3
                stock = (stock & ((1 << have) - 1)) << take | (
                    int.from_bytes(data[first:first + 8], "little") >> (left & 7)) & ((1 << take) - 1)
                have += take
                if have < width:
                    raise Damaged("a Zstandard block is wrong")
            symbol, used = table[stock >> (have - width) & mask]
            out[k] = symbol
            have -= used
        if left + have != 64:
            raise Damaged("a Zstandard block is wrong")
        return bytes(out)
