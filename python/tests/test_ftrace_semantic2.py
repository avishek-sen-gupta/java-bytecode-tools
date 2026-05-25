"""Tests for ftrace_semantic2: flat semantic graph pipeline.

Uses ref blocks (kind=drilldown) directly from the blocks array.
No children recursion. Output is FlatSemanticGraph.
"""

from copy import deepcopy

from ftrace_semantic2 import (
    _build_ref_nodes,
    _split_blocks,
    transform_flat,
)
from ftrace_types import FlatSemanticGraph, NodeKind

# --- Fixtures ---

_REAL_BLOCK = {
    "id": "B0",
    "stmts": [{"line": 10, "call": "com.example.Foo.bar"}],
}

_BRANCH_BLOCK = {
    "id": "B1",
    "stmts": [{"line": 20, "branch": "x > 0"}],
    "branchCondition": "x > 0",
}

_REF_BLOCK = {
    "id": "R0",
    "kind": "drilldown",
    "class": "com.example.Foo",
    "method": "bar",
    "methodSignature": "com.example.Foo.bar()",
    "stmts": [],
}

_DRILLDOWN_EDGE = {"fromBlock": "B0", "toBlock": "R0", "kind": "drilldown"}
_CF_EDGE = {"fromBlock": "B0", "toBlock": "B1"}


def _make_method_cfg(**kwargs):
    """Build a minimal MethodCFG with given overrides."""
    return {
        "class": "com.example.App",
        "method": "run",
        "methodSignature": "com.example.App.run()",
        "blocks": [],
        "edges": [],
        "traps": [],
        "sourceTrace": [],
        **kwargs,
    }


# --- _split_blocks ---


class TestSplitBlocks:
    def test_empty_blocks(self):
        real, ref = _split_blocks([])
        assert real == []
        assert ref == []

    def test_separates_ref_blocks(self):
        blocks = [_REAL_BLOCK, _REF_BLOCK]
        real, ref = _split_blocks(blocks)
        assert real == [_REAL_BLOCK]
        assert ref == [_REF_BLOCK]

    def test_all_real_blocks(self):
        blocks = [_REAL_BLOCK, _BRANCH_BLOCK]
        real, ref = _split_blocks(blocks)
        assert real == [_REAL_BLOCK, _BRANCH_BLOCK]
        assert ref == []

    def test_does_not_mutate_input(self):
        blocks = [_REAL_BLOCK, _REF_BLOCK]
        orig = deepcopy(blocks)
        _split_blocks(blocks)
        assert blocks == orig


# --- _build_ref_nodes ---


class TestBuildRefNodes:
    def test_empty_ref_blocks(self):
        nodes, first, last, counter = _build_ref_nodes([], 0)
        assert nodes == []
        assert first == {}
        assert last == {}
        assert counter == 0

    def test_single_ref_block(self):
        nodes, first, last, counter = _build_ref_nodes([_REF_BLOCK], 0)
        assert len(nodes) == 1
        node = nodes[0]
        assert node["id"] == "n0"
        assert node["kind"] == NodeKind.REF
        assert node["lines"] == []
        assert "Foo.bar" in node["label"][0]

    def test_counter_advances(self):
        nodes, first, last, counter = _build_ref_nodes([_REF_BLOCK], 5)
        assert nodes[0]["id"] == "n5"
        assert counter == 6

    def test_block_first_and_last_point_to_same_node(self):
        _, first, last, _ = _build_ref_nodes([_REF_BLOCK], 0)
        assert first["R0"] == "n0"
        assert last["R0"] == "n0"

    def test_multiple_ref_blocks(self):
        r1 = {**_REF_BLOCK, "id": "R1", "method": "baz"}
        nodes, first, last, counter = _build_ref_nodes([_REF_BLOCK, r1], 3)
        assert len(nodes) == 2
        assert nodes[0]["id"] == "n3"
        assert nodes[1]["id"] == "n4"
        assert first["R0"] == "n3"
        assert first["R1"] == "n4"
        assert counter == 5


# --- transform_flat ---


class TestTransformFlat:
    def test_empty_method_produces_flat_semantic_graph(self):
        cfg = _make_method_cfg(
            blocks=[{"id": "B0", "stmts": [{"line": 5}]}],
        )
        result: FlatSemanticGraph = transform_flat(cfg)
        assert "nodes" in result
        assert "edges" in result
        assert "clusters" in result
        assert "exceptionEdges" in result
        assert "entryNodeId" in result
        assert "children" not in result

    def test_entry_node_id_set(self):
        cfg = _make_method_cfg(
            blocks=[{"id": "B0", "stmts": [{"line": 5}]}],
        )
        result = transform_flat(cfg)
        assert result["entryNodeId"] == result["nodes"][0]["id"]

    def test_ref_block_produces_ref_node(self):
        cfg = _make_method_cfg(
            blocks=[_REAL_BLOCK, _REF_BLOCK],
            edges=[_DRILLDOWN_EDGE],
        )
        result = transform_flat(cfg)
        kinds = [n["kind"] for n in result["nodes"]]
        assert NodeKind.REF in kinds

    def test_ref_node_label_contains_class_and_method(self):
        cfg = _make_method_cfg(
            blocks=[_REAL_BLOCK, _REF_BLOCK],
            edges=[_DRILLDOWN_EDGE],
        )
        result = transform_flat(cfg)
        ref_nodes = [n for n in result["nodes"] if n["kind"] == NodeKind.REF]
        assert len(ref_nodes) == 1
        assert "Foo.bar" in ref_nodes[0]["label"][0]

    def test_drilldown_edge_in_output(self):
        cfg = _make_method_cfg(
            blocks=[_REAL_BLOCK, _REF_BLOCK],
            edges=[_DRILLDOWN_EDGE],
        )
        result = transform_flat(cfg)
        drilldown_edges = [e for e in result["edges"] if e.get("kind") == "drilldown"]
        assert len(drilldown_edges) == 1

    def test_drilldown_edge_connects_source_to_ref_node(self):
        cfg = _make_method_cfg(
            blocks=[_REAL_BLOCK, _REF_BLOCK],
            edges=[_DRILLDOWN_EDGE],
        )
        result = transform_flat(cfg)
        ref_nodes = [n for n in result["nodes"] if n["kind"] == NodeKind.REF]
        drilldown_edges = [e for e in result["edges"] if e.get("kind") == "drilldown"]
        ref_nid = ref_nodes[0]["id"]
        assert drilldown_edges[0]["to"] == ref_nid

    def test_cf_edges_present(self):
        cfg = _make_method_cfg(
            blocks=[
                {"id": "B0", "stmts": [{"line": 10}]},
                {"id": "B1", "stmts": [{"line": 20}]},
            ],
            edges=[{"fromBlock": "B0", "toBlock": "B1"}],
        )
        result = transform_flat(cfg)
        cf_edges = [e for e in result["edges"] if e.get("kind") != "drilldown"]
        assert len(cf_edges) > 0

    def test_no_children_in_output(self):
        cfg = _make_method_cfg(
            blocks=[_REAL_BLOCK],
            children=[{"class": "com.example.Foo", "method": "bar", "ref": True}],
        )
        result = transform_flat(cfg)
        assert "children" not in result

    def test_multiple_ref_blocks_all_become_ref_nodes(self):
        r1 = {
            **_REF_BLOCK,
            "id": "R1",
            "method": "baz",
            "methodSignature": "com.example.Foo.baz()",
        }
        cfg = _make_method_cfg(
            blocks=[_REAL_BLOCK, _REF_BLOCK, r1],
            edges=[
                _DRILLDOWN_EDGE,
                {"fromBlock": "B0", "toBlock": "R1", "kind": "drilldown"},
            ],
        )
        result = transform_flat(cfg)
        ref_nodes = [n for n in result["nodes"] if n["kind"] == NodeKind.REF]
        assert len(ref_nodes) == 2

    def test_does_not_mutate_input(self):
        cfg = _make_method_cfg(
            blocks=[_REAL_BLOCK, _REF_BLOCK],
            edges=[_DRILLDOWN_EDGE],
        )
        original = deepcopy(cfg)
        transform_flat(cfg)
        assert cfg == original

    def test_branch_edge_labels_preserved(self):
        cfg = _make_method_cfg(
            blocks=[
                {
                    "id": "B0",
                    "stmts": [{"line": 10, "branch": "x > 0"}],
                    "branchCondition": "x > 0",
                },
                {"id": "B1", "stmts": [{"line": 20}]},
                {"id": "B2", "stmts": [{"line": 30}]},
            ],
            edges=[
                {"fromBlock": "B0", "toBlock": "B1", "label": "T"},
                {"fromBlock": "B0", "toBlock": "B2", "label": "F"},
            ],
        )
        result = transform_flat(cfg)
        labels = {e.get("branch") for e in result["edges"] if "branch" in e}
        assert "T" in labels
        assert "F" in labels

    def test_clusters_built_from_traps(self):
        cfg = _make_method_cfg(
            blocks=[
                {"id": "B0", "stmts": [{"line": 10}]},
                {"id": "B1", "stmts": [{"line": 20}]},
            ],
            edges=[{"fromBlock": "B0", "toBlock": "B1"}],
            traps=[
                {
                    "handler": "B1",
                    "type": "java.lang.Exception",
                    "coveredBlocks": ["B0"],
                    "handlerBlocks": ["B1"],
                }
            ],
        )
        result = transform_flat(cfg)
        assert len(result["clusters"]) == 2  # try + handler pair
