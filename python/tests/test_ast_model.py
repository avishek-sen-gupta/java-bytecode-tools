"""Tests for ast_model: frozen dataclasses for AST intermediate representation."""

import copy
import pytest

from org.mojo.tools.ast_model import (
    AstNode,
    FieldDecl,
    ParamDecl,
    MethodDecl,
    LocalVarDecl,
    ImportDecl,
    ClassDeclarations,
    AstClass,
    AstMetadata,
    AstOutput,
)


class TestAstNode:
    def test_construction(self):
        node = AstNode(
            id="n1",
            kind="for_loop",
            parent="n0",
            start_line=10,
            end_line=20,
            text="int i = 0; i < 10; i++",
            children=("n2", "n3"),
        )
        assert node.kind == "for_loop"
        assert node.children == ("n2", "n3")

    def test_frozen(self):
        node = AstNode(
            id="n1",
            kind="if",
            parent="n0",
            start_line=1,
            end_line=5,
            text="x > 0",
            children=(),
        )
        with pytest.raises(AttributeError):
            node.kind = "while_loop"

    def test_does_not_mutate_input(self):
        children = ["n2", "n3"]
        node = AstNode(
            id="n1",
            kind="block",
            parent="n0",
            start_line=1,
            end_line=5,
            text="",
            children=tuple(children),
        )
        children.append("n4")
        assert len(node.children) == 2

    def test_root_node_has_empty_parent(self):
        node = AstNode(
            id="n0",
            kind="class",
            parent="",
            start_line=1,
            end_line=100,
            text="",
            children=("n1",),
        )
        assert node.parent == ""


class TestFieldDecl:
    def test_construction(self):
        f = FieldDecl(name="orders", type_name="List<Order>", line=7)
        assert f.name == "orders"
        assert f.type_name == "List<Order>"

    def test_frozen(self):
        f = FieldDecl(name="x", type_name="int", line=1)
        with pytest.raises(AttributeError):
            f.name = "y"


class TestMethodDecl:
    def test_construction_with_params(self):
        m = MethodDecl(
            name="processOrder",
            return_type="String",
            start_line=10,
            end_line=45,
            params=(ParamDecl(index=0, name="orderId", type_name="int", line=10),),
        )
        assert m.params[0].name == "orderId"

    def test_frozen(self):
        m = MethodDecl(
            name="f",
            return_type="void",
            start_line=1,
            end_line=2,
            params=(),
        )
        with pytest.raises(AttributeError):
            m.name = "g"


class TestAstClass:
    def test_construction(self):
        cls = AstClass(
            class_name="com.example.OrderService",
            source_file="src/main/java/com/example/OrderService.java",
            scoped_by_calltree=True,
            nodes=(
                AstNode(
                    id="n0",
                    kind="class",
                    parent="",
                    start_line=1,
                    end_line=50,
                    text="",
                    children=(),
                ),
            ),
            declarations=ClassDeclarations(fields=(), methods=(), local_vars=()),
            imports=(),
        )
        assert cls.scoped_by_calltree is True
        assert len(cls.nodes) == 1

    def test_does_not_mutate_input(self):
        nodes_list = [
            AstNode(
                id="n0",
                kind="class",
                parent="",
                start_line=1,
                end_line=50,
                text="",
                children=(),
            ),
        ]
        cls = AstClass(
            class_name="X",
            source_file="X.java",
            scoped_by_calltree=False,
            nodes=tuple(nodes_list),
            declarations=ClassDeclarations(fields=(), methods=(), local_vars=()),
            imports=(),
        )
        nodes_list.append(
            AstNode(
                id="n1",
                kind="method",
                parent="n0",
                start_line=2,
                end_line=3,
                text="",
                children=(),
            ),
        )
        assert len(cls.nodes) == 1


class TestAstOutput:
    def test_construction(self):
        output = AstOutput(
            classes=(),
            metadata=AstMetadata(
                source_dir="/src",
                calltree_classes=12,
                transitive_classes=5,
                total_classes=17,
            ),
        )
        assert output.metadata.total_classes == 17

    def test_frozen(self):
        output = AstOutput(
            classes=(),
            metadata=AstMetadata(
                source_dir="/src",
                calltree_classes=0,
                transitive_classes=0,
                total_classes=0,
            ),
        )
        with pytest.raises(AttributeError):
            output.classes = ()
