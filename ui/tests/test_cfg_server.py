import json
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

    with patch.object(cfg_server, "run_java_src_cfg", return_value=_fake_cfg("com.example.Foo", "bar")), \
         patch.object(cfg_server, "run_symbol_types", return_value=_fake_symbols("com.example.Foo", "bar")), \
         patch.object(cfg_server, "render_svg", return_value=FAKE_SVG):
        client = TestClient(app)
        response = client.get("/cfg?class=com.example.Foo&method=bar")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]


def test_cfg_response_contains_inline_svg(tmp_path):
    _make_source(tmp_path, "com.example.Foo")
    configure(tmp_path, [])

    with patch.object(cfg_server, "run_java_src_cfg", return_value=_fake_cfg("com.example.Foo", "bar")), \
         patch.object(cfg_server, "run_symbol_types", return_value=_fake_symbols("com.example.Foo", "bar")), \
         patch.object(cfg_server, "render_svg", return_value=FAKE_SVG):
        client = TestClient(app)
        response = client.get("/cfg?class=com.example.Foo&method=bar")

    assert "<svg" in response.text
    assert "<img" not in response.text


def test_unknown_class_returns_no_cfg_page(tmp_path):
    configure(tmp_path, [])
    client = TestClient(app)
    response = client.get("/cfg?class=com.example.Unknown&method=bar")
    assert response.status_code == 200
    assert "Source file not found" in response.text


def test_interface_method_returns_no_cfg_page(tmp_path):
    _make_source(tmp_path, "com.example.Foo")
    configure(tmp_path, [])

    with patch.object(
        cfg_server,
        "run_java_src_cfg",
        side_effect=RuntimeError("java-src-cfg failed for com.example.Foo.abstractMethod"),
    ):
        client = TestClient(app)
        response = client.get("/cfg?class=com.example.Foo&method=abstractMethod")

    assert response.status_code == 200
    assert "java-src-cfg failed for com.example.Foo.abstractMethod" in response.text


def test_interface_method_shows_concrete_impls(tmp_path):
    _make_source(tmp_path, "com.example.IFoo")
    cg_index = {("com.example.Caller", "go", 5): [("com.example.FooImpl", "abstractMethod")]}
    configure(tmp_path, [], cg_index)

    with patch.object(cfg_server, "run_java_src_cfg", side_effect=RuntimeError("java-src-cfg failed")):
        client = TestClient(app)
        response = client.get("/cfg?class=com.example.IFoo&method=abstractMethod")

    assert response.status_code == 200
    assert "com.example.FooImpl" in response.text
    assert "/cfg?class=com.example.FooImpl" in response.text


def test_bad_line_shows_real_error_not_hardcoded_reason(tmp_path):
    """A --line that matches no declaration is a distinct failure from 'no body' (interface /
    abstract method); the page must show the real java-src-cfg error, not the hardcoded
    'interface or abstract method' string that used to cover every RuntimeError."""
    src = tmp_path / "com" / "example" / "Foo.java"
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text(
        "package com.example;\n"
        "class Foo {\n"
        "    void bar() { return; }\n"
        "}\n"
    )
    configure(tmp_path, [])

    client = TestClient(app)
    response = client.get("/cfg?class=com.example.Foo&method=bar&line=999")

    assert response.status_code == 200
    assert "No com.example.Foo.bar declaration starts at line 999" in response.text
    assert "interface or abstract method" not in response.text


def test_render_svg_failure_returns_500(tmp_path):
    _make_source(tmp_path, "com.example.Foo")
    configure(tmp_path, [])

    with patch.object(cfg_server, "run_java_src_cfg", return_value=_fake_cfg("com.example.Foo", "bar")), \
         patch.object(cfg_server, "run_symbol_types", return_value=_fake_symbols("com.example.Foo", "bar")), \
         patch.object(cfg_server, "render_svg", side_effect=RuntimeError("dot failed")):
        client = TestClient(app)
        response = client.get("/cfg?class=com.example.Foo&method=bar")

    assert response.status_code == 500


def test_symbol_types_failure_still_renders(tmp_path):
    _make_source(tmp_path, "com.example.Foo")
    configure(tmp_path, [])

    with patch.object(cfg_server, "run_java_src_cfg", return_value=_fake_cfg("com.example.Foo", "bar")), \
         patch.object(cfg_server, "run_symbol_types", return_value={"class": "com.example.Foo", "methods": []}), \
         patch.object(cfg_server, "render_svg", return_value=FAKE_SVG):
        client = TestClient(app)
        response = client.get("/cfg?class=com.example.Foo&method=bar")

    assert response.status_code == 200


def test_parse_sig_extracts_class_and_method():
    from cfg_lookup import parse_sig
    assert parse_sig("<com.example.Foo: void bar()>") == ("com.example.Foo", "bar")


def test_parse_sig_with_params():
    from cfg_lookup import parse_sig
    assert parse_sig("<com.example.Foo: int compute(java.lang.String, int)>") == ("com.example.Foo", "compute")


def test_load_callgraph_index(tmp_path):
    from cfg_lookup import load_callgraph_index
    cg_file = tmp_path / "cg.json"
    cg_file.write_text(json.dumps({
        "callsites": {
            "<com.example.Foo: void bar()>": {
                "<com.example.Baz: void qux()>": [{"stmtId": "<com.example.Foo: void bar()>#s0", "line": 42}]
            }
        }
    }))
    index = load_callgraph_index(cg_file)
    assert index[("com.example.Foo", "bar", 42)] == [("com.example.Baz", "qux")]


def test_load_callgraph_index_indexes_every_call_site(tmp_path):
    """A callee invoked from two lines must produce two index entries, one per line --
    collapsing to a single (lowest) line loses the hyperlink for the second call site."""
    from cfg_lookup import load_callgraph_index
    cg_file = tmp_path / "cg.json"
    cg_file.write_text(json.dumps({
        "callsites": {
            "<com.example.Foo: void bar()>": {
                "<com.example.Baz: void qux()>": [
                    {"stmtId": "<com.example.Foo: void bar()>#s0", "line": 10},
                    {"stmtId": "<com.example.Foo: void bar()>#s1", "line": 20},
                ]
            }
        }
    }))
    index = load_callgraph_index(cg_file)
    assert index[("com.example.Foo", "bar", 10)] == [("com.example.Baz", "qux")]
    assert index[("com.example.Foo", "bar", 20)] == [("com.example.Baz", "qux")]


def test_load_callgraph_index_two_call_sites_same_line_are_both_indexed(tmp_path):
    """Two invokes of the SAME callee on ONE line are two call sites, distinguishable only by
    stmtId; both must resolve under the same (class, method, line) index key."""
    from cfg_lookup import load_callgraph_index
    cg_file = tmp_path / "cg.json"
    cg_file.write_text(json.dumps({
        "callsites": {
            "<com.example.Foo: void bar()>": {
                "<com.example.Baz: void qux()>": [
                    {"stmtId": "<com.example.Foo: void bar()>#s0", "line": 42},
                    {"stmtId": "<com.example.Foo: void bar()>#s1", "line": 42},
                ]
            }
        }
    }))
    index = load_callgraph_index(cg_file)
    assert index[("com.example.Foo", "bar", 42)] == [
        ("com.example.Baz", "qux"),
        ("com.example.Baz", "qux"),
    ]


def test_callgraph_endpoint_uses_cg(tmp_path):
    _make_source(tmp_path, "com.example.Foo")
    _make_source(tmp_path, "com.example.ServiceImpl")
    cg_index = {("com.example.Foo", "bar", 1): [("com.example.ServiceImpl", "process")]}
    configure(tmp_path, [], cg_index)

    with patch.object(cfg_server, "run_java_src_cfg", return_value=_fake_cfg("com.example.Foo", "bar")), \
         patch.object(cfg_server, "run_symbol_types", return_value=_fake_symbols("com.example.Foo", "bar")), \
         patch.object(cfg_server, "render_svg", return_value=FAKE_SVG):
        client = TestClient(app)
        response = client.get("/cfg?class=com.example.Foo&method=bar")

    assert response.status_code == 200


def test_find_concrete_implementations_returns_unique():
    from cfg_lookup import find_concrete_implementations
    index = {
        ("A", "m", 1): [("ImplX", "process"), ("ImplY", "process")],
        ("B", "n", 2): [("ImplX", "process")],  # duplicate callee
    }
    result = find_concrete_implementations(index, "process")
    assert ("ImplX", "process") in result
    assert ("ImplY", "process") in result
    assert result.count(("ImplX", "process")) == 1


def test_find_concrete_implementations_finds_caller_keys():
    """Caller keys (concrete method bodies) are the primary implementation source."""
    from cfg_lookup import find_concrete_implementations
    index = {
        ("IFoo", "caller", 5): [("IFoo", "process")],
        ("ConcreteImpl", "process", 1): [("Dep", "helper")],
    }
    result = find_concrete_implementations(index, "process")
    assert ("ConcreteImpl", "process") in result
    assert ("IFoo", "process") in result
    assert result.count(("ConcreteImpl", "process")) == 1


# ── overload disambiguation ───────────────────────────────────────────────────

def test_disambiguation_page_shown_for_multiple_overloads(tmp_path):
    _make_source(tmp_path, "com.example.Foo")
    configure(tmp_path, [])

    with patch.object(cfg_server, "find_overload_lines", return_value=[5, 12]):
        client = TestClient(app)
        response = client.get("/cfg?class=com.example.Foo&method=bar")

    assert response.status_code == 200
    assert "disambiguate" in response.text or "overload" in response.text.lower()
    assert "line=5" in response.text
    assert "line=12" in response.text


def test_no_disambiguation_for_single_overload(tmp_path):
    _make_source(tmp_path, "com.example.Foo")
    configure(tmp_path, [])

    with patch.object(cfg_server, "find_overload_lines", return_value=[5]), \
         patch.object(cfg_server, "run_java_src_cfg", return_value=_fake_cfg("com.example.Foo", "bar")), \
         patch.object(cfg_server, "run_symbol_types", return_value=_fake_symbols("com.example.Foo", "bar")), \
         patch.object(cfg_server, "render_svg", return_value=FAKE_SVG):
        client = TestClient(app)
        response = client.get("/cfg?class=com.example.Foo&method=bar")

    assert response.status_code == 200
    assert "<svg" in response.text


def test_line_param_bypasses_disambiguation(tmp_path):
    _make_source(tmp_path, "com.example.Foo")
    configure(tmp_path, [])

    with patch.object(cfg_server, "run_java_src_cfg", return_value=_fake_cfg("com.example.Foo", "bar")) as mock_run, \
         patch.object(cfg_server, "run_symbol_types", return_value=_fake_symbols("com.example.Foo", "bar")), \
         patch.object(cfg_server, "render_svg", return_value=FAKE_SVG):
        client = TestClient(app)
        response = client.get("/cfg?class=com.example.Foo&method=bar&line=5")

    assert response.status_code == 200
    mock_run.assert_called_once()
    _, kwargs = mock_run.call_args
    assert kwargs.get("line") == 5 or mock_run.call_args[0][3] == 5
