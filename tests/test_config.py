from __future__ import annotations

import pytest

from remoteguard.rules import Finding


def test_missing_config_uses_defaults(tmp_path):
    from remoteguard.config import Config, load_config

    assert load_config(tmp_path) == Config(ignore=set(), exclude=[], fail_on="high")


def test_config_rejects_oversized_input(tmp_path):
    from remoteguard.config import load_config

    (tmp_path / "remoteguard.toml").write_text("#" * 65_537, encoding="utf-8")
    with pytest.raises(ValueError, match="size"):
        load_config(tmp_path)


def test_config_does_not_follow_a_link(tmp_path):
    from remoteguard.config import load_config

    config = tmp_path / "remoteguard.toml"
    other = tmp_path / "other.toml"
    other.write_text('fail_on = "low"\n', encoding="utf-8")
    try:
        config.symlink_to(other)
    except OSError as exc:
        pytest.skip(f"symbolic links unavailable: {exc}")
    with pytest.raises(ValueError, match="regular file"):
        load_config(tmp_path)


def test_supported_config_matches_tomllib(tmp_path):
    from remoteguard.config import Config, _parse_subset, load_config

    sample = r'''
ignore = ["RG005", 'RG007',] # accepted findings
exclude = [
    "tests/**",
    "path with # and comma,/**",
    'literal\path',
]
fail_on = "medium"
'''
    (tmp_path / "remoteguard.toml").write_text(sample, encoding="utf-8")
    expected = Config(
        ignore={"RG005", "RG007"},
        exclude=["tests/**", "path with # and comma,/**", r"literal\path"],
        fail_on="medium",
    )
    assert load_config(tmp_path) == expected
    parsed = _parse_subset(sample)
    assert parsed == {
        "ignore": ["RG005", "RG007"],
        "exclude": expected.exclude,
        "fail_on": "medium",
    }
    try:
        import tomllib
    except ImportError:
        return
    assert parsed == tomllib.loads(sample)


@pytest.mark.parametrize("sample", [
    'ignore = ["RG999"]',
    'exclude = "tests/**"',
    'fail_on = "urgent"',
    'ignroe = ["RG005"]',
    'ignore = ["RG005"]\nignore = []',
    'ignore = ["RG005" "RG007"]',
    'ignore = [] fail_on = "low"',
])
def test_invalid_config_names_file(tmp_path, sample):
    from remoteguard.config import load_config

    (tmp_path / "remoteguard.toml").write_text(sample, encoding="utf-8")
    with pytest.raises(ValueError, match="remoteguard.toml"):
        load_config(tmp_path)


@pytest.mark.parametrize(("lines", "suppressed"), [
    (["binding -- remoteguard: ignore RG005"], True),
    (["-- remoteguard: ignore RG001, RG005", "binding"], True),
    (["-- remoteguard: ignore", "binding"], True),
    (["-- remoteguard: ignore RG001", "binding"], False),
    (["-- remoteguard: ignore RG005", "", "binding"], False),
    (['binding "-- remoteguard: ignore RG005"'], False),
    (["--[[", "-- remoteguard: ignore RG005", "]] binding"], False),
    (["binding -- remoteguard: ignore RG005, typo"], False),
])
def test_inline_suppression(lines, suppressed):
    from remoteguard.config import is_suppressed

    finding = Finding("RG005", "medium", "Shop.luau", len(lines), "Shop", "", "", "")
    assert is_suppressed(finding, lines) is suppressed


def test_suppression_follows_binding_for_a_finding_inside_the_handler():
    from remoteguard.config import is_suppressed

    lines = [
        '-- remoteguard: ignore RG001',
        'Shop.OnServerEvent:Connect(function(player, choice)',
        '    local selected = choice + 1',
        'end)',
    ]
    finding = Finding("RG001", "high", "Shop.luau", 3, "Shop", "", "", lines[2])
    assert is_suppressed(finding, lines)


def test_comment_inside_handler_cannot_suppress_binding():
    from remoteguard.config import is_suppressed

    lines = [
        'Shop.OnServerEvent:Connect(function(player, choice)',
        '    -- remoteguard: ignore RG001',
        '    local selected = choice + 1',
        'end)',
    ]
    finding = Finding("RG001", "high", "Shop.luau", 3, "Shop", "", "", lines[2])
    assert not is_suppressed(finding, lines)
