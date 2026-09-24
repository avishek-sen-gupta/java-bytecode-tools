"""Tests for flow_explain.graph: typed per-method views of a src-xcfg graph."""

from org.mojo.tools.flow_explain.graph import EdgeCategory, NodeKind, method_graphs
from tests.flow_explain_support import edge, graph, method

ROOT = "<demo.A: void run()>"


def test_splits_the_graph_into_methods_with_normal_and_exception_edges():
    nodes, edges = method(
        "m0",
        ROOT,
        [
            ("n2", "stmt", "work();"),
            ("n3", "catch", "catch (IOException e)"),
            ("n4", "return", "return;"),
        ],
        [
            ("n0", "n2"),
            ("n2", "n4"),
            ("n2", "n3", "exception", "java.io.IOException"),
            ("n3", "n4"),
            ("n4", "n1"),
        ],
    )
    g = graph(
        ROOT,
        (nodes, edges),
        extra_edges=[edge("m0:n2", "o0", "call", kind="call")],
        opaque=["<lib.X: void y()>"],
    )

    methods = method_graphs(g)
    m = methods[ROOT]

    assert list(methods) == [ROOT]
    assert (m.entry, m.exit) == ("m0:n0", "m0:n1")
    assert m.kind("m0:n3") == NodeKind.CATCH
    assert [(e.target, e.category) for e in m.normal["m0:n2"]] == [
        ("m0:n4", EdgeCategory.SEQUENTIAL)
    ]
    assert [(e.target, e.category, e.detail) for e in m.exceptional["m0:n2"]] == [
        ("m0:n3", EdgeCategory.EXCEPTION, "java.io.IOException")
    ]
    assert m.normal["m0:n1"] == []


def test_throw_edges_count_as_normal_flow_ending_the_method():
    nodes, edges = method(
        "m0",
        ROOT,
        [("n2", "throw", "throw new X();")],
        [("n0", "n2"), ("n2", "n1", "throw")],
    )

    m = method_graphs(graph(ROOT, (nodes, edges)))[ROOT]

    assert [(e.target, e.category) for e in m.normal["m0:n2"]] == [
        ("m0:n1", EdgeCategory.THROW)
    ]
    assert m.exceptional["m0:n2"] == []
