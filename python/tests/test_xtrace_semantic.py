"""Tests for xtrace_semantic: pure-function passes for semantic graph building."""

from copy import deepcopy

from org.mojo.tools.xtrace_semantic import (
    _classify_group,
    _resolve_edge_triples,
    assign_clusters_pass,
    assign_trap_clusters,
    blocks_for_cluster,
    build_semantic_graph_pass,
    merge_block_stmts,
    merge_stmts_pass,
)
from org.mojo.tools.xtrace_types import (
    ClusterRole,
    NodeCounter,
    NodeKind,
    RawStmt,
    RawTrap,
)

# --- merge_block_stmts ---


class TestMergeBlockStmts:
    def test_empty_stmts(self):
        assert merge_block_stmts([]) == []

    def test_single_stmt(self):
        stmts: list[RawStmt] = [{"line": 10}]
        result = merge_block_stmts(stmts)
        assert len(result) == 1
        assert result[0]["line"] == 10

    def test_merges_same_line(self):
        stmts: list[RawStmt] = [{"line": 10}, {"line": 10}]
        result = merge_block_stmts(stmts)
        assert len(result) == 1
        assert result[0]["line"] == 10

    def test_different_lines_sorted(self):
        stmts: list[RawStmt] = [{"line": 20}, {"line": 10}]
        result = merge_block_stmts(stmts)
        assert len(result) == 2
        assert result[0]["line"] == 10
        assert result[1]["line"] == 20

    def test_negative_line_skipped(self):
        stmts: list[RawStmt] = [{"line": -1}, {"line": 10}]
        result = merge_block_stmts(stmts)
        assert len(result) == 1
        assert result[0]["line"] == 10

    def test_does_not_mutate_input(self):
        stmts: list[RawStmt] = [{"line": 10}]
        stmts_copy = deepcopy(stmts)
        merge_block_stmts(stmts)
        assert stmts == stmts_copy

    # Branch block behaviour
    def test_branch_conditional_preserved_as_last_entry(self):
        # Conditional (last stmt) shares line 10 with an earlier stmt.
        # It must remain the final entry so _process_block_stmts labels it BRANCH.
        stmts: list[RawStmt] = [{"line": 9}, {"line": 10}, {"line": 9}]
        result = merge_block_stmts(stmts, is_branch=True)
        assert result[-1]["line"] == 9  # conditional at line 9 is last
        assert result[-2]["line"] == 10  # earlier stmt at line 10 is before it

    def test_branch_conditional_not_duplicated_when_line_unique(self):
        # Conditional line 12 does not appear earlier — behaves normally.
        stmts: list[RawStmt] = [{"line": 10}, {"line": 11}, {"line": 12}]
        result = merge_block_stmts(stmts, is_branch=True)
        assert [e["line"] for e in result] == [10, 11, 12]

    def test_branch_conditional_line_excluded_from_preceding_entries(self):
        # Line 10 appears both in preceding stmts and as the conditional.
        # Preceding occurrence must not produce a separate entry for line 10.
        stmts: list[RawStmt] = [{"line": 10}, {"line": 11}, {"line": 10}]
        result = merge_block_stmts(stmts, is_branch=True)
        assert result.count({"line": 10}) == 1  # only the conditional
        assert result[-1]["line"] == 10


# --- assign_trap_clusters ---


class TestAssignTrapClusters:
    def test_empty_traps(self):
        assert assign_trap_clusters([]) == {}

    def test_single_trap(self):
        traps: list[RawTrap] = [
            {
                "handler": "b2",
                "type": "java.io.IOException",
                "coveredBlocks": ["b0", "b1"],
                "handlerBlocks": ["b2", "b3"],
            }
        ]
        result = assign_trap_clusters(traps)
        assert result["b0"]["kind"] == ClusterRole.TRY
        assert result["b0"]["trapIndex"] == 0
        assert result["b2"]["kind"] == ClusterRole.HANDLER
        assert result["b2"]["trapIndex"] == 0

    def test_handler_wins_over_covered(self):
        traps: list[RawTrap] = [
            {
                "handler": "b2",
                "type": "Exception",
                "coveredBlocks": ["b0", "b2"],
                "handlerBlocks": ["b2"],
            }
        ]
        result = assign_trap_clusters(traps)
        assert result["b2"]["kind"] == ClusterRole.HANDLER


# --- blocks_for_cluster ---


class TestBlocksForCluster:
    def test_filters_by_kind_and_index(self):
        assignment = {
            "b0": {"kind": ClusterRole.TRY, "trapIndex": 0},
            "b1": {"kind": ClusterRole.TRY, "trapIndex": 0},
            "b2": {"kind": ClusterRole.HANDLER, "trapIndex": 0},
            "b3": {"kind": ClusterRole.TRY, "trapIndex": 1},
        }
        result = blocks_for_cluster(assignment, ClusterRole.TRY, 0)
        assert result == ["b0", "b1"]

    def test_empty_assignment(self):
        assert blocks_for_cluster({}, ClusterRole.TRY, 0) == []


# --- merge_stmts_pass ---


class TestMergeStmtsPass:
    def test_leaf_node_passthrough(self):
        tree = {"class": "Foo", "method": "bar", "ref": True}
        result = merge_stmts_pass(tree)
        assert result.get("ref") is True

    def test_blocks_get_merged_stmts(self):
        tree = {
            "class": "Foo",
            "method": "bar",
            "blocks": [
                {
                    "id": "b0",
                    "stmts": [{"line": 10}, {"line": 10}],
                }
            ],
        }
        result = merge_stmts_pass(tree)
        merged = result["blocks"][0]["mergedStmts"]
        assert len(merged) == 1
        assert merged[0]["line"] == 10

    def test_does_not_mutate_input(self):
        tree = {
            "class": "Foo",
            "method": "bar",
            "blocks": [{"id": "b0", "stmts": [{"line": 10}]}],
        }
        tree_copy = deepcopy(tree)
        merge_stmts_pass(tree)
        assert tree == tree_copy

    def test_branch_block_conditional_stands_alone(self):
        # b0 is a branch block (T edge). Its last stmt (line 9) shares a line
        # with an earlier stmt — after merge, line 9 must be the final entry.
        tree = {
            "class": "Foo",
            "method": "bar",
            "blocks": [{"id": "b0", "stmts": [{"line": 9}, {"line": 10}, {"line": 9}]}],
            "edges": [{"fromBlock": "b0", "toBlock": "b1", "label": "T"}],
        }
        result = merge_stmts_pass(tree)
        merged = result["blocks"][0]["mergedStmts"]
        assert merged[-1]["line"] == 9

    def test_non_branch_block_unchanged_dedup_behaviour(self):
        # b0 has no T/F edge — original sort+dedup applies.
        tree = {
            "class": "Foo",
            "method": "bar",
            "blocks": [{"id": "b0", "stmts": [{"line": 9}, {"line": 10}, {"line": 9}]}],
            "edges": [],
        }
        result = merge_stmts_pass(tree)
        merged = result["blocks"][0]["mergedStmts"]
        assert [e["line"] for e in merged] == [9, 10]


# --- assign_clusters_pass ---


class TestAssignClustersPass:
    def test_adds_cluster_assignment(self):
        tree = {
            "class": "Foo",
            "method": "bar",
            "traps": [
                {
                    "handler": "b2",
                    "type": "Exception",
                    "coveredBlocks": ["b0"],
                    "handlerBlocks": ["b2"],
                }
            ],
        }
        result = assign_clusters_pass(tree)
        assignment = result.get("metadata", {}).get("clusterAssignment", {})
        assert "b0" in assignment
        assert assignment["b0"]["kind"] == ClusterRole.TRY


# --- build_semantic_graph_pass ---


class TestBuildSemanticGraphPass:
    def test_leaf_passthrough(self):
        tree = {"class": "Foo", "method": "bar", "ref": True}
        result, counter = build_semantic_graph_pass(tree)
        assert result.get("ref") is True
        assert counter.value == 0

    def test_blocks_method(self):
        tree = {
            "class": "Foo",
            "method": "bar",
            "blocks": [
                {"id": "b0", "stmts": [{"line": 10}]},
                {"id": "b1", "stmts": [{"line": 11}]},
            ],
            "edges": [{"fromBlock": "b0", "toBlock": "b1"}],
            "traps": [],
            "metadata": {},
        }
        enriched = merge_stmts_pass(tree)
        result, counter = build_semantic_graph_pass(enriched)
        assert len(result.get("nodes", [])) == 2
        assert len(result.get("edges", [])) == 1

    def test_counter_threading(self):
        tree = {
            "class": "Foo",
            "method": "bar",
            "blocks": [{"id": "b0", "stmts": [{"line": 10}]}],
            "edges": [],
            "traps": [],
            "metadata": {},
        }
        enriched = merge_stmts_pass(tree)
        result, counter = build_semantic_graph_pass(enriched, NodeCounter(100))
        assert result["nodes"][0]["id"] == "n100"
        assert counter.value == 101

    def test_nodes_carry_class_name(self):
        tree = {
            "class": "com.example.Foo",
            "method": "bar",
            "blocks": [{"id": "b0", "stmts": [{"line": 10}]}],
            "edges": [],
            "traps": [],
        }
        enriched = merge_stmts_pass(tree)
        enriched = assign_clusters_pass(enriched)
        result, _ = build_semantic_graph_pass(enriched)
        assert result["nodes"][0]["className"] == "com.example.Foo"

    def test_stmt_id_survives_full_plain_block_pass_chain(self):
        # stmtId must flow: RawStmt → merge_block_stmts → MergedStmt → SemanticNode
        tree = {
            "class": "com.example.Foo",
            "method": "bar",
            "blocks": [{"id": "b0", "stmts": [{"line": 10, "stmtId": "s42"}]}],
            "edges": [],
            "traps": [],
            "metadata": {},
        }
        enriched = merge_stmts_pass(tree)
        result, _ = build_semantic_graph_pass(enriched)
        assert result["nodes"][0]["stmtId"] == "s42"

    def test_stmt_id_survives_full_branch_block_pass_chain(self):
        # stmtId on the conditional stmt must reach the BRANCH SemanticNode
        tree = {
            "class": "com.example.Foo",
            "method": "bar",
            "blocks": [
                {
                    "id": "b0",
                    "stmts": [
                        {"line": 10, "stmtId": "s1"},
                        {"line": 11, "stmtId": "s2"},
                    ],
                },
                {"id": "b1", "stmts": [{"line": 12}]},
                {"id": "b2", "stmts": [{"line": 13}]},
            ],
            "edges": [
                {"fromBlock": "b0", "toBlock": "b1", "label": "T"},
                {"fromBlock": "b0", "toBlock": "b2", "label": "F"},
            ],
            "traps": [],
            "metadata": {},
        }
        enriched = merge_stmts_pass(tree)
        result, _ = build_semantic_graph_pass(enriched)
        branch_nodes = [n for n in result["nodes"] if n["kind"] == NodeKind.BRANCH]
        assert len(branch_nodes) == 1
        assert branch_nodes[0]["stmtId"] == "s2"


# --- trap edge propagation ---


class TestTrapEdgePropagation:
    """Trap edges emitted by ForwardTracer should appear in semantic graph with kind='trap'."""

    def _cfg_with_trap_edge(self):
        return {
            "class": "com.example.Svc",
            "method": "handle",
            "blocks": [
                {"id": "B0", "stmts": [{"line": 10}]},
                {"id": "B1", "stmts": [{"line": 11}]},
                {"id": "B2", "stmts": [{"line": 20}]},
            ],
            "edges": [
                {"fromBlock": "B0", "toBlock": "B1"},
                {
                    "fromBlock": "B0",
                    "toBlock": "B2",
                    "kind": "trap",
                    "trapType": "java.lang.Exception",
                },
            ],
            "traps": [],
            "metadata": {},
        }

    def test_trap_edge_preserved_with_kind_in_semantic_graph(self):
        cfg = self._cfg_with_trap_edge()
        enriched = merge_stmts_pass(cfg)
        result, _ = build_semantic_graph_pass(enriched)
        trap_edges = [e for e in result.get("edges", []) if e.get("kind") == "trap"]
        assert len(trap_edges) >= 1

    def test_normal_edge_has_no_kind_field(self):
        cfg = self._cfg_with_trap_edge()
        enriched = merge_stmts_pass(cfg)
        result, _ = build_semantic_graph_pass(enriched)
        normal_edges = [e for e in result.get("edges", []) if "kind" not in e]
        assert len(normal_edges) >= 1

    def test_resolve_edge_triples_preserves_kind(self):
        block_first = {"B0": "n0", "B2": "n2"}
        block_last = {"B0": "n0", "B2": "n2"}
        raw_edges = [
            {
                "fromBlock": "B0",
                "toBlock": "B2",
                "kind": "trap",
                "trapType": "java.lang.Exception",
            },
        ]
        resolved = _resolve_edge_triples(raw_edges, block_first, block_last)
        assert resolved[0].get("kind") == "trap"

    def test_classify_group_emits_kind_for_trap(self):
        group = [
            {
                "from_nid": "n0",
                "to_nid": "n2",
                "label": "",
                "to_block": "B2",
                "kind": "trap",
            }
        ]
        edges = _classify_group(group)
        assert edges[0].get("kind") == "trap"
