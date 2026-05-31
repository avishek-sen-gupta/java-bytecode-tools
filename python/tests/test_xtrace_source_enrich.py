"""Tests for xtrace_source_enrich: Java source text enrichment for semantic graph nodes."""

from pathlib import Path

import pytest

from org.mojo.tools import xtrace_source_enrich
from org.mojo.tools.xtrace_source_enrich import (
    discover_source_dirs,
    find_java_file,
    find_statement_at_line,
    PARSER,
    enrich_graph,
)
from org.mojo.tools.xtrace_types import FlatSemanticGraph, SemanticNode

# A small Java fixture used by find_statement_at_line tests
FIXTURE_SRC = """\
package com.example;
public class Fixture {
    public void method() {
        int x = 1;
        if (x > 0
                && x < 10) {
            System.out.println(x);
        }
        return;
    }
}
""".encode()


class TestDiscoverSourceDirs:
    def test_finds_src_main_java_dirs(self, tmp_path):
        (tmp_path / "module-a" / "src" / "main" / "java").mkdir(parents=True)
        (tmp_path / "module-b" / "src" / "main" / "java").mkdir(parents=True)
        result = discover_source_dirs(tmp_path)
        assert tmp_path / "module-a" / "src" / "main" / "java" in result
        assert tmp_path / "module-b" / "src" / "main" / "java" in result

    def test_returns_empty_when_none_found(self, tmp_path):
        (tmp_path / "some" / "other" / "dir").mkdir(parents=True)
        assert discover_source_dirs(tmp_path) == ()

    def test_ignores_target_directories(self, tmp_path):
        (tmp_path / "module-a" / "src" / "main" / "java").mkdir(parents=True)
        (tmp_path / "module-a" / "target" / "src" / "main" / "java").mkdir(parents=True)
        result = discover_source_dirs(tmp_path)
        assert len(result) == 1
        assert tmp_path / "module-a" / "src" / "main" / "java" in result

    def test_custom_pattern_finds_matching_dirs(self, tmp_path):
        (tmp_path / "ModuleA" / "src").mkdir(parents=True)
        (tmp_path / "ModuleB" / "src").mkdir(parents=True)
        result = discover_source_dirs(tmp_path, pattern="*/src")
        assert tmp_path / "ModuleA" / "src" in result
        assert tmp_path / "ModuleB" / "src" in result

    def test_custom_pattern_ignores_target(self, tmp_path):
        (tmp_path / "ModuleA" / "src").mkdir(parents=True)
        (tmp_path / "ModuleA" / "target" / "src").mkdir(parents=True)
        result = discover_source_dirs(tmp_path, pattern="*/src")
        assert len(result) == 1
        assert tmp_path / "ModuleA" / "src" in result


class TestFindJavaFile:
    def test_returns_path_when_found(self, tmp_path):
        pkg = tmp_path / "com" / "example"
        pkg.mkdir(parents=True)
        (pkg / "Foo.java").write_bytes(b"class Foo {}")
        result = find_java_file("com.example.Foo", (tmp_path,))
        assert result == tmp_path / "com" / "example" / "Foo.java"

    def test_returns_empty_path_when_missing(self, tmp_path):
        result = find_java_file("com.example.Missing", (tmp_path,))
        assert result == Path("")

    def test_searches_multiple_source_dirs(self, tmp_path):
        dir_a = tmp_path / "a"
        dir_b = tmp_path / "b"
        dir_a.mkdir()
        dir_b.mkdir()
        pkg = dir_b / "com" / "example"
        pkg.mkdir(parents=True)
        (pkg / "Bar.java").write_bytes(b"class Bar {}")
        result = find_java_file("com.example.Bar", (dir_a, dir_b))
        assert result == dir_b / "com" / "example" / "Bar.java"


class TestFindStatementAtLine:
    def _parse(self):
        return PARSER.parse(FIXTURE_SRC)

    def test_single_line_statement(self):
        # line 4: "        int x = 1;"
        tree = self._parse()
        result = find_statement_at_line(tree.root_node, FIXTURE_SRC, 4)
        assert result == "int x = 1;"

    def test_multiline_statement_collapsed(self):
        # line 5: "        if (x > 0" spans to line 8 including body
        tree = self._parse()
        result = find_statement_at_line(tree.root_node, FIXTURE_SRC, 5)
        assert result.startswith("if")
        assert "\n" not in result
        assert "x > 0" in result
        assert "x < 10" in result

    def test_return_statement(self):
        # line 9: "        return;"
        tree = self._parse()
        result = find_statement_at_line(tree.root_node, FIXTURE_SRC, 9)
        assert result == "return;"

    def test_unknown_line_returns_empty(self):
        tree = self._parse()
        result = find_statement_at_line(tree.root_node, FIXTURE_SRC, 999)
        assert result == ""

    def test_whitespace_normalized(self):
        src = b"class F { void m() { int x =\n    1; } }"
        tree = PARSER.parse(src)
        result = find_statement_at_line(tree.root_node, src, 1)
        assert "  " not in result  # no double spaces

    def test_truncated_to_120_chars(self):
        long_stmt = "int x = " + "a" * 200 + ";"
        src = f"class F {{ void m() {{ {long_stmt} }} }}".encode()
        tree = PARSER.parse(src)
        result = find_statement_at_line(tree.root_node, src, 1)
        assert len(result) == 121  # 120 chars + ellipsis
        assert result.endswith("…")


def _make_graph(nodes) -> FlatSemanticGraph:
    return {
        "nodes": nodes,
        "edges": [],
        "clusters": [],
        "exceptionEdges": [],
        "entryNodeId": nodes[0]["id"] if nodes else "",
    }


def _make_node(nid="n0", line=10, class_name="com.example.Foo") -> SemanticNode:
    return {
        "id": nid,
        "lines": [line],
        "kind": "PLAIN",
        "label": [f"L{line}"],
        "className": class_name,
    }


class TestEnrichGraph:
    def _write_java(self, tmp_path, pkg_path, content):
        path = tmp_path / (pkg_path + ".java")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def test_adds_source_to_node(self, tmp_path):
        self._write_java(
            tmp_path,
            "com/example/Foo",
            "package com.example;\npublic class Foo {\n    void bar() {\n        int x = 1;\n    }\n}",
        )
        graph = _make_graph([_make_node(line=4)])
        result = enrich_graph(graph, (tmp_path,))
        assert result["nodes"][0]["source"] == "int x = 1;"

    def test_skips_node_with_no_lines(self, tmp_path):
        node = {**_make_node(), "lines": []}
        graph = _make_graph([node])
        result = enrich_graph(graph, (tmp_path,))
        assert "source" not in result["nodes"][0]

    def test_skips_node_when_file_not_found(self, tmp_path):
        graph = _make_graph([_make_node(class_name="com.example.Missing")])
        result = enrich_graph(graph, (tmp_path,))
        assert "source" not in result["nodes"][0]

    def test_skips_node_when_no_statement_at_line(self, tmp_path):
        self._write_java(
            tmp_path, "com/example/Foo", "package com.example;\npublic class Foo {}"
        )
        graph = _make_graph([_make_node(line=999)])
        result = enrich_graph(graph, (tmp_path,))
        assert "source" not in result["nodes"][0]

    def test_parses_each_file_once(self, tmp_path):
        self._write_java(
            tmp_path,
            "com/example/Foo",
            "package com.example;\npublic class Foo {\n    void bar() {\n        int x = 1;\n    }\n}",
        )
        nodes = [_make_node("n0", 4), _make_node("n1", 4)]
        graph = _make_graph(nodes)
        import unittest.mock

        real_parse = xtrace_source_enrich.PARSER.parse
        mock_parser = unittest.mock.MagicMock(wraps=xtrace_source_enrich.PARSER)
        mock_parser.parse.side_effect = real_parse
        with unittest.mock.patch(
            "org.mojo.tools.xtrace_source_enrich.PARSER", mock_parser
        ):
            result = enrich_graph(graph, (tmp_path,))
        assert mock_parser.parse.call_count == 1
        assert result["nodes"][0]["source"] == "int x = 1;"
        assert result["nodes"][1]["source"] == "int x = 1;"

    def test_does_not_mutate_input(self, tmp_path):
        self._write_java(
            tmp_path,
            "com/example/Foo",
            "package com.example;\npublic class Foo {\n    void bar() {\n        int x = 1;\n    }\n}",
        )
        node = _make_node(line=4)
        graph = _make_graph([node])
        original_node_keys = set(node.keys())
        enrich_graph(graph, (tmp_path,))
        assert set(node.keys()) == original_node_keys


class TestEnrichGraphLogging:
    _JAVA = "package com.example;\npublic class Foo {\n    void bar() {\n        int x = 1;\n    }\n}"

    def _write_java(self, tmp_path, pkg_path, content):
        path = tmp_path / (pkg_path + ".java")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def test_logs_parsed_file_at_debug(self, tmp_path, caplog):
        import logging

        self._write_java(tmp_path, "com/example/Foo", self._JAVA)
        with caplog.at_level(
            logging.DEBUG, logger="org.mojo.tools.xtrace_source_enrich"
        ):
            enrich_graph(_make_graph([_make_node(line=4)]), (tmp_path,))
        assert any("[parsed]" in r.message for r in caplog.records)

    def test_logs_not_found_class_at_debug(self, tmp_path, caplog):
        import logging

        with caplog.at_level(
            logging.DEBUG, logger="org.mojo.tools.xtrace_source_enrich"
        ):
            enrich_graph(
                _make_graph([_make_node(class_name="com.example.Missing")]), (tmp_path,)
            )
        assert any(
            "[not-found]" in r.message and "Missing" in r.message
            for r in caplog.records
        )

    def test_logs_no_statement_at_debug(self, tmp_path, caplog):
        import logging

        self._write_java(tmp_path, "com/example/Foo", self._JAVA)
        with caplog.at_level(
            logging.DEBUG, logger="org.mojo.tools.xtrace_source_enrich"
        ):
            enrich_graph(_make_graph([_make_node(line=999)]), (tmp_path,))
        assert any("[no-stmt]" in r.message for r in caplog.records)

    def test_logs_summary_at_info(self, tmp_path, caplog):
        import logging

        self._write_java(tmp_path, "com/example/Foo", self._JAVA)
        nodes = [
            _make_node("n0", 4),
            _make_node("n1", class_name="com.example.Missing"),
        ]
        with caplog.at_level(
            logging.INFO, logger="org.mojo.tools.xtrace_source_enrich"
        ):
            enrich_graph(_make_graph(nodes), (tmp_path,))
        info_msgs = [r.message for r in caplog.records if r.levelno == logging.INFO]
        assert len(info_msgs) == 1
        assert "1/2" in info_msgs[0]  # enriched 1 of 2 nodes
        assert "1" in info_msgs[0]  # 1 file parsed
        assert "not found" in info_msgs[0]


def _make_branch_node(nid="n0", line=10, stmt_id="s1") -> SemanticNode:
    return {
        "id": nid,
        "lines": [line],
        "kind": "branch",
        "label": [f"L{line}"],
        "className": "com.example.Foo",
        "stmtId": stmt_id,
    }


class TestEnrichGraphJimple:
    def _make_db(self, tmp_path, rows: list[tuple[str, str]]) -> Path:
        """Create a minimal DuckDB with stmt table rows (stmt_id, jimple)."""
        import duckdb

        db_path = tmp_path / "index.db"
        con = duckdb.connect(str(db_path))
        con.execute("CREATE TABLE statement (stmt_id TEXT, jimple TEXT)")
        for stmt_id, jimple in rows:
            con.execute("INSERT INTO statement VALUES (?, ?)", [stmt_id, jimple])
        con.close()
        return db_path

    def test_adds_jimple_to_branch_node_with_stmt_id(self, tmp_path):
        db = self._make_db(tmp_path, [("s1", "if $i0 > 0 goto label1")])
        graph = _make_graph([_make_branch_node(stmt_id="s1")])
        result = enrich_graph(graph, (), db_path=db)
        assert result["nodes"][0]["jimple"] == "if $i0 > 0 goto label1"

    def test_no_jimple_for_plain_node(self, tmp_path):
        db = self._make_db(tmp_path, [("s1", "x = 1")])
        plain = {**_make_branch_node(stmt_id="s1"), "kind": "plain"}
        graph = _make_graph([plain])
        result = enrich_graph(graph, (), db_path=db)
        assert "jimple" not in result["nodes"][0]

    def test_no_jimple_when_stmt_id_absent(self, tmp_path):
        db = self._make_db(tmp_path, [])
        node = {k: v for k, v in _make_branch_node().items() if k != "stmtId"}
        graph = _make_graph([node])
        result = enrich_graph(graph, (), db_path=db)
        assert "jimple" not in result["nodes"][0]

    def test_no_jimple_when_db_not_provided(self, tmp_path):
        graph = _make_graph([_make_branch_node(stmt_id="s1")])
        result = enrich_graph(graph, ())
        assert "jimple" not in result["nodes"][0]

    def test_branch_source_truncated_shorter(self, tmp_path):
        db = self._make_db(tmp_path, [])
        long_src = "a" * 200
        node = {**_make_branch_node(), "source": long_src}
        graph = _make_graph([node])
        result = enrich_graph(graph, (), db_path=db)
        assert len(result["nodes"][0]["source"]) < 120
