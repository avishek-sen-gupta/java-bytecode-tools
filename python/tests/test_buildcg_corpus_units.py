"""buildcg-corpus: the pure pieces."""

import json
from pathlib import Path

from org.mojo.tools.j2ee.buildcg_corpus import (
    Outcome,
    buildcg_argv,
    elapsed,
    java_opts,
    load_extra_cp,
    progress_line,
)


def test_buildcg_argv_puts_extras_after_the_jar_on_one_classpath():
    assert buildcg_argv(
        "/jbt/bytecode.sh",
        Path("/r/a.jar"),
        ["/x.jar", "/y.jar"],
        Path("/o/a.json.partial"),
    ) == [
        "/jbt/bytecode.sh",
        "/r/a.jar:/x.jar:/y.jar",
        "buildcg",
        "--output",
        "/o/a.json.partial",
    ]


def test_java_opts_replaces_only_the_heap():
    opts = java_opts("2g").split()
    assert opts.count("-Xmx2g") == 1
    assert not any(o.startswith("-Xmx") and o != "-Xmx2g" for o in opts)
    assert "-Xss16m" in opts and "-XX:+UseG1GC" in opts


def test_elapsed_switches_unit_at_a_minute_and_an_hour():
    assert [elapsed(s) for s in (0.4, 59.4, 60, 75, 3599, 3700)] == [
        "0s",
        "59s",
        "1m00s",
        "1m15s",
        "59m59s",
        "1h01m",
    ]


def test_progress_line_shows_position_outcome_stem_and_log_on_failure():
    log = Path("/o/logs/a.buildcg.log")
    assert progress_line(Outcome.OK, 3, 12, "a", 75.0, log) == "[ 3/12] OK   a (1m15s)"
    assert progress_line(Outcome.SKIP, 12, 12, "a", 0.0, log) == "[12/12] SKIP a"
    assert (
        progress_line(Outcome.FAIL, 1, 5, "a", 4.0, log)
        == f"[1/5] FAIL a (4s) — see {log}"
    )


def test_load_extra_cp_keys_by_jar_name_ignoring_blank_lines_and_defaulting_extras(
    tmp_path: Path,
):
    path = tmp_path / "extra-cp.jsonl"
    path.write_text(
        json.dumps({"jar": "a.jar", "extra_jars": ["/x.jar"]})
        + "\n\n"
        + json.dumps({"jar": "b.jar"})
        + "\n"
    )
    assert load_extra_cp(str(path)) == {"a.jar": ["/x.jar"], "b.jar": []}
