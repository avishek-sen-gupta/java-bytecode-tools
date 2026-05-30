"""Tests for ast_extract: Tree-sitter parsing and class scoping."""

from pathlib import Path

from org.mojo.tools.ast_extract import (
    extract_seed_classes,
    locate_source_file,
    parse_java_file,
    extract_type_references,
    extract_ast,
)
from org.mojo.tools.ast_model import (
    AstClass,
    ClassDeclarations,
    FieldDecl,
    MethodDecl,
    ParamDecl,
    LocalVarDecl,
    AstOutput,
)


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


FIXTURES = Path(__file__).parent / "fixtures"


class TestParseJavaFile:
    def test_simple_class_structure(self):
        result = parse_java_file(
            FIXTURES / "com/example/SimpleClass.java", "com.example.SimpleClass", True
        )
        assert isinstance(result, AstClass)
        assert result.class_name == "com.example.SimpleClass"
        assert result.scoped_by_calltree is True

    def test_simple_class_has_nodes(self):
        result = parse_java_file(
            FIXTURES / "com/example/SimpleClass.java", "com.example.SimpleClass", True
        )
        kinds = [n.kind for n in result.nodes]
        assert "class" in kinds

    def test_simple_class_fields(self):
        result = parse_java_file(
            FIXTURES / "com/example/SimpleClass.java", "com.example.SimpleClass", True
        )
        field_names = [f.name for f in result.declarations.fields]
        assert "items" in field_names

    def test_simple_class_methods(self):
        result = parse_java_file(
            FIXTURES / "com/example/SimpleClass.java", "com.example.SimpleClass", True
        )
        method_names = [m.name for m in result.declarations.methods]
        assert "process" in method_names

    def test_simple_class_params(self):
        result = parse_java_file(
            FIXTURES / "com/example/SimpleClass.java", "com.example.SimpleClass", True
        )
        process = [m for m in result.declarations.methods if m.name == "process"][0]
        assert len(process.params) == 1
        assert process.params[0].name == "count"
        assert process.params[0].type_name == "int"

    def test_simple_class_local_vars(self):
        result = parse_java_file(
            FIXTURES / "com/example/SimpleClass.java", "com.example.SimpleClass", True
        )
        var_names = [lv.name for lv in result.declarations.local_vars]
        assert "result" in var_names

    def test_simple_class_imports(self):
        result = parse_java_file(
            FIXTURES / "com/example/SimpleClass.java", "com.example.SimpleClass", True
        )
        import_names = [i.name for i in result.imports]
        assert "java.util.List" in import_names

    def test_simple_class_line_numbers(self):
        result = parse_java_file(
            FIXTURES / "com/example/SimpleClass.java", "com.example.SimpleClass", True
        )
        class_node = [n for n in result.nodes if n.kind == "class"][0]
        assert class_node.start_line >= 1
        assert class_node.end_line > class_node.start_line

    def test_control_flow_constructs(self):
        result = parse_java_file(
            FIXTURES / "com/example/ControlFlow.java", "com.example.ControlFlow", True
        )
        kinds = {n.kind for n in result.nodes}
        assert "for_loop" in kinds
        assert "enhanced_for" in kinds
        assert "while_loop" in kinds
        assert "do_while_loop" in kinds
        assert "if" in kinds
        assert "switch_stmt" in kinds
        assert "try" in kinds
        assert "catch" in kinds
        assert "finally" in kinds
        assert "synchronized" in kinds

    def test_parent_child_consistency(self):
        """Every node's parent references an existing node or is empty (root)."""
        result = parse_java_file(
            FIXTURES / "com/example/SimpleClass.java", "com.example.SimpleClass", True
        )
        node_ids = {n.id for n in result.nodes}
        for node in result.nodes:
            if node.parent:
                assert (
                    node.parent in node_ids
                ), f"Node {node.id} references nonexistent parent {node.parent}"

    def test_children_reference_existing_nodes(self):
        """Every child ID in a node's children list exists in the node set."""
        result = parse_java_file(
            FIXTURES / "com/example/SimpleClass.java", "com.example.SimpleClass", True
        )
        node_ids = {n.id for n in result.nodes}
        for node in result.nodes:
            for child_id in node.children:
                assert (
                    child_id in node_ids
                ), f"Node {node.id} lists nonexistent child {child_id}"

    def test_does_not_mutate_source(self):
        """parse_java_file is a pure function operating on file contents."""
        path = FIXTURES / "com/example/SimpleClass.java"
        content_before = path.read_text()
        parse_java_file(path, "com.example.SimpleClass", True)
        assert path.read_text() == content_before


class TestExtractTypeReferences:
    def test_field_types(self):
        decls = ClassDeclarations(
            fields=(FieldDecl(name="data", type_name="DataClass", line=5),),
            methods=(),
            local_vars=(),
        )
        result = extract_type_references(decls)
        assert "DataClass" in result

    def test_param_types(self):
        decls = ClassDeclarations(
            fields=(),
            methods=(
                MethodDecl(
                    name="update",
                    return_type="void",
                    start_line=10,
                    end_line=15,
                    params=(
                        ParamDecl(index=0, name="d", type_name="DataClass", line=10),
                    ),
                ),
            ),
            local_vars=(),
        )
        result = extract_type_references(decls)
        assert "DataClass" in result

    def test_return_types(self):
        decls = ClassDeclarations(
            fields=(),
            methods=(
                MethodDecl(
                    name="get",
                    return_type="DataClass",
                    start_line=10,
                    end_line=12,
                    params=(),
                ),
            ),
            local_vars=(),
        )
        result = extract_type_references(decls)
        assert "DataClass" in result

    def test_local_var_types(self):
        decls = ClassDeclarations(
            fields=(),
            methods=(),
            local_vars=(
                LocalVarDecl(method="foo", name="d", type_name="DataClass", line=7),
            ),
        )
        result = extract_type_references(decls)
        assert "DataClass" in result

    def test_strips_generic_wrapper(self):
        decls = ClassDeclarations(
            fields=(FieldDecl(name="items", type_name="List<DataClass>", line=5),),
            methods=(),
            local_vars=(),
        )
        result = extract_type_references(decls)
        assert "DataClass" in result
        assert "List" in result

    def test_excludes_primitives(self):
        decls = ClassDeclarations(
            fields=(FieldDecl(name="x", type_name="int", line=1),),
            methods=(
                MethodDecl(
                    name="f",
                    return_type="void",
                    start_line=2,
                    end_line=3,
                    params=(),
                ),
            ),
            local_vars=(),
        )
        result = extract_type_references(decls)
        assert "int" not in result
        assert "void" not in result

    def test_deduplicates(self):
        decls = ClassDeclarations(
            fields=(
                FieldDecl(name="a", type_name="DataClass", line=1),
                FieldDecl(name="b", type_name="DataClass", line=2),
            ),
            methods=(),
            local_vars=(),
        )
        result = extract_type_references(decls)
        assert isinstance(result, frozenset)


class TestExtractAst:
    def _calltree_for(self, *classes: str) -> dict:
        """Build a minimal calltree with the given class names."""
        nodes = {}
        for cls in classes:
            sig = f"<{cls}: void main()>"
            nodes[sig] = {
                "class": cls,
                "method": "main",
                "methodSignature": sig,
            }
        first_sig = next(iter(nodes))
        return {"nodes": nodes, "calls": [], "metadata": {"root": first_sig}}

    def test_seed_class_included(self):
        calltree = self._calltree_for("com.example.SimpleClass")
        result = extract_ast(calltree, FIXTURES)
        assert isinstance(result, AstOutput)
        class_names = [c.class_name for c in result.classes]
        assert "com.example.SimpleClass" in class_names

    def test_transitive_class_included(self):
        calltree = self._calltree_for("com.example.TypeRefs")
        result = extract_ast(calltree, FIXTURES)
        class_names = [c.class_name for c in result.classes]
        assert "com.example.TypeRefs" in class_names
        assert "com.example.DataClass" in class_names

    def test_seed_class_marked_as_calltree_scoped(self):
        calltree = self._calltree_for("com.example.TypeRefs")
        result = extract_ast(calltree, FIXTURES)
        type_refs_cls = [
            c for c in result.classes if c.class_name == "com.example.TypeRefs"
        ][0]
        assert type_refs_cls.scoped_by_calltree is True

    def test_transitive_class_not_calltree_scoped(self):
        calltree = self._calltree_for("com.example.TypeRefs")
        result = extract_ast(calltree, FIXTURES)
        data_cls = [
            c for c in result.classes if c.class_name == "com.example.DataClass"
        ][0]
        assert data_cls.scoped_by_calltree is False

    def test_metadata_counts(self):
        calltree = self._calltree_for("com.example.TypeRefs")
        result = extract_ast(calltree, FIXTURES)
        assert result.metadata.calltree_classes == 1
        assert result.metadata.total_classes >= 2

    def test_missing_class_skipped(self):
        calltree = self._calltree_for("com.example.Nonexistent")
        result = extract_ast(calltree, FIXTURES)
        assert len(result.classes) == 0

    def test_no_infinite_loop_on_circular_refs(self):
        """CircularA references CircularB and CircularB references CircularA.
        Closure must terminate and include exactly both classes — no infinite expansion.
        """
        calltree = self._calltree_for("com.example.CircularA")
        result = extract_ast(calltree, FIXTURES)
        class_names = {c.class_name for c in result.classes}
        assert "com.example.CircularA" in class_names
        assert "com.example.CircularB" in class_names
        assert result.metadata.total_classes == 2

    def test_import_based_resolution(self):
        """Type names are resolved using import declarations for FQCN mapping."""
        calltree = self._calltree_for("com.example.TypeRefs")
        result = extract_ast(calltree, FIXTURES)
        class_names = {c.class_name for c in result.classes}
        assert "com.example.DataClass" in class_names
