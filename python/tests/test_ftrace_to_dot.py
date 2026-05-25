"""Tests for ftrace_to_dot helper functions."""


class TestShortLabel:
    def test_extracts_short_class_and_method(self):
        from ftrace_to_dot import short_label

        node = {"class": "com.example.OrderService", "method": "processOrder"}
        assert short_label(node) == "OrderService.processOrder"

    def test_handles_missing_fields(self):
        from ftrace_to_dot import short_label

        assert short_label({}) == "?.?"


class TestBlockLabel:
    def test_includes_stmt_lines(self):
        from ftrace_to_dot import block_label

        block = {"id": "B0", "stmts": [{"line": 18, "text": "x = arg0"}]}
        label = block_label(block)
        assert "18" in label
        assert "x = arg0" in label

    def test_includes_branch_condition(self):
        from ftrace_to_dot import block_label

        block = {
            "id": "B0",
            "stmts": [{"line": 18, "text": "if (x > 0)"}],
            "branchCondition": "x > 0",
        }
        label = block_label(block)
        assert "x > 0" in label

    def test_truncates_at_five_stmts(self):
        from ftrace_to_dot import block_label

        stmts = [{"line": i, "text": f"stmt{i}"} for i in range(8)]
        block = {"id": "B0", "stmts": stmts}
        label = block_label(block)
        assert "stmt7" not in label
        assert "stmt4" in label

    def test_falls_back_to_block_id_when_empty(self):
        from ftrace_to_dot import block_label

        block = {"id": "B0", "stmts": []}
        assert block_label(block) == "B0"


class TestFindBlockForLine:
    def test_returns_block_id_when_line_present(self):
        from ftrace_to_dot import find_block_for_line

        blocks = [
            {"id": "B0", "stmts": [{"line": 18, "text": "x = 1"}]},
            {"id": "B1", "stmts": [{"line": 22, "text": "y = 2"}]},
        ]
        assert find_block_for_line(blocks, 22) == "B1"

    def test_returns_empty_string_when_no_match(self):
        from ftrace_to_dot import find_block_for_line

        blocks = [{"id": "B0", "stmts": [{"line": 18, "text": "x = 1"}]}]
        assert find_block_for_line(blocks, 99) == ""

    def test_returns_empty_string_for_empty_blocks(self):
        from ftrace_to_dot import find_block_for_line

        assert find_block_for_line([], 18) == ""


class TestNodeId:
    def test_produces_stable_id(self):
        from ftrace_to_dot import _node_id

        assert _node_id(3, "B0") == "b_3_B0"

    def test_sanitizes_special_chars(self):
        from ftrace_to_dot import _node_id

        assert _node_id(0, "B-0") == "b_0_B_0"


class TestRenderBlock:
    def test_plain_block_uses_box_shape(self):
        from ftrace_to_dot import _render_block

        block = {"id": "B0", "stmts": [{"line": 10, "text": "x = 1"}]}
        line = _render_block(block, 0)
        assert "shape=box" in line
        assert "b_0_B0" in line

    def test_branch_block_uses_diamond_shape(self):
        from ftrace_to_dot import _render_block

        block = {
            "id": "B0",
            "stmts": [{"line": 10, "text": "if x"}],
            "branchCondition": "x > 0",
        }
        line = _render_block(block, 0)
        assert "shape=diamond" in line

    def test_does_not_mutate_input(self):
        from ftrace_to_dot import _render_block

        block = {"id": "B0", "stmts": [{"line": 1, "text": "x"}]}
        original = dict(block)
        _render_block(block, 0)
        assert block == original


class TestRenderCfEdges:
    def test_true_branch_edge_is_green(self):
        from ftrace_to_dot import _render_cf_edges

        edges = [{"fromBlock": "B0", "toBlock": "B1", "label": "T"}]
        lines = _render_cf_edges(edges, 0)
        assert len(lines) == 1
        assert "#28a745" in lines[0]
        assert 'label="T"' in lines[0]

    def test_false_branch_edge_is_red(self):
        from ftrace_to_dot import _render_cf_edges

        edges = [{"fromBlock": "B0", "toBlock": "B1", "label": "F"}]
        lines = _render_cf_edges(edges, 0)
        assert "#dc3545" in lines[0]

    def test_unconditional_edge_has_no_label(self):
        from ftrace_to_dot import _render_cf_edges

        edges = [{"fromBlock": "B0", "toBlock": "B1"}]
        lines = _render_cf_edges(edges, 0)
        assert "label" not in lines[0]

    def test_returns_empty_list_for_no_edges(self):
        from ftrace_to_dot import _render_cf_edges

        assert _render_cf_edges([], 0) == []


class TestRenderRefLeaf:
    def test_label_includes_ref_suffix(self):
        from ftrace_to_dot import _render_ref_leaf

        node = {
            "class": "com.example.PaymentService",
            "method": "charge",
            "methodSignature": "<com.example.PaymentService: void charge()>",
            "ref": True,
        }
        lines, nid, next_counter = _render_ref_leaf(node, 5)
        full = "\n".join(lines)
        assert "(ref)" in full
        assert "PaymentService.charge" in full

    def test_uses_dashed_grey_style(self):
        from ftrace_to_dot import _render_ref_leaf

        node = {"class": "com.example.X", "method": "m", "ref": True}
        lines, _, _ = _render_ref_leaf(node, 0)
        full = "\n".join(lines)
        assert "dashed" in full
        assert "#e8e8e8" in full
        assert "#999999" in full

    def test_returns_incremented_counter(self):
        from ftrace_to_dot import _render_ref_leaf

        node = {"class": "X", "method": "m", "ref": True}
        _, _, next_counter = _render_ref_leaf(node, 7)
        assert next_counter == 8

    def test_does_not_mutate_input(self):
        from ftrace_to_dot import _render_ref_leaf

        import copy

        node = {"class": "com.example.X", "method": "m", "ref": True}
        original = copy.deepcopy(node)
        _render_ref_leaf(node, 0)
        assert node == original


class TestRenderMethodSingleNoChildren:
    def _method(self) -> dict:
        return {
            "class": "com.example.OrderService",
            "method": "processOrder",
            "lineStart": 18,
            "lineEnd": 30,
            "blocks": [
                {
                    "id": "B0",
                    "stmts": [{"line": 18, "text": "x = arg0"}],
                    "branchCondition": "x > 0",
                },
                {"id": "B1", "stmts": [{"line": 20, "text": "return x"}]},
            ],
            "edges": [
                {"fromBlock": "B0", "toBlock": "B1", "label": "T"},
                {"fromBlock": "B0", "toBlock": "B2", "label": "F"},
            ],
            "traps": [],
            "children": [],
        }

    def test_returns_cluster_subgraph(self):
        from ftrace_to_dot import render_method

        lines, cross, entry, next_c = render_method(self._method(), 0)
        full = "\n".join(lines)
        assert "subgraph cluster_0" in full
        assert "OrderService.processOrder" in full

    def test_entry_block_id_is_first_block(self):
        from ftrace_to_dot import render_method

        _, _, entry, _ = render_method(self._method(), 0)
        assert entry == "b_0_B0"

    def test_blocks_are_rendered(self):
        from ftrace_to_dot import render_method

        lines, _, _, _ = render_method(self._method(), 0)
        full = "\n".join(lines)
        assert "b_0_B0" in full
        assert "b_0_B1" in full

    def test_cf_edges_are_rendered(self):
        from ftrace_to_dot import render_method

        lines, _, _, _ = render_method(self._method(), 0)
        full = "\n".join(lines)
        assert "#28a745" in full  # T edge green
        assert "#dc3545" in full  # F edge red

    def test_no_cross_edges_for_no_children(self):
        from ftrace_to_dot import render_method

        _, cross, _, _ = render_method(self._method(), 0)
        assert cross == []

    def test_counter_advances(self):
        from ftrace_to_dot import render_method

        _, _, _, next_c = render_method(self._method(), 0)
        assert next_c == 1  # no children consumed extra counters

    def test_ref_node_dispatches_to_leaf(self):
        from ftrace_to_dot import render_method

        node = {
            "class": "com.example.PaymentService",
            "method": "charge",
            "ref": True,
        }
        lines, cross, entry, next_c = render_method(node, 3)
        full = "\n".join(lines)
        assert "(ref)" in full
        assert "subgraph" not in full
        assert next_c == 4

    def test_does_not_mutate_input(self):
        from ftrace_to_dot import render_method

        import copy

        node = self._method()
        original = copy.deepcopy(node)
        render_method(node, 0)
        assert node == original
