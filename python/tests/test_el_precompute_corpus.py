# tests/test_el_precompute_corpus.py
import pathlib
from unittest.mock import MagicMock, patch

from org.mojo.tools.j2ee.el_precompute_corpus import (
    _build_one_app,
    Status,
)


def _web_app(tmp_path):
    jar = tmp_path / "widgetapp.jar"
    source_name = "widgetapp-src"
    wc = tmp_path / "corpus" / source_name / "WebContent"
    (wc / "WEB-INF").mkdir(parents=True)
    (wc / "WEB-INF" / "web.xml").write_text("<web-app/>")
    jar_to_source = {jar.name: [source_name]}
    return jar, tmp_path / "corpus", tmp_path / "out", jar_to_source


def _fake_pipeline(el_output: str):
    """subprocess.run stand-in: bean-registry succeeds, el-precompute writes
    el_output to its --output path and succeeds."""

    def run(argv, **_):
        if "--output" in argv and "el-precompute" in argv:
            pathlib.Path(argv[argv.index("--output") + 1]).write_text(el_output)
        return MagicMock(returncode=0)

    return run


def _build(tmp_path, monkeypatch, el_output: str):
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    jar, corpus, out_dir, jar_to_source = _web_app(tmp_path)
    with patch(
        "org.mojo.tools.j2ee.el_precompute_corpus.subprocess.run",
        _fake_pipeline(el_output),
    ):
        status = _build_one_app(
            jar, corpus, out_dir, {}, jar_to_source, str(tmp_path)
        ).status
    return status, out_dir


def test_build_one_app_keeps_the_map_only_when_beans_loaded(tmp_path, monkeypatch):
    status, out_dir = _build(
        tmp_path,
        monkeypatch,
        '{"metadata": {"bean_count": 2, "bean_load_failures": 1}}',
    )
    assert status == Status.OK
    assert [p.name for p in out_dir.iterdir()] == ["widgetapp.json"]


def test_build_one_app_discards_a_map_where_no_bean_loaded(tmp_path, monkeypatch):
    status, out_dir = _build(
        tmp_path,
        monkeypatch,
        '{"metadata": {"bean_count": 2, "bean_load_failures": 2}}',
    )
    assert (status, list(out_dir.iterdir())) == (Status.FAIL_CP, [])


def test_build_one_app_discards_an_unreadable_map(tmp_path, monkeypatch):
    status, out_dir = _build(tmp_path, monkeypatch, "not json")
    assert (status, list(out_dir.iterdir())) == (Status.FAIL_EL, [])


def _unmapped(tmp_path, monkeypatch, jar_to_source):
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    corpus = tmp_path / "corpus"
    corpus.mkdir()
    return _build_one_app(
        tmp_path / "widgetapp.jar",
        corpus,
        tmp_path / "out",
        {},
        jar_to_source,
        str(tmp_path),
    )


def test_build_one_app_warns_when_the_jar_is_absent_from_the_map(tmp_path, monkeypatch):
    """No fallback to guessing a source directory from the JAR's filename: the
    map is the only source of truth, so a JAR missing from it is reported."""
    result = _unmapped(tmp_path, monkeypatch, {})
    assert result.status == Status.NOT_IN_MAP
    assert result.warnings == ("widgetapp.jar is not in the jar-to-source map",)


def test_build_one_app_warns_when_the_jar_has_a_row_with_no_sources(
    tmp_path, monkeypatch
):
    result = _unmapped(tmp_path, monkeypatch, {"widgetapp.jar": []})
    assert result.status == Status.NO_SOURCE
    assert result.warnings == ("widgetapp.jar has no sources in the jar-to-source map",)


def test_build_one_app_warns_for_every_mapped_directory_that_does_not_exist(
    tmp_path, monkeypatch
):
    result = _unmapped(
        tmp_path, monkeypatch, {"widgetapp.jar": ["gone-one", "gone-two"]}
    )
    corpus = tmp_path / "corpus"
    assert result.status == Status.NO_SOURCE
    assert result.warnings == (
        f"widgetapp.jar: mapped source 'gone-one' does not exist under {corpus}",
        f"widgetapp.jar: mapped source 'gone-two' does not exist under {corpus}",
    )


def test_build_one_app_still_builds_from_the_existing_sources_and_warns_about_the_rest(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    jar, corpus, out_dir, jar_to_source = _web_app(tmp_path)
    jar_to_source[jar.name].append("gone")
    with patch(
        "org.mojo.tools.j2ee.el_precompute_corpus.subprocess.run",
        _fake_pipeline('{"metadata": {"bean_count": 1, "bean_load_failures": 0}}'),
    ):
        result = _build_one_app(jar, corpus, out_dir, {}, jar_to_source, str(tmp_path))
    assert result.status == Status.OK
    assert result.warnings == (
        f"widgetapp.jar: mapped source 'gone' does not exist under {corpus}",
    )


def test_build_one_app_combines_webcontent_and_src_roots_across_every_mapped_source(
    tmp_path, monkeypatch
):
    """A JAR built from more than one source project (a legacy multi-project
    build) must have its WebContent and java src roots searched for across
    every mapped directory, not just the first."""
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    jar = tmp_path / "widgetapp.jar"
    corpus = tmp_path / "corpus"
    # WebContent/web.xml lives only under the *second* mapped source --
    # proving the first one being WebContent-less isn't treated as NO_WEB.
    (corpus / "widget-core").mkdir(parents=True)
    wc = corpus / "widget-web" / "WebContent"
    (wc / "WEB-INF").mkdir(parents=True)
    (wc / "WEB-INF" / "web.xml").write_text("<web-app/>")
    jar_to_source = {jar.name: ["widget-core", "widget-web"]}

    with patch(
        "org.mojo.tools.j2ee.el_precompute_corpus.subprocess.run",
        _fake_pipeline('{"metadata": {"bean_count": 1, "bean_load_failures": 0}}'),
    ):
        status = _build_one_app(
            jar, corpus, tmp_path / "out", {}, jar_to_source, str(tmp_path)
        ).status
    assert status == Status.OK


def _web_root(path):
    (path / "WebContent" / "WEB-INF").mkdir(parents=True)
    (path / "WebContent" / "WEB-INF" / "web.xml").write_text("<web-app/>")
    return path / "WebContent"


def _two_web_apps(tmp_path, monkeypatch, first, second):
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    corpus = tmp_path / "corpus"
    roots = (_web_root(corpus / first), _web_root(corpus / second))
    ran = MagicMock()
    with patch("org.mojo.tools.j2ee.el_precompute_corpus.subprocess.run", ran):
        result = _build_one_app(
            tmp_path / "widgetapp.jar",
            corpus,
            tmp_path / "out",
            {},
            {"widgetapp.jar": [first, second]},
            str(tmp_path),
        )
    return result, roots, ran, tmp_path / "out"


def test_build_one_app_refuses_sources_that_hold_more_than_one_web_app(
    tmp_path, monkeypatch
):
    """Every mapped source contributes, but only one may be a web app: the
    tools it drives take a single web root, so any other would be silently
    dropped."""
    result, roots, ran, out_dir = _two_web_apps(
        tmp_path, monkeypatch, "widget-web", "widget-admin"
    )
    assert result.status == Status.MULTIPLE_WEB
    assert result.warnings == (
        f"widgetapp.jar has 2 web apps ({roots[0]}, {roots[1]}); "
        "map it to sources holding exactly one",
    )
    ran.assert_not_called()
    assert not out_dir.exists()


def test_build_one_app_refuses_one_source_that_holds_two_web_apps(
    tmp_path, monkeypatch
):
    """A nested second copy of a web app inside one source counts as well."""
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    corpus = tmp_path / "corpus"
    _web_root(corpus / "widget-web")
    _web_root(corpus / "widget-web" / "backup")
    result = _build_one_app(
        tmp_path / "widgetapp.jar",
        corpus,
        tmp_path / "out",
        {},
        {"widgetapp.jar": ["widget-web"]},
        str(tmp_path),
    )
    assert result.status == Status.MULTIPLE_WEB


def _build_again(tmp_path, monkeypatch, el_output: str, force: bool):
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    jar, corpus, out_dir, jar_to_source = _web_app(tmp_path)
    out_dir.mkdir()
    (out_dir / "widgetapp.json").write_text("old map")
    with patch(
        "org.mojo.tools.j2ee.el_precompute_corpus.subprocess.run",
        _fake_pipeline(el_output),
    ):
        result = _build_one_app(
            jar, corpus, out_dir, {}, jar_to_source, str(tmp_path), force=force
        )
    return result.status, (out_dir / "widgetapp.json").read_text()


def test_build_one_app_skips_an_existing_map_unless_forced(tmp_path, monkeypatch):
    fresh = '{"metadata": {"bean_count": 1, "bean_load_failures": 0}}'
    assert _build_again(tmp_path, monkeypatch, fresh, force=False) == (
        Status.SKIP,
        "old map",
    )


def test_build_one_app_forced_rebuilds_over_an_existing_map(tmp_path, monkeypatch):
    fresh = '{"metadata": {"bean_count": 1, "bean_load_failures": 0}}'
    assert _build_again(tmp_path, monkeypatch, fresh, force=True) == (Status.OK, fresh)


def test_build_one_app_forced_run_that_fails_leaves_no_old_map(tmp_path, monkeypatch):
    no_bean_loaded = '{"metadata": {"bean_count": 1, "bean_load_failures": 1}}'
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    jar, corpus, out_dir, jar_to_source = _web_app(tmp_path)
    out_dir.mkdir()
    (out_dir / "widgetapp.json").write_text("old map")
    with patch(
        "org.mojo.tools.j2ee.el_precompute_corpus.subprocess.run",
        _fake_pipeline(no_bean_loaded),
    ):
        result = _build_one_app(
            jar, corpus, out_dir, {}, jar_to_source, str(tmp_path), force=True
        )
    assert (result.status, list(out_dir.iterdir())) == (Status.FAIL_CP, [])


def test_build_one_app_forced_run_removes_the_old_map_of_a_jar_no_longer_mapped(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    (tmp_path / "corpus").mkdir()
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    (out_dir / "widgetapp.json").write_text("old map")
    result = _build_one_app(
        tmp_path / "widgetapp.jar",
        tmp_path / "corpus",
        out_dir,
        {},
        {},
        str(tmp_path),
        force=True,
    )
    assert (result.status, list(out_dir.iterdir())) == (Status.NOT_IN_MAP, [])
