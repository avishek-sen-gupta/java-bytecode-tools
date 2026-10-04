# tests/test_el_precompute_corpus.py
import pathlib
from unittest.mock import MagicMock, patch

from org.mojo.tools.j2ee.el_precompute_corpus import (
    _build_one_app,
    Status,
)


def _web_app(tmp_path):
    jar = tmp_path / "widgetapp.jar"
    source_name = "widgetapp-WidgetCorp@4588e9d4fa7_masked"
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
        status, _ = _build_one_app(
            jar, corpus, out_dir, {}, jar_to_source, str(tmp_path)
        )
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


def test_build_one_app_reports_no_source_when_jar_is_absent_from_the_map(
    tmp_path, monkeypatch
):
    """el-precompute-corpus must not fall back to guessing a source directory
    from the JAR's filename -- a JAR missing from the caller-supplied map is
    exactly as unresolved as one whose mapped directories don't exist."""
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    jar, corpus, out_dir = (
        tmp_path / "widgetapp.jar",
        tmp_path / "corpus",
        tmp_path / "out",
    )
    corpus.mkdir()
    status, _ = _build_one_app(jar, corpus, out_dir, {}, {}, str(tmp_path))
    assert status == Status.NO_SOURCE


def test_build_one_app_reports_no_source_when_every_mapped_directory_is_missing(
    tmp_path, monkeypatch
):
    """The map pointing at directories that don't actually exist under
    corpus_root is a legitimate miss, not a crash."""
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    jar, corpus, out_dir = (
        tmp_path / "widgetapp.jar",
        tmp_path / "corpus",
        tmp_path / "out",
    )
    corpus.mkdir()
    jar_to_source = {jar.name: ["no-such-directory"]}
    status, _ = _build_one_app(jar, corpus, out_dir, {}, jar_to_source, str(tmp_path))
    assert status == Status.NO_SOURCE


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
        status, _ = _build_one_app(
            jar, corpus, tmp_path / "out", {}, jar_to_source, str(tmp_path)
        )
    assert status == Status.OK
