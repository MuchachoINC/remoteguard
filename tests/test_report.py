from __future__ import annotations

import json

from remoteguard.rules import Finding


def _sample():
    from remoteguard.scan import ScanResult

    return ScanResult(
        findings=[Finding("RG001", "low", "src/My # menu.luau", 3, "Menu",
                          "Check this selection.", "Validate its type.", "local value = selection")],
        files_scanned=2,
        handlers=1,
        warnings=["Skipped one file."],
    )


def test_json_reports_structured_findings_and_counts():
    from remoteguard.report import render_json

    report = json.loads(render_json(_sample()))
    assert report == {
        "files_scanned": 2,
        "handlers": 1,
        "warnings": ["Skipped one file."],
        "findings": [{
            "rule": "RG001", "severity": "low", "path": "src/My # menu.luau", "line": 3,
            "remote": "Menu", "message": "Check this selection.", "hint": "Validate its type.",
            "snippet": "local value = selection",
        }],
    }


def test_sarif_uses_relative_encoded_uri_and_finding_severity(tmp_path):
    from remoteguard.report import render_sarif

    report = json.loads(render_sarif(_sample(), tmp_path))
    assert report["version"] == "2.1.0"
    run = report["runs"][0]
    assert run["tool"]["driver"]["name"] == "remoteguard"
    assert [rule["id"] for rule in run["tool"]["driver"]["rules"]] == [
        f"RG{n:03}" for n in range(1, 8)
    ]
    row = run["results"][0]
    assert row["ruleId"] == "RG001"
    assert row["level"] == "note"
    location = row["locations"][0]["physicalLocation"]
    assert location["artifactLocation"]["uri"] == "src/My%20%23%20menu.luau"
    assert location["region"] == {"startLine": 3}


def test_text_renders_hint_and_only_uses_color_when_enabled():
    from remoteguard.report import render_text

    plain = render_text(_sample(), color=False)
    assert "src/My # menu.luau:3" in plain
    assert "Validate its type." in plain
    assert "\x1b" not in plain
    assert "\x1b[" in render_text(_sample(), color=True)


def test_text_escapes_terminal_control_characters():
    from dataclasses import replace

    from remoteguard.report import render_text

    result = _sample()
    result.findings[0] = replace(result.findings[0], snippet="hidden\x1b[2J")
    rendered = render_text(result, color=False)
    assert "\x1b" not in rendered
    assert "hidden\\x1b[2J" in rendered


def test_text_summarizes_rojo_coverage_before_listing_files():
    from dataclasses import replace

    from remoteguard.report import render_text

    result = replace(_sample(), coverage={
        "server.luau": "scanned",
        "shared.luau": "partial: source warnings",
        "client.luau": "skipped: client script",
        "missing.luau": "skipped: file unavailable",
    })
    section = render_text(result, color=False).splitlines()[-5:]
    assert section == [
        "Rojo coverage (1 scanned, 1 partial, 2 skipped)",
        "  scanned server.luau",
        "  partial: source warnings shared.luau",
        "  skipped: client script client.luau",
        "  skipped: file unavailable missing.luau",
    ]
