"""Tests for ast_render: AST intermediate model → JSON output."""

import json

from org.mojo.tools.ast_model import (
    AstClass,
    AstMetadata,
    AstNode,
    AstOutput,
    ClassDeclarations,
    FieldDecl,
    ImportDecl,
    LocalVarDecl,
    MethodDecl,
    ParamDecl,
)
from org.mojo.tools.ast_render import render_ast_json


def _minimal_class() -> AstClass:
    return AstClass(
        class_name="com.example.Foo",
        source_file="src/main/java/com/example/Foo.java",
        scoped_by_calltree=True,
        nodes=(
            AstNode(
                id="n0",
                kind="class",
                parent="",
                start_line=3,
                end_line=20,
                text="",
                children=("n1",),
            ),
            AstNode(
                id="n1",
                kind="method_declaration",
                parent="n0",
                start_line=5,
                end_line=18,
                text="",
                children=("n2",),
            ),
            AstNode(
                id="n2",
                kind="for_loop",
                parent="n1",
                start_line=7,
                end_line=15,
                text="int i = 0; i < 10; i++",
                children=(),
            ),
        ),
        declarations=ClassDeclarations(
            fields=(FieldDecl(name="count", type_name="int", line=4),),
            methods=(
                MethodDecl(
                    name="process",
                    return_type="void",
                    start_line=5,
                    end_line=18,
                    params=(ParamDecl(index=0, name="x", type_name="int", line=5),),
                ),
            ),
            local_vars=(
                LocalVarDecl(method="process", name="i", type_name="int", line=7),
            ),
        ),
        imports=(ImportDecl(name="java.util.List", is_static=False),),
    )


def _minimal_output() -> AstOutput:
    return AstOutput(
        classes=(_minimal_class(),),
        metadata=AstMetadata(
            source_dir="/src",
            calltree_classes=1,
            transitive_classes=0,
            total_classes=1,
        ),
    )


class TestRenderAstJson:
    def test_returns_valid_json_string(self):
        result = render_ast_json(_minimal_output())
        parsed = json.loads(result)
        assert "classes" in parsed
        assert "metadata" in parsed

    def test_class_fields(self):
        result = json.loads(render_ast_json(_minimal_output()))
        cls = result["classes"][0]
        assert cls["class_name"] == "com.example.Foo"
        assert cls["source_file"] == "src/main/java/com/example/Foo.java"
        assert cls["scoped_by_calltree"] is True

    def test_node_structure(self):
        result = json.loads(render_ast_json(_minimal_output()))
        nodes = result["classes"][0]["nodes"]
        assert len(nodes) == 3
        root = nodes[0]
        assert root["id"] == "n0"
        assert root["kind"] == "class"
        assert root["parent"] is None  # empty string → null in JSON
        assert root["children"] == ["n1"]

    def test_for_loop_has_text(self):
        result = json.loads(render_ast_json(_minimal_output()))
        for_node = result["classes"][0]["nodes"][2]
        assert for_node["text"] == "int i = 0; i < 10; i++"

    def test_empty_text_renders_as_null(self):
        result = json.loads(render_ast_json(_minimal_output()))
        class_node = result["classes"][0]["nodes"][0]
        assert class_node["text"] is None

    def test_declarations_fields(self):
        result = json.loads(render_ast_json(_minimal_output()))
        decls = result["classes"][0]["declarations"]
        assert decls["fields"] == [{"name": "count", "type": "int", "line": 4}]

    def test_declarations_methods_with_params(self):
        result = json.loads(render_ast_json(_minimal_output()))
        methods = result["classes"][0]["declarations"]["methods"]
        assert len(methods) == 1
        assert methods[0]["name"] == "process"
        assert methods[0]["params"][0] == {
            "index": 0,
            "name": "x",
            "type": "int",
            "line": 5,
        }

    def test_declarations_local_vars(self):
        result = json.loads(render_ast_json(_minimal_output()))
        lvs = result["classes"][0]["declarations"]["local_vars"]
        assert lvs == [{"method": "process", "name": "i", "type": "int", "line": 7}]

    def test_imports(self):
        result = json.loads(render_ast_json(_minimal_output()))
        imports = result["classes"][0]["imports"]
        assert imports == [{"name": "java.util.List", "static": False}]

    def test_metadata(self):
        result = json.loads(render_ast_json(_minimal_output()))
        meta = result["metadata"]
        assert meta["source_dir"] == "/src"
        assert meta["calltree_classes"] == 1
        assert meta["total_classes"] == 1
        assert meta["tool"] == "ast-emit"
        assert meta["version"] == "0.1.0"

    def test_does_not_mutate_input(self):
        output = _minimal_output()
        original_classes = output.classes
        render_ast_json(output)
        assert output.classes is original_classes

    def test_empty_output(self):
        output = AstOutput(
            classes=(),
            metadata=AstMetadata(
                source_dir="/empty",
                calltree_classes=0,
                transitive_classes=0,
                total_classes=0,
            ),
        )
        result = json.loads(render_ast_json(output))
        assert result["classes"] == []
