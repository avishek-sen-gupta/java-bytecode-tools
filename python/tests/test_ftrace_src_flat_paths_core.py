"""Tests for ftrace_src_flat_paths_core — DFS path enumeration."""

from ftrace_src_flat_paths_core import (
    find_blocks_containing_line,
    enumerate_block_paths,
)


class TestFindBlocksContainingLine:
    def test_finds_matching_block(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}, {"line": 11}]},
            {"id": "b1", "stmts": [{"line": 20}]},
        ]
        assert find_blocks_containing_line(blocks, 10) == frozenset({"b0"})

    def test_returns_multiple_blocks(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 10}]},
        ]
        assert find_blocks_containing_line(blocks, 10) == frozenset({"b0", "b1"})

    def test_no_match_returns_empty(self):
        blocks = [{"id": "b0", "stmts": [{"line": 10}]}]
        assert find_blocks_containing_line(blocks, 99) == frozenset()


class TestEnumerateBlockPaths:
    def test_linear_path(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 20}]},
            {"id": "b2", "stmts": [{"line": 30}]},
        ]
        edges = [
            {"fromBlock": "b0", "toBlock": "b1"},
            {"fromBlock": "b1", "toBlock": "b2"},
        ]
        paths = enumerate_block_paths(blocks, edges, 10, 30)
        assert paths == [["b0", "b1", "b2"]]

    def test_diamond_produces_two_paths(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 20}]},
            {"id": "b2", "stmts": [{"line": 21}]},
            {"id": "b3", "stmts": [{"line": 30}]},
        ]
        edges = [
            {"fromBlock": "b0", "toBlock": "b1"},
            {"fromBlock": "b0", "toBlock": "b2"},
            {"fromBlock": "b1", "toBlock": "b3"},
            {"fromBlock": "b2", "toBlock": "b3"},
        ]
        paths = enumerate_block_paths(blocks, edges, 10, 30)
        assert len(paths) == 2
        assert ["b0", "b1", "b3"] in paths
        assert ["b0", "b2", "b3"] in paths

    def test_cycle_terminates(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 20}]},
            {"id": "b2", "stmts": [{"line": 30}]},
        ]
        edges = [
            {"fromBlock": "b0", "toBlock": "b1"},
            {"fromBlock": "b1", "toBlock": "b0"},  # back-edge
            {"fromBlock": "b1", "toBlock": "b2"},
        ]
        paths = enumerate_block_paths(blocks, edges, 10, 30)
        assert paths == [["b0", "b1", "b2"]]

    def test_no_path_returns_empty(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 30}]},
        ]
        edges: list[dict] = []  # no edges
        paths = enumerate_block_paths(blocks, edges, 10, 30)
        assert paths == []

    def test_source_is_sink(self):
        blocks = [{"id": "b0", "stmts": [{"line": 10}, {"line": 30}]}]
        edges: list[dict] = []
        paths = enumerate_block_paths(blocks, edges, 10, 30)
        # Source block IS the sink block → single path of one block
        assert paths == [["b0"]]
