# tests/test_el_precompute_corpus.py
import pathlib
from unittest.mock import MagicMock, patch

from org.mojo.tools.j2ee.el_precompute_corpus import (
    _build_one_app,
    _source_slug,
    _find_webcontent,
)


def test_source_slug_strips_module_suffix_and_replaces_dash_hash():
    jar = pathlib.Path("widgetapp-WidgetCorp-4588e9d4fa7_masked--WidgetModule-1.0.jar")
    assert _source_slug(jar) == "widgetapp-WidgetCorp@4588e9d4fa7_masked"


def test_source_slug_handles_mixed_case_module():
    jar = pathlib.Path("otherapp-OtherCorp-ad8edd921ae_masked--OtherGenModule-1.0.jar")
    assert _source_slug(jar) == "otherapp-OtherCorp@ad8edd921ae_masked"


def test_find_webcontent_returns_path_when_present(tmp_path):
    wc = tmp_path / "MyModule" / "WebContent"
    (wc / "WEB-INF").mkdir(parents=True)
    (wc / "WEB-INF" / "web.xml").write_text("<web-app/>")
    result = _find_webcontent(tmp_path)
    assert result == wc


def test_find_webcontent_returns_none_when_absent(tmp_path):
    (tmp_path / "src").mkdir()
    assert _find_webcontent(tmp_path) is None


def test_find_webcontent_requires_webxml(tmp_path):
    # WebContent without web.xml is not a valid JSF app root
    wc = tmp_path / "Module" / "WebContent"
    wc.mkdir(parents=True)
    assert _find_webcontent(tmp_path) is None


def _web_app(tmp_path):
    jar = tmp_path / "widgetapp-WidgetCorp-4588e9d4fa7_masked--WidgetModule-1.0.jar"
    wc = tmp_path / "corpus" / "widgetapp-WidgetCorp@4588e9d4fa7_masked" / "WebContent"
    (wc / "WEB-INF").mkdir(parents=True)
    (wc / "WEB-INF" / "web.xml").write_text("<web-app/>")
    return jar, tmp_path / "corpus", tmp_path / "out"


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
    jar, corpus, out_dir = _web_app(tmp_path)
    with patch(
        "org.mojo.tools.j2ee.el_precompute_corpus.subprocess.run",
        _fake_pipeline(el_output),
    ):
        status, _ = _build_one_app(jar, corpus, out_dir, {}, str(tmp_path))
    return status, out_dir


def test_build_one_app_keeps_the_map_only_when_beans_loaded(tmp_path, monkeypatch):
    status, out_dir = _build(
        tmp_path,
        monkeypatch,
        '{"metadata": {"bean_count": 2, "bean_load_failures": 1}}',
    )
    assert status == "OK"
    assert [p.name for p in out_dir.iterdir()] == [
        "widgetapp-WidgetCorp@4588e9d4fa7_masked.json"
    ]


def test_build_one_app_discards_a_map_where_no_bean_loaded(tmp_path, monkeypatch):
    status, out_dir = _build(
        tmp_path,
        monkeypatch,
        '{"metadata": {"bean_count": 2, "bean_load_failures": 2}}',
    )
    assert (status, list(out_dir.iterdir())) == ("FAIL_CP", [])


def test_build_one_app_discards_an_unreadable_map(tmp_path, monkeypatch):
    status, out_dir = _build(tmp_path, monkeypatch, "not json")
    assert (status, list(out_dir.iterdir())) == ("FAIL_EL", [])
