"""Tests for flow-explain --manifest: several flows as tabs of one page."""

import json
import re
import subprocess
import sys
from pathlib import Path

from org.mojo.tools.flow_explain.manifest import NO_TRIGGER
from org.mojo.tools.flow_explain.render import render_multi_page

FIXTURE = Path(__file__).parent / "fixtures" / "checkout_submit.json"
REPO = Path(__file__).parent.parent.parent
CWD = Path(__file__).parent.parent
TEMPLATE = '<title>{{TITLE}}</title><script id="vm" type="application/json">{{VIEW_MODEL}}</script>'


def embedded(page: str) -> dict:
    return json.loads(
        re.search(
            r'<script id="vm" type="application/json">(.*?)</script>', page, re.S
        ).group(1)
    )


def run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", *args], capture_output=True, text=True, cwd=CWD
    )


def test_multi_page_payload_is_escaped_like_a_single_page():
    page = render_multi_page("A<b>", [], TEMPLATE)

    assert page.startswith("<title>A&lt;b&gt;</title>")
    assert embedded(page) == {"multi": True, "title": "A<b>", "tabs": []}


def test_manifest_builds_one_tab_per_flow_with_defaults_filled(tmp_path):
    narration = tmp_path / "n.jsonl"
    run(
        "org.mojo.tools.flow_explain.narrate_cli",
        "--input",
        str(FIXTURE),
        "--output",
        str(narration),
        "--backend",
        "lorem",
    )
    trigger = {"kind": "HTTP POST", "quote": "/checkout", "file": "web.xml", "line": 12}
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps(
            {
                "title": "Checkout entry points",
                "tabs": [
                    {
                        "label": "Submit",
                        "input": str(FIXTURE),
                        "narration": str(narration),
                        "trigger": trigger,
                        "cics_programs": ["ORD001", "PAY002"],
                    },
                    {"label": "Submit again", "input": str(FIXTURE)},
                ],
            }
        )
    )
    out = tmp_path / "site.html"

    result = run(
        "org.mojo.tools.flow_explain.cli",
        "--manifest",
        str(manifest),
        "--output",
        str(out),
        "--source-base",
        str(REPO),
    )
    payload = embedded(out.read_text())
    first, second = payload["tabs"]

    assert result.returncode == 0, result.stderr
    assert "2 tabs" in result.stderr
    assert (payload["multi"], payload["title"]) == (True, "Checkout entry points")
    assert (first["label"], first["trigger"], first["cics_programs"]) == (
        "Submit",
        trigger,
        ["ORD001", "PAY002"],
    )
    assert first["vm"]["narration"]["source"] == "jsonl"
    assert (
        second["trigger"],
        second["cics_programs"],
        second["vm"]["narration"]["source"],
    ) == (NO_TRIGGER, [], "lorem")
    assert (
        first["vm"]["rootTitle"]
        == second["vm"]["rootTitle"]
        == "CheckoutController.submit"
    )
