"""Tests for flow_explain.render and the flow-explain CLI."""

import json
import re
import subprocess
import sys
from pathlib import Path

from org.mojo.tools.flow_explain.render import render_page

FIXTURE = Path(__file__).parent / "fixtures" / "checkout_submit.json"
REPO = Path(__file__).parent.parent.parent
TEMPLATE = '<title>{{TITLE}}</title><script id="vm" type="application/json">{{VIEW_MODEL}}</script>'


def embedded(page: str) -> dict:
    match = re.search(
        r'<script id="vm" type="application/json">(.*?)</script>', page, re.S
    )
    assert match, "view model script missing"
    return json.loads(match.group(1))


def test_embeds_the_view_model_so_it_survives_script_terminators():
    vm = {"title": "A.b", "note": "</script><b>x</b>"}

    page = render_page(vm, TEMPLATE)

    assert page.startswith("<title>A.b</title>")
    assert embedded(page) == vm


def test_title_is_html_escaped():
    assert render_page({"title": "A<b>"}, TEMPLATE).startswith(
        "<title>A&lt;b&gt;</title>"
    )


def test_cli_writes_a_page_from_real_src_xcfg_output(tmp_path):
    out = tmp_path / "explainer.html"

    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "org.mojo.tools.flow_explain.cli",
            "--input",
            str(FIXTURE),
            "--output",
            str(out),
            "--source-base",
            str(REPO),
        ],
        capture_output=True,
        text=True,
        cwd=Path(__file__).parent.parent,
    )
    vm = embedded(out.read_text())

    assert run.returncode == 0, run.stderr
    assert vm["rootTitle"] == "CheckoutController.submit"
    assert len(vm["chapters"]) == 8
    assert "[flow-explain] 8 chapters" in run.stderr


def test_cli_refuses_a_graph_whose_source_files_are_missing(tmp_path):
    run = subprocess.run(
        [
            sys.executable,
            "-m",
            "org.mojo.tools.flow_explain.cli",
            "--input",
            str(FIXTURE),
            "--output",
            str(tmp_path / "x.html"),
            "--source-base",
            str(tmp_path),
        ],
        capture_output=True,
        text=True,
        cwd=Path(__file__).parent.parent,
    )

    assert run.returncode != 0
    assert "source file not found" in run.stderr
