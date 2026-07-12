"""Tests for java_src_cfg_to_dot: DOT/SVG visualiser for java-src-cfg output."""

from org.mojo.tools.java_src_cfg_to_dot import (
    _edge_line,
    _node_def,
    _node_label,
    render_dot,
)


class TestNodeLabel:
    def test_contains_block_id(self):
        block = {"id": "B0", "stmts": [{"line": 1, "text": "x()"}]}
        label = _node_label(block)
        assert "B0" in label

    def test_stmt_line_and_text_appear(self):
        block = {"id": "B1", "stmts": [{"line": 5, "text": "foo()"}]}
        label = _node_label(block)
        assert "5" in label
        assert "foo()" in label

    def test_html_escapes_special_chars(self):
        block = {"id": "B0", "stmts": [{"line": 1, "text": "x < y && z > 0"}]}
        label = _node_label(block)
        assert "&lt;" in label
        assert "&amp;" in label
        assert "&gt;" in label

    def test_multiple_stmts_all_appear(self):
        block = {
            "id": "B0",
            "stmts": [{"line": 1, "text": "a()"}, {"line": 2, "text": "b()"}],
        }
        label = _node_label(block)
        assert "a()" in label
        assert "b()" in label


class TestNodeDef:
    def test_empty_block_renders_as_point(self):
        block = {"id": "B0", "stmts": []}
        defn = _node_def(block)
        assert "shape=point" in defn

    def test_empty_block_def_contains_id(self):
        block = {"id": "B3", "stmts": []}
        defn = _node_def(block)
        assert "B3" in defn

    def test_non_empty_block_def_contains_label(self):
        block = {"id": "B1", "stmts": [{"line": 2, "text": "foo()"}]}
        defn = _node_def(block)
        assert "label=" in defn
        assert "foo()" in defn

    def test_empty_block_def_has_no_label_attr(self):
        block = {"id": "B0", "stmts": []}
        defn = _node_def(block)
        assert "label=" not in defn


class TestEdgeLine:
    def test_unlabelled_edge_has_no_attrs(self):
        line = _edge_line({"fromBlock": "B0", "toBlock": "B1"})
        assert line == "  B0 -> B1;"
        assert "[" not in line

    def test_t_edge_is_blue(self):
        line = _edge_line({"fromBlock": "B0", "toBlock": "B1", "label": "T"})
        assert "blue" in line
        assert '"T"' in line

    def test_f_edge_is_blue(self):
        line = _edge_line({"fromBlock": "B0", "toBlock": "B2", "label": "F"})
        assert "blue" in line
        assert '"F"' in line

    def test_catch_edge_is_orange(self):
        line = _edge_line(
            {"fromBlock": "B0", "toBlock": "B3", "label": "catch:IOException"}
        )
        assert "orange" in line
        assert "catch:IOException" in line


class TestRenderDot:
    _TRACE = {
        "class": "com.example.Foo",
        "method": "bar",
        "blocks": [
            {"id": "B0", "stmts": [{"line": 3, "text": "x = 1"}]},
            {"id": "B1", "stmts": [{"line": 5, "text": "return x"}]},
        ],
        "edges": [{"fromBlock": "B0", "toBlock": "B1"}],
    }

    def test_starts_with_digraph(self):
        dot = render_dot(self._TRACE)
        assert dot.startswith("digraph cfg {")

    def test_title_contains_class_and_method(self):
        dot = render_dot(self._TRACE)
        assert "com.example.Foo.bar()" in dot

    def test_blocks_appear_as_node_defs(self):
        dot = render_dot(self._TRACE)
        assert "B0 [label=" in dot
        assert "B1 [label=" in dot

    def test_edge_appears(self):
        dot = render_dot(self._TRACE)
        assert "B0 -> B1" in dot

    def test_html_escapes_class_name(self):
        trace = {**self._TRACE, "class": "<Evil>"}
        dot = render_dot(trace)
        assert "&lt;Evil&gt;" in dot
        assert "<Evil>" not in dot


# ── regions ride on nodes, never on clusters ─────────────────────────────────


class TestNoGraphvizClusters:
    """dot's cluster layout aborts the whole drawing on CFG-shaped graphs: a loop
    spanning two try regions makes the collapsed cluster graph cyclic and
    unrankable ("trouble in init_rank"), and it fails other ways besides. A
    grouping box is not worth a renderer that can refuse to draw anything, so
    regions are shown on the nodes instead.
    """

    _TRACE = {
        "class": "C",
        "method": "m",
        "blocks": [
            {"id": "B0", "stmts": [{"line": 1, "text": "a();"}]},
            {"id": "B1", "stmts": [{"line": 2, "text": "b();"}]},
            {"id": "B2", "stmts": [{"line": 3, "text": "c();"}]},
        ],
        "edges": [
            {"fromBlock": "B0", "toBlock": "B1"},
            {"fromBlock": "B1", "toBlock": "B2"},
        ],
        "regions": [
            {"kind": "try", "blocks": ["B1"]},
            {"kind": "catch:E", "blocks": ["B2"]},
        ],
    }

    def test_emits_no_clusters(self):
        assert "subgraph cluster_" not in render_dot(self._TRACE)

    def test_region_kind_appears_on_the_node(self):
        dot = render_dot(self._TRACE)
        assert "[try]" in dot
        assert "[catch:E]" in dot

    def test_every_block_defined_exactly_once(self):
        dot = render_dot(self._TRACE)
        for bid in ("B0", "B1", "B2"):
            assert dot.count(f"{bid} [") == 1
