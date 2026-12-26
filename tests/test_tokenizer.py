from __future__ import annotations

from remoteguard.tokenizer import KEYWORDS, Token, tokenize, tokenize_with_warnings


def values(src):
    return [t.value for t in tokenize(src)]


def test_long_bracket_string_and_comment():
    src = "local a = [[x\ny]]\n--[==[ c\n]] still\n]==]\nlocal b"
    toks = tokenize(src)
    assert [t.kind for t in toks if t.kind in ("string", "comment")] == ["string", "comment"]
    assert toks[-1] == Token("name", "b", 6, 7)
    assert toks[-2].kind == "keyword"


def test_strings_with_escapes():
    toks = tokenize('"a\\"b" \'x\'')
    assert [(t.kind, t.value) for t in toks] == [("string", '"a\\"b"'), ("string", "'x'")]


def test_backtick_interpolation():
    toks = tokenize("`hi {name}`")
    assert len(toks) == 1 and toks[0].kind == "string"


def test_compound_ops():
    for op in ["+=", "//", "..=", "::", "->"]:
        toks = tokenize(f"a {op} b")
        assert [t.value for t in toks] == ["a", op, "b"]
        assert toks[1].kind == "op"


def test_crlf_line_numbers():
    toks = tokenize("a\r\nb\r\nc")
    assert toks[2].value == "c" and toks[2].line == 3


def test_unterminated_string_warns():
    toks, warnings = tokenize_with_warnings('local x = "abc\nlocal y = 1')
    assert warnings and "1" in warnings[0]
    assert "y" in [t.value for t in toks]
    tokenize('"abc')
    tokenize("--[[ never closed")
    assert tokenize_with_warnings("[==[ open")[1]


def test_type_annotations_tokenize():
    assert values("function(player: Player, amount: number)") == [
        "function", "(", "player", ":", "Player", ",", "amount", ":", "number", ")",
    ]


def test_numbers_and_comments():
    toks = tokenize("0xFF 0b101 1_000 1.5e-3 .5 -- remoteguard: ignore RG005\nx")
    assert [t.kind for t in toks] == ["number"] * 5 + ["comment", "name"]
    assert toks[5].value == "-- remoteguard: ignore RG005"
    assert toks[1].col == 6


def test_keywords_and_stray_chars():
    assert "continue" in KEYWORDS
    toks = tokenize("a ? $ b")
    assert [t.value for t in toks] == ["a", "?", "$", "b"]


def test_unicode_digit_like_chars_do_not_crash():
    assert tokenize("x = ² .²") is not None
    assert tokenize("a = .²") is not None


def test_an_interpolated_string_ends_at_its_own_quote():
    values = [token.value for token in tokenize("a = `x{ [[`]] .. \"`}\" .. `{b}` --`\n}y\\{` b = 1")]
    assert values[-3:] == ["b", "=", "1"] and values[2].endswith("y\\{`")


def test_a_string_goes_on_after_a_line_end_skipped_with_z():
    assert [token.kind for token in tokenize('"a\\z\n   b" x')] == ["string", "name"]


def test_a_string_inside_an_interpolated_one_goes_on_after_z():
    tokens, warnings = tokenize_with_warnings('local s = `{"a\\z\nb"}` -- " }\nx = 1\n--`')
    assert [token.value for token in tokens if token.kind == "name"] == ["local", "s", "x"][1:] and not warnings
