from pathlib import Path
from unittest.mock import patch
import pytest
from fastapi.testclient import TestClient

import cfg_server
from cfg_server import app, configure


# ── fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def reset_config(tmp_path):
    configure(tmp_path, [])
    yield


def _make_source(tmp_path: Path, fqcn: str) -> Path:
    parts = fqcn.replace(".", "/")
    src = tmp_path / (parts + ".java")
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text(f"class {fqcn.split('.')[-1]} {{}}")
    return src


def _fake_cfg(cls: str, method: str) -> dict:
    return {
        "trace": {
            "class": cls,
            "method": method,
            "blocks": [{"id": "b0", "stmts": [{"line": 1, "text": "return 42;"}]}],
            "edges": [],
            "regions": [],
        }
    }


def _fake_symbols(cls: str, method: str) -> dict:
    return {
        "class": cls,
        "methods": [{"method": method, "symbols": [], "calls": []}],
    }


FAKE_SVG = "<svg xmlns='http://www.w3.org/2000/svg'><g></g></svg>"


# ── tests ─────────────────────────────────────────────────────────────────────

def test_cfg_returns_html(tmp_path):
    _make_source(tmp_path, "com.example.Foo")
    configure(tmp_path, [])

    with patch.object(cfg_server, "_run_java_src_cfg", return_value=_fake_cfg("com.example.Foo", "bar")), \
         patch.object(cfg_server, "_run_symbol_types", return_value=_fake_symbols("com.example.Foo", "bar")), \
         patch.object(cfg_server, "_render_svg", return_value=FAKE_SVG):
        client = TestClient(app)
        response = client.get("/cfg?class=com.example.Foo&method=bar")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_cfg_response_contains_inline_svg(tmp_path):
    _make_source(tmp_path, "com.example.Foo")
    configure(tmp_path, [])

    with patch.object(cfg_server, "_run_java_src_cfg", return_value=_fake_cfg("com.example.Foo", "bar")), \
         patch.object(cfg_server, "_run_symbol_types", return_value=_fake_symbols("com.example.Foo", "bar")), \
         patch.object(cfg_server, "_render_svg", return_value=FAKE_SVG):
        client = TestClient(app)
        response = client.get("/cfg?class=com.example.Foo&method=bar")

    assert "<svg" in response.text
    assert "<img" not in response.text


def test_unknown_class_returns_404(tmp_path):
    configure(tmp_path, [])
    client = TestClient(app)
    response = client.get("/cfg?class=com.example.Unknown&method=bar")
    assert response.status_code == 404


def test_failed_cfg_subprocess_returns_404(tmp_path):
    _make_source(tmp_path, "com.example.Foo")
    configure(tmp_path, [])

    with patch.object(cfg_server, "_run_java_src_cfg", side_effect=RuntimeError("java-src-cfg failed")):
        client = TestClient(app)
        response = client.get("/cfg?class=com.example.Foo&method=missingMethod")

    assert response.status_code == 404


def test_render_svg_failure_returns_500(tmp_path):
    _make_source(tmp_path, "com.example.Foo")
    configure(tmp_path, [])

    with patch.object(cfg_server, "_run_java_src_cfg", return_value=_fake_cfg("com.example.Foo", "bar")), \
         patch.object(cfg_server, "_run_symbol_types", return_value=_fake_symbols("com.example.Foo", "bar")), \
         patch.object(cfg_server, "_render_svg", side_effect=RuntimeError("dot failed")):
        client = TestClient(app)
        response = client.get("/cfg?class=com.example.Foo&method=bar")

    assert response.status_code == 500


def test_symbol_types_failure_still_renders(tmp_path):
    _make_source(tmp_path, "com.example.Foo")
    configure(tmp_path, [])

    with patch.object(cfg_server, "_run_java_src_cfg", return_value=_fake_cfg("com.example.Foo", "bar")), \
         patch.object(cfg_server, "_run_symbol_types", return_value={"class": "com.example.Foo", "methods": []}), \
         patch.object(cfg_server, "_render_svg", return_value=FAKE_SVG):
        client = TestClient(app)
        response = client.get("/cfg?class=com.example.Foo&method=bar")

    assert response.status_code == 200
