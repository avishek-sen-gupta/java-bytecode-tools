"""Tests for ast_extract: Tree-sitter parsing and class scoping."""

from ast_extract import extract_seed_classes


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
