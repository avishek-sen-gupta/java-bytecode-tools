"""Tests for src_xcfg_to_dot: DOT rendering of src-xcfg's {root, nodes, edges} graph."""

import json
from pathlib import Path

from org.mojo.tools.src_xcfg_to_dot import (
    XcfgEdge,
    XcfgGraph,
    XcfgNode,
    edge_statement,
    node_statement,
    render_dot,
)

FIXTURE = Path(__file__).parent / "fixtures" / "src_xcfg_program.json"


def _node(node_id: str, kind: str, text: str = "", line: int = 0) -> XcfgNode:
    return {
        "id": node_id,
        "kind": kind,
        "method": "<demo.A: void m()>",
        "startLine": line,
        "text": text,
    }


def _edge(
    source: str, target: str, kind: str, category: str, detail: str = ""
) -> XcfgEdge:
    return {
        "from": source,
        "to": target,
        "kind": kind,
        "category": category,
        "detail": detail,
    }


def test_node_shapes_and_labels_follow_kind():
    assert node_statement(_node("m0:n2", "cond", "if (x > 0)", 5)) == (
        '  "m0:n2" [shape=diamond, label="5: if (x > 0)"];'
    )
    assert node_statement(_node("m0:n0", "entry", "void m()", 3)) == (
        '  "m0:n0" [shape=oval, label="3: void m()"];'
    )
    assert node_statement(_node("m0:n3", "stmt", 'log("a");', 6)) == (
        '  "m0:n3" [shape=box, label="6: log(\\"a\\");"];'
    )
    opaque: XcfgNode = {
        "id": "o0",
        "kind": "opaque",
        "method": "<java.lang.Math: int abs(int)>",
    }
    assert node_statement(opaque) == (
        '  "o0" [shape=box, style=filled, fillcolor=lightgrey, '
        'label="<java.lang.Math: int abs(int)>"];'
    )


def test_edge_labels_and_styles_follow_the_typed_category():
    assert edge_statement(_edge("a", "b", "flow", "sequential")) == '  "a" -> "b";'
    assert (
        edge_statement(_edge("a", "b", "flow", "true")) == '  "a" -> "b" [label="T"];'
    )
    assert (
        edge_statement(_edge("a", "b", "flow", "false")) == '  "a" -> "b" [label="F"];'
    )
    assert (
        edge_statement(_edge("a", "b", "flow", "next"))
        == '  "a" -> "b" [label="next"];'
    )
    assert edge_statement(_edge("a", "b", "flow", "case", '"a", "b"')) == (
        '  "a" -> "b" [label="case \\"a\\", \\"b\\""];'
    )
    assert (
        edge_statement(_edge("a", "b", "flow", "default"))
        == '  "a" -> "b" [label="default"];'
    )
    assert edge_statement(_edge("a", "b", "call", "call")) == (
        '  "a" -> "b" [color=red, style=dashed];'
    )
    assert edge_statement(_edge("a", "b", "return", "return")) == (
        '  "a" -> "b" [color=grey, style=dotted];'
    )
    assert edge_statement(_edge("a", "b", "flow", "exception", "java.lang.Error")) == (
        '  "a" -> "b" [label="exc:java.lang.Error", color=orange];'
    )
    assert edge_statement(_edge("a", "EXIT", "flow", "throw")) == (
        '  "a" -> "EXIT" [label="throw", color=orange];'
    )


def test_renders_real_tool_output_with_one_cluster_per_method():
    graph: XcfgGraph = json.loads(FIXTURE.read_text())

    dot = render_dot(graph)

    assert dot.startswith("digraph xcfg {\n")
    assert dot.rstrip().endswith("}")
    assert dot.count("subgraph cluster_") == 4
    assert 'label="<demo.App: double total(demo.Shape)>";' in dot
    assert '"m0:n2" -> "o0" [color=red, style=dashed];' in dot
    assert '"m1:n1" -> "m0:n2" [color=grey, style=dotted];' in dot
    assert '"o0" [shape=box, style=filled, fillcolor=lightgrey' in dot
    assert "8: return s.area() + Math.abs(-1);" in dot


def test_does_not_mutate_input():
    graph: XcfgGraph = json.loads(FIXTURE.read_text())
    before = json.dumps(graph, sort_keys=True)

    render_dot(graph)

    assert json.dumps(graph, sort_keys=True) == before
