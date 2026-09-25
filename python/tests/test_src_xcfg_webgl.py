"""Tests for src_xcfg_webgl: a src-xcfg graph as a WebGL (sigma.js) page."""

import json
import re

from org.mojo.tools.src_xcfg_webgl import (
    build_webgl_graph,
    minimal_dot,
    parse_plain_layout,
    render_webgl,
)

ROOT = "<demo.A: void run()>"
GRAPH = {
    "root": ROOT,
    "nodes": [
        {
            "id": "m0:n0",
            "kind": "entry",
            "method": ROOT,
            "startLine": 3,
            "text": "void run()",
        },
        {
            "id": "m0:n2",
            "kind": "cond",
            "method": ROOT,
            "startLine": 4,
            "text": "if (" + "x" * 70 + ")",
        },
        {"id": "o0", "kind": "opaque", "method": "<lib.X: void y()>"},
    ],
    "edges": [
        {
            "from": "m0:n0",
            "to": "m0:n2",
            "kind": "flow",
            "category": "sequential",
            "detail": "",
        },
        {"from": "m0:n2", "to": "o0", "kind": "call", "category": "call", "detail": ""},
        {
            "from": "m0:n2",
            "to": "gone",
            "kind": "flow",
            "category": "true",
            "detail": "",
        },
    ],
}


def test_layout_input_is_structure_only_with_quoted_ids():
    assert minimal_dot(
        {
            "root": "",
            "nodes": [{"id": 'a"b', "kind": "stmt", "method": ""}],
            "edges": [],
        }
    ) == ('digraph xcfg {\n  "a\\"b";\n}')


def test_parses_sfdp_plain_output_including_quoted_names():
    plain = 'graph 1 10 10\nnode "m0:n0" 1.5 2.25 0.75 0.5 "m0:n0" solid ellipse black lightgrey\nnode o0 3 4 0.75 0.5 o0 solid ellipse black lightgrey\nedge "m0:n0" o0 2 1 1 2 2 solid black\nstop\n'

    assert parse_plain_layout(plain) == {"m0:n0": (1.5, 2.25), "o0": (3.0, 4.0)}


def test_builds_indexed_rows_with_kinds_colours_sizes_and_labels():
    model = build_webgl_graph(GRAPH, {"m0:n0": (1.0, 2.0), "m0:n2": (3.0, 4.0)}, "")

    assert model.title == ROOT
    assert (model.node_kinds, model.edge_kinds) == (
        ["entry", "cond", "opaque"],
        ["sequential", "call"],
    )
    assert model.node_colors["cond"] == "#d97706"
    assert [row[0] for row in model.nodes] == [
        "3: void run()",
        "4: if (" + "x" * 56 + "…",
        "o0",
    ]
    assert [row[2:4] for row in model.nodes] == [[1.0, 2.0], [3.0, 4.0], [0.0, 0.0]]
    assert model.nodes[1][4] > model.nodes[0][4]
    assert model.edges == [[0, 1, 0], [1, 2, 1]]


def test_page_escapes_the_title_and_cannot_be_broken_by_labels():
    graph = {**GRAPH, "nodes": [{**GRAPH["nodes"][0], "text": "</script><b>x"}]}
    page = render_webgl(build_webgl_graph(graph, {}, ""), "/*graphology*/", "/*sigma*/")

    assert "<title>&lt;demo.A: void run()&gt;</title>" in page
    assert "<h1>&lt;demo.A: void run()&gt;</h1>" in page
    assert "</script><b>" not in page
    assert "/*graphology*/" in page and "/*sigma*/" in page
    nodes = json.loads(re.search(r"const NODES = (.*?);\n", page).group(1))
    assert nodes[0][0] == "3: </script><b>x"
