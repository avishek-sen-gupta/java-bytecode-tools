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
