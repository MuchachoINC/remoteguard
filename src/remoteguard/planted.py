"""Signs that somebody planted a script, as in models and plugins with a backdoor. A sign is either "strong", for code
that hides what it does, or "look", for ordinary code that loads something from outside the file. No sign doesn't
prove that a script is safe."""
from __future__ import annotations

import re
from bisect import bisect_left
from dataclasses import dataclass, replace
from heapq import heappop, heappush

from remoteguard.tokenizer import Token, interpolated_parts, tokenize_with_warnings

_WORDS = ("require", "getfenv", "setfenv", "loadstring", "HttpService", "InsertService", "MarketplaceService",
          "LoadAsset", "GetAsync", "PostAsync", "HttpGet")
_WORD = re.compile(r"(?<![A-Za-z0-9_])(?:" + "|".join(_WORDS) + r")(?![A-Za-z0-9_])")
_BACKWARDS = {word[::-1]: word for word in _WORDS}
_BACKWARDS_WORD = re.compile(r"(?<![A-Za-z0-9_])(?:" + "|".join(_BACKWARDS) + r")(?![A-Za-z0-9_])")
_ESCAPE = re.compile(r"\\(?:z\s*|x([0-9a-fA-F]{2})|u\{([0-9a-fA-F]{1,8})\}|([0-9]{1,3})|(.))", re.DOTALL)
_PLAIN_ESCAPES = {"a": "\a", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}
_PLAIN_NAME = re.compile(r"""(["'])([A-Za-z_][A-Za-z0-9_]*)\1""")
_MODEL = re.compile(r"(?:rbxassetid://|[?&]id=)([0-9]+)")
_DOWNLOADS = frozenset({"GetAsync", "HttpGet", "HttpGetAsync", "PostAsync", "RequestAsync"})
_CALLS = ("require", "loadstring", "getfenv")
_LOADERS = frozenset({"LoadAsset", "LoadAssetAsync"})
_SUMS = frozenset({"+", "-", "*", "/", "//", "%", "^"})
_BINARY = _SUMS | {"..", "==", "~=", "<", ">", "<=", ">=", "and", "or"}
_BEFORE_VALUE = frozenset({"and", "or", "not", "return", "in", "while", "until", "if", "elseif"})
_FAR = 100
_DEEP = 20
_LONG = 200  # tokens looked at inside one value, so that no file takes forever


@dataclass(frozen=True)
class Sign:
    line: int
    level: str  # "strong" or "look"
    sign: str
    message: str


def look_at(source: str, parent_kind: str = "", warnings: list[str] | None = None, depth: int = 0) -> list[Sign]:
    tokens, unsure = tokenize_with_warnings(source)
    found: dict[tuple[int, str], Sign] = {}

    def add(line: int, level: str, sign: str, message: str) -> None:
        old = found.get((line, sign))
        if old is None or (old.level, level) == ("look", "strong"):
            found[line, sign] = Sign(line, level, sign, message)

    for line in _far_right(tokens):
        add(line, "strong", "out-of-sight", f"code stands more than {_FAR} spaces to the right, out of sight")
    code = _plainer(_without_types(_interpolated(
        [token for token in tokens if token.kind != "comment"], unsure)))
    if warnings is not None:
        warnings += unsure
    for line, word in _hidden_words(code):
        add(line, "strong", "hidden-word", f'"{word}" is written in a way that hides it')
    _Reader(code, add).read()
    if depth < 2:
        for at, token in enumerate(code):  # code that is written into another script
            if token.value == "Source" and _is(code, at + 1, "=") and at and code[at - 1].value == ".":
                written = _fixed(code, at + 2)
                for one in look_at(written[0], "", None, depth + 1) if written else ():
                    add(token.line, one.level, one.sign, f"writes a script: {one.message}")
    return sorted(found.values(), key=lambda one: (one.line, one.sign))


def _is(code: list[Token], at: int, *values: str) -> bool:
    if at < 0 or at + len(values) > len(code):
        return False
    for value in values:
        if code[at].value != value:
            return False
        at += 1
    return True


def _short(number: str) -> str:
    return number if len(number) <= 20 else number[:20] + "..."


def _far_right(tokens: list[Token]) -> list[int]:
    found, indent, end_line, end = [], 1, 0, 1  # where the last line of code began, and where the last token ended
    for token in tokens:
        if token.kind != "comment":
            first = token.line != end_line
            if token.col - (indent if first else end) >= _FAR:
                found.append(token.line)
            if first:
                indent = token.col
        lines = token.value.count("\n")
        end_line = token.line + lines
        end = len(token.value) - token.value.rfind("\n") if lines else token.col + len(token.value)
    return found


# The code is first written in one plain way, so that every check has only one form to read.

def _interpolated(code: list[Token], warnings: list[str], depth: int = 0) -> list[Token]:
    """Writes `a{b}c` as ("a" .. (b) .. "c")."""
    found = []
    for token in code:
        if token.kind != "string" or not token.value.startswith("`"):
            found.append(token)
            continue
        parts = interpolated_parts(token.value) if depth <= _DEEP else []
        if depth > _DEEP and "{" in token.value:
            warnings.append(f"line {token.line}: interpolated strings are nested too deeply")
        if len(parts) < 2:
            found.append(replace(token, value=f'"{token.value[1:-1]}"'))
            continue
        line = token.line
        found.append(Token("op", "(", line, 0))
        for number, (is_code, text) in enumerate(parts):
            if number:
                found.append(Token("op", "..", line, 0))
            if is_code:
                inner = [replace(one, line=one.line + line - 1) for one in tokenize_with_warnings(text)[0]
                         if one.kind != "comment"]
                found += [Token("op", "(", line, 0), *_interpolated(inner, warnings, depth + 1), Token("op", ")", line, 0)]
            else:
                found.append(Token("string", f'"{text}"', line, 0))
            line += text.count("\n")
        found.append(Token("op", ")", line, 0))
    return found


def _without_types(code: list[Token]) -> list[Token]:
    closing, found, at = _closing(code), [], 0
    while at < len(code):
        token = code[at]
        if token.value == "::":
            at = _type_end(code, at + 1, closing)
        elif token.value == "type" and token.kind == "name" and at + 2 < len(code) and code[at + 1].kind == "name" and (
                code[at + 2].value in ("=", "<")):
            at = _angles_end(code, at + 2)
            at = _type_end(code, at + 1, closing) if _is(code, at, "=") else at
        elif token.value == "local" and not _is(code, at + 1, "function"):
            found.append(token)
            at = _names(code, at + 1, closing, found)
        elif token.value == "function":
            found.append(token)
            at += 1
            while at < len(code) and (code[at].kind == "name" or code[at].value in (".", ":")):
                found.append(code[at])
                at += 1
            at = _angles_end(code, at)
            if _is(code, at, "(") and at in closing:
                end = closing[at]
                found.append(code[at])
                at = _names(code, at + 1, closing, found, end)
                while at < end:
                    at += 1
                found.append(code[end])
                at = _type_end(code, end + 2, closing) if _is(code, end + 1, ":") else end + 1
        else:
            found.append(token)
            at += 1
    return found


def _names(code: list[Token], at: int, closing: dict[int, int], found: list[Token], end: int | None = None) -> int:
    """Copies `a, b` out of `a: type, b: type`."""
    end = len(code) if end is None else end
    while at < end and (code[at].kind == "name" or code[at].value == "..."):
        found.append(code[at])
        at += 1
        if _is(code, at, ":"):
            at = _type_end(code, at + 1, closing)
        if at < end and code[at].value == ",":
            found.append(code[at])
            at += 1
        else:
            break
    return at


def _angles_end(code: list[Token], at: int) -> int:
    if not _is(code, at, "<"):
        return at
    depth = 0
    for end in range(at, min(len(code), at + _LONG)):
        depth += (code[end].value == "<") - (code[end].value == ">")
        if not depth:
            return end + 1
    return at + 1


def _type_end(code: list[Token], at: int, closing: dict[int, int]) -> int:
    while at < len(code):
        token = code[at]
        if token.value in ("|", "&"):
            at += 1
            continue
        if token.value in ("(", "{"):
            at = closing.get(at, at) + 1
        elif token.value == "..." or token.kind in ("name", "string") or token.value in ("nil", "true", "false"):
            at += 1
            while _is(code, at, ".") and at + 1 < len(code) and code[at + 1].kind == "name":
                at += 2
            at = _angles_end(code, at)
            if token.value == "typeof" and _is(code, at, "("):
                at = closing.get(at, at) + 1
            elif token.value == "..." and at < len(code) and code[at].kind == "name":
                at += 1
        else:
            return at
        while _is(code, at, "?"):
            at += 1
        if at < len(code) and code[at].value in ("|", "&", "->"):
            at += 1
            continue
        return at
    return at


def _plainer(code: list[Token]) -> list[Token]:
    """Writes `t["name"]` as `t.name`, and leaves out brackets that change nothing: `((x))` and `(name)`."""
    closing, drop = _closing(code), set()
    for at, end in closing.items():
        if code[at].value != "(":
            continue
        inner = closing.get(at + 1) if _is(code, at + 1, "(") else None
        called = at and (code[at - 1].kind in ("name", "string") or code[at - 1].value in (")", "]", "}", "function"))
        if inner == end - 1:
            drop |= {at + 1, inner}
        elif end == at + 2 and not called and code[at + 1].kind in ("name", "number"):
            drop |= {at, end}
    code = [token for at, token in enumerate(code) if at not in drop]
    found, at = [], 0
    while at < len(code):
        token = code[at]
        name = (_PLAIN_NAME.fullmatch(code[at + 1].value) if token.value == "[" and _is(code, at + 2, "]") and found
                and (found[-1].kind == "name" or found[-1].value in (")", "]")) else None)
        if name:
            found += [replace(token, value="."), Token("name", name[2], token.line, code[at + 1].col)]
            at += 3
        else:
            found.append(token)
            at += 1
    return found


# Text that can be worked out from the file alone

def _text(raw: str) -> str:
    """What a quoted string means."""
    if raw.startswith("["):
        start = raw.index("[", 1) + 1
        return raw[start:len(raw) - start]

    def one(match: re.Match[str]) -> str:
        two, code, digits, other = match.groups()
        number = int(two or code, 16) if two or code else int(digits) if digits else None
        if number is not None:
            return chr(number) if number < 0x110000 else "?"
        return _PLAIN_ESCAPES.get(other, other) if other else ""

    return _ESCAPE.sub(one, raw[1:-1])


def _number(token: Token) -> int | None:
    try:
        return int(token.value.replace("_", ""), 0)
    except ValueError:
        return None


def _letters(code: list[Token], at: int) -> tuple[str, int]:
    """Numbers with commas between them, read as letters."""
    letters = []
    while at < len(code) and code[at].kind == "number":
        number = _number(code[at])
        letters.append(chr(number) if number is not None and 0 <= number < 256 else "?")
        at += 1
        if not _is(code, at, ","):
            break
        at += 1
    return "".join(letters), at


def _fixed(code: list[Token], at: int, depth: int = 0) -> tuple[str, int] | None:
    """The text that starts here, if it can be worked out from the file alone, and where it ends."""
    if depth > _DEEP or at >= len(code):
        return None
    parts = []
    while True:
        one = None
        if at >= len(code):
            pass
        elif code[at].kind == "string":
            one = _text(code[at].value), at + 1
        elif _is(code, at, "string", ".", "char", "("):
            letters, end = _letters(code, at + 4)
            one = (letters, end + 1) if _is(code, end, ")") else None
        elif _is(code, at, "string", ".", "reverse", "("):
            inner = _fixed(code, at + 4, depth + 1)
            one = (inner[0][::-1], inner[1] + 1) if inner and _is(code, inner[1], ")") else None
        elif _is(code, at, "("):
            inner = _fixed(code, at + 1, depth + 1)
            one = (inner[0], inner[1] + 1) if inner and _is(code, inner[1], ")") else None
        if one is None:
            return ("".join(parts), at - 1) if parts else None
        text, at = one
        turned = False
        while _is(code, at, ":", "reverse", "(", ")"):
            turned, at = not turned, at + 4
        parts.append(text[::-1] if turned else text)
        if not _is(code, at, ".."):
            return "".join(parts), at
        at += 1


def _hidden_words(code: list[Token]) -> list[tuple[int, str]]:
    found, at = [], 0
    while at < len(code):
        token, end, text = code[at], at + 1, ""
        if token.kind == "number":
            text, end = _letters(code, at)
        elif token.kind == "string" or token.value in ("string", "("):
            fixed = _fixed(code, at)
            if fixed:
                text, end = fixed
        if text:
            written = "\n".join(part.value for part in code[at:end])
            for word in sorted(set(_WORD.findall(text))):
                if word not in written:
                    found.append((token.line, word))
            for word in sorted(set(_BACKWARDS_WORD.findall(text))):
                found.append((token.line, _BACKWARDS[word]))
        at = end
    return found


# What names hold

def _closing(code: list[Token]) -> dict[int, int]:
    found, waiting = {}, []
    for at, token in enumerate(code):
        if token.kind == "op":
            if token.value in ("(", "[", "{"):
                waiting.append(at)
            elif token.value in (")", "]", "}") and waiting:
                found[waiting.pop()] = at
    return found


def _function_ends(code: list[Token]) -> tuple[dict[int, int], set[int]]:
    """Where each `function` ends, and the `if`, `then` and `else` that belong to a value, which has no `end`."""
    ends, inline, waiting = {}, set(), []
    for at, token in enumerate(code):
        if token.kind != "keyword":
            continue
        value, before = token.value, code[at - 1] if at else None
        if value == "if":
            if before is not None and (
                    before.value in _BEFORE_VALUE or at - 1 in inline
                    or (before.kind == "op" and before.value not in (")", "]", "}", ";", "..."))):
                inline.add(at)
            waiting.append(at)
        elif value in ("function", "do", "repeat"):
            waiting.append(at)
        elif value in ("then", "elseif", "else") and waiting and waiting[-1] in inline:
            inline.add(at)
            if value == "else":
                waiting.pop()
        elif value in ("end", "until") and waiting:
            ends[waiting.pop()] = at
    return ends, inline


def _handlers(code: list[Token]) -> set[str]:
    """The names of functions that get what players send: `event:Connect(name)` and `remote.OnServerInvoke = name`."""
    found = set()
    for at, token in enumerate(code):
        if token.value == "OnServerEvent" and _is(code, at + 1, ":") and _is(code, at + 3, "("):
            end, last = at + 4, ")"
        elif token.value == "OnServerInvoke" and _is(code, at + 1, "="):
            end, last = at + 2, ""
        else:
            continue
        start = end
        while end + 1 < len(code) and code[end].kind == "name" and code[end + 1].value == ".":
            end += 2
        if end >= len(code) or code[end].kind != "name" or (last and not _is(code, end + 1, last)):
            continue
        after = code[end + 1] if end + 1 < len(code) else None
        if after is None or not (after.kind == "string" or after.value in ("(", "{", ":", "[")):  # not make(...)
            found.add("".join(one.value for one in code[start:end + 1]))
    return found


def _name_before(code: list[Token], end: int) -> str:
    """The name that ends right before `end`, such as `pets.equip`."""
    if not end or code[end - 1].kind != "name":
        return ""
    start = end - 1
    while start > 1 and code[start - 1].value in (".", ":") and code[start - 2].kind == "name":
        start -= 2
    return "".join("." if one.value == ":" else one.value for one in code[start:end])


def _functions(code: list[Token], ends: dict[int, int]) -> tuple[dict[int, str], set[str]]:
    """The name that each `function` is given, with the tables it stands in, and the names that get something else.

    A name starts with `?` when its table has none."""
    names, others = {}, set()
    waiting: list[tuple[int, str | None]] = []  # open tables and their names, and open functions, which have none
    for at, token in enumerate(code):
        while waiting and waiting[-1][1] is None and waiting[-1][0] <= at:
            waiting.pop()
        if token.value == "}" and waiting and waiting[-1][1] is not None:
            waiting.pop()
        elif token.value in ("function", "{", "="):
            if token.value == "function" and at + 1 < len(code) and code[at + 1].kind == "name":
                end = at + 2
                while end + 1 < len(code) and code[end].value in (".", ":"):
                    end += 2
                name = _name_before(code, end)
            else:
                equals = at if token.value == "=" else at - 1
                name = _name_before(code, equals) if _is(code, equals, "=") else ""
                if waiting and waiting[-1][1] is not None:
                    table = waiting[-1][1]
                    name = f"{table}.{name}" if name and len(table) < 200 else f"?.{name}"
            if token.value == "=":
                if not (_is(code, at + 1, "function") or _is(code, at + 1, "{")):
                    others.add(name)
            elif token.value == "{":
                waiting.append((at, name or "?"))
            else:
                names[at] = name
                waiting.append((ends.get(at, len(code)), None))
    return names, others


@dataclass(frozen=True)
class _Held:
    """What a name holds. `kind` is one of: "call" (a function in _CALLS), "globals", "number" (written out, or with
    no token if it is worked out), "downloaded", "decoded", "sent" (by a player) or "fetches" (a function that
    downloads)."""
    kind: str
    call: str = ""
    number: Token | None = None


class _Reader:
    def __init__(self, code: list[Token], add) -> None:
        self.code, self.add = code, add
        self.closing = _closing(code)
        self.opening = {end: at for at, end in self.closing.items()}
        self.ends, self.inline = _function_ends(code)
        self.downloads = [at for at, token in enumerate(code) if token.kind == "name" and token.value in _DOWNLOADS]
        self.letters = [at for at, token in enumerate(code) if token.value == "char" and _is(code, at + 1, "(")]
        self.handlers = self._named_handlers()
        self.scopes: list[set[str]] = [set()]  # the names that each open block brought
        self.names: dict[str, list[tuple[int, _Held | None]]] = {}  # what a name holds, by block, the innermost last
        for name in _CALLS:
            self._local(name, _Held("call", name))
        self.fields: dict[tuple[str, str], _Held | None] = {}  # by the name of the table and of the field
        self.brackets: list[tuple[int, int]] = []  # the open ones, and the block that they stand in
        # A name holds its new value only after the statement that gives it: (from where, order, name, value, local)
        self.later: list[tuple[int, int, str, _Held | None, bool]] = []
        self.count = 0

    def _named_handlers(self) -> set[int]:
        """Where the functions start that are handlers by their name.

        `Connect(pets.equip)` means the function with that whole name. If this file has none, or gives the name
        something else too, any function called `equip` may be meant."""
        names, others = _functions(self.code, self.ends)
        whole, last = _handlers(self.code), set()
        written = set(names.values())
        for name in whole:
            parts = name.split(".")
            if name not in written or len(parts) > 8 or any(
                    ".".join(parts[:end]) in others for end in range(1, len(parts) + 1)):
                last.add(parts[-1])
        return {at for at, name in names.items() if name in whole or name.rpartition(".")[2] in last}

    def read(self) -> None:
        code, loops = self.code, set()
        for at, token in enumerate(code):
            while self.later and self.later[0][0] <= at:
                _, _, name, held, local = heappop(self.later)
                self._bind(name, held, local)
            if token.value in ("(", "[", "{"):
                self.brackets.append((at, len(self.scopes)))
            elif token.value in (")", "]", "}") and self.brackets:
                self.brackets.pop()
            if token.kind == "keyword":
                self._block(at, loops)
            elif token.value in ("=", "..="):
                self._assigned(at)
            elif token.kind == "name" and not (at and code[at - 1].value in (":", "function")):
                self._used(at)
            if token.kind == "name" and _is(code, at + 1, "(") or token.value in _LOADERS:
                self._loads_model(at)

    def _block(self, at: int, loops: set[int]) -> None:
        code, value = self.code, self.code[at].value
        if value in ("end", "until", "elseif", "else") and at not in self.inline and len(self.scopes) > 1:
            for name in self.scopes.pop():
                self.names[name].pop()
        if value == "function":
            self._function(at)
        elif value == "for":
            loops.add(len(self.scopes))
            self.scopes.append(set())
            end = at + 1
            while end < len(code) and (code[end].kind == "name" or code[end].value == ","):
                if code[end].kind == "name":
                    self._local(code[end].value, None)
                end += 1
        elif value == "do" and len(self.scopes) - 1 in loops:
            loops.discard(len(self.scopes) - 1)  # the scope of this `for` is already there
        elif value in ("do", "then", "else", "repeat") and at not in self.inline:
            self.scopes.append(set())

    def _function(self, at: int) -> None:
        code, start = self.code, at + 1
        while start < len(code) and (code[start].kind == "name" or code[start].value in (".", ":")):
            start += 1
        if start == at + 2:  # function name(...)
            held = _Held("fetches") if self._has(self.downloads, at, self.ends.get(at, at)) else None
            self._bind(code[at + 1].value, held, bool(at) and code[at - 1].value == "local")
        names = [one.value for one in code[start + 1:self.closing.get(start, start)] if one.kind == "name"]
        sent: list[str] = []
        if _is(code, at - 4, "OnServerEvent", ":") and _is(code, at - 1, "("):
            sent = names[1:]
        elif _is(code, at - 2, "OnServerInvoke", "=") or _is(code, start - 1, "OnServerInvoke"):
            sent = names[1:]
        elif at in self.handlers:
            sent = names[1:]
        elif _is(code, at - 4, "Chatted", ":") and _is(code, at - 1, "("):
            sent = names
        self.scopes.append(set())
        from_players = set(sent)
        for name in names:
            self._local(name, _Held("sent") if name in from_players else None)

    def _local(self, name: str, held: _Held | None) -> None:
        values = self.names.setdefault(name, [])
        if name in self.scopes[-1]:
            values.pop()
        self.scopes[-1].add(name)
        values.append((len(self.scopes), held))

    def _bind(self, name: str, held: _Held | None, local: bool) -> None:
        values = self.names.get(name)
        if local:
            self._local(name, held)
        elif not values:
            self.scopes[0].add(name)
            self.names[name] = [(1, held)]
        elif held or values[-1][0] == len(self.scopes):  # in a branch, the old value may still be there afterwards
            values[-1] = values[-1][0], held

    def _held(self, at: int) -> _Held | None:
        """What the name at code[at] holds here. For `a.b`, code[at] is b."""
        name = self.code[at].value
        if self.code[at].kind != "name":
            return None
        if at and self.code[at - 1].value == ".":
            table = self.code[at - 2] if at > 1 else None
            if name in _CALLS:
                whole = table and table.kind == "name" and not _is(self.code, at - 3, ".") and self._held(at - 2)
                return _Held("call", name) if self._after_getfenv(at - 1) or (
                    whole and whole.kind == "globals") else None
            return self.fields.get((table.value, name)) if table and table.kind == "name" else None
        values = self.names.get(name)
        return values[-1][1] if values else None

    def _assigned(self, at: int) -> None:
        code, name = self.code, at - 1
        if at < 1:
            return
        value = at + 1
        if code[name].value == "]":  # t[i] = ...
            name = self.opening.get(name, 0) - 1
            if name >= 0 and code[name].kind == "name" and self._value(value, self._end(value)) == _Held("decoded"):
                self._bind(code[name].value, _Held("decoded"), False)
            return
        if code[name].kind != "name":
            return
        before = code[name - 1].value if name else ""
        if before == ".":
            self._field(code[name - 2].value, code[name].value, self._value(value, self._end(value)))
            return
        if before in ("{", ",", ";") and self.brackets and self.brackets[-1][1] == len(self.scopes) and (
                code[self.brackets[-1][0]].value == "{"):  # a = { name = ... }
            table = self.brackets[-1][0]
            self._field(code[table - 2].value if _is(code, table - 1, "=") and table > 1 else "", code[name].value, self._value(value, self._end(value)))
            return
        names = [code[name].value]
        while len(names) < _LONG and _is(code, name - 1, ",") and name > 1 and code[name - 2].kind == "name" and not (
                name > 2 and code[name - 3].value == "."):
            name -= 2
            names.insert(0, code[name].value)
        local, held, end = bool(name) and code[name - 1].value == "local", None, value
        given = []
        for one in names:
            if value is not None:
                end = self._end(value)
                held = self._value(value, end)
                value = end + 1 if _is(code, end, ",") else None
            elif held and held.kind not in ("downloaded", "decoded", "sent"):
                held = None  # only a call gives several values
            if held or code[at].value == "=":
                given.append((one, held))
        for one, held in given:
            self.count += 1
            heappush(self.later, (max(end, at + 1), self.count, one, held, local))

    def _field(self, table: str, field: str, held: _Held | None) -> None:
        name = table, field
        old = self.fields.get(name)
        if name in self.fields and old != held and not (old and old.kind == "call"):
            held = held if held and held.kind == "call" else None  # different things: say nothing
        elif old and old.kind == "call":
            held = old
        self.fields[name] = held

    def _end(self, at: int) -> int:
        """Where the value that starts here ends."""
        code, pending = self.code, 0
        while at < len(code):
            value = code[at].value
            if value in ("-", "#", "not"):
                at += 1
                continue
            if value == "if":
                pending, at = pending + 1, at + 1
                continue
            if value == "function":
                at = self.ends.get(at, len(code) - 1) + 1
            elif value in ("(", "{"):
                at = self.closing.get(at, len(code) - 1) + 1
            elif code[at].kind in ("name", "string", "number") or value in ("nil", "true", "false", "..."):
                at += 1
            else:
                return at
            while at < len(code):
                value = code[at].value
                if value in (".", ":") and at + 1 < len(code) and code[at + 1].kind == "name":
                    at += 2
                elif value in ("(", "[", "{"):
                    at = self.closing.get(at, len(code) - 1) + 1
                elif code[at].kind == "string":
                    at += 1
                else:
                    break
            if at < len(code) and code[at].value in _BINARY:
                at += 1
            elif pending and at < len(code) and code[at].value in ("then", "elseif", "else"):
                pending -= code[at].value == "else"
                at += 1
            else:
                return at
        return at

    @staticmethod
    def _has(places: list[int], start: int, end: int) -> bool:
        after = bisect_left(places, start)
        return after < len(places) and places[after] < end

    def _inside(self, kinds: tuple[str, ...], start: int, end: int) -> str:
        """The kind of the first name between start and end that holds one of these."""
        for at in range(start, min(end, start + _LONG)):
            held = self._held(at) if self.code[at].kind == "name" else None
            if held and held.kind in kinds:
                return held.kind
        return ""

    def _value(self, start: int, end: int) -> _Held | None:
        """What a name holds once it is given the value code[start:end]."""
        code = self.code
        if start >= min(end, len(code)):
            return None
        if code[start].value == "function":
            return _Held("fetches") if self._has(self.downloads, start, end) else None
        if code[start].value == "{":
            return None
        last = end - 1
        if code[last].value in _CALLS and self._after_getfenv(last - 1) and _is(code, last - 1, "."):
            return _Held("call", code[last].value)
        chain = self._start(last) == start and code[last].kind == "name"  # a or a.b.c
        if chain:
            held = self._held(last)
            if held:
                return held
            held = self._held(start)
            return held if held and held.kind in ("downloaded", "sent") else None
        if code[start].kind == "number":
            return _Held("number", number=code[start] if end == start + 1 else None)
        called = self._held(start)
        if called and called.call == "getfenv" and self.closing.get(start + 1) == last:
            return _Held("globals")
        if self._has(self.downloads, start, end):
            return _Held("downloaded")
        if self._has(self.letters, start, end):
            return _Held("decoded")
        operators = self._operators(start, end)
        if self._is_worked_out(start, end) or (operators and operators <= _SUMS):
            return _Held("number")
        kind = self._inside(("downloaded", "decoded"), start, end)
        if not kind and (operators == {".."} or code[start].value in ("string", "tostring") or (
                called and called.kind == "sent" and _is(code, start + 1, ":"))):
            kind = self._inside(("sent",), start, end)  # text made from what a player sends
        return _Held(kind) if kind else None

    def _operators(self, start: int, end: int) -> set[str]:
        """The operators between start and end that don't stand in brackets."""
        found, at = set(), start
        for _ in range(_LONG):
            if at >= end:
                break
            value = self.code[at].value
            if value == "function" or value == "if":
                return {value}
            if value in _BINARY and at > start and self.code[at - 1].value not in _BINARY:
                found.add(value)
            at = self.closing.get(at, at) + 1
        return found

    def _is_worked_out(self, start: int, end: int) -> bool:
        """tonumber(...) or anything:GetAttribute(...) as a whole."""
        if _is(self.code, start, "tonumber", "("):
            return self.closing.get(start + 1) == end - 1
        call = self.opening.get(end - 1, 0) - 1
        return call >= start and self.code[call].value == "GetAttribute" and self.code[end - 1].value == ")"

    def _start(self, at: int) -> int:
        """Where `a.b.c` begins, given its last name."""
        first = at - _LONG
        while at > max(1, first) and self.code[at - 1].value == "." and self.code[at - 2].kind == "name":
            at -= 2
        return at

    def _after_getfenv(self, dot: int) -> bool:
        """True for the dot in `getfenv().name`."""
        call = self.opening.get(dot - 1, 0) - 1
        return call >= 0 and self.code[call].value == "getfenv"

    # How they are used

    def _used(self, at: int) -> None:
        code, held = self.code, self._held(at)
        if held is None or _is(code, at + 1, "="):
            return
        if held.kind == "globals":
            self._globals_used(self._start(at), at + 1)
        elif held.call == "getfenv":
            if _is(code, at + 1, "(") and at + 1 in self.closing:
                self._globals_used(self._start(at), self.closing[at + 1] + 1)
        elif held.call and _is(code, at + 1, "("):
            end = self.closing.get(at + 1, at + 2)
            self._called(held.call, code[at].line, at + 2, end)
        elif held.call and _is(code, at + 1, ",") and at and code[self._start(at) - 1].value in ("(", ","):
            # pcall(require, id), task.delay(5, require, id), xpcall(require, handler, id)
            start = at + 2
            for _ in range(_DEEP):
                end = self._end(start)
                if held.call == "require" and end > start:
                    self._called(held.call, code[at].line, start, end)
                if not _is(code, end, ","):
                    break
                start = end + 1

    def _called(self, call: str, line: int, start: int, end: int) -> None:
        if start >= min(end, len(self.code)):
            return
        if call == "require":
            self._required(line, start, min(end, self._end(start)))
            return
        kind = self._inside(("downloaded", "fetches", "decoded", "sent"), start, end)
        if self._has(self.downloads, start, end) or kind in ("downloaded", "fetches"):
            self.add(line, "strong", "runs-download", "runs code that it downloads")
        elif self._has(self.letters, start, end) or kind == "decoded":
            self.add(line, "strong", "runs-decoded", "runs code that it decodes first")
        elif kind == "sent":
            self.add(line, "strong", "runs-player-text", "runs code that a player sends")
        elif self.code[end - 1].value == ")":
            self.add(line, "look", "runs-text", "runs code that another function puts together")

    def _required(self, line: int, start: int, end: int) -> None:
        code, first, last = self.code, self.code[start], end - 1
        if last < start:
            return
        if self._start(last) == start and code[last].kind == "name":
            held = self._held(last) or self._held(start)
            if held and held.kind == "sent":
                self.add(line, "look", "player-module", "a player chooses which module is loaded")
                return
            if held and held.kind == "downloaded":
                self.add(line, "strong", "worked-out-require", "require gets what it downloads")
                return
            if held and held.kind == "number" and held == self._held(last):
                self._module(line, held.number)
            return
        if start == last and first.kind == "number":
            self._module(line, first)
            return
        if self._has(self.downloads, start, end) and not any(
                one.value in ("[", "FindFirstChild", "WaitForChild") for one in code[start:min(end, start + _LONG)]):
            self.add(line, "strong", "worked-out-require", "require gets what it downloads")
            return
        worked_out = first.value in ("math", "bit32") and _is(code, start + 1, ".")
        at, end = start, min(end, start + _LONG)
        while at < end and not worked_out:
            token = code[at]
            worked_out = (token.value in ("tonumber", "GetAttribute") and _is(code, at + 1, "(")) or (
                token.kind == "op" and token.value in _SUMS)
            at = self.closing.get(at, at) + 1
        if worked_out:
            self._module(line, None)

    def _module(self, line: int, number: Token | None) -> None:
        if number is None:
            self.add(line, "strong", "worked-out-require", "require gets a module number that is worked out first")
        elif number.value.isdigit():
            self.add(line, "look", "outside-module", f"loads module {_short(number.value)} from Roblox: check who made it")
        else:
            self.add(line, "strong", "worked-out-require", "require gets a module number written in an unusual way")

    def _globals_used(self, start: int, end: int) -> None:
        """Looks at one use of getfenv(), which stands in code[start:end]."""
        code = self.code
        while _is(code, end, ")") and start and code[start - 1].value == "(" and (
                start < 2 or code[start - 2].kind not in ("name", "string")):  # (getfenv())[name]
            start, end = start - 1, end + 1
        if _is(code, start - 2, "rawget", "(") and _is(code, end, ","):
            by_name, last = end + 1, self._end(end + 1)
        elif _is(code, start - 1, "in") or _is(code, start - 3, "in", "pairs", "(") or _is(
                code, start - 3, "in", "next", ","):
            self.add(code[start].line, "strong", "worked-out-name",
                     "searches through all functions instead of naming one")
            return
        elif _is(code, end, "[") and end in self.closing and not _is(code, self.closing[end] + 1, "="):
            by_name, last = end + 1, self.closing[end]
        else:
            return
        if last != by_name + 1 or code[by_name].kind != "string":
            self.add(code[start].line, "strong", "worked-out-name",
                     "looks up a function by a name that is worked out first")

    def _loads_model(self, at: int) -> None:
        code, name = self.code, self.code[at].value
        if name == "insert" and _is(code, at - 2, "table", ".") and at + 2 < len(code):  # table.insert(t, char(n))
            end = self.closing.get(at + 1, at)
            if code[at + 2].kind == "name" and _is(code, at + 3, ",") and self._has(self.letters, at, end):
                self._bind(code[at + 2].value, _Held("decoded"), False)
            return
        start = at + 2
        if name == "GetObjects" and start < len(code) and code[start].kind == "string":
            model = _MODEL.search(code[start].value)
            if model:
                self._model(at, model[1])
        if name not in _LOADERS:
            return
        if _is(code, at + 1, ","):  # pcall(service.LoadAsset, service, id)
            start = self._end(start) + 1
        elif not _is(code, at + 1, "("):
            return
        end = self._end(start)
        if end <= start or end > len(code):
            return
        held = self._value(start, end)
        if held and held.kind == "number":
            self._model(at, held.number.value if held.number else "")

    def _model(self, at: int, number: str) -> None:
        self.add(self.code[at].line, "look", "outside-model",
                 f"loads model {_short(number)} from Roblox: check who made it" if number
                 else "loads a model from Roblox whose number is worked out first")
