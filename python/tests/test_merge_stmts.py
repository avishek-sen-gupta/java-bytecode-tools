"""Tests for pass 1: merge_stmts."""

from org.mojo.tools.ftrace_types import MergedStmt, RawBlock


class TestMergeBlockStmts:
    """Unit tests for the per-block stmt merging function."""

    def test_single_stmt(self):
        from org.mojo.tools.ftrace_semantic import merge_block_stmts

        result: list[MergedStmt] = merge_block_stmts([{"line": 5}])
        assert result == [{"line": 5}]

    def test_multiple_stmts_same_line_deduplicates(self):
        from org.mojo.tools.ftrace_semantic import merge_block_stmts

        result = merge_block_stmts([{"line": 9}, {"line": 9}, {"line": 9}])
        assert len(result) == 1
        assert result[0]["line"] == 9

    def test_negative_lines_excluded(self):
        from org.mojo.tools.ftrace_semantic import merge_block_stmts

        result = merge_block_stmts([{"line": -1}, {"line": 5}])
        assert len(result) == 1
        assert result[0]["line"] == 5

    def test_sorted_by_line(self):
        from org.mojo.tools.ftrace_semantic import merge_block_stmts

        result = merge_block_stmts([{"line": 10}, {"line": 3}, {"line": 7}])
        assert [m["line"] for m in result] == [3, 7, 10]

    def test_empty_stmts(self):
        from org.mojo.tools.ftrace_semantic import merge_block_stmts

        assert merge_block_stmts([]) == []


class TestMergeStmtsPass:
    """Tests for the full tree-walking pass."""

    def test_adds_merged_stmts_to_blocks(self):
        from org.mojo.tools.ftrace_semantic import merge_stmts_pass

        tree = {
            "class": "Svc",
            "method": "run",
            "blocks": [
                {
                    "id": "B0",
                    "stmts": [{"line": 5}, {"line": 5}],
                },
            ],
            "traps": [],
            "children": [],
        }
        result = merge_stmts_pass(tree)
        assert result is not tree
        assert "mergedStmts" in result["blocks"][0]
        assert result["blocks"][0]["mergedStmts"][0]["line"] == 5

    def test_preserves_raw_stmts(self):
        from org.mojo.tools.ftrace_semantic import merge_stmts_pass

        tree = {
            "class": "Svc",
            "method": "run",
            "blocks": [
                {"id": "B0", "stmts": [{"line": 5}]},
            ],
            "traps": [],
            "children": [],
        }
        result = merge_stmts_pass(tree)
        assert "stmts" in result["blocks"][0]

    def test_recurses_into_children(self):
        from org.mojo.tools.ftrace_semantic import merge_stmts_pass

        tree = {
            "class": "Svc",
            "method": "run",
            "blocks": [{"id": "B0", "stmts": [{"line": 5}]}],
            "traps": [],
            "children": [
                {
                    "class": "Svc",
                    "method": "inner",
                    "blocks": [{"id": "B0", "stmts": [{"line": 10}]}],
                    "traps": [],
                    "children": [],
                }
            ],
        }
        result = merge_stmts_pass(tree)
        assert "mergedStmts" in result["children"][0]["blocks"][0]

    def test_leaf_nodes_pass_through(self):
        from org.mojo.tools.ftrace_semantic import merge_stmts_pass

        tree = {"class": "Svc", "method": "run", "ref": True, "methodSignature": "sig"}
        result = merge_stmts_pass(tree)
        assert result == tree
        assert result is not tree

    def test_does_not_mutate_input(self):
        from org.mojo.tools.ftrace_semantic import merge_stmts_pass
        import copy

        tree = {
            "class": "Svc",
            "method": "run",
            "blocks": [{"id": "B0", "stmts": [{"line": 5}]}],
            "traps": [],
            "children": [],
        }
        original = copy.deepcopy(tree)
        merge_stmts_pass(tree)
        assert tree == original
