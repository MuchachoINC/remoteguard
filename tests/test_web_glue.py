import importlib.util
import json
from pathlib import Path

from remoteguard.config import load_config
from remoteguard.report import render_json
from remoteguard.scan import scan_path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "vulnerable-game"
UNSAFE = b"R.OnServerEvent:Connect(function(player, amount)\n  store.Value = amount\nend)\n"


def _glue():
    spec = importlib.util.spec_from_file_location("web_glue", ROOT / "web" / "glue.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_online_checker_matches_the_cli_on_the_example_game():
    files = {path.relative_to(EXAMPLE).as_posix(): path.read_bytes() for path in EXAMPLE.rglob("*.luau")}
    online = json.loads(_glue().check(files))
    cli = json.loads(render_json(scan_path(EXAMPLE, load_config(EXAMPLE))))
    assert online["findings"] == cli["findings"]
    assert online["findings"]
    assert online["handlers"] == cli["handlers"]
    assert online["version"]


def test_online_checker_reports_unsafe_names_instead_of_dropping_them_silently():
    result = json.loads(
        _glue().check({"../escape.luau": UNSAFE, "/abs.luau": UNSAFE, "a\\b.luau": UNSAFE, "notes.txt": UNSAFE})
    )
    assert result["files_scanned"] == 0
    assert result["findings"] == []
    assert len(result["warnings"]) == 4


def test_online_checker_uses_the_folder_config_like_the_cli():
    files = {"remoteguard.toml": b'exclude = ["vendor/**"]\nignore = ["RG005"]\n', "vendor/x.luau": UNSAFE, "a.luau": UNSAFE}
    result = json.loads(_glue().check(files))
    assert {f["path"] for f in result["findings"]} == {"a.luau"}
    assert "RG005" not in {f["rule"] for f in result["findings"]}
    bad = json.loads(_glue().check({"remoteguard.toml": b'nope = 1\n', "a.luau": UNSAFE}))
    assert "remoteguard.toml" in bad["error"]
    # The message names the file but not the page's temporary folder.
    assert bad["error"].startswith("remoteguard.toml: ")
    assert "remoteguard.toml" not in bad["error"][len("remoteguard.toml: "):]


def test_online_checker_skips_bad_encodings_and_passes_page_skips_through():
    result = json.loads(_glue().check({"a.luau": b"\xff\xfe" + UNSAFE}, ["big.luau: skipped"]))
    assert result["files_scanned"] == 0
    assert result["warnings"][0] == "big.luau: skipped"
    assert any("UTF-8" in warning for warning in result["warnings"])
