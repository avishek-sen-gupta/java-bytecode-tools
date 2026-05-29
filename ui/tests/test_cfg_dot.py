import copy
from pathlib import Path
import pytest
from cfg_dot import build_dot


# ── helpers ───────────────────────────────────────────────────────────────────

def _trace(line: int, text: str = "service.save(x)") -> dict:
    return {
        "class": "com.example.Foo",
        "method": "bar",
        "blocks": [{"id": "b0", "stmts": [{"line": line, "text": text}]}],
        "edges": [],
        "regions": [],
    }


def _call(line: int, name: str, declaring_type: str | None) -> dict:
    resolved = (
        {
            "declaring_type": declaring_type,
            "signature": f"{name}()",
            "return_type": "void",
        }
        if declaring_type is not None
        else None
    )
    return {"line": line, "col": 8, "name": name, "resolved": resolved}


def _make_source(tmp_path: Path, fqcn: str) -> None:
    parts = fqcn.replace(".", "/")
    src = tmp_path / (parts + ".java")
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text(f"class {fqcn.split('.')[-1]} {{}}")


# ── tests ─────────────────────────────────────────────────────────────────────

def test_plain_stmt_no_calls(tmp_path):
    dot = build_dot(_trace(10), [], tmp_path)
    assert "HREF" not in dot


def test_resolved_call_with_source_gets_href(tmp_path):
    _make_source(tmp_path, "com.example.Service")
    calls = [_call(10, "save", "com.example.Service")]
    dot = build_dot(_trace(10), calls, tmp_path)
    assert 'HREF="/cfg?class=com.example.Service&amp;method=save"' in dot


def test_resolved_call_no_source_is_grey(tmp_path):
    calls = [_call(10, "save", "com.example.Service")]
    dot = build_dot(_trace(10), calls, tmp_path)
    assert "HREF" not in dot
    assert "#888888" in dot


def test_unresolved_call_leaves_stmt_plain(tmp_path):
    calls = [_call(10, "save", None)]
    dot = build_dot(_trace(10), calls, tmp_path)
    assert "HREF" not in dot
    assert "#888888" not in dot


def test_href_encodes_ampersand(tmp_path):
    _make_source(tmp_path, "com.example.Service")
    calls = [_call(10, "save", "com.example.Service")]
    dot = build_dot(_trace(10), calls, tmp_path)
    assert "&amp;" in dot
    assert "&method=" not in dot


def test_stmt_on_different_line_is_plain(tmp_path):
    _make_source(tmp_path, "com.example.Service")
    calls = [_call(99, "save", "com.example.Service")]
    dot = build_dot(_trace(10), calls, tmp_path)
    assert "HREF" not in dot


def test_inner_class_resolves_to_outer_source(tmp_path):
    _make_source(tmp_path, "com.example.Outer")
    calls = [_call(10, "doIt", "com.example.Outer$Inner")]
    dot = build_dot(_trace(10), calls, tmp_path)
    assert 'HREF="/cfg?class=com.example.Outer$Inner&amp;method=doIt"' in dot


def test_does_not_mutate_input(tmp_path):
    _make_source(tmp_path, "com.example.Service")
    trace = _trace(10)
    calls = [_call(10, "save", "com.example.Service")]
    original_trace = copy.deepcopy(trace)
    original_calls = copy.deepcopy(calls)
    build_dot(trace, calls, tmp_path)
    assert trace == original_trace
    assert calls == original_calls
