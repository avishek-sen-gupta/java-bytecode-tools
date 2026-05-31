"""Tests for xtrace_src_flat_paths_core — DFS path enumeration."""

from org.mojo.tools.xtrace_src_flat_paths_core import (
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


class TestEnumerateBlockPathsMaxPaths:
    """max_paths=N caps results; default (0) means unlimited."""

    # Diamond CFG: b0 → b1|b2 → b3 (2 paths)
    BLOCKS = [
        {"id": "b0", "stmts": [{"line": 10}]},
        {"id": "b1", "stmts": [{"line": 20}]},
        {"id": "b2", "stmts": [{"line": 21}]},
        {"id": "b3", "stmts": [{"line": 30}]},
    ]
    EDGES = [
        {"fromBlock": "b0", "toBlock": "b1"},
        {"fromBlock": "b0", "toBlock": "b2"},
        {"fromBlock": "b1", "toBlock": "b3"},
        {"fromBlock": "b2", "toBlock": "b3"},
    ]

    def test_max_paths_limits_result_count(self):
        paths = enumerate_block_paths(self.BLOCKS, self.EDGES, 10, 30, max_paths=1)
        assert len(paths) == 1

    def test_max_paths_larger_than_available_returns_all(self):
        paths = enumerate_block_paths(self.BLOCKS, self.EDGES, 10, 30, max_paths=99)
        assert len(paths) == 2

    def test_max_paths_zero_means_unlimited(self):
        paths = enumerate_block_paths(self.BLOCKS, self.EDGES, 10, 30, max_paths=0)
        assert len(paths) == 2

    def test_default_is_unlimited(self):
        paths = enumerate_block_paths(self.BLOCKS, self.EDGES, 10, 30)
        assert len(paths) == 2


from org.mojo.tools.xtrace_src_flat_paths_core import collect_steps, PathStep


class TestCollectSteps:
    def test_collects_lines_from_blocks(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}, {"line": 11}]},
            {"id": "b1", "stmts": [{"line": 20}]},
        ]
        block_index = {b["id"]: b for b in blocks}
        steps = collect_steps(["b0", "b1"], block_index, "com.example.Foo")
        assert steps == [
            PathStep(line=10, cls="com.example.Foo"),
            PathStep(line=11, cls="com.example.Foo"),
            PathStep(line=20, cls="com.example.Foo"),
        ]

    def test_deduplicates_consecutive(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 10}]},  # same line
            {"id": "b2", "stmts": [{"line": 20}]},
        ]
        block_index = {b["id"]: b for b in blocks}
        steps = collect_steps(["b0", "b1", "b2"], block_index, "com.example.Foo")
        assert steps == [
            PathStep(line=10, cls="com.example.Foo"),
            PathStep(line=20, cls="com.example.Foo"),
        ]

    def test_same_line_different_class_not_deduplicated(self):
        blocks_a = [{"id": "b0", "stmts": [{"line": 10}]}]
        blocks_b = [{"id": "b1", "stmts": [{"line": 10}]}]
        block_index = {b["id"]: b for b in blocks_a + blocks_b}
        # Simulate two method contexts by collecting and concatenating
        steps_a = collect_steps(["b0"], block_index, "com.example.A")
        steps_b = collect_steps(["b1"], block_index, "com.example.B")
        combined = steps_a + steps_b
        assert len(combined) == 2
        assert combined[0].cls == "com.example.A"
        assert combined[1].cls == "com.example.B"

    def test_does_not_mutate_input(self):
        blocks = [{"id": "b0", "stmts": [{"line": 10}]}]
        block_index = {b["id"]: b for b in blocks}
        original_keys = set(block_index.keys())
        collect_steps(["b0"], block_index, "com.example.Foo")
        assert set(block_index.keys()) == original_keys
