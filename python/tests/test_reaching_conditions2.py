"""Unit tests for reaching_conditions2 pure functions."""

import copy

import pytest


def _block(block_id: str, stmt_ids: list[str]) -> dict:
    return {"id": block_id, "stmts": [{"line": 1, "stmtId": sid} for sid in stmt_ids]}


def _edge(from_block: str, to_block: str, label: str = "") -> dict:
    e = {"fromBlock": from_block, "toBlock": to_block}
    if label:
        e["label"] = label
    return e


class TestBuildEdgeLabelIndex:
    def test_labeled_edge(self):
        from reaching_conditions2 import build_edge_label_index

        edges = [_edge("b0", "b1", "T"), _edge("b0", "b2", "F")]
        idx = build_edge_label_index(edges)
        assert idx[("b0", "b1")] == "T"
        assert idx[("b0", "b2")] == "F"

    def test_unlabeled_edge_stored_as_empty_string(self):
        from reaching_conditions2 import build_edge_label_index

        idx = build_edge_label_index([_edge("b0", "b1")])
        assert idx[("b0", "b1")] == ""

    def test_empty_edges(self):
        from reaching_conditions2 import build_edge_label_index

        assert build_edge_label_index([]) == {}

    def test_does_not_mutate_input(self):
        from reaching_conditions2 import build_edge_label_index

        edges = [_edge("b0", "b1", "T")]
        original = copy.deepcopy(edges)
        build_edge_label_index(edges)
        assert edges == original


class TestBuildBlockIndex:
    def test_indexes_by_id(self):
        from reaching_conditions2 import build_block_index

        blocks = [_block("b0", ["s0"]), _block("b1", ["s1"])]
        idx = build_block_index(blocks)
        assert idx["b0"]["id"] == "b0"
        assert idx["b1"]["id"] == "b1"

    def test_empty_blocks(self):
        from reaching_conditions2 import build_block_index

        assert build_block_index([]) == {}

    def test_does_not_mutate_input(self):
        from reaching_conditions2 import build_block_index

        blocks = [_block("b0", ["s0"])]
        original = copy.deepcopy(blocks)
        build_block_index(blocks)
        assert blocks == original


class TestExtractClassFromMethodSig:
    def test_extracts_fqcn(self):
        from reaching_conditions2 import extract_class_from_method_sig

        result = extract_class_from_method_sig(
            "<com.example.app.MyService: void doThing()>"
        )
        assert result == "com.example.app.MyService"

    def test_short_class(self):
        from reaching_conditions2 import extract_class_from_method_sig

        result = extract_class_from_method_sig("<Foo: int bar()>")
        assert result == "Foo"


class TestRenderConditionExpr:
    def test_renders_local_op1_and_int_op2(self):
        from reaching_conditions2 import render_condition_expr

        condition = {"op1": {"name": "x"}, "op2": {"value": 0}, "symbol": " != "}
        assert render_condition_expr(condition) == "x != 0"

    def test_renders_two_locals(self):
        from reaching_conditions2 import render_condition_expr

        condition = {"op1": {"name": "a"}, "op2": {"name": "b"}, "symbol": " > "}
        assert render_condition_expr(condition) == "a > b"

    def test_symbol_with_spaces_preserved(self):
        from reaching_conditions2 import render_condition_expr

        condition = {"op1": {"name": "flag"}, "op2": {"value": 1}, "symbol": " == "}
        assert render_condition_expr(condition) == "flag == 1"


class TestRenderFieldAccessJimple:
    def test_renders_field_access(self):
        from reaching_conditions2 import render_field_access_jimple

        right_op = {
            "base": {"name": "obj"},
            "fieldSignature": {
                "declClassType": {"fullyQualifiedName": "com.example.Foo"},
                "type": {"fullyQualifiedName": "int"},
                "name": "bar",
            },
        }
        assert render_field_access_jimple(right_op) == "obj.<com.example.Foo: int bar>"

    def test_renders_stack_variable_base(self):
        from reaching_conditions2 import render_field_access_jimple

        right_op = {
            "base": {"name": "$stack3"},
            "fieldSignature": {
                "declClassType": {"fullyQualifiedName": "com.example.A"},
                "type": {"fullyQualifiedName": "java.lang.String"},
                "name": "label",
            },
        }
        assert (
            render_field_access_jimple(right_op)
            == "$stack3.<com.example.A: java.lang.String label>"
        )


class TestRenderInvokeJimple:
    def test_renders_virtual_call_no_params(self):
        from reaching_conditions2 import render_invoke_jimple

        invoke_expr = {
            "base": {"name": "svc"},
            "methodSignature": {
                "declClassType": {"fullyQualifiedName": "com.example.Svc"},
                "type": {"fullyQualifiedName": "void"},
                "name": "run",
                "parameterTypes": [],
            },
        }
        assert (
            render_invoke_jimple(invoke_expr) == "svc.<com.example.Svc: void run()>()"
        )

    def test_renders_virtual_call_with_params(self):
        from reaching_conditions2 import render_invoke_jimple

        invoke_expr = {
            "base": {"name": "repo"},
            "methodSignature": {
                "declClassType": {"fullyQualifiedName": "com.example.Repo"},
                "type": {"fullyQualifiedName": "java.lang.String"},
                "name": "findById",
                "parameterTypes": [
                    {
                        "fullyQualifiedName": "int",
                        "className": "int",
                        "packageName": {"name": ""},
                    }
                ],
            },
        }
        assert (
            render_invoke_jimple(invoke_expr)
            == "repo.<com.example.Repo: java.lang.String findById(int)>()"
        )
