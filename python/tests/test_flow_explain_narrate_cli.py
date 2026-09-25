"""End-to-end tests of flow-narrate and flow-explain --narration, with the offline lorem backend."""

import json
import re
import subprocess
import sys
from pathlib import Path

FIXTURE = Path(__file__).parent / "fixtures" / "checkout_submit.json"
REPO = Path(__file__).parent.parent.parent
CWD = Path(__file__).parent.parent
REQUESTS = 81


def cli(module: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-m", module, *args], capture_output=True, text=True, cwd=CWD
    )


def narrate(out: Path, *extra: str) -> subprocess.CompletedProcess:
    return cli(
        "org.mojo.tools.flow_explain.narrate_cli",
        "--input",
        str(FIXTURE),
        "--output",
        str(out),
        "--backend",
        "lorem",
        *extra,
    )


def test_narrates_every_item_once_then_reuses_them(tmp_path):
    out = tmp_path / "narration.jsonl"

    first = narrate(out)
    second = narrate(out)
    keys = [json.loads(line)["key"] for line in out.read_text().splitlines()]

    assert first.returncode == 0, first.stderr
    assert f"{REQUESTS} requests" in first.stderr
    assert f"done · {REQUESTS} called · 0 reused · 0 failed" in first.stderr
    assert f"done · 0 called · {REQUESTS} reused · 0 failed" in second.stderr
    assert len(keys) == REQUESTS and keys == sorted(keys)


def test_dry_run_reports_without_calling(tmp_path):
    out = tmp_path / "narration.jsonl"

    before = narrate(out, "--dry-run")
    narrate(out)
    after = narrate(out, "--dry-run")

    assert before.returncode == 0 and not out.with_suffix(".jsonl.tmp").exists()
    assert f"total · {REQUESTS} new · 0 cached · 0 stale" in before.stderr
    assert f"total · 0 new · {REQUESTS} cached · 0 stale" in after.stderr


def test_the_page_reads_stored_narration_and_counts_what_is_missing(tmp_path):
    out = tmp_path / "narration.jsonl"
    narrate(out)
    lines = out.read_text().splitlines()
    out.write_text("\n".join(lines[1:]) + "\n")
    page = tmp_path / "page.html"

    run = cli(
        "org.mojo.tools.flow_explain.cli",
        "--input",
        str(FIXTURE),
        "--output",
        str(page),
        "--source-base",
        str(REPO),
        "--narration",
        str(out),
    )
    vm = json.loads(
        re.search(
            r'<script id="vm" type="application/json">(.*?)</script>',
            page.read_text(),
            re.S,
        ).group(1)
    )

    assert run.returncode == 0, run.stderr
    assert vm["narration"] == {
        "source": "jsonl",
        "narrated": REQUESTS - 1,
        "missing": 1,
        "stale": 0,
    }
    assert f"narration: {REQUESTS - 1} narrated · 1 missing · 0 stale" in run.stderr


def test_library_loggers_are_quieted_so_progress_lines_stay_readable():
    import logging

    from org.mojo.tools.flow_explain.narrate_cli import (
        NOISY_LOGGERS,
        quiet_library_logs,
    )

    quiet_library_logs()

    assert "LiteLLM" in NOISY_LOGGERS
    assert all(
        logging.getLogger(name).getEffectiveLevel() >= logging.WARNING
        for name in NOISY_LOGGERS
    )
