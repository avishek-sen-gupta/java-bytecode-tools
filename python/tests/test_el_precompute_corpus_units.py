"""el-precompute-corpus: the pure pieces and the timeout path."""

import stat
from pathlib import Path

import pytest

from org.mojo.tools.j2ee import el_precompute_corpus as el
from org.mojo.tools.j2ee.el_precompute_corpus import (
    Status,
    _classpath,
    _no_bean_loaded,
    _webcontent_roots,
    load_jar_to_source,
)


def test_classpath_is_jar_then_extras_then_platform_jars_skipping_empty_entries():
    assert _classpath(Path("/r/a.jar"), ["/x.jar"], "/p/one.jar::/p/two.jar:") == (
        "/r/a.jar:/x.jar:/p/one.jar:/p/two.jar"
    )
    assert _classpath(Path("/r/a.jar"), [], "") == "/r/a.jar"


def test_no_bean_loaded_only_when_there_are_beans_and_every_one_failed():
    assert [
        _no_bean_loaded(meta)
        for meta in (
            {"bean_count": 2, "bean_load_failures": 2},
            {"bean_count": 2, "bean_load_failures": 1},
            {"bean_count": 0, "bean_load_failures": 0},
            {},
        )
    ] == [True, False, False, False]


def test_status_failures_are_exactly_the_ones_that_fail_the_run():
    assert {s for s in Status if s.fails_the_run} == {
        Status.FAIL_BEANS,
        Status.FAIL_EL,
        Status.FAIL_CP,
        Status.MULTIPLE_WEB,
        Status.TIMEOUT,
    }


def test_unmapped_jars_warn_but_do_not_fail_the_run():
    assert not Status.NOT_IN_MAP.fails_the_run
    assert not Status.NO_SOURCE.fails_the_run


def test_webcontent_roots_lists_every_webcontent_with_a_web_xml_in_sorted_order(
    tmp_path: Path,
):
    for module, has_web_xml in (("b", True), ("a", True), ("c", False)):
        web_inf = tmp_path / module / "WebContent" / "WEB-INF"
        web_inf.mkdir(parents=True)
        if has_web_xml:
            (web_inf / "web.xml").write_text("<web-app/>")
    assert _webcontent_roots([tmp_path]) == (
        tmp_path / "a" / "WebContent",
        tmp_path / "b" / "WebContent",
    )
    assert _webcontent_roots([tmp_path / "nowhere"]) == ()


def test_el_precompute_that_outlives_its_timeout_is_a_timeout_and_leaves_no_map(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    jbt = tmp_path / "jbt"
    for path, body in (
        (
            jbt / "python" / ".venv" / "bin" / "bean-registry",
            "#!/bin/sh\necho '{}' > \"$4\"\n",
        ),
        (jbt / "scripts" / "bytecode.sh", "#!/bin/sh\nsleep 5\n"),
    ):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(body)
        path.chmod(path.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("JBT_HOME", str(jbt))
    monkeypatch.setattr(el, "EL_TIMEOUT_S", 0.3)
    web_inf = tmp_path / "corpus" / "src-for-app" / "WebContent" / "WEB-INF"
    web_inf.mkdir(parents=True)
    (web_inf / "web.xml").write_text("<web-app/>")
    jar = tmp_path / "app.jar"

    status = el._build_one_app(
        jar,
        tmp_path / "corpus",
        tmp_path / "out",
        {},
        {"app.jar": ["src-for-app"]},
        str(jbt / "python"),
    ).status

    assert (status, list((tmp_path / "out").iterdir())) == (Status.TIMEOUT, [])


def _map_file(tmp_path: Path, *rows: str) -> str:
    path = tmp_path / "jar-to-source.jsonl"
    path.write_text("\n".join(rows) + "\n")
    return str(path)


def test_load_jar_to_source_maps_each_jar_to_its_sources_ignoring_blank_lines(
    tmp_path: Path,
):
    path = _map_file(
        tmp_path,
        '{"jar": "a.jar", "sources": ["one", "two"]}',
        "",
        '{"jar": "b.jar", "sources": ["three"]}',
    )
    assert load_jar_to_source(path) == {"a.jar": ["one", "two"], "b.jar": ["three"]}


def test_load_jar_to_source_keeps_a_row_with_no_sources_as_an_empty_list(
    tmp_path: Path,
):
    path = _map_file(tmp_path, '{"jar": "a.jar"}', '{"jar": "b.jar", "sources": []}')
    assert load_jar_to_source(path) == {"a.jar": [], "b.jar": []}


def test_load_jar_to_source_refuses_a_jar_that_has_more_than_one_row(tmp_path: Path):
    path = _map_file(
        tmp_path,
        '{"jar": "a.jar", "sources": ["one"]}',
        '{"jar": "b.jar", "sources": ["two"]}',
        '{"jar": "a.jar", "sources": ["three"]}',
    )
    with pytest.raises(SystemExit) as exit_info:
        load_jar_to_source(path)
    assert "a.jar" in str(exit_info.value.code) and "b.jar" not in str(
        exit_info.value.code
    )


def test_load_jar_to_source_refuses_a_row_without_a_jar(tmp_path: Path):
    path = _map_file(tmp_path, '{"sources": ["one"]}')
    with pytest.raises(SystemExit) as exit_info:
        load_jar_to_source(path)
    assert "jar" in str(exit_info.value.code)
