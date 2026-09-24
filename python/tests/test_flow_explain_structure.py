"""Tests for flow_explain.significance and flow_explain.structure: region trees from method CFGs."""

from org.mojo.tools.flow_explain.graph import EdgeCategory, method_graphs
from org.mojo.tools.flow_explain.significance import (
    Step,
    StepKind,
    chapter_methods,
    classifier,
    external_to,
)
from org.mojo.tools.flow_explain.structure import Region, RegionKind, build_region_tree
from tests.flow_explain_support import graph, method

ROOT = "<demo.A: void run()>"
HELPER = "<demo.A: int helper()>"
GETTER = "<demo.A: int size()>"
GATEWAY = "<vendor.Gateway: void pay()>"
JDK = "<java.lang.String: int length()>"


def tree(spec: list[tuple], flows: list[tuple]) -> Region:
    m = method_graphs(graph(ROOT, method("m0", ROOT, spec, flows)))[ROOT]
    return build_region_tree(m, classifier(frozenset({ROOT}), lambda s: False))


def shape(region: Region) -> object:
    """A compact picture of a region tree: kinds, node ids, and arm answers."""
    match region.kind:
        case RegionKind.SEQUENCE:
            return [shape(c) for c in region.children]
        case RegionKind.DECISION:
            return {
                "decision": region.node_ids[0],
                "arms": [
                    (
                        a.category.value,
                        a.detail,
                        shape(a.body),
                        "ends" if a.ends else "continues" if a.continues else "joins",
                    )
                    for a in region.arms
                ],
            }
        case RegionKind.LOOP:
            return {"loop": region.node_ids[0], "body": shape(region.children[0])}
        case _:
            return f"{region.kind.value}:{','.join(region.node_ids)}"


def test_consecutive_plain_statements_merge_into_one_action():
    t = tree(
        [("n2", "stmt", "a();"), ("n3", "stmt", "b();"), ("n4", "return", "return;")],
        [("n0", "n2"), ("n2", "n3"), ("n3", "n4"), ("n4", "n1")],
    )
    assert shape(t) == ["action:m0:n2,m0:n3", "exit:m0:n4"]


def test_if_else_arms_rejoin_at_the_immediate_post_dominator():
    t = tree(
        [
            ("n2", "cond", "if (x)"),
            ("n3", "stmt", "a();"),
            ("n4", "stmt", "b();"),
            ("n5", "stmt", "c();"),
        ],
        [
            ("n0", "n2"),
            ("n2", "n3", "true"),
            ("n2", "n4", "false"),
            ("n3", "n5"),
            ("n4", "n5"),
            ("n5", "n1"),
        ],
    )
    assert shape(t) == [
        {
            "decision": "m0:n2",
            "arms": [
                ("true", "", ["action:m0:n3"], "joins"),
                ("false", "", ["action:m0:n4"], "joins"),
            ],
        },
        "action:m0:n5",
    ]


def test_a_guard_clause_keeps_the_rest_of_the_method_on_the_main_line():
    t = tree(
        [
            ("n2", "cond", "if (x == null)"),
            ("n3", "return", "return;"),
            ("n4", "stmt", "a();"),
            ("n5", "stmt", "b();"),
        ],
        [
            ("n0", "n2"),
            ("n2", "n3", "true"),
            ("n2", "n4", "false"),
            ("n3", "n1"),
            ("n4", "n5"),
            ("n5", "n1"),
        ],
    )
    assert shape(t) == [
        {
            "decision": "m0:n2",
            "arms": [
                ("true", "", ["exit:m0:n3"], "ends"),
                ("false", "", [], "continues"),
            ],
        },
        "action:m0:n4,m0:n5",
    ]


def test_while_loop_body_and_exit():
    t = tree(
        [("n2", "cond", "while (x)"), ("n3", "stmt", "a();"), ("n4", "stmt", "b();")],
        [
            ("n0", "n2"),
            ("n2", "n3", "true"),
            ("n3", "n2"),
            ("n2", "n4", "false"),
            ("n4", "n1"),
        ],
    )
    assert shape(t) == [{"loop": "m0:n2", "body": ["action:m0:n3"]}, "action:m0:n4"]


def test_do_while_loop_starts_at_its_body_and_hides_the_bottom_test():
    t = tree(
        [("n2", "stmt", "a();"), ("n3", "cond", "while (x)"), ("n4", "stmt", "b();")],
        [
            ("n0", "n2"),
            ("n2", "n3"),
            ("n3", "n2", "true"),
            ("n3", "n4", "false"),
            ("n4", "n1"),
        ],
    )
    assert shape(t) == [{"loop": "m0:n2", "body": ["action:m0:n2"]}, "action:m0:n4"]


def test_decision_inside_a_loop_that_leaves_it():
    t = tree(
        [
            ("n2", "cond", "for (T t : ts)"),
            ("n3", "cond", "if (bad)"),
            ("n4", "break", "break;"),
            ("n5", "stmt", "a();"),
            ("n6", "stmt", "done();"),
        ],
        [
            ("n0", "n2"),
            ("n2", "n3", "next"),
            ("n3", "n4", "true"),
            ("n4", "n6"),
            ("n3", "n5", "false"),
            ("n5", "n2"),
            ("n2", "n6", "false"),
            ("n6", "n1"),
        ],
    )
    loop = t.children[0]
    decision = loop.children[0].children[0]

    assert [a.leaves_loop for a in decision.arms] == [True, False]
    assert shape(t)[1] == "action:m0:n6"


def test_switch_arms_carry_their_case_labels():
    t = tree(
        [
            ("n2", "cond", "switch (k)"),
            ("n3", "return", "return 1;"),
            ("n4", "return", "return 2;"),
            ("n5", "return", "return 3;"),
        ],
        [
            ("n0", "n2"),
            ("n2", "n3", "case", "A"),
            ("n2", "n4", "case", "B, C"),
            ("n2", "n5", "default"),
            ("n3", "n1"),
            ("n4", "n1"),
            ("n5", "n1"),
        ],
    )
    decision = t.children[0]
    assert [(a.category, a.detail) for a in decision.arms if not a.continues] == [
        (EdgeCategory.CASE, "A"),
        (EdgeCategory.CASE, "B, C"),
    ]
    assert [a.category for a in decision.arms if a.continues] == [EdgeCategory.DEFAULT]


def test_failures_attach_a_catch_handler_to_the_statement_that_raises():
    t = tree(
        [
            ("n2", "stmt", "pay();"),
            ("n3", "catch", "catch (Declined e)"),
            ("n4", "return", 'return "no";'),
            ("n5", "return", 'return "ok";'),
        ],
        [
            ("n0", "n2"),
            ("n2", "n5"),
            ("n2", "n3", "exception", "demo.Declined"),
            ("n3", "n4"),
            ("n4", "n1"),
            ("n5", "n1"),
        ],
    )
    risky = t.children[0]
    [failure] = risky.failures

    assert shape(t) == ["action:m0:n2", "exit:m0:n5"]
    assert (failure.catch_node, failure.types, failure.ends) == (
        "m0:n3",
        ["demo.Declined"],
        True,
    )
    assert shape(failure.handler) == ["exit:m0:n4"]


def test_trivial_methods_fold_and_the_rest_are_chapters():
    root = method(
        "m0",
        ROOT,
        [("n2", "stmt", "helper();", [HELPER]), ("n3", "stmt", "size();", [GETTER])],
        [("n0", "n2"), ("n2", "n3"), ("n3", "n1")],
    )
    helper = method(
        "m1",
        HELPER,
        [("n2", "stmt", "pay();", [GATEWAY]), ("n3", "return", "return 1;")],
        [("n0", "n2"), ("n2", "n3"), ("n3", "n1")],
    )
    getter = method(
        "m2",
        GETTER,
        [("n2", "return", "return s.length();", [JDK])],
        [("n0", "n2"), ("n2", "n1")],
    )
    methods = method_graphs(graph(ROOT, root, helper, getter, opaque=[GATEWAY, JDK]))
    is_external = external_to(methods, ["java.", "javax.", "jdk."])

    chapters = chapter_methods(methods, is_external)
    classify = classifier(chapters, is_external)

    assert chapters == frozenset({ROOT, HELPER})
    assert classify(methods[ROOT].nodes["m0:n2"]) == Step(StepKind.CALL, HELPER)
    assert classify(methods[ROOT].nodes["m0:n3"]) == Step(StepKind.ACTION)
    assert classify(methods[HELPER].nodes["m1:n2"]) == Step(StepKind.EXTERNAL, GATEWAY)
    assert classify(methods[GETTER].nodes["m2:n2"]) == Step(StepKind.EXIT)
