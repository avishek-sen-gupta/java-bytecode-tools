# tests/test_el_precompute_corpus.py
import pathlib

from org.mojo.tools.j2ee.el_precompute_corpus import (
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
