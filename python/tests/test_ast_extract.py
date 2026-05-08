"""Tests for ast_extract: Tree-sitter parsing and class scoping."""

from pathlib import Path

from ast_extract import extract_seed_classes, locate_source_file


class TestExtractSeedClasses:
    def test_single_method(self):
        calltree = {
            "nodes": {
                "<com.example.Foo: void bar()>": {
                    "class": "com.example.Foo",
                    "method": "bar",
                    "methodSignature": "<com.example.Foo: void bar()>",
                },
            },
            "calls": [],
            "metadata": {"root": "<com.example.Foo: void bar()>"},
        }
        result = extract_seed_classes(calltree)
        assert result == frozenset({"com.example.Foo"})

    def test_multiple_classes(self):
        calltree = {
            "nodes": {
                "<com.example.A: void m1()>": {
                    "class": "com.example.A",
                    "method": "m1",
                    "methodSignature": "<com.example.A: void m1()>",
                },
                "<com.example.B: int m2(java.lang.String)>": {
                    "class": "com.example.B",
                    "method": "m2",
                    "methodSignature": "<com.example.B: int m2(java.lang.String)>",
                },
            },
            "calls": [
                {
                    "from": "<com.example.A: void m1()>",
                    "to": "<com.example.B: int m2(java.lang.String)>",
                }
            ],
            "metadata": {"root": "<com.example.A: void m1()>"},
        }
        result = extract_seed_classes(calltree)
        assert result == frozenset({"com.example.A", "com.example.B"})

    def test_deduplicates_same_class(self):
        calltree = {
            "nodes": {
                "<com.example.Foo: void a()>": {
                    "class": "com.example.Foo",
                    "method": "a",
                    "methodSignature": "<com.example.Foo: void a()>",
                },
                "<com.example.Foo: void b()>": {
                    "class": "com.example.Foo",
                    "method": "b",
                    "methodSignature": "<com.example.Foo: void b()>",
                },
            },
            "calls": [],
            "metadata": {"root": "<com.example.Foo: void a()>"},
        }
        result = extract_seed_classes(calltree)
        assert result == frozenset({"com.example.Foo"})

    def test_empty_calltree(self):
        calltree = {"nodes": {}, "calls": [], "metadata": {}}
        result = extract_seed_classes(calltree)
        assert result == frozenset()


class TestLocateSourceFile:
    def test_finds_file_by_package_path(self, tmp_path):
        java_file = tmp_path / "com" / "example" / "Foo.java"
        java_file.parent.mkdir(parents=True)
        java_file.write_text("package com.example; public class Foo {}")
        result = locate_source_file("com.example.Foo", tmp_path)
        assert result == java_file

    def test_returns_empty_string_when_not_found(self, tmp_path):
        result = locate_source_file("com.example.Missing", tmp_path)
        assert result == ""

    def test_handles_nested_class_uses_outer(self, tmp_path):
        java_file = tmp_path / "com" / "example" / "Outer.java"
        java_file.parent.mkdir(parents=True)
        java_file.write_text(
            "package com.example; public class Outer { class Inner {} }"
        )
        result = locate_source_file("com.example.Outer$Inner", tmp_path)
        assert result == java_file

    def test_handles_default_package(self, tmp_path):
        java_file = tmp_path / "Foo.java"
        java_file.write_text("public class Foo {}")
        result = locate_source_file("Foo", tmp_path)
        assert result == java_file
