"""el-precompute-corpus end to end: main() driving stand-in bean-registry and
bytecode.sh executables."""

import ast
import json
import stat
import sys
from pathlib import Path

import pytest

from org.mojo.tools.j2ee.el_precompute_corpus import main

_BEAN_REGISTRY = """#!/bin/sh
while [ $# -gt 0 ]; do
  [ "$1" = "--web-xml" ] && web_xml="$2"
  [ "$1" = "--output" ] && out="$2"
  shift
done
grep -q NOBEANS "$web_xml" && exit 3
grep -q BADBEANS "$web_xml" && exit 1
echo '{}' > "$out"
"""

_BYTECODE_SH = """#!/bin/sh
cp="$1"; shift
while [ $# -gt 0 ]; do
  [ "$1" = "--extensions" ] && extensions="$2"
  [ "$1" = "--output" ] && out="$2"
  shift
done
printf '{"cp": "%s", "extensions": "%s", "metadata": {"bean_count": 1, "bean_load_failures": 0}}' \
  "$cp" "$extensions" > "$out"
"""

_HASH = "a" * 12


def _executable(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def _app(root: Path, project: str, web_xml: str = "<web-app/>") -> None:
    (root / "reactor").mkdir(exist_ok=True)
    (root / "reactor" / f"{project}-{_HASH}_masked--mod-1.0.jar").write_bytes(b"")
    web_inf = root / "corpus" / f"{project}@{_HASH}_masked" / "WebContent" / "WEB-INF"
    web_inf.mkdir(parents=True)
    (web_inf / "web.xml").write_text(web_xml)


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    jbt = tmp_path / "jbt"
    _executable(jbt / "python" / ".venv" / "bin" / "bean-registry", _BEAN_REGISTRY)
    _executable(jbt / "scripts" / "bytecode.sh", _BYTECODE_SH)
    monkeypatch.setenv("JBT_HOME", str(jbt))
    return tmp_path


def _run(monkeypatch: pytest.MonkeyPatch, root: Path, *args: str) -> None:
    argv = [
        "el-precompute-corpus",
        "--reactor-dir",
        str(root / "reactor"),
        "--corpus-root",
        str(root / "corpus"),
        "--out-dir",
        str(root / "out"),
        "--workers",
        "1",
        *args,
    ]
    monkeypatch.setattr(sys, "argv", argv)
    main()


def _done_counts(output: str) -> dict[str, int]:
    (line,) = [l for l in output.splitlines() if l.startswith("Done: ")]
    return ast.literal_eval(line.removeprefix("Done: "))


def _map(root: Path, project: str) -> Path:
    return root / "out" / f"{project}@{_HASH}_masked.json"


def test_writes_one_map_per_web_app_and_skips_apps_with_nothing_to_map(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    _app(root, "good")
    _app(root, "nobeans", "<web-app>NOBEANS</web-app>")
    (root / "reactor" / f"nosource-{_HASH}_masked--mod-1.0.jar").write_bytes(b"")
    extra_cp = root / "extra-cp.jsonl"
    good_jar = f"good-{_HASH}_masked--mod-1.0.jar"
    extra_cp.write_text(json.dumps({"jar": good_jar, "extra_jars": ["/x/a.jar"]}))

    _run(
        monkeypatch,
        root,
        "--extra-cp",
        str(extra_cp),
        "--platform-cp",
        "/p/servlet.jar:/p/jsf.jar",
        "--extensions",
        "xhtml",
    )

    written = json.loads(_map(root, "good").read_text())
    assert (written["cp"], written["extensions"]) == (
        f"{root}/reactor/{good_jar}:/x/a.jar:/p/servlet.jar:/p/jsf.jar",
        "xhtml",
    )
    assert [p.name for p in (root / "out").iterdir()] == [_map(root, "good").name]
    assert _done_counts(capsys.readouterr().out) == {
        "OK": 1,
        "NO_BEANS": 1,
        "NO_SOURCE": 1,
    }


def test_rerun_skips_apps_whose_map_exists(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    _app(root, "good")
    _run(monkeypatch, root)
    capsys.readouterr()
    _run(monkeypatch, root)
    assert _done_counts(capsys.readouterr().out) == {"SKIP": 1}


def test_bean_registry_failure_exits_nonzero_and_writes_no_map(
    root: Path, monkeypatch: pytest.MonkeyPatch
):
    _app(root, "broken", "<web-app>BADBEANS</web-app>")
    with pytest.raises(SystemExit) as exit_info:
        _run(monkeypatch, root)
    assert exit_info.value.code == 1
    assert not (root / "out").exists() or list((root / "out").iterdir()) == []
