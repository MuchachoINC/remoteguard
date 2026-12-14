import importlib.util
import json
from pathlib import Path

from remoteguard.config import load_config
from remoteguard.report import render_json
from remoteguard.scan import scan_path

ROOT = Path(__file__).resolve().parent.parent
EXAMPLE = ROOT / "examples" / "vulnerable-game"


def _glue():
    spec = importlib.util.spec_from_file_location("web_glue", ROOT / "web" / "glue.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_online_checker_matches_the_cli_on_the_example_game():
    files = {
        path.relative_to(EXAMPLE).as_posix(): path.read_text(encoding="utf-8")
        for path in EXAMPLE.rglob("*.luau")
    }
    online = json.loads(_glue().check(files))
    cli = json.loads(render_json(scan_path(EXAMPLE, load_config(EXAMPLE))))
    assert online["findings"] == cli["findings"]
    assert online["findings"]
    assert online["handlers"] == cli["handlers"]
    assert online["version"]


def test_online_checker_ignores_unsafe_and_non_lua_names():
    source = "R.OnServerEvent:Connect(function(player, amount)\n  store.Value = amount\nend)\n"
    result = json.loads(
        _glue().check({"../escape.luau": source, "/abs.luau": source, "notes.txt": source})
    )
    assert result["files_scanned"] == 0
    assert result["findings"] == []
