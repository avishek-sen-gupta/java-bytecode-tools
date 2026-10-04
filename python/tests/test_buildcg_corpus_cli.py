"""buildcg-corpus end to end: main() driving a real (stand-in) bytecode.sh."""

import json
import stat
import sys
from pathlib import Path

import pytest

from org.mojo.tools.j2ee.buildcg_corpus import main

_BYTECODE_SH = """#!/bin/sh
cp="$1"; shift
while [ $# -gt 0 ]; do
  [ "$1" = "--output" ] && out="$2"
  shift
done
case "$cp" in
  *bad.jar*) echo "boom" >&2; exit 1 ;;
esac
printf '%s' "$cp" > "$out"
"""


@pytest.fixture
def corpus(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    script = tmp_path / "jbt" / "scripts" / "bytecode.sh"
    script.parent.mkdir(parents=True)
    script.write_text(_BYTECODE_SH)
    script.chmod(script.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("JBT_HOME", str(tmp_path / "jbt"))
    reactor = tmp_path / "reactor"
    reactor.mkdir()
    for name in ("good.jar", "other.jar"):
        (reactor / name).write_bytes(b"")
    return tmp_path


def _run(monkeypatch: pytest.MonkeyPatch, root: Path, *args: str) -> None:
    argv = [
        "buildcg-corpus",
        "--reactor-dir",
        str(root / "reactor"),
        "--out-dir",
        str(root / "out"),
        "--workers",
        "1",
        *args,
    ]
    monkeypatch.setattr(sys, "argv", argv)
    main()


def _cg(root: Path, stem: str) -> Path:
    return root / "out" / "cg" / f"{stem}.json"


def test_builds_one_call_graph_per_jar_on_the_jar_plus_its_extras(
    corpus: Path, monkeypatch: pytest.MonkeyPatch
):
    extra_cp = corpus / "extra-cp.jsonl"
    extra_cp.write_text(
        json.dumps({"jar": "good.jar", "extra_jars": ["/x/a.jar", "/x/b.jar"]})
        + "\n\n"
        + json.dumps({"jar": "other.jar"})
        + "\n"
    )
    _run(monkeypatch, corpus, "--extra-cp", str(extra_cp))
    reactor = corpus / "reactor"
    assert _cg(corpus, "good").read_text() == f"{reactor}/good.jar:/x/a.jar:/x/b.jar"
    assert _cg(corpus, "other").read_text() == f"{reactor}/other.jar"
    assert sorted(p.name for p in (corpus / "out" / "logs").iterdir()) == [
        "good.buildcg.log",
        "other.buildcg.log",
    ]


def test_second_run_skips_existing_output_and_force_rebuilds_it(
    corpus: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    _run(monkeypatch, corpus)
    extra_cp = corpus / "extra-cp.jsonl"
    extra_cp.write_text(json.dumps({"jar": "good.jar", "extra_jars": ["/x/a.jar"]}))
    capsys.readouterr()

    _run(monkeypatch, corpus, "--extra-cp", str(extra_cp))
    assert capsys.readouterr().out.count("SKIP") == 2
    assert _cg(corpus, "good").read_text().endswith("good.jar")

    _run(monkeypatch, corpus, "--extra-cp", str(extra_cp), "--force")
    assert _cg(corpus, "good").read_text().endswith("good.jar:/x/a.jar")


def test_failing_jar_exits_nonzero_keeps_its_log_and_leaves_no_output(
    corpus: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    (corpus / "reactor" / "bad.jar").write_bytes(b"")
    with pytest.raises(SystemExit) as exit_info:
        _run(monkeypatch, corpus)
    assert exit_info.value.code == 1
    assert not _cg(corpus, "bad").exists()
    assert _cg(corpus, "good").exists()
    assert "boom" in (corpus / "out" / "logs" / "bad.buildcg.log").read_text()
    assert "FAIL bad" in capsys.readouterr().out


def test_missing_jbt_home_exits_with_a_message(
    corpus: Path, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.delenv("JBT_HOME")
    with pytest.raises(SystemExit) as exit_info:
        _run(monkeypatch, corpus)
    assert "JBT_HOME is not set" in str(exit_info.value.code)
