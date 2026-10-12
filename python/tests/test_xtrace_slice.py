"""Tests for xtrace_slice — consolidates xtrace_inter_slice, xtrace_intra_slice, xtrace_expand_refs."""

import copy
import json
import subprocess
import sys
from pathlib import Path

_PYTHON_DIR = Path(__file__).parent.parent

from org.mojo.tools.method_spec import SpecForm, parse_method_spec
from org.mojo.tools.xtrace_slice import (
    backward_reachable,
    blocks_containing_line,
    class_from_signature,
    collect_ref_signatures,
    expand_refs,
    find_subtree,
    forward_reachable,
    index_full_tree,
    intra_slice,
    lines_in_kept_blocks,
    matches,
    parse_node_spec,
    prune_to_target,
    slice_blocks,
    slice_children,
    slice_edges,
    slice_traps,
)

# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _block(block_id: str, lines: list[int]) -> dict:
    return {"id": block_id, "stmts": [{"line": line} for line in lines]}


def _edge(from_block: str, to_block: str, label: str = "") -> dict:
    e = {"fromBlock": from_block, "toBlock": to_block}
    if label:
        e["label"] = label
    return e


def _trap_edge(
    from_block: str, to_block: str, trap_type: str = "java.lang.Exception"
) -> dict:
    return {
        "fromBlock": from_block,
        "toBlock": to_block,
        "kind": "trap",
        "trapType": trap_type,
    }


def _make_full_node(sig: str) -> dict:
    return {
        "class": "com.example.Svc",
        "method": "doWork",
        "methodSignature": sig,
        "lineStart": 10,
        "lineEnd": 20,
        "blocks": [{"id": "B0", "stmts": []}],
        "traps": [
            {"handler": "B2", "type": "RuntimeException", "coveredBlocks": ["B0"]}
        ],
        "children": [],
    }


def _make_ref_node(sig: str, call_site_line: int = 5) -> dict:
    return {
        "class": "com.example.Svc",
        "method": "doWork",
        "methodSignature": sig,
        "ref": True,
        "callSiteLine": call_site_line,
    }


def _index_from_nodes(*nodes: dict) -> dict:
    return {n["methodSignature"]: n for n in nodes}


# ---------------------------------------------------------------------------
# expand_refs  (equivalent to test_expand_refs.py)
# ---------------------------------------------------------------------------


class TestExpandRefs:
    def test_callsiteline_preserved_from_ref_node(self):
        """callSiteLine comes from the ref node, not the full expansion."""
        sig = "<com.example.Svc: void doWork()>"
        full = _make_full_node(sig)
        full["callSiteLine"] = 99
        ref = _make_ref_node(sig, call_site_line=42)
        expanded = expand_refs(ref, _index_from_nodes(full), frozenset())
        assert expanded["callSiteLine"] == 42

    def test_callsitestmtid_preserved_from_ref_node(self):
        """The call site's statement identity survives expansion, alongside its line: two
        calls on one line are told apart only by it."""
        sig = "<com.example.Svc: void doWork()>"
        full = _make_full_node(sig)
        full["callSiteStmtId"] = "<com.example.Other: void x()>#s9"
        ref = {
            **_make_ref_node(sig, call_site_line=42),
            "callSiteStmtId": "<C: void m()>#s3",
        }
        expanded = expand_refs(ref, _index_from_nodes(full), frozenset())
        assert (expanded["callSiteLine"], expanded["callSiteStmtId"]) == (
            42,
            "<C: void m()>#s3",
        )

    def test_callsitestmtid_stays_absent_when_ref_node_has_none(self):
        """A call in unreachable code has no statement id; expansion must not borrow one
        from the callee's full body."""
        sig = "<com.example.Svc: void doWork()>"
        full = _make_full_node(sig)
        full["callSiteStmtId"] = "<com.example.Other: void x()>#s9"
        expanded = expand_refs(
            _make_ref_node(sig), _index_from_nodes(full), frozenset()
        )
        assert "callSiteStmtId" not in expanded

    def test_ref_flag_removed(self):
        sig = "<com.example.Svc: void doWork()>"
        expanded = expand_refs(
            _make_ref_node(sig), _index_from_nodes(_make_full_node(sig)), frozenset()
        )
        assert "ref" not in expanded

    def test_cycle_detection(self):
        sig = "<com.example.Svc: void doWork()>"
        expanded = expand_refs(
            _make_ref_node(sig),
            _index_from_nodes(_make_full_node(sig)),
            frozenset({sig}),
        )
        assert expanded.get("ref", False) is True

    def test_ref_not_in_index_returned_as_is(self):
        ref = _make_ref_node("<com.example.Svc: void missing()>")
        assert expand_refs(ref, {}, frozenset()).get("ref", False) is True

    def test_non_ref_leaf_without_children_key_returned_as_copy(self):
        node = {"methodSignature": "<Svc: void leaf()>", "blocks": [{"id": "b0"}]}
        result = expand_refs(node, {}, frozenset())
        assert result["blocks"] == node["blocks"]
        assert result is not node

    def test_ref_key_stripped_from_full_node_during_expansion(self):
        sig = "<com.example.Svc: void doWork()>"
        full = _make_full_node(sig)
        full["ref"] = True  # full node has a ref key that must be stripped
        result = expand_refs(_make_ref_node(sig), _index_from_nodes(full), frozenset())
        assert "ref" not in result

    def test_path_propagated_to_prevent_cross_level_cycle(self):
        # root A (non-ref) → B(ref). B's full → A(ref). A's sig must be in path
        # when expanding B so that A(ref) within B is returned as-is (not re-expanded).
        sig_a = "<Svc: void a()>"
        sig_b = "<Svc: void b()>"
        full_a = _make_full_node(sig_a)  # A's full: no children
        full_b = _make_full_node(sig_b)
        full_b["children"] = [_make_ref_node(sig_a, 15)]  # B calls back to A
        root = dict(full_a)
        root["children"] = [_make_ref_node(sig_b, 10)]  # root (=A) calls B
        index = _index_from_nodes(full_a, full_b)
        result = expand_refs(root, index, frozenset())
        b_node = result["children"][0]
        assert not b_node.get("ref")  # B was expanded
        a_in_b = b_node["children"][0]
        assert a_in_b.get("ref") is True  # A within B is still a ref — cycle blocked

    def test_children_recursively_expanded(self):
        parent_sig = "<com.example.Svc: void parent()>"
        child_sig = "<com.example.Svc: void child()>"
        child_full = _make_full_node(child_sig)
        parent_full = _make_full_node(parent_sig)
        parent_full["children"] = [_make_ref_node(child_sig, call_site_line=15)]
        expanded = expand_refs(
            _make_ref_node(parent_sig, 1),
            _index_from_nodes(parent_full, child_full),
            frozenset(),
        )
        assert expanded["children"][0]["callSiteLine"] == 15
        assert expanded["children"][0]["blocks"] == child_full["blocks"]

    def test_non_ref_children_recursed(self):
        child_sig = "<com.example.Svc: void child()>"
        child_full = _make_full_node(child_sig)
        parent = {
            "methodSignature": "<com.example.Svc: void parent()>",
            "children": [_make_ref_node(child_sig)],
        }
        expanded = expand_refs(parent, _index_from_nodes(child_full), frozenset())
        assert "ref" not in expanded["children"][0]
        assert expanded["children"][0]["blocks"] == child_full["blocks"]

    def test_does_not_mutate_input(self):
        sig = "<com.example.Svc: void doWork()>"
        ref = _make_ref_node(sig)
        index = _index_from_nodes(_make_full_node(sig))
        original_ref = copy.deepcopy(ref)
        original_index = copy.deepcopy(index)
        expand_refs(ref, index, frozenset())
        assert ref == original_ref
        assert index == original_index


# ---------------------------------------------------------------------------
# collect_ref_signatures  (equivalent to test_xtrace_inter_slice_unit.py)
# ---------------------------------------------------------------------------


class TestCollectRefSignatures:
    def test_empty_node(self):
        assert collect_ref_signatures({"children": []}) == frozenset()

    def test_single_ref(self):
        node = {"children": [{"methodSignature": "<Svc: void a()>", "ref": True}]}
        assert collect_ref_signatures(node) == frozenset({"<Svc: void a()>"})

    def test_non_ref_ignored(self):
        node = {"children": [{"methodSignature": "<Svc: void a()>"}]}
        assert collect_ref_signatures(node) == frozenset()

    def test_nested_refs(self):
        node = {
            "methodSignature": "<Svc: void parent()>",
            "children": [
                {
                    "methodSignature": "<Svc: void child()>",
                    "children": [
                        {"methodSignature": "<Svc: void grandchild()>", "ref": True}
                    ],
                },
                {"methodSignature": "<Svc: void sibling()>", "ref": True},
            ],
        }
        assert collect_ref_signatures(node) == frozenset(
            {"<Svc: void grandchild()>", "<Svc: void sibling()>"}
        )

    def test_ref_without_signature_ignored(self):
        assert collect_ref_signatures({"children": [{"ref": True}]}) == frozenset()

    def test_does_not_mutate_input(self):
        node = {"children": [{"methodSignature": "<Svc: void a()>", "ref": True}]}
        original = copy.deepcopy(node)
        collect_ref_signatures(node)
        assert node == original


# ---------------------------------------------------------------------------
# index_full_tree
# ---------------------------------------------------------------------------


class TestIndexFullTree:
    def test_empty_signatures(self):
        assert (
            index_full_tree(
                {"methodSignature": "<Svc: void a()>", "children": []}, frozenset()
            )
            == {}
        )

    def test_indexes_matching_signature(self):
        sig = "<Svc: void a()>"
        tree = {"methodSignature": sig, "children": []}
        result = index_full_tree(tree, frozenset({sig}))
        assert result[sig] is tree

    def test_skips_ref_nodes(self):
        sig = "<Svc: void a()>"
        assert (
            index_full_tree(
                {"methodSignature": sig, "ref": True, "children": []}, frozenset({sig})
            )
            == {}
        )

    def test_skips_cycle_nodes(self):
        sig = "<Svc: void a()>"
        assert (
            index_full_tree(
                {"methodSignature": sig, "cycle": True, "children": []},
                frozenset({sig}),
            )
            == {}
        )

    def test_skips_filtered_nodes(self):
        sig = "<Svc: void a()>"
        assert (
            index_full_tree(
                {"methodSignature": sig, "filtered": True, "children": []},
                frozenset({sig}),
            )
            == {}
        )

    def test_first_occurrence_wins(self):
        sig = "<Svc: void a()>"
        first = {"methodSignature": sig, "children": [], "marker": "first"}
        second = {"methodSignature": sig, "children": [], "marker": "second"}
        result = index_full_tree({"children": [first, second]}, frozenset({sig}))
        assert result[sig]["marker"] == "first"

    def test_unmatched_signatures_excluded(self):
        tree = {
            "children": [
                {"methodSignature": "<Svc: void a()>", "children": []},
                {"methodSignature": "<Svc: void b()>", "children": []},
            ]
        }
        result = index_full_tree(tree, frozenset({"<Svc: void a()>"}))
        assert "<Svc: void a()>" in result
        assert "<Svc: void b()>" not in result

    def test_node_without_children_key_is_indexed(self):
        sig = "<Svc: void leaf()>"
        node = {"methodSignature": sig}  # no "children" key
        result = index_full_tree(node, frozenset({sig}))
        assert sig in result

    def test_does_not_mutate_input(self):
        sig = "<Svc: void a()>"
        tree = {"methodSignature": sig, "children": []}
        original = copy.deepcopy(tree)
        index_full_tree(tree, frozenset({sig}))
        assert tree == original


# ---------------------------------------------------------------------------
# matches
# ---------------------------------------------------------------------------


class TestMatches:
    def _node(self, class_name: str, line_start: int = 0, line_end: int = 0) -> dict:
        return {
            "class": class_name,
            "lineStart": line_start,
            "lineEnd": line_end,
            "children": [],
        }

    def test_matches_by_class_only(self):
        assert (
            matches(
                self._node("com.example.Service"),
                parse_node_spec("com.example.Service"),
            )
            is True
        )

    def test_rejects_class_mismatch(self):
        assert (
            matches(
                self._node("com.example.Service"), parse_node_spec("com.example.Other")
            )
            is False
        )

    def test_matches_line_within_range(self):
        assert (
            matches(
                self._node("com.example.Service", 10, 50),
                parse_node_spec("com.example.Service:30"),
            )
            is True
        )

    def test_matches_line_at_start(self):
        assert (
            matches(
                self._node("com.example.Service", 10, 50),
                parse_node_spec("com.example.Service:10"),
            )
            is True
        )

    def test_matches_line_at_end(self):
        assert (
            matches(
                self._node("com.example.Service", 10, 50),
                parse_node_spec("com.example.Service:50"),
            )
            is True
        )

    def test_rejects_line_out_of_range(self):
        assert (
            matches(
                self._node("com.example.Service", 10, 50),
                parse_node_spec("com.example.Service:60"),
            )
            is False
        )

    def test_rejects_line_before_range(self):
        assert (
            matches(
                self._node("com.example.Service", 10, 50),
                parse_node_spec("com.example.Service:5"),
            )
            is False
        )

    def test_line_zero_skips_range_check(self):
        assert (
            matches(
                {"class": "com.example.Service", "children": []},
                parse_node_spec("com.example.Service"),
            )
            is True
        )

    def test_missing_line_fields_no_match_when_line_given(self):
        assert (
            matches(
                {"class": "com.example.Service", "children": []},
                parse_node_spec("com.example.Service:42"),
            )
            is False
        )

    def test_class_and_method_matches_on_the_method_name(self):
        node = {"class": "com.example.Service", "method": "run", "children": []}
        assert matches(node, parse_node_spec("com.example.Service#run")) is True
        assert matches(node, parse_node_spec("com.example.Service#walk")) is False
        assert matches(node, parse_node_spec("com.example.Other#run")) is False

    def test_signature_matches_on_the_whole_signature(self):
        node = {
            "class": "com.example.Service",
            "method": "run",
            "methodSignature": "<com.example.Service: void run(int)>",
            "children": [],
        }
        assert (
            matches(node, parse_node_spec("<com.example.Service: void run(int)>"))
            is True
        )
        assert (
            matches(node, parse_node_spec("<com.example.Service: void run()>")) is False
        )

    def test_node_missing_line_end_doesnt_match_positive_line(self):
        # lineEnd absent → default 0; 1 > 0 → False. Distinguishes default 0 from 1.
        assert matches({"class": "X", "lineStart": 0}, parse_node_spec("X:1")) is False


class TestParseNodeSpec:
    def test_bare_class_means_any_node_of_the_class_from_method_entry(self):
        spec = parse_node_spec("com.example.Service")
        assert (spec.form, spec.class_name, spec.line) == (
            SpecForm.CLASS_AND_LINE,
            "com.example.Service",
            0,
        )

    def test_the_three_method_forms_are_parsed_as_method_spec_does(self):
        for text in [
            "com.example.Service:42",
            "com.example.Service#run",
            "<C: void r()>",
        ]:
            assert parse_node_spec(text) == parse_method_spec(text)

    def test_malformed_method_form_is_still_rejected(self):
        import pytest

        with pytest.raises(ValueError, match="names no method"):
            parse_node_spec("com.example.Service#")


# ---------------------------------------------------------------------------
# find_subtree
# ---------------------------------------------------------------------------


class TestFindSubtree:
    def test_finds_node_at_root(self):
        node = {"class": "com.example.A", "lineStart": 1, "lineEnd": 10, "children": []}
        assert find_subtree(node, parse_node_spec("com.example.A")) == [node]

    def test_finds_node_in_children(self):
        child = {
            "class": "com.example.B",
            "lineStart": 5,
            "lineEnd": 20,
            "children": [],
        }
        root = {"class": "com.example.A", "children": [child]}
        assert find_subtree(root, parse_node_spec("com.example.B")) == [child]

    def test_finds_node_in_grandchildren(self):
        grandchild = {
            "class": "com.example.C",
            "lineStart": 1,
            "lineEnd": 5,
            "children": [],
        }
        child = {"class": "com.example.B", "children": [grandchild]}
        root = {"class": "com.example.A", "children": [child]}
        assert find_subtree(root, parse_node_spec("com.example.C")) == [grandchild]

    def test_returns_empty_when_not_found(self):
        assert (
            find_subtree(
                {"class": "com.example.A", "children": []},
                parse_node_spec("com.example.Z"),
            )
            == []
        )

    def test_returns_first_match_dfs_order(self):
        first = {
            "class": "com.example.B",
            "lineStart": 1,
            "lineEnd": 10,
            "children": [],
            "marker": "first",
        }
        second = {
            "class": "com.example.B",
            "lineStart": 1,
            "lineEnd": 10,
            "children": [],
            "marker": "second",
        }
        result = find_subtree(
            {"class": "com.example.A", "children": [first, second]},
            parse_node_spec("com.example.B"),
        )
        assert result[0].get("marker") == "first"

    def test_does_not_mutate_input(self):
        node = {
            "class": "com.example.A",
            "children": [{"class": "com.example.B", "children": []}],
        }
        original = copy.deepcopy(node)
        find_subtree(node, parse_node_spec("com.example.B"))
        assert node == original


# ---------------------------------------------------------------------------
# prune_to_target
# ---------------------------------------------------------------------------


class TestPruneToTarget:
    def test_returns_empty_when_not_reachable(self):
        assert (
            prune_to_target(
                {"class": "com.example.A", "children": []},
                parse_node_spec("com.example.Z"),
            )
            == []
        )

    def test_returns_node_with_no_children_when_node_is_target(self):
        node = {
            "class": "com.example.A",
            "lineStart": 1,
            "lineEnd": 10,
            "children": [{"class": "com.example.B", "children": []}],
        }
        result = prune_to_target(node, parse_node_spec("com.example.A"))
        assert len(result) == 1
        assert result[0]["children"] == []

    def test_returns_single_path_to_target(self):
        target = {
            "class": "com.example.C",
            "lineStart": 1,
            "lineEnd": 5,
            "children": [],
        }
        branch = {"class": "com.example.B", "children": [target]}
        sibling = {"class": "com.example.X", "children": []}
        root = {"class": "com.example.A", "children": [branch, sibling]}
        result = prune_to_target(root, parse_node_spec("com.example.C"))
        assert len(result) == 1
        pruned = result[0]
        assert len(pruned["children"]) == 1
        assert pruned["children"][0]["class"] == "com.example.B"
        assert pruned["children"][0]["children"][0]["class"] == "com.example.C"

    def test_preserves_both_paths(self):
        target1 = {
            "class": "com.example.C",
            "lineStart": 1,
            "lineEnd": 5,
            "children": [],
        }
        target2 = {
            "class": "com.example.C",
            "lineStart": 1,
            "lineEnd": 5,
            "children": [],
        }
        root = {
            "class": "com.example.A",
            "children": [
                {"class": "com.example.B1", "children": [target1]},
                {"class": "com.example.B2", "children": [target2]},
                {"class": "com.example.X", "children": []},
            ],
        }
        result = prune_to_target(root, parse_node_spec("com.example.C"))
        assert len(result[0]["children"]) == 2
        child_classes = {c["class"] for c in result[0]["children"]}
        assert child_classes == {"com.example.B1", "com.example.B2"}

    def test_strips_children_of_target(self):
        deeper = {"class": "com.example.D", "children": []}
        target = {
            "class": "com.example.C",
            "lineStart": 1,
            "lineEnd": 5,
            "children": [deeper],
        }
        root = {"class": "com.example.A", "children": [target]}
        result = prune_to_target(root, parse_node_spec("com.example.C"))
        target_node = result[0]["children"][0]
        assert target_node["class"] == "com.example.C"
        assert target_node["children"] == []

    def test_does_not_mutate_input(self):
        target = {
            "class": "com.example.C",
            "lineStart": 1,
            "lineEnd": 5,
            "children": [],
        }
        root = {"class": "com.example.A", "children": [target]}
        original = copy.deepcopy(root)
        prune_to_target(root, parse_node_spec("com.example.C"))
        assert root == original


# ---------------------------------------------------------------------------
# Intra-slice helpers  (equivalent to test_xtrace_intra_slice.py)
# ---------------------------------------------------------------------------


class TestBlocksContainingLine:
    def test_returns_block_id_when_line_present(self):
        assert blocks_containing_line([_block("b0", [10, 11, 12])], 11) == frozenset(
            {"b0"}
        )

    def test_returns_empty_when_line_absent(self):
        assert blocks_containing_line([_block("b0", [10, 11])], 99) == frozenset()

    def test_returns_multiple_blocks_for_same_line(self):
        assert blocks_containing_line(
            [_block("b0", [10]), _block("b1", [10])], 10
        ) == frozenset({"b0", "b1"})

    def test_returns_empty_for_block_without_stmts_key(self):
        assert blocks_containing_line([{"id": "b0"}], 10) == frozenset()

    def test_does_not_mutate_input(self):
        blocks = [_block("b0", [10])]
        original = copy.deepcopy(blocks)
        blocks_containing_line(blocks, 10)
        assert blocks == original


class TestForwardReachable:
    def test_single_start_block_no_edges(self):
        assert forward_reachable(frozenset({"b0"}), []) == frozenset({"b0"})

    def test_follows_single_edge(self):
        assert forward_reachable(frozenset({"b0"}), [_edge("b0", "b1")]) == frozenset(
            {"b0", "b1"}
        )

    def test_follows_chain(self):
        edges = [_edge("b0", "b1"), _edge("b1", "b2")]
        assert forward_reachable(frozenset({"b0"}), edges) == frozenset(
            {"b0", "b1", "b2"}
        )

    def test_follows_branch(self):
        edges = [_edge("b0", "b1", "T"), _edge("b0", "b2", "F")]
        assert forward_reachable(frozenset({"b0"}), edges) == frozenset(
            {"b0", "b1", "b2"}
        )

    def test_does_not_follow_cycle_infinitely(self):
        edges = [_edge("b0", "b1"), _edge("b1", "b0")]
        assert forward_reachable(frozenset({"b0"}), edges) == frozenset({"b0", "b1"})

    def test_does_not_mutate_input(self):
        edges = [_edge("b0", "b1")]
        original = copy.deepcopy(edges)
        forward_reachable(frozenset({"b0"}), edges)
        assert edges == original


class TestBackwardReachable:
    def test_single_start_block_no_edges(self):
        assert backward_reachable(frozenset({"b2"}), []) == frozenset({"b2"})

    def test_follows_edge_backwards(self):
        assert backward_reachable(frozenset({"b1"}), [_edge("b0", "b1")]) == frozenset(
            {"b0", "b1"}
        )

    def test_follows_chain_backwards(self):
        edges = [_edge("b0", "b1"), _edge("b1", "b2")]
        assert backward_reachable(frozenset({"b2"}), edges) == frozenset(
            {"b0", "b1", "b2"}
        )

    def test_does_not_follow_cycle_infinitely(self):
        edges = [_edge("b0", "b1"), _edge("b1", "b0")]
        assert backward_reachable(frozenset({"b1"}), edges) == frozenset({"b0", "b1"})

    def test_does_not_mutate_input(self):
        edges = [_edge("b0", "b1")]
        original = copy.deepcopy(edges)
        backward_reachable(frozenset({"b1"}), edges)
        assert edges == original


class TestSliceBlocks:
    def test_keeps_blocks_in_kept(self):
        blocks = [_block("b0", [10]), _block("b1", [20]), _block("b2", [30])]
        assert [b["id"] for b in slice_blocks(blocks, frozenset({"b0", "b2"}))] == [
            "b0",
            "b2",
        ]

    def test_returns_empty_when_none_kept(self):
        assert slice_blocks([_block("b0", [10])], frozenset()) == []

    def test_does_not_mutate_input(self):
        blocks = [_block("b0", [10])]
        original = copy.deepcopy(blocks)
        slice_blocks(blocks, frozenset({"b0"}))
        assert blocks == original


class TestSliceEdges:
    def test_keeps_edges_with_both_endpoints_in_kept(self):
        edges = [_edge("b0", "b1"), _edge("b1", "b2"), _edge("b0", "b2")]
        result = slice_edges(edges, frozenset({"b0", "b1"}))
        assert len(result) == 1
        assert result[0]["fromBlock"] == "b0" and result[0]["toBlock"] == "b1"

    def test_drops_edges_with_missing_source(self):
        assert slice_edges([_edge("b99", "b1")], frozenset({"b1"})) == []

    def test_drops_edges_with_missing_target(self):
        assert slice_edges([_edge("b0", "b99")], frozenset({"b0"})) == []

    def test_does_not_mutate_input(self):
        edges = [_edge("b0", "b1")]
        original = copy.deepcopy(edges)
        slice_edges(edges, frozenset({"b0", "b1"}))
        assert edges == original


class TestSliceTraps:
    def _trap(
        self, handler: str, covered: list[str], handler_blocks: list[str]
    ) -> dict:
        return {
            "handler": handler,
            "type": "java.lang.Exception",
            "coveredBlocks": covered,
            "handlerBlocks": handler_blocks,
        }

    def test_keeps_trap_when_covered_blocks_intersect_kept(self):
        trap = self._trap("h0", ["b0", "b1"], ["h0"])
        assert len(slice_traps([trap], frozenset({"b0"}))) == 1

    def test_keeps_trap_when_handler_blocks_intersect_kept(self):
        trap = self._trap("h0", ["b5"], ["h0", "h1"])
        assert len(slice_traps([trap], frozenset({"h0"}))) == 1

    def test_drops_trap_with_no_intersection(self):
        trap = self._trap("h0", ["b5", "b6"], ["h0"])
        assert slice_traps([trap], frozenset({"b0", "b1"})) == []

    def test_trims_covered_blocks(self):
        trap = self._trap("h0", ["b0", "b1", "b2"], ["h0"])
        result = slice_traps([trap], frozenset({"b0", "b2"}))
        assert frozenset(result[0]["coveredBlocks"]) == frozenset({"b0", "b2"})

    def test_trims_handler_blocks_to_intersection(self):
        trap = self._trap("h0", ["b0"], ["h0", "h1", "h2"])
        result = slice_traps([trap], frozenset({"b0", "h0", "h2"}))
        assert frozenset(result[0]["handlerBlocks"]) == frozenset({"h0", "h2"})

    def test_does_not_mutate_input(self):
        trap = self._trap("h0", ["b0"], ["h0"])
        original = copy.deepcopy([trap])
        slice_traps([trap], frozenset({"b0"}))
        assert [trap] == original


class TestLinesInKeptBlocks:
    def test_collects_lines_from_kept_blocks(self):
        blocks = [_block("b0", [10, 11]), _block("b1", [20]), _block("b2", [30])]
        assert lines_in_kept_blocks(blocks, frozenset({"b0", "b2"})) == frozenset(
            {10, 11, 30}
        )

    def test_excludes_lines_from_dropped_blocks(self):
        blocks = [_block("b0", [10]), _block("b1", [20])]
        assert 20 not in lines_in_kept_blocks(blocks, frozenset({"b0"}))

    def test_returns_empty_when_no_kept_blocks(self):
        assert lines_in_kept_blocks([_block("b0", [10])], frozenset()) == frozenset()

    def test_does_not_mutate_input(self):
        blocks = [_block("b0", [10])]
        original = copy.deepcopy(blocks)
        lines_in_kept_blocks(blocks, frozenset({"b0"}))
        assert blocks == original


class TestSliceChildren:
    def _child(self, call_site_line: int) -> dict:
        return {
            "class": "com.example.Svc",
            "method": "m",
            "methodSignature": f"<Svc: void m{call_site_line}()>",
            "ref": True,
            "callSiteLine": call_site_line,
        }

    def test_keeps_children_in_kept_lines(self):
        children = [self._child(10), self._child(20), self._child(30)]
        assert [
            c["callSiteLine"] for c in slice_children(children, frozenset({10, 30}))
        ] == [
            10,
            30,
        ]

    def test_drops_children_outside_kept_lines(self):
        assert slice_children([self._child(99)], frozenset({10})) == []

    def test_excludes_child_without_callsite_line_key(self):
        # A child lacking callSiteLine uses default -1, which must not be in kept_lines.
        # Distinguishes default -1 from +1 (which could accidentally match line 1).
        child = {"class": "com.example.Svc", "method": "m", "ref": True}
        assert slice_children([child], frozenset({1})) == []

    def test_does_not_mutate_input(self):
        children = [self._child(10)]
        original = copy.deepcopy(children)
        slice_children(children, frozenset({10}))
        assert children == original


class TestClassFromSignature:
    def test_simple_signature(self):
        assert (
            class_from_signature("<com.example.Svc: void doWork()>")
            == "com.example.Svc"
        )

    def test_nested_package(self):
        assert (
            class_from_signature(
                "<org.foo.bar.Baz: java.lang.String process(int, boolean)>"
            )
            == "org.foo.bar.Baz"
        )

    def test_default_package(self):
        assert class_from_signature("<MyClass: void run()>") == "MyClass"


class TestIntraSlice:
    def _cfg(
        self,
        blocks: list[dict],
        edges: list[dict],
        children: list[dict] | None = None,
    ) -> dict:
        return {
            "class": "com.example.Svc",
            "method": "process",
            "methodSignature": "<Svc: void process()>",
            "blocks": blocks,
            "edges": edges,
            "traps": [],
            "children": children or [],
        }

    def test_linear_path_kept_in_full(self):
        blocks = [_block("b0", [10]), _block("b1", [20]), _block("b2", [30])]
        edges = [_edge("b0", "b1"), _edge("b1", "b2")]
        result = intra_slice(self._cfg(blocks, edges), 10, 30)
        assert frozenset(b["id"] for b in result["blocks"]) == frozenset(
            {"b0", "b1", "b2"}
        )

    def test_dead_branch_pruned(self):
        blocks = [
            _block("b0", [10]),
            _block("b1", [20]),
            _block("b2", [30]),
            _block("b3", [40]),
        ]
        edges = [_edge("b0", "b1", "T"), _edge("b0", "b2", "F"), _edge("b2", "b3")]
        result = intra_slice(self._cfg(blocks, edges), 10, 20)
        kept = frozenset(b["id"] for b in result["blocks"])
        assert kept == frozenset({"b0", "b1"})

    def test_children_filtered_by_callsite_line(self):
        blocks = [_block("b0", [10]), _block("b1", [20])]
        edges = [_edge("b0", "b1")]
        children = [
            {
                "class": "com.example.Svc",
                "method": "a",
                "methodSignature": "<Svc: void a()>",
                "ref": True,
                "callSiteLine": 10,
            },
            {
                "class": "com.example.Svc",
                "method": "b",
                "methodSignature": "<Svc: void b()>",
                "ref": True,
                "callSiteLine": 99,
            },
        ]
        result = intra_slice(self._cfg(blocks, edges, children=children), 10, 20)
        assert len(result["children"]) == 1
        assert result["children"][0]["callSiteLine"] == 10

    def test_drilldown_edges_excluded_from_slice_graph(self):
        # b0→b1→b3 (normal), b0→b2→b3 (drilldown). Slice to b3 must exclude b2.
        blocks = [
            _block("b0", [10]),
            _block("b1", [20]),
            _block("b2", [99]),
            _block("b3", [30]),
        ]
        edges = [
            _edge("b0", "b1"),
            _edge("b1", "b3"),
            {"fromBlock": "b0", "toBlock": "b2", "kind": "drilldown"},
            {"fromBlock": "b2", "toBlock": "b3", "kind": "drilldown"},
        ]
        result = intra_slice(self._cfg(blocks, edges), 10, 30)
        kept = frozenset(b["id"] for b in result["blocks"])
        assert "b2" not in kept
        assert frozenset({"b0", "b1", "b3"}).issubset(kept)

    def test_from_line_matched_not_at_first_block_excludes_earlier_blocks(self):
        # from_line=10 is in b1 (not b0). Slicing from b1 to b2 must drop b0.
        blocks = [_block("b0", [5]), _block("b1", [10]), _block("b2", [20])]
        edges = [_edge("b0", "b1"), _edge("b1", "b2")]
        result = intra_slice(self._cfg(blocks, edges), 10, 20)
        kept = frozenset(b["id"] for b in result["blocks"])
        assert kept == frozenset({"b1", "b2"})

    def test_from_line_not_found_falls_back_to_first_block(self):
        # from_line=999 not in any block → fallback to blocks[0]=b0.
        blocks = [_block("b0", [10]), _block("b1", [20])]
        edges = [_edge("b0", "b1")]
        result = intra_slice(self._cfg(blocks, edges), 999, 20)
        assert any(b["id"] == "b0" for b in result["blocks"])

    def test_to_line_not_found_falls_back_to_last_block(self):
        # to_line=999 not in any block → fallback to blocks[-1]=b2.
        blocks = [_block("b0", [10]), _block("b1", [20]), _block("b2", [30])]
        edges = [_edge("b0", "b1"), _edge("b1", "b2")]
        result = intra_slice(self._cfg(blocks, edges), 10, 999)
        assert frozenset(b["id"] for b in result["blocks"]) == frozenset(
            {"b0", "b1", "b2"}
        )

    def test_no_path_to_target_falls_back_to_from_blocks(self):
        # b0→b1, b2 isolated. No path from b0 to b2. Kept falls back to from_blocks={b0}.
        blocks = [_block("b0", [10]), _block("b1", [20]), _block("b2", [30])]
        edges = [_edge("b0", "b1")]
        result = intra_slice(self._cfg(blocks, edges), 10, 30)
        block_ids = frozenset(b["id"] for b in result["blocks"])
        assert "b0" in block_ids
        assert "b1" not in block_ids  # forward-only; no intersection with backward(b2)

    def test_result_edges_key_contains_sliced_edges(self):
        # The "edges" key in the result must hold sliced edges, not originals.
        # Kills mutations that write sliced_edges to a wrong key in the return dict.
        blocks = [_block("b0", [10]), _block("b1", [20]), _block("b2", [30])]
        edges = [_edge("b0", "b1"), _edge("b1", "b2")]
        result = intra_slice(self._cfg(blocks, edges), 10, 20)  # b2 excluded
        edge_pairs = {(e["fromBlock"], e["toBlock"]) for e in result["edges"]}
        assert ("b0", "b1") in edge_pairs
        assert ("b1", "b2") not in edge_pairs

    def test_result_traps_key_contains_sliced_traps(self):
        # The "traps" key in the result must reflect sliced traps.
        # Kills mutations that write sliced_traps to a wrong key, skip slicing,
        # or look up traps under a wrong cfg key.
        blocks = [_block("b0", [10]), _block("b1", [20]), _block("h0", [30])]
        edges = [_edge("b0", "b1")]
        cfg = {
            "class": "com.example.Svc",
            "method": "process",
            "methodSignature": "<Svc: void process()>",
            "blocks": blocks,
            "edges": edges,
            "traps": [{"coveredBlocks": ["b0"], "handlerBlocks": ["h0"]}],
            "children": [],
        }
        # kept={b0,b1}; h0 not in kept → handler pruned from trap
        result = intra_slice(cfg, 10, 20)
        assert isinstance(result["traps"], list)
        assert len(result["traps"]) == 1
        assert result["traps"][0]["handlerBlocks"] == []

    def test_does_not_mutate_input(self):
        blocks = [_block("b0", [10]), _block("b1", [20])]
        edges = [_edge("b0", "b1")]
        cfg = self._cfg(blocks, edges)
        original = copy.deepcopy(cfg)
        intra_slice(cfg, 10, 20)
        assert cfg == original


class TestIntraSliceWithTrapEdges:
    def _cfg(self, blocks: list[dict], edges: list[dict]) -> dict:
        return {
            "class": "com.example.Svc",
            "method": "process",
            "methodSignature": "<Svc: void process()>",
            "blocks": blocks,
            "edges": edges,
            "traps": [],
            "children": [],
        }

    def test_handler_block_reachable_via_trap_edge(self):
        blocks = [_block("b0", [10]), _block("b1", [20]), _block("h0", [30])]
        edges = [_edge("b0", "b1"), _trap_edge("b0", "h0")]
        result = intra_slice(self._cfg(blocks, edges), 10, 30)
        kept = frozenset(b["id"] for b in result["blocks"])
        assert "b0" in kept and "h0" in kept

    def test_normal_branch_excluded_when_not_on_trap_path(self):
        blocks = [_block("b0", [10]), _block("b1", [20]), _block("h0", [30])]
        edges = [_edge("b0", "b1"), _trap_edge("b0", "h0")]
        result = intra_slice(self._cfg(blocks, edges), 10, 30)
        assert "b1" not in frozenset(b["id"] for b in result["blocks"])

    def test_trap_edge_preserved_with_kind_and_traptype(self):
        blocks = [_block("b0", [10]), _block("h0", [30])]
        edges = [_trap_edge("b0", "h0", "com.example.Ex")]
        result = intra_slice(self._cfg(blocks, edges), 10, 30)
        trap_edges = [e for e in result["edges"] if e.get("kind") == "trap"]
        assert len(trap_edges) == 1
        assert trap_edges[0]["trapType"] == "com.example.Ex"

    def test_normal_edges_have_no_kind_field(self):
        blocks = [_block("b0", [10]), _block("b1", [20]), _block("h0", [30])]
        edges = [_edge("b0", "b1"), _trap_edge("b0", "h0")]
        result = intra_slice(self._cfg(blocks, edges), 10, 20)
        normal_edges = [e for e in result["edges"] if "kind" not in e]
        assert any(
            e["fromBlock"] == "b0" and e["toBlock"] == "b1" for e in normal_edges
        )

    def test_does_not_mutate_input(self):
        blocks = [_block("b0", [10]), _block("h0", [30])]
        edges = [_trap_edge("b0", "h0")]
        cfg = self._cfg(blocks, edges)
        original = copy.deepcopy(cfg)
        intra_slice(cfg, 10, 30)
        assert cfg == original


# ---------------------------------------------------------------------------
# Pruned conditional branch warnings
# ---------------------------------------------------------------------------


class TestPrunedConditionalEdges:
    def test_returns_labeled_edge_whose_target_was_removed(self):
        from org.mojo.tools.xtrace_slice import pruned_conditional_edges

        edges = [_edge("b0", "b1", "T"), _edge("b0", "b2", "F")]
        kept = frozenset({"b0", "b1"})  # b2 removed
        result = pruned_conditional_edges(edges, kept)
        assert len(result) == 1
        assert result[0]["fromBlock"] == "b0"
        assert result[0]["label"] == "F"

    def test_returns_t_labeled_edge_whose_target_was_removed(self):
        from org.mojo.tools.xtrace_slice import pruned_conditional_edges

        edges = [_edge("b0", "b1", "T"), _edge("b0", "b2", "F")]
        kept = frozenset({"b0", "b2"})  # b1 (T branch) removed
        result = pruned_conditional_edges(edges, kept)
        assert len(result) == 1
        assert result[0]["label"] == "T"

    def test_ignores_unlabeled_pruned_edges(self):
        from org.mojo.tools.xtrace_slice import pruned_conditional_edges

        edges = [_edge("b0", "b1"), _edge("b1", "b2")]
        kept = frozenset({"b0"})
        result = pruned_conditional_edges(edges, kept)
        assert result == []

    def test_no_result_when_both_targets_kept(self):
        from org.mojo.tools.xtrace_slice import pruned_conditional_edges

        edges = [_edge("b0", "b1", "T"), _edge("b0", "b2", "F")]
        kept = frozenset({"b0", "b1", "b2"})
        result = pruned_conditional_edges(edges, kept)
        assert result == []

    def test_ignores_edges_from_pruned_source(self):
        from org.mojo.tools.xtrace_slice import pruned_conditional_edges

        # b0 itself is not in kept — only warn about kept blocks losing a direction
        edges = [_edge("b0", "b1", "T"), _edge("b0", "b2", "F")]
        kept = frozenset({"b1", "b2"})
        result = pruned_conditional_edges(edges, kept)
        assert result == []


class TestIntraSlicePrunedBranchLogging:
    def _cfg(self, blocks, edges):
        return {
            "class": "com.example.Svc",
            "method": "process",
            "blocks": blocks,
            "edges": edges,
            "traps": [],
            "children": [],
        }

    def test_logs_warning_when_conditional_branch_pruned(self, caplog):
        import logging

        blocks = [_block("b0", [10]), _block("b1", [20]), _block("b2", [30])]
        edges = [_edge("b0", "b1", "T"), _edge("b0", "b2", "F"), _edge("b1", "b2")]
        # slice from 10 to 20: b2 is the to_block but also reachable from b1,
        # so kept = {b0, b1, b2}. Need b2 to be unreachable to force pruning.
        # Use a graph where F leads to b3 (dead end not on path to b1):
        blocks = [
            _block("b0", [10]),
            _block("b1", [20]),
            _block("b3", [99]),
        ]
        edges = [_edge("b0", "b1", "T"), _edge("b0", "b3", "F")]
        with caplog.at_level(logging.WARNING, logger="org.mojo.tools.xtrace_slice"):
            intra_slice(self._cfg(blocks, edges), 10, 20)
        assert any("pruned_branch" in r.message for r in caplog.records)
        assert any("b0" in r.message for r in caplog.records)

    def test_no_warning_when_both_branches_kept(self, caplog):
        import logging

        # Diamond: b0 branches T→b1 and F→b2, both converge at b3 (sink).
        # Slicing from b0 to b3 keeps all blocks — no branch pruned.
        blocks = [
            _block("b0", [10]),
            _block("b1", [20]),
            _block("b2", [30]),
            _block("b3", [40]),
        ]
        edges = [
            _edge("b0", "b1", "T"),
            _edge("b0", "b2", "F"),
            _edge("b1", "b3"),
            _edge("b2", "b3"),
        ]
        with caplog.at_level(logging.WARNING, logger="org.mojo.tools.xtrace_slice"):
            intra_slice(self._cfg(blocks, edges), 10, 40)
        assert not any("pruned_branch" in r.message for r in caplog.records)

    def test_log_message_content(self, caplog):
        import logging

        # F branch (b0→b3) is pruned; verify log message content is correct.
        blocks = [_block("b0", [10]), _block("b1", [20]), _block("b3", [99])]
        edges = [_edge("b0", "b1", "T"), _edge("b0", "b3", "F")]
        with caplog.at_level(logging.WARNING, logger="org.mojo.tools.xtrace_slice"):
            intra_slice(self._cfg(blocks, edges), 10, 20)
        assert any(r.message.startswith("[pruned_branch]") for r in caplog.records)
        msg = next(r.message for r in caplog.records if "pruned" in r.message)
        assert "com.example.Svc" in msg  # class name present
        assert "process" in msg  # method name present
        assert "F" in msg  # pruned edge label
        assert "b3" in msg  # toBlock of pruned edge


# ---------------------------------------------------------------------------
# CLI tests — equivalent to TestSliceParamsInterSlice and TestSliceParamsIntraSlice
# ---------------------------------------------------------------------------


def _run_xtrace_slice(args: list[str], input_json: dict) -> dict:
    result = subprocess.run(
        [sys.executable, "-m", "org.mojo.tools.xtrace_slice", *args],
        input=json.dumps(input_json),
        capture_output=True,
        text=True,
        cwd=_PYTHON_DIR,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _inter_envelope() -> dict:
    """Fixture matching TestSliceParamsInterSlice._envelope()."""
    return {
        "trace": {
            "class": "com.example.A",
            "method": "doStuff",
            "lineStart": 10,
            "lineEnd": 50,
            "methodSignature": "<com.example.A: void doStuff()>",
            "blocks": [],
            "edges": [],
            "children": [
                {
                    "class": "com.example.B",
                    "method": "helper",
                    "lineStart": 20,
                    "lineEnd": 30,
                    "methodSignature": "<com.example.B: void helper()>",
                    "blocks": [],
                    "edges": [],
                    "children": [],
                }
            ],
        },
        "refIndex": {},
    }


def _intra_envelope() -> dict:
    """Fixture matching TestSliceParamsIntraSlice._envelope()."""
    return {
        "trace": {
            "class": "com.example.Svc",
            "method": "doWork",
            "methodSignature": "<com.example.Svc: void doWork()>",
            "lineStart": 10,
            "lineEnd": 40,
            "blocks": [
                {"id": "b0", "stmts": [{"line": 10}, {"line": 11}]},
                {"id": "b1", "stmts": [{"line": 20}, {"line": 21}]},
                {"id": "b2", "stmts": [{"line": 30}, {"line": 31}]},
            ],
            "edges": [
                {"fromBlock": "b0", "toBlock": "b1"},
                {"fromBlock": "b1", "toBlock": "b2"},
            ],
            "traps": [],
            "children": [],
        },
        "refIndex": {},
    }


class TestXtraceSliceInterSliceCLI:
    """Equivalent to TestSliceParamsInterSlice in test_xtrace_inter_slice_unit.py."""

    def test_from_and_to_includes_all_four_fields(self):
        out = _run_xtrace_slice(
            [
                "--from",
                "com.example.A:10",
                "--to",
                "com.example.B:20",
            ],
            _inter_envelope(),
        )
        params = out["sliceParams"]
        assert params["fromClass"] == "com.example.A"
        assert params["fromLine"] == 10
        assert params["toClass"] == "com.example.B"
        assert params["toLine"] == 20

    def test_from_only_omits_to_fields(self):
        out = _run_xtrace_slice(["--from", "com.example.A"], _inter_envelope())
        params = out["sliceParams"]
        assert params["fromClass"] == "com.example.A"
        assert "fromLine" not in params
        assert "toClass" not in params
        assert "toLine" not in params

    def test_to_only_omits_from_fields(self):
        out = _run_xtrace_slice(["--to", "com.example.B:20"], _inter_envelope())
        params = out["sliceParams"]
        assert params["toClass"] == "com.example.B"
        assert params["toLine"] == 20
        assert "fromClass" not in params
        assert "fromLine" not in params

    def test_from_line_zero_omitted_from_params(self):
        out = _run_xtrace_slice(["--from", "com.example.A:0"], _inter_envelope())
        params = out["sliceParams"]
        assert params["fromClass"] == "com.example.A"
        assert "fromLine" not in params

    def test_no_slice_params_when_no_args(self):
        out = _run_xtrace_slice([], _inter_envelope())
        assert "sliceParams" not in out

    def test_the_separate_line_flags_are_gone(self):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "org.mojo.tools.xtrace_slice",
                "--to",
                "com.example.B",
                "--to-line",
                "20",
            ],
            input=json.dumps(_inter_envelope()),
            capture_output=True,
            text=True,
            cwd=_PYTHON_DIR,
        )
        assert result.returncode != 0
        assert "unrecognized arguments: --to-line" in result.stderr

    def test_malformed_spec_exits_nonzero_naming_the_forms(self):
        result = subprocess.run(
            [sys.executable, "-m", "org.mojo.tools.xtrace_slice", "--to", "C#"],
            input=json.dumps(_inter_envelope()),
            capture_output=True,
            text=True,
            cwd=_PYTHON_DIR,
        )
        assert result.returncode != 0
        assert "'C#' names no method" in result.stderr
        assert "Traceback" not in result.stderr

    def test_from_class_and_method_navigates_to_that_method(self):
        out = _run_xtrace_slice(["--from", "com.example.B#helper"], _inter_envelope())
        assert out["trace"]["methodSignature"] == "<com.example.B: void helper()>"
        assert out["sliceParams"] == {"fromClass": "com.example.B"}

    def test_to_exact_signature_prunes_to_that_method(self):
        out = _run_xtrace_slice(
            ["--to", "<com.example.B: void helper()>"], _inter_envelope()
        )
        assert [c["methodSignature"] for c in out["trace"]["children"]] == [
            "<com.example.B: void helper()>"
        ]
        assert out["sliceParams"] == {"toClass": "com.example.B"}

    def test_same_class_but_a_different_method_is_an_inter_slice(self):
        envelope = _inter_envelope()
        callee = envelope["trace"]["children"][0]
        envelope["trace"]["children"] = [
            {**callee, "class": "com.example.A", "method": "helper"}
        ]
        out = _run_xtrace_slice(
            ["--from", "com.example.A#doStuff", "--to", "com.example.A#helper"],
            envelope,
        )
        assert [c["method"] for c in out["trace"]["children"]] == ["helper"]

    def test_to_a_method_the_trace_lacks_exits_nonzero(self):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "org.mojo.tools.xtrace_slice",
                "--to",
                "com.example.B#missing",
            ],
            input=json.dumps(_inter_envelope()),
            capture_output=True,
            text=True,
            cwd=_PYTHON_DIR,
        )
        assert result.returncode != 0
        assert "com.example.B#missing" in result.stderr

    def test_from_not_found_exits_nonzero(self):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "org.mojo.tools.xtrace_slice",
                "--from",
                "com.example.Missing",
            ],
            input=json.dumps(_inter_envelope()),
            capture_output=True,
            text=True,
            cwd=_PYTHON_DIR,
        )
        assert result.returncode != 0


class TestXtraceSliceIntraSliceCLI:
    """Equivalent to TestSliceParamsIntraSlice in test_xtrace_intra_slice.py."""

    def test_intra_includes_from_and_to_fields(self):
        out = _run_xtrace_slice(
            [
                "--from",
                "com.example.Svc:10",
                "--to",
                "com.example.Svc:30",
            ],
            _intra_envelope(),
        )
        params = out["sliceParams"]
        assert params["fromClass"] == "com.example.Svc"
        assert params["fromLine"] == 10
        assert params["toClass"] == "com.example.Svc"
        assert params["toLine"] == 30

    def test_intra_slice_keeps_correct_blocks(self):
        out = _run_xtrace_slice(
            [
                "--from",
                "com.example.Svc:10",
                "--to",
                "com.example.Svc:20",
            ],
            _intra_envelope(),
        )
        kept_ids = {b["id"] for b in out["trace"]["blocks"]}
        assert "b0" in kept_ids
        assert "b1" in kept_ids
        assert "b2" not in kept_ids

    def test_class_extracted_from_nested_signature(self):
        envelope = _intra_envelope()
        envelope["trace"]["class"] = "org.foo.bar.Baz"
        envelope["trace"][
            "methodSignature"
        ] = "<org.foo.bar.Baz: java.lang.String process(int, boolean)>"
        out = _run_xtrace_slice(
            [
                "--from",
                "org.foo.bar.Baz:10",
                "--to",
                "org.foo.bar.Baz:30",
            ],
            envelope,
        )
        params = out["sliceParams"]
        assert params["fromClass"] == "org.foo.bar.Baz"
        assert params["toClass"] == "org.foo.bar.Baz"
