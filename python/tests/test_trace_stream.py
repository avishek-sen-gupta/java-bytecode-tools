"""Tests for trace_stream: the node/edge line format and its post-order reader."""

import json

from org.mojo.tools.trace_stream import (
    EdgeKind,
    Ids,
    NodeKind,
    edge_line,
    is_node,
    node_line,
    read_nodes,
    read_records,
)


def _inv(node_id, body=()):
    return node_line(
        NodeKind.INVOCATION,
        node_id,
        {
            "depth": 0,
            "method": {"cls": "demo.C", "method": "m", "desc": "()V"},
            "file": "C.java",
            "exitKind": "normal",
            "body": list(body),
        },
    )


class TestLines:
    def test_node_line_leads_with_its_discriminator_and_id(self):
        line = _inv(7)
        assert line.startswith('{"n": "inv", "id": 7')
        assert is_node(json.loads(line))

    def test_edge_line_leads_with_its_discriminator(self):
        line = edge_line(EdgeKind.CALL, 9, 7, 2)
        assert line.startswith('{"e": "call"')
        assert json.loads(line) == {"e": "call", "from": 9, "to": 7, "slot": 2}
        assert not is_node(json.loads(line))

    def test_ids_start_at_one_so_zero_means_no_node(self):
        ids = Ids()
        assert [ids.next(), ids.next(), ids.next()] == [1, 2, 3]


class TestReadNodes:
    def test_pairs_each_node_with_the_edges_leaving_it(self):
        lines = [
            _inv(1),
            edge_line(EdgeKind.CALL, 3, 1, 0),
            _inv(2),
            edge_line(EdgeKind.CALL, 3, 2, 1),
            _inv(3),
        ]
        paired = [
            (node["id"], [e["to"] for e in edges]) for node, edges in read_nodes(lines)
        ]
        assert paired == [(1, []), (2, []), (3, [1, 2])]

    def test_drops_edges_once_their_source_node_arrives(self):
        lines = [_inv(1), edge_line(EdgeKind.CALL, 2, 1, 0), _inv(2), _inv(3)]
        assert [len(edges) for _, edges in read_nodes(lines)] == [0, 1, 0]

    def test_yields_a_payload_node_with_no_edges(self):
        lines = [
            node_line(
                NodeKind.SQL,
                1,
                {"line": 30, "method": "prepareStatement", "text": "select 1"},
            ),
            edge_line(EdgeKind.EMITS, 2, 1, 4),
            _inv(2),
        ]
        nodes = [(node["n"], node["id"]) for node, _ in read_nodes(lines)]
        assert nodes == [("sql", 1), ("inv", 2)]

    def test_skips_blank_lines(self):
        assert len(list(read_records([_inv(1), "", "  ", _inv(2)]))) == 2
