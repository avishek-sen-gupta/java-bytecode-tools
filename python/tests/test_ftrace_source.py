"""Tests for ftrace_source module — source enrichment utilities."""

from pathlib import Path

from org.mojo.tools.ftrace_source import build_class_file_map, read_source_line


class TestBuildClassFileMap:
    def test_simple_class(self, tmp_path: Path):
        # com/example/Foo.java → com.example.Foo
        pkg_dir = tmp_path / "com" / "example"
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "Foo.java").write_text("class Foo {}")
        result = build_class_file_map((tmp_path,))
        assert result["com.example.Foo"] == pkg_dir / "Foo.java"

    def test_default_package(self, tmp_path: Path):
        (tmp_path / "Main.java").write_text("class Main {}")
        result = build_class_file_map((tmp_path,))
        assert result["Main"] == tmp_path / "Main.java"

    def test_multiple_source_dirs(self, tmp_path: Path):
        dir_a = tmp_path / "a" / "com" / "example"
        dir_a.mkdir(parents=True)
        (dir_a / "A.java").write_text("class A {}")

        dir_b = tmp_path / "b" / "org" / "other"
        dir_b.mkdir(parents=True)
        (dir_b / "B.java").write_text("class B {}")

        result = build_class_file_map((tmp_path / "a", tmp_path / "b"))
        assert result["com.example.A"] == dir_a / "A.java"
        assert result["org.other.B"] == dir_b / "B.java"

    def test_inner_class_resolves_to_outer_file(self, tmp_path: Path):
        pkg_dir = tmp_path / "com" / "example"
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "Outer.java").write_text("class Outer { class Inner {} }")
        result = build_class_file_map((tmp_path,))
        assert result["com.example.Outer"] == pkg_dir / "Outer.java"
        assert result["com.example.Outer$Inner"] == pkg_dir / "Outer.java"


class TestReadSourceLine:
    def test_reads_correct_line(self, tmp_path: Path):
        f = tmp_path / "Foo.java"
        f.write_text("line1\nline2\nline3\n")
        cache: dict[Path, list[str]] = {}
        assert read_source_line(f, 2, cache) == "line2"

    def test_caches_file_contents(self, tmp_path: Path):
        f = tmp_path / "Foo.java"
        f.write_text("line1\nline2\n")
        cache: dict[Path, list[str]] = {}
        read_source_line(f, 1, cache)
        assert f in cache
        # Second call uses cache (even if file changed)
        f.write_text("changed\n")
        assert read_source_line(f, 1, cache) == "line1"

    def test_missing_file_returns_empty(self):
        cache: dict[Path, list[str]] = {}
        assert read_source_line(Path("/nonexistent/Foo.java"), 1, cache) == ""

    def test_line_out_of_range_returns_empty(self, tmp_path: Path):
        f = tmp_path / "Foo.java"
        f.write_text("only one line\n")
        cache: dict[Path, list[str]] = {}
        assert read_source_line(f, 99, cache) == ""

    def test_strips_whitespace(self, tmp_path: Path):
        f = tmp_path / "Foo.java"
        f.write_text("    indented line;\n")
        cache: dict[Path, list[str]] = {}
        assert read_source_line(f, 1, cache) == "indented line;"
