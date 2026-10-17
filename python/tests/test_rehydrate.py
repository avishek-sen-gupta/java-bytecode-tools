"""Tests for the rehydrate helper: lines back to the nested document, losslessly."""

from org.mojo.tools.trace_stream import EdgeKind, NodeKind, edge_line, node_line
from tests.rehydrate import rehydrate

METHOD = {"cls": "demo.C", "method": "m", "desc": "()V"}
CALLEE = {"cls": "demo.D", "method": "n", "desc": "()V"}
CALL_ITEM = {
    "what": "call",
    "line": 5,
    "site": 1,
    "target": {"cls": "demo/D", "method": "n", "desc": "()V"},
}
STEP_ITEM = {"what": "step", "line": 4, "site": 0}


def _inv(node_id, method, body, depth=0, file="C.java"):
    return node_line(
        NodeKind.INVOCATION,
        node_id,
        {
            "depth": depth,
            "tid": 1,
            "method": method,
            "file": file,
            "exitKind": "normal",
            "exception": "",
            "body": body,
        },
    )


def test_nests_a_callee_at_the_call_item_its_edge_names():
    lines = [
        _inv(2, CALLEE, [], depth=1, file="D.java"),
        edge_line(EdgeKind.CALL, 1, 2, 1),
        _inv(1, METHOD, [STEP_ITEM, CALL_ITEM]),
    ]
    assert rehydrate(lines) == {
        "sources": {"demo.D": "D.java", "demo.C": "C.java"},
        "roots": [
            {
                "method": METHOD,
                "tid": 1,
                "exitKind": "normal",
                "exception": "",
                "body": [
                    STEP_ITEM,
                    {
                        **CALL_ITEM,
                        "callees": [
                            {
                                "method": CALLEE,
                                "tid": 1,
                                "exitKind": "normal",
                                "exception": "",
                                "body": [],
                            }
                        ],
                    },
                ],
            }
        ],
    }


def test_an_unlinked_call_item_gets_an_empty_callees_list():
    lines = [_inv(1, METHOD, [CALL_ITEM])]
    body = rehydrate(lines)["roots"][0]["body"]
    assert body == [{**CALL_ITEM, "callees": []}]


def test_roots_are_every_node_no_call_edge_points_at_in_line_order():
    lines = [_inv(1, METHOD, []), _inv(2, CALLEE, [])]
    assert [r["method"] for r in rehydrate(lines)["roots"]] == [METHOD, CALLEE]
