import copy
import re
import shutil
from pathlib import Path

import pytest

from cfg_dot import build_dot, render_svg

# ── helpers ───────────────────────────────────────────────────────────────────


def _trace(line: int, text: str = "service.save(x)") -> dict:
    return {
        "class": "com.example.Foo",
        "method": "bar",
        "blocks": [{"id": "b0", "stmts": [{"line": line, "text": text}]}],
        "edges": [],
        "regions": [],
    }


def _call(line: int, name: str, declaring_type: str) -> dict:
    resolved = (
        {
            "declaring_type": declaring_type,
            "signature": f"{name}()",
            "return_type": "void",
        }
        if declaring_type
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
    calls = [_call(10, "save", "")]
    dot = build_dot(_trace(10), calls, tmp_path)
    assert "HREF" not in dot
    assert "#888888" not in dot


def test_href_encodes_ampersand(tmp_path):
    _make_source(tmp_path, "com.example.Service")
    calls = [_call(10, "save", "com.example.Service")]
    dot = build_dot(_trace(10), calls, tmp_path)
    assert "&amp;" in dot
    assert "&method=" not in dot


def test_href_escapes_angle_brackets_in_method_name(tmp_path):
    """<init> and <clinit> must be HTML-escaped in HREF attributes."""
    _make_source(tmp_path, "com.example.Service")
    calls = [_call(10, "<init>", "com.example.Service")]
    dot = build_dot(_trace(10), calls, tmp_path)
    assert "&lt;init&gt;" in dot
    assert "<init>" not in dot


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


def test_cg_callee_with_source_gets_href(tmp_path):
    """Call graph callee whose source exists → clickable [ShortName] link TD."""
    _make_source(tmp_path, "com.example.ServiceImpl")
    cg_by_line = {10: [("com.example.ServiceImpl", "process")]}
    dot = build_dot(_trace(10), [], tmp_path, cg_by_line)
    assert 'HREF="/cfg?class=com.example.ServiceImpl&amp;method=process"' in dot
    assert "[ServiceImpl]" in dot


def test_multiple_cg_callees_all_get_links(tmp_path):
    """All CG callees with source get their own link TD."""
    _make_source(tmp_path, "com.example.ImplA")
    _make_source(tmp_path, "com.example.ImplB")
    cg_by_line = {10: [("com.example.ImplA", "run"), ("com.example.ImplB", "run")]}
    dot = build_dot(_trace(10), [], tmp_path, cg_by_line)
    assert "class=com.example.ImplA" in dot
    assert "class=com.example.ImplB" in dot
    assert "[ImplA]" in dot
    assert "[ImplB]" in dot


def test_cg_callee_no_source_is_grey(tmp_path):
    """Call graph callee with no local source → grey."""
    cg_by_line = {10: [("com.example.ServiceImpl", "process")]}
    dot = build_dot(_trace(10), [], tmp_path, cg_by_line)
    assert "HREF" not in dot
    assert "#888888" in dot


def test_cg_takes_priority_over_jp(tmp_path):
    """Call graph callee (concrete bytecode target) beats JP-resolved declared type."""
    _make_source(tmp_path, "com.example.Service")
    _make_source(tmp_path, "com.example.ServiceImpl")
    calls = [_call(10, "save", "com.example.Service")]
    cg_by_line = {10: [("com.example.ServiceImpl", "save")]}
    dot = build_dot(_trace(10), calls, tmp_path, cg_by_line)
    assert "class=com.example.ServiceImpl" in dot
    assert "class=com.example.Service&amp;" not in dot


def test_cg_on_different_line_ignored(tmp_path):
    """Call graph callee for a different line doesn't affect this statement."""
    _make_source(tmp_path, "com.example.ServiceImpl")
    cg_by_line = {99: [("com.example.ServiceImpl", "process")]}
    dot = build_dot(_trace(10), [], tmp_path, cg_by_line)
    assert "HREF" not in dot


def test_empty_cg_by_line_unchanged(tmp_path):
    """Empty cg_by_line produces same output as no call graph."""
    dot_without = build_dot(_trace(10), [], tmp_path)
    dot_with = build_dot(_trace(10), [], tmp_path, {})
    assert dot_without == dot_with


# ── clustering: a node may appear in at most one Graphviz cluster ─────────────

# Shapes where java-src-cfg emits nested/duplicated regions: a finally copy on an
# abrupt-exit path sits inside the enclosing try's span, and a nested try sits
# inside the outer one. If any block ends up in two regions, build_dot writes its
# node definition into two `subgraph cluster_N` blocks and dot aborts with
# "trouble in init_rank".
_REGION_HEAVY_SOURCES = {
    "break_under_finally": """\
class C { void m(int n){ while(n>0){ try { if(p()) break; a(); } finally { c(); } } d(); } }""",
    "return_under_finally": """\
class C { void m(){ try { a(); return; } finally { c(); } } }""",
    "nested_try_finally": """\
class C { void m(int n){ while(n>0){ try { try { break; } finally { i(); } } finally { o(); } } d(); } }""",
    "try_catch_finally_with_break": """\
class C { void m(int n){ o: for(;;){ try { if(a(n)) break o; w(n); } catch(E e){ log(e); } finally { c(n); } } d(); } }""",
}


def _cfg_trace(src: str) -> dict:
    import tree_sitter_java as tsjava
    from tree_sitter import Language, Parser

    from org.mojo.tools.java_src_cfg import build_method_cfg, cfg_to_json

    tree = Parser(Language(tsjava.language())).parse(src.encode())
    cfg = build_method_cfg(tree.root_node, src.encode(), "C", "m")
    return cfg_to_json(cfg)["trace"]


def _node_def_counts(dot_src: str) -> dict[str, int]:
    """Count node DEFINITIONS -- lines whose first token is a block id.

    Deliberately not a substring count: `B7 -> B8 [label="T"]` would otherwise
    register as a definition of B8.
    """
    counts: dict[str, int] = {}
    for line in dot_src.splitlines():
        match = re.match(r"\s*(B\d+)\s*\[", line)
        if match:
            counts[match.group(1)] = counts.get(match.group(1), 0) + 1
    return counts


@pytest.mark.parametrize(
    "src", _REGION_HEAVY_SOURCES.values(), ids=_REGION_HEAVY_SOURCES
)
def test_each_block_is_defined_exactly_once_in_dot(src, tmp_path):
    trace = _cfg_trace(src)
    counts = _node_def_counts(build_dot(trace, [], tmp_path))
    assert sorted(b for b, n in counts.items() if n > 1) == []


@pytest.mark.parametrize(
    "src", _REGION_HEAVY_SOURCES.values(), ids=_REGION_HEAVY_SOURCES
)
def test_every_block_gets_a_node_definition(src, tmp_path):
    trace = _cfg_trace(src)
    counts = _node_def_counts(build_dot(trace, [], tmp_path))
    assert {b["id"] for b in trace["blocks"]} == set(counts)


@pytest.mark.skipif(shutil.which("dot") is None, reason="graphviz not installed")
@pytest.mark.parametrize(
    "src", _REGION_HEAVY_SOURCES.values(), ids=_REGION_HEAVY_SOURCES
)
def test_graphviz_actually_renders(src, tmp_path):
    """The end-to-end guard: dot must not abort on the emitted source."""
    svg = render_svg(build_dot(_cfg_trace(src), [], tmp_path))
    assert svg.startswith("<?xml") or "<svg" in svg


# ── region clusters vs. inter-cluster cycles ─────────────────────────────────

# dot collapses each cluster to a virtual node to assign ranks, and that
# collapsed graph must be acyclic. A CFG whose loop back-edge spans two try
# regions makes it cyclic, and dot aborts with "trouble in init_rank". This is
# exactly what a Natural/CICS screen loop with per-screen try/catch produces.


def _trace_regions(blocks, edges, regions):
    return {
        "class": "C",
        "method": "m",
        "blocks": [
            {"id": b, "stmts": [{"line": i + 1, "text": f"s{i}();"}]}
            for i, b in enumerate(blocks)
        ],
        "edges": [{"fromBlock": a, "toBlock": b} for a, b in edges],
        "regions": regions,
    }


_SIMPLE = _trace_regions(
    ["B0", "B1", "B2", "B3"],
    [("B0", "B1"), ("B1", "B2"), ("B2", "B3")],
    [{"kind": "try", "blocks": ["B1"]}, {"kind": "catch:E", "blocks": ["B2"]}],
)

# Two distinct try regions with a loop back-edge running from the second into
# the first: try#1 -> try#2 -> try#1. This is the shape a screen loop with a
# per-iteration try/catch produces, and the one that made dot abort.
_LOOPING = _trace_regions(
    ["B0", "B1", "B2", "B3", "B4"],
    [("B0", "B1"), ("B1", "B3"), ("B3", "B2"), ("B2", "B4")],
    [
        {"kind": "try", "blocks": ["B1", "B2"]},
        {"kind": "try", "blocks": ["B3"]},
    ],
)


@pytest.mark.parametrize("trace", [_SIMPLE, _LOOPING], ids=["simple", "looping"])
def test_never_emits_graphviz_clusters(trace, tmp_path):
    """Regions ride on the nodes, never on subgraph clusters.

    dot's cluster layout aborts the entire drawing on CFG-shaped graphs -- with
    "trouble in init_rank" when the region graph is cyclic, and with other errors
    even when it is not. Regions are only a visual grouping, so they are not
    worth a rendering path that can refuse to draw anything at all.
    """
    assert "subgraph cluster_" not in build_dot(trace, [], tmp_path)


@pytest.mark.parametrize("trace", [_SIMPLE, _LOOPING], ids=["simple", "looping"])
def test_region_membership_is_shown_on_the_node(trace, tmp_path):
    dot = build_dot(trace, [], tmp_path)
    assert "[try]" in dot
    assert "steelblue" in dot  # the try tint


@pytest.mark.parametrize("trace", [_SIMPLE, _LOOPING], ids=["simple", "looping"])
def test_defines_each_block_exactly_once(trace, tmp_path):
    counts = _node_def_counts(build_dot(trace, [], tmp_path))
    assert {b["id"] for b in trace["blocks"]} == set(counts)
    assert sorted(b for b, n in counts.items() if n > 1) == []


@pytest.mark.skipif(shutil.which("dot") is None, reason="graphviz not installed")
@pytest.mark.parametrize("trace", [_SIMPLE, _LOOPING], ids=["simple", "looping"])
def test_renders(trace, tmp_path):
    assert "<svg" in render_svg(build_dot(trace, [], tmp_path))


@pytest.mark.skipif(shutil.which("dot") is None, reason="graphviz not installed")
def test_synchronized_in_try_in_loop_renders(tmp_path):
    """Regression: this graph's region GRAPH is acyclic, so a cycle check would
    happily cluster it -- and dot then dies with "source point not in any
    triangle". Only dropping clusters outright makes it render."""
    src = (
        "class C { void m(int n) { outer: for (;;) { try { synchronized (lk) { a(); } }"
        " catch (E e) { log(e); } } d(); } }"
    )
    assert "<svg" in render_svg(build_dot(_cfg_trace(src), [], tmp_path))
