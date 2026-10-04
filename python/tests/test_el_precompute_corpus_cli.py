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


def _executable(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


# Jar filenames and their source directory names are deliberately unrelated
# strings (no shared prefix, hash, or suffix) -- el-precompute-corpus must
# resolve one to the other purely via the supplied map, never by pattern.
def _app(
    root: Path, jar_name: str, source_dir: str, web_xml: str = "<web-app/>"
) -> None:
    (root / "reactor").mkdir(exist_ok=True)
    (root / "reactor" / f"{jar_name}.jar").write_bytes(b"")
    web_inf = root / "corpus" / source_dir / "WebContent" / "WEB-INF"
    web_inf.mkdir(parents=True)
    (web_inf / "web.xml").write_text(web_xml)


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    jbt = tmp_path / "jbt"
    _executable(jbt / "python" / ".venv" / "bin" / "bean-registry", _BEAN_REGISTRY)
    _executable(jbt / "scripts" / "bytecode.sh", _BYTECODE_SH)
    monkeypatch.setenv("JBT_HOME", str(jbt))
    return tmp_path


def _write_jar_to_source_map(root: Path, mapping: dict[str, str]) -> Path:
    path = root / "jar-to-source.jsonl"
    path.write_text(
        "\n".join(
            json.dumps({"jar": f"{jar}.jar", "sources": [source]})
            for jar, source in mapping.items()
        )
    )
    return path


def _run(
    monkeypatch: pytest.MonkeyPatch, root: Path, jar_to_source_map: Path, *args: str
) -> None:
    argv = [
        "el-precompute-corpus",
        "--reactor-dir",
        str(root / "reactor"),
        "--corpus-root",
        str(root / "corpus"),
        "--jar-to-source-map",
        str(jar_to_source_map),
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


def _map(root: Path, jar_name: str) -> Path:
    return root / "out" / f"{jar_name}.json"


def test_writes_one_map_per_web_app_and_skips_apps_with_nothing_to_map(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    _app(root, "good", "src-for-good")
    _app(root, "nobeans", "src-for-nobeans", "<web-app>NOBEANS</web-app>")
    (root / "reactor" / "nosource.jar").write_bytes(b"")
    jar_to_source_map = _write_jar_to_source_map(
        root, {"good": "src-for-good", "nobeans": "src-for-nobeans"}
    )
    extra_cp = root / "extra-cp.jsonl"
    extra_cp.write_text(json.dumps({"jar": "good.jar", "extra_jars": ["/x/a.jar"]}))

    _run(
        monkeypatch,
        root,
        jar_to_source_map,
        "--extra-cp",
        str(extra_cp),
        "--platform-cp",
        "/p/servlet.jar:/p/jsf.jar",
        "--extensions",
        "xhtml",
    )

    written = json.loads(_map(root, "good").read_text())
    assert (written["cp"], written["extensions"]) == (
        f"{root}/reactor/good.jar:/x/a.jar:/p/servlet.jar:/p/jsf.jar",
        "xhtml",
    )
    assert [p.name for p in (root / "out").iterdir()] == [_map(root, "good").name]
    assert _done_counts(capsys.readouterr().out) == {
        "OK": 1,
        "NO_BEANS": 1,
        "NOT_IN_MAP": 1,
    }


def test_rerun_skips_apps_whose_map_exists(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    _app(root, "good", "src-for-good")
    jar_to_source_map = _write_jar_to_source_map(root, {"good": "src-for-good"})
    _run(monkeypatch, root, jar_to_source_map)
    capsys.readouterr()
    _run(monkeypatch, root, jar_to_source_map)
    assert _done_counts(capsys.readouterr().out) == {"SKIP": 1}


def test_bean_registry_failure_exits_nonzero_and_writes_no_map(
    root: Path, monkeypatch: pytest.MonkeyPatch
):
    _app(root, "broken", "src-for-broken", "<web-app>BADBEANS</web-app>")
    jar_to_source_map = _write_jar_to_source_map(root, {"broken": "src-for-broken"})
    with pytest.raises(SystemExit) as exit_info:
        _run(monkeypatch, root, jar_to_source_map)
    assert exit_info.value.code == 1
    assert not (root / "out").exists() or list((root / "out").iterdir()) == []


def test_warns_about_jars_missing_from_the_map_and_mapped_directories_that_do_not_exist(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    _app(root, "good", "src-for-good")
    (root / "reactor" / "unmapped.jar").write_bytes(b"")
    (root / "reactor" / "dangling.jar").write_bytes(b"")
    (root / "reactor" / "empty.jar").write_bytes(b"")
    map_file = root / "jar-to-source.jsonl"
    map_file.write_text(
        "\n".join(
            [
                json.dumps({"jar": "good.jar", "sources": ["src-for-good"]}),
                json.dumps({"jar": "dangling.jar", "sources": ["no-such-dir"]}),
                json.dumps({"jar": "empty.jar"}),
            ]
        )
    )

    _run(monkeypatch, root, map_file)

    warnings = sorted(
        line for line in capsys.readouterr().out.splitlines() if "WARNING" in line
    )
    assert warnings == [
        f"WARNING dangling.jar: mapped source 'no-such-dir' does not exist under {root / 'corpus'}",
        "WARNING empty.jar has no sources in the jar-to-source map",
        "WARNING unmapped.jar is not in the jar-to-source map",
    ]


def test_a_jar_mapped_to_two_web_apps_fails_the_run_and_names_both(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    _app(root, "twin", "src-one")
    web_inf = root / "corpus" / "src-two" / "WebContent" / "WEB-INF"
    web_inf.mkdir(parents=True)
    (web_inf / "web.xml").write_text("<web-app/>")
    map_file = root / "jar-to-source.jsonl"
    map_file.write_text(
        json.dumps({"jar": "twin.jar", "sources": ["src-one", "src-two"]})
    )

    with pytest.raises(SystemExit) as exit_info:
        _run(monkeypatch, root, map_file)

    out = capsys.readouterr().out
    assert exit_info.value.code == 1
    assert _done_counts(out) == {"MULTIPLE_WEB": 1}
    assert "src-one/WebContent" in out and "src-two/WebContent" in out
    assert not (root / "out").exists()


def test_force_rebuilds_maps_that_already_exist(
    root: Path, monkeypatch: pytest.MonkeyPatch
):
    _app(root, "good", "src-for-good")
    map_file = _write_jar_to_source_map(root, {"good": "src-for-good"})
    _run(monkeypatch, root, map_file)
    extra_cp = root / "extra-cp.jsonl"
    extra_cp.write_text(json.dumps({"jar": "good.jar", "extra_jars": ["/x/a.jar"]}))

    _run(monkeypatch, root, map_file, "--extra-cp", str(extra_cp))
    assert "/x/a.jar" not in _map(root, "good").read_text()

    _run(monkeypatch, root, map_file, "--extra-cp", str(extra_cp), "--force")
    assert "/x/a.jar" in _map(root, "good").read_text()
