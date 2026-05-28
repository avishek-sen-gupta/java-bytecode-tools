"""Tests for ftrace_source_enrich: Java source text enrichment for semantic graph nodes."""

from pathlib import Path

import pytest

from ftrace_source_enrich import find_java_file, find_statement_at_line, PARSER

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
