"""Unit tests for reaching_conditions2 pure functions."""

import copy
import json

import duckdb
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
        from org.mojo.tools.reaching_conditions import build_edge_label_index

        edges = [_edge("b0", "b1", "T"), _edge("b0", "b2", "F")]
        idx = build_edge_label_index(edges)
        assert idx[("b0", "b1")] == "T"
        assert idx[("b0", "b2")] == "F"

    def test_unlabeled_edge_stored_as_empty_string(self):
        from org.mojo.tools.reaching_conditions import build_edge_label_index

        idx = build_edge_label_index([_edge("b0", "b1")])
        assert idx[("b0", "b1")] == ""

    def test_empty_edges(self):
        from org.mojo.tools.reaching_conditions import build_edge_label_index

        assert build_edge_label_index([]) == {}

    def test_does_not_mutate_input(self):
        from org.mojo.tools.reaching_conditions import build_edge_label_index

        edges = [_edge("b0", "b1", "T")]
        original = copy.deepcopy(edges)
        build_edge_label_index(edges)
        assert edges == original


class TestBuildBlockIndex:
    def test_indexes_by_id(self):
        from org.mojo.tools.reaching_conditions import build_block_index

        blocks = [_block("b0", ["s0"]), _block("b1", ["s1"])]
        idx = build_block_index(blocks)
        assert idx["b0"]["id"] == "b0"
        assert idx["b1"]["id"] == "b1"

    def test_empty_blocks(self):
        from org.mojo.tools.reaching_conditions import build_block_index

        assert build_block_index([]) == {}

    def test_does_not_mutate_input(self):
        from org.mojo.tools.reaching_conditions import build_block_index

        blocks = [_block("b0", ["s0"])]
        original = copy.deepcopy(blocks)
        build_block_index(blocks)
        assert blocks == original


class TestExtractClassFromMethodSig:
    def test_extracts_fqcn(self):
        from org.mojo.tools.reaching_conditions import extract_class_from_method_sig

        result = extract_class_from_method_sig(
            "<com.example.app.MyService: void doThing()>"
        )
        assert result == "com.example.app.MyService"

    def test_short_class(self):
        from org.mojo.tools.reaching_conditions import extract_class_from_method_sig

        result = extract_class_from_method_sig("<Foo: int bar()>")
        assert result == "Foo"


class TestRenderConditionExpr:
    def test_renders_local_op1_and_int_op2(self):
        from org.mojo.tools.reaching_conditions import render_condition_expr

        condition = {"op1": {"name": "x"}, "op2": {"value": 0}, "symbol": " != "}
        assert render_condition_expr(condition) == "x != 0"

    def test_renders_two_locals(self):
        from org.mojo.tools.reaching_conditions import render_condition_expr

        condition = {"op1": {"name": "a"}, "op2": {"name": "b"}, "symbol": " > "}
        assert render_condition_expr(condition) == "a > b"

    def test_symbol_with_spaces_preserved(self):
        from org.mojo.tools.reaching_conditions import render_condition_expr

        condition = {"op1": {"name": "flag"}, "op2": {"value": 1}, "symbol": " == "}
        assert render_condition_expr(condition) == "flag == 1"

    def test_substitutes_stack_var_op1(self):
        from org.mojo.tools.reaching_conditions import render_condition_expr

        condition = {"op1": {"name": "$stack3"}, "op2": {"value": 0}, "symbol": " != "}
        index = {"$stack3": "order.getStatus()"}
        assert render_condition_expr(condition, index) == "order.getStatus() != 0"

    def test_substitutes_stack_var_op2(self):
        from org.mojo.tools.reaching_conditions import render_condition_expr

        condition = {"op1": {"name": "x"}, "op2": {"name": "$stack5"}, "symbol": " == "}
        index = {"$stack5": "svc.getLimit()"}
        assert render_condition_expr(condition, index) == "x == svc.getLimit()"

    def test_no_substitution_when_not_in_index(self):
        from org.mojo.tools.reaching_conditions import render_condition_expr

        condition = {"op1": {"name": "$stack9"}, "op2": {"value": 0}, "symbol": " != "}
        assert render_condition_expr(condition, {}) == "$stack9 != 0"

    def test_default_empty_index(self):
        from org.mojo.tools.reaching_conditions import render_condition_expr

        condition = {"op1": {"name": "$stack9"}, "op2": {"value": 0}, "symbol": " != "}
        assert render_condition_expr(condition) == "$stack9 != 0"


class TestRenderFieldAccessJimple:
    def test_renders_field_access(self):
        from org.mojo.tools.reaching_conditions import render_field_access_jimple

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
        from org.mojo.tools.reaching_conditions import render_field_access_jimple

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
        from org.mojo.tools.reaching_conditions import render_invoke_jimple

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

    def test_renders_virtual_call_void_return_type(self):
        from org.mojo.tools.reaching_conditions import render_invoke_jimple

        invoke_expr = {
            "base": {"name": "out"},
            "methodSignature": {
                "declClassType": {"fullyQualifiedName": "java.io.PrintStream"},
                "type": {},
                "name": "println",
                "parameterTypes": [{"fullyQualifiedName": "java.lang.String"}],
            },
        }
        assert (
            render_invoke_jimple(invoke_expr)
            == "out.<java.io.PrintStream: void println(java.lang.String)>()"
        )

    def test_renders_virtual_call_with_params(self):
        from org.mojo.tools.reaching_conditions import render_invoke_jimple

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

    def test_resolves_stack_base_from_index(self):
        from org.mojo.tools.reaching_conditions import render_invoke_jimple

        invoke_expr = {
            "base": {"name": "$stack36"},
            "methodSignature": {
                "declClassType": {"fullyQualifiedName": "com.example.Order"},
                "type": {"fullyQualifiedName": "java.util.Set"},
                "name": "getItems",
                "parameterTypes": [],
            },
        }
        index = {"$stack36": "this.order"}
        assert (
            render_invoke_jimple(invoke_expr, index)
            == "this.order.<com.example.Order: java.util.Set getItems()>()"
        )

    def test_unresolved_stack_base_falls_back_to_raw_name(self):
        from org.mojo.tools.reaching_conditions import render_invoke_jimple

        invoke_expr = {
            "base": {"name": "$stack36"},
            "methodSignature": {
                "declClassType": {"fullyQualifiedName": "com.example.Order"},
                "type": {"fullyQualifiedName": "java.util.Set"},
                "name": "getItems",
                "parameterTypes": [],
            },
        }
        assert (
            render_invoke_jimple(invoke_expr, {})
            == "$stack36.<com.example.Order: java.util.Set getItems()>()"
        )


class TestRenderFieldAccessJimpleStackResolution:
    def _right_op(self, base: str) -> dict:
        return {
            "base": {"name": base},
            "fieldSignature": {
                "declClassType": {"fullyQualifiedName": "com.example.Foo"},
                "type": {"fullyQualifiedName": "int"},
                "name": "val",
            },
        }

    def test_resolves_stack_base_from_index(self):
        from org.mojo.tools.reaching_conditions import render_field_access_jimple

        index = {"$stack3": "this.order"}
        assert (
            render_field_access_jimple(self._right_op("$stack3"), index)
            == "this.order.<com.example.Foo: int val>"
        )

    def test_unresolved_stack_base_falls_back_to_raw_name(self):
        from org.mojo.tools.reaching_conditions import render_field_access_jimple

        assert (
            render_field_access_jimple(self._right_op("$stack3"), {})
            == "$stack3.<com.example.Foo: int val>"
        )


# ── helpers for conditions_for_stmt tests ───────────────────────────────────

_METHOD_SIG = "<com.example.app.MyService: void myMethod()>"
_CLASS = "com.example.app.MyService"


def _ir(
    stmt_kind: str, ast: dict, source_names: dict | None = None, line: int = 10
) -> dict:
    return {
        "methodSignature": _METHOD_SIG,
        "line": line,
        "stmtKind": stmt_kind,
        "jimple": "",
        "ast": ast,
        "sourceNames": source_names or {},
    }


def _if_ast(op1_name: str, op2_value: int = 0, symbol: str = " != ") -> dict:
    return {
        "condition": {
            "op1": {"name": op1_name},
            "op2": {"value": op2_value},
            "symbol": symbol,
        }
    }


def _field_ast(
    base_name: str,
    fqcn: str = "com.example.Foo",
    field_type: str = "int",
    field_name: str = "val",
) -> dict:
    return {
        "rightOp": {
            "base": {"name": base_name},
            "fieldSignature": {
                "declClassType": {"fullyQualifiedName": fqcn},
                "type": {"fullyQualifiedName": field_type},
                "name": field_name,
            },
        }
    }


def _invoke_ast(
    base_name: str, method_name: str = "doIt", fqcn: str = "com.example.Foo"
) -> dict:
    return {
        "invokeExpr": {
            "base": {"name": base_name},
            "methodSignature": {
                "declClassType": {"fullyQualifiedName": fqcn},
                "type": {"fullyQualifiedName": "void"},
                "name": method_name,
                "parameterTypes": [],
            },
        }
    }


# ── actual tests ─────────────────────────────────────────────────────────────


class TestConditionsForStmt:
    def test_explicit_condition_true_branch(self):
        from org.mojo.tools.reaching_conditions import conditions_for_stmt

        ir_entry = _ir("JIfStmt", _if_ast("x"))
        result = conditions_for_stmt(ir_entry, "b0", "b1", {("b0", "b1"): "T"})
        assert len(result) == 1
        cond = result[0]
        assert cond["type"] == "explicit"
        assert cond["polarity"] == "true"
        assert cond["jimple"] == "x != 0"
        assert cond["source"] == "x"
        assert cond["sourceName"] == "x"
        assert cond["class"] == _CLASS
        assert cond["line"] == 10

    def test_explicit_condition_false_branch(self):
        from org.mojo.tools.reaching_conditions import conditions_for_stmt

        ir_entry = _ir("JIfStmt", _if_ast("flag"))
        result = conditions_for_stmt(ir_entry, "b0", "b2", {("b0", "b2"): "F"})
        assert result[0]["polarity"] == "false"

    def test_explicit_condition_unlabeled_edge_skipped(self):
        from org.mojo.tools.reaching_conditions import conditions_for_stmt

        ir_entry = _ir("JIfStmt", _if_ast("x"))
        result = conditions_for_stmt(ir_entry, "b0", "b1", {("b0", "b1"): ""})
        assert result == []

    def test_explicit_condition_last_block_skipped(self):
        from org.mojo.tools.reaching_conditions import conditions_for_stmt

        ir_entry = _ir("JIfStmt", _if_ast("x"))
        result = conditions_for_stmt(ir_entry, "b0", "", {})
        assert result == []

    def test_implicit_null_field_read(self):
        from org.mojo.tools.reaching_conditions import conditions_for_stmt

        ir_entry = _ir("JAssignStmt", _field_ast("obj"))
        result = conditions_for_stmt(ir_entry, "b0", "", {})
        assert len(result) == 1
        cond = result[0]
        assert cond["type"] == "implicit_null"
        assert cond["polarity"] == "not_null"
        assert cond["jimple"] == "obj.<com.example.Foo: int val>"
        assert cond["source"] == "obj"
        assert cond["sourceName"] == "obj"

    def test_implicit_null_skips_this_base(self):
        from org.mojo.tools.reaching_conditions import conditions_for_stmt

        ir_entry = _ir("JAssignStmt", _field_ast("this"))
        result = conditions_for_stmt(ir_entry, "b0", "", {})
        assert result == []

    def test_implicit_null_virtual_invoke_assign(self):
        from org.mojo.tools.reaching_conditions import conditions_for_stmt

        ir_entry = _ir("JAssignStmt", _invoke_ast("svc"))
        result = conditions_for_stmt(ir_entry, "b0", "", {})
        assert len(result) == 1
        cond = result[0]
        assert cond["type"] == "implicit_null"
        assert cond["polarity"] == "not_null"
        assert "svc." in cond["jimple"]
        assert cond["source"] == "svc"

    def test_implicit_null_virtual_invoke_stmt(self):
        from org.mojo.tools.reaching_conditions import conditions_for_stmt

        ir_entry = _ir("JInvokeStmt", _invoke_ast("svc"))
        result = conditions_for_stmt(ir_entry, "b0", "", {})
        assert len(result) == 1
        assert result[0]["type"] == "implicit_null"

    def test_implicit_null_skips_this_invoke(self):
        from org.mojo.tools.reaching_conditions import conditions_for_stmt

        ir_entry = _ir("JInvokeStmt", _invoke_ast("this"))
        result = conditions_for_stmt(ir_entry, "b0", "", {})
        assert result == []

    def test_implicit_null_skips_init_invoke(self):
        from org.mojo.tools.reaching_conditions import conditions_for_stmt

        ir_entry = _ir("JInvokeStmt", _invoke_ast("obj", method_name="<init>"))
        result = conditions_for_stmt(ir_entry, "b0", "", {})
        assert result == []

    def test_sourcename_resolved_when_present(self):
        from org.mojo.tools.reaching_conditions import conditions_for_stmt

        ir_entry = _ir("JIfStmt", _if_ast("$stack3"), source_names={"$stack3": "count"})
        result = conditions_for_stmt(ir_entry, "b0", "b1", {("b0", "b1"): "T"})
        assert result[0]["sourceName"] == "count"
        assert result[0]["source"] == "$stack3"

    def test_sourcename_falls_back_to_jimple_name(self):
        from org.mojo.tools.reaching_conditions import conditions_for_stmt

        ir_entry = _ir("JIfStmt", _if_ast("$stack5"), source_names={})
        result = conditions_for_stmt(ir_entry, "b0", "b1", {("b0", "b1"): "T"})
        assert result[0]["sourceName"] == "$stack5"

    def test_non_if_non_assign_stmt_returns_empty(self):
        from org.mojo.tools.reaching_conditions import conditions_for_stmt

        ir_entry = _ir("JGotoStmt", {})
        result = conditions_for_stmt(ir_entry, "b0", "b1", {("b0", "b1"): "T"})
        assert result == []

    def test_does_not_mutate_input(self):
        from org.mojo.tools.reaching_conditions import conditions_for_stmt

        ir_entry = _ir("JIfStmt", _if_ast("x"))
        original = copy.deepcopy(ir_entry)
        edge_idx = {("b0", "b1"): "T"}
        conditions_for_stmt(ir_entry, "b0", "b1", edge_idx)
        assert ir_entry == original


class TestConditionsForPath:
    def test_explicit_condition_on_t_edge(self):
        from org.mojo.tools.reaching_conditions import (
            build_block_index,
            build_edge_label_index,
            conditions_for_path,
        )

        blocks = [
            {"id": "b0", "stmts": [{"line": 5, "stmtId": "m#s0"}]},
            {"id": "b1", "stmts": [{"line": 10, "stmtId": "m#s1"}]},
        ]
        edges = [_edge("b0", "b1", "T")]
        ir_sidecar = {
            "m#s0": _ir("JIfStmt", _if_ast("x"), line=5),
            "m#s1": _ir("JAssignStmt", {}, line=10),
        }
        path = ["b0", "b1"]
        result = conditions_for_path(
            path, build_block_index(blocks), ir_sidecar, build_edge_label_index(edges)
        )
        assert len(result) == 1
        assert result[0]["polarity"] == "true"

    def test_skips_stmt_without_stmtid(self):
        from org.mojo.tools.reaching_conditions import (
            build_block_index,
            conditions_for_path,
        )

        blocks = [{"id": "b0", "stmts": [{"line": 5}]}]  # no stmtId
        result = conditions_for_path(["b0"], build_block_index(blocks), {}, {})
        assert result == []

    def test_skips_stmt_not_in_sidecar(self):
        from org.mojo.tools.reaching_conditions import (
            build_block_index,
            conditions_for_path,
        )

        blocks = [{"id": "b0", "stmts": [{"line": 5, "stmtId": "m#s99"}]}]
        result = conditions_for_path(["b0"], build_block_index(blocks), {}, {})
        assert result == []

    def test_does_not_mutate_input(self):
        from org.mojo.tools.reaching_conditions import (
            build_block_index,
            conditions_for_path,
        )

        blocks = [{"id": "b0", "stmts": [{"line": 5, "stmtId": "m#s0"}]}]
        ir_sidecar = {"m#s0": _ir("JGotoStmt", {})}
        path = ["b0"]
        original_blocks = copy.deepcopy(blocks)
        original_sidecar = copy.deepcopy(ir_sidecar)
        conditions_for_path(path, build_block_index(blocks), ir_sidecar, {})
        assert blocks == original_blocks
        assert ir_sidecar == original_sidecar


class TestCollectNeededStmtIds:
    def test_collects_stmt_ids_from_all_blocks(self):
        from org.mojo.tools.reaching_conditions import collect_needed_stmt_ids

        cfg_artifact = {
            "trace": {
                "blocks": [
                    {
                        "id": "b0",
                        "stmts": [
                            {"line": 1, "stmtId": "m#s0"},
                            {"line": 2, "stmtId": "m#s1"},
                        ],
                    },
                    {"id": "b1", "stmts": [{"line": 3, "stmtId": "m#s2"}]},
                ]
            }
        }
        assert collect_needed_stmt_ids(cfg_artifact) == frozenset(
            {"m#s0", "m#s1", "m#s2"}
        )

    def test_skips_stmts_without_stmt_id(self):
        from org.mojo.tools.reaching_conditions import collect_needed_stmt_ids

        cfg_artifact = {
            "trace": {
                "blocks": [
                    {"id": "b0", "stmts": [{"line": 1}, {"line": 2, "stmtId": "m#s1"}]},
                ]
            }
        }
        assert collect_needed_stmt_ids(cfg_artifact) == frozenset({"m#s1"})

    def test_empty_trace_returns_empty(self):
        from org.mojo.tools.reaching_conditions import collect_needed_stmt_ids

        assert collect_needed_stmt_ids({"trace": {"blocks": []}}) == frozenset()


class TestExtractConditions:
    def test_two_paths_from_branch(self):
        from org.mojo.tools.reaching_conditions import extract_conditions

        # CFG: b0 (JIfStmt) → b1 (T) or b2 (F), both → b3 (sink)
        cfg_artifact = {
            "sliceParams": {"fromLine": 1, "toLine": 30},
            "trace": {
                "blocks": [
                    {"id": "b0", "stmts": [{"line": 1, "stmtId": "m#s0"}]},
                    {"id": "b1", "stmts": [{"line": 15, "stmtId": "m#s1"}]},
                    {"id": "b2", "stmts": [{"line": 20, "stmtId": "m#s2"}]},
                    {"id": "b3", "stmts": [{"line": 30, "stmtId": "m#s3"}]},
                ],
                "edges": [
                    _edge("b0", "b1", "T"),
                    _edge("b0", "b2", "F"),
                    _edge("b1", "b3"),
                    _edge("b2", "b3"),
                ],
            },
        }
        ir_sidecar = {
            "m#s0": _ir("JIfStmt", _if_ast("flag"), line=1),
            "m#s1": _ir("JAssignStmt", {}, line=15),
            "m#s2": _ir("JAssignStmt", {}, line=20),
            "m#s3": _ir("JAssignStmt", {}, line=30),
        }
        result = extract_conditions(cfg_artifact, ir_sidecar)
        assert len(result) == 2
        assert result[0]["path_index"] == 0
        assert result[1]["path_index"] == 1
        polarities = {r["conditions"][0]["polarity"] for r in result}
        assert polarities == {"true", "false"}

    def test_no_paths_returns_empty_list(self):
        from org.mojo.tools.reaching_conditions import extract_conditions

        cfg_artifact = {
            "sliceParams": {"fromLine": 1, "toLine": 99},
            "trace": {
                "blocks": [{"id": "b0", "stmts": [{"line": 1, "stmtId": "m#s0"}]}],
                "edges": [],
            },
        }
        result = extract_conditions(cfg_artifact, {})
        assert result == []

    def test_does_not_mutate_input(self):
        from org.mojo.tools.reaching_conditions import extract_conditions

        cfg_artifact = {
            "sliceParams": {"fromLine": 1, "toLine": 5},
            "trace": {
                "blocks": [
                    {"id": "b0", "stmts": [{"line": 1, "stmtId": "m#s0"}]},
                    {"id": "b1", "stmts": [{"line": 5, "stmtId": "m#s1"}]},
                ],
                "edges": [_edge("b0", "b1")],
            },
        }
        ir_sidecar = {
            "m#s0": _ir("JGotoStmt", {}, line=1),
            "m#s1": _ir("JGotoStmt", {}, line=5),
        }
        original_cfg = copy.deepcopy(cfg_artifact)
        original_ir = copy.deepcopy(ir_sidecar)
        extract_conditions(cfg_artifact, ir_sidecar)
        assert cfg_artifact == original_cfg
        assert ir_sidecar == original_ir


def _make_stmt_db(rows: list[tuple]) -> duckdb.DuckDBPyConnection:
    db = duckdb.connect(":memory:")
    db.execute(
        "CREATE TABLE statement ("
        "stmt_id VARCHAR, method_sig VARCHAR, ordinal INTEGER, "
        "line INTEGER, stmt_kind VARCHAR, jimple VARCHAR, "
        "ast VARCHAR, block_id VARCHAR)"
    )
    if rows:
        db.executemany("INSERT INTO statement VALUES (?, ?, ?, ?, ?, ?, ?, ?)", rows)
    return db


class TestMethodSigsFromStmtIds:
    def test_extracts_method_sig(self):
        from org.mojo.tools.reaching_conditions import _method_sigs_from_stmt_ids

        result = _method_sigs_from_stmt_ids(frozenset({"<A: void foo()>#s0"}))
        assert result == frozenset({"<A: void foo()>"})

    def test_multiple_stmt_ids_same_method_deduplicated(self):
        from org.mojo.tools.reaching_conditions import _method_sigs_from_stmt_ids

        result = _method_sigs_from_stmt_ids(
            frozenset({"<A: void foo()>#s0", "<A: void foo()>#s3"})
        )
        assert result == frozenset({"<A: void foo()>"})

    def test_multiple_methods(self):
        from org.mojo.tools.reaching_conditions import _method_sigs_from_stmt_ids

        result = _method_sigs_from_stmt_ids(
            frozenset({"<A: void foo()>#s0", "<B: void bar()>#s1"})
        )
        assert result == frozenset({"<A: void foo()>", "<B: void bar()>"})

    def test_empty_returns_empty(self):
        from org.mojo.tools.reaching_conditions import _method_sigs_from_stmt_ids

        assert _method_sigs_from_stmt_ids(frozenset()) == frozenset()


class TestLoadIrFromDb:
    def test_loads_matching_entries(self):
        from org.mojo.tools.reaching_conditions import load_ir_from_db

        ast_str = json.dumps({"condition": {"op1": {"name": "x"}}})
        db = _make_stmt_db(
            [
                (
                    "<A: void foo()>#s0",
                    "<A: void foo()>",
                    0,
                    5,
                    "JIfStmt",
                    "if x != 0",
                    ast_str,
                    "b0",
                )
            ]
        )
        result = load_ir_from_db(db, frozenset({"<A: void foo()>#s0"}))
        assert set(result.keys()) == {"<A: void foo()>#s0"}
        entry = result["<A: void foo()>#s0"]
        assert entry["stmtKind"] == "JIfStmt"
        assert entry["jimple"] == "if x != 0"
        assert entry["methodSignature"] == "<A: void foo()>"
        assert entry["line"] == 5

    def test_ast_parsed_from_json_string(self):
        from org.mojo.tools.reaching_conditions import load_ir_from_db

        ast_str = json.dumps({"leftOp": {"name": "$stack3"}})
        db = _make_stmt_db(
            [
                (
                    "<A: void foo()>#s0",
                    "<A: void foo()>",
                    0,
                    10,
                    "JAssignStmt",
                    "$stack3 = expr()",
                    ast_str,
                    "b0",
                )
            ]
        )
        result = load_ir_from_db(db, frozenset({"<A: void foo()>#s0"}))
        assert result["<A: void foo()>#s0"]["ast"] == {"leftOp": {"name": "$stack3"}}

    def test_source_names_is_empty_dict(self):
        from org.mojo.tools.reaching_conditions import load_ir_from_db

        db = _make_stmt_db(
            [
                (
                    "<A: void foo()>#s0",
                    "<A: void foo()>",
                    0,
                    10,
                    "JGotoStmt",
                    "goto",
                    "{}",
                    "b0",
                )
            ]
        )
        result = load_ir_from_db(db, frozenset({"<A: void foo()>#s0"}))
        assert result["<A: void foo()>#s0"]["sourceNames"] == {}

    def test_skips_ids_not_in_db(self):
        from org.mojo.tools.reaching_conditions import load_ir_from_db

        db = _make_stmt_db([])
        result = load_ir_from_db(db, frozenset({"<A: void foo()>#s99"}))
        assert result == {}

    def test_empty_needed_ids_returns_empty(self):
        from org.mojo.tools.reaching_conditions import load_ir_from_db

        db = _make_stmt_db([])
        assert load_ir_from_db(db, frozenset()) == {}

    def test_null_ast_becomes_empty_dict(self):
        from org.mojo.tools.reaching_conditions import load_ir_from_db

        db = _make_stmt_db(
            [
                (
                    "<A: void foo()>#s0",
                    "<A: void foo()>",
                    0,
                    10,
                    "JReturnVoidStmt",
                    "return",
                    None,
                    "b0",
                )
            ]
        )
        result = load_ir_from_db(db, frozenset({"<A: void foo()>#s0"}))
        assert result["<A: void foo()>#s0"]["ast"] == {}


class TestLoadStackDefIndexFromDb:
    def test_indexes_stack_var_assignments(self):
        from org.mojo.tools.reaching_conditions import load_stack_def_index_from_db

        ast_str = json.dumps({"leftOp": {"name": "$stack3"}})
        db = _make_stmt_db(
            [
                (
                    "<A: void foo()>_s0",
                    "<A: void foo()>",
                    0,
                    10,
                    "JAssignStmt",
                    "$stack3 = order.getStatus()",
                    ast_str,
                    "b0",
                )
            ]
        )
        result = load_stack_def_index_from_db(db, frozenset({"<A: void foo()>"}))
        assert result == {"$stack3": "order.getStatus()"}

    def test_skips_non_assign_stmts(self):
        from org.mojo.tools.reaching_conditions import load_stack_def_index_from_db

        db = _make_stmt_db(
            [
                (
                    "<A: void foo()>_s0",
                    "<A: void foo()>",
                    0,
                    10,
                    "JIfStmt",
                    "if $stack3 != null",
                    json.dumps({}),
                    "b0",
                )
            ]
        )
        result = load_stack_def_index_from_db(db, frozenset({"<A: void foo()>"}))
        assert result == {}

    def test_skips_non_stack_lhs(self):
        from org.mojo.tools.reaching_conditions import load_stack_def_index_from_db

        ast_str = json.dumps({"leftOp": {"name": "status"}})
        db = _make_stmt_db(
            [
                (
                    "<A: void foo()>_s0",
                    "<A: void foo()>",
                    0,
                    10,
                    "JAssignStmt",
                    "status = something",
                    ast_str,
                    "b0",
                )
            ]
        )
        result = load_stack_def_index_from_db(db, frozenset({"<A: void foo()>"}))
        assert result == {}

    def test_covers_multiple_method_sigs(self):
        from org.mojo.tools.reaching_conditions import load_stack_def_index_from_db

        db = _make_stmt_db(
            [
                (
                    "<A: void foo()>_s0",
                    "<A: void foo()>",
                    0,
                    10,
                    "JAssignStmt",
                    "$a = expr1()",
                    json.dumps({"leftOp": {"name": "$a"}}),
                    "b0",
                ),
                (
                    "<B: void bar()>_s0",
                    "<B: void bar()>",
                    0,
                    20,
                    "JAssignStmt",
                    "$b = expr2()",
                    json.dumps({"leftOp": {"name": "$b"}}),
                    "b0",
                ),
            ]
        )
        result = load_stack_def_index_from_db(
            db, frozenset({"<A: void foo()>", "<B: void bar()>"})
        )
        assert result == {"$a": "expr1()", "$b": "expr2()"}

    def test_empty_method_sigs_returns_empty(self):
        from org.mojo.tools.reaching_conditions import load_stack_def_index_from_db

        db = _make_stmt_db([])
        result = load_stack_def_index_from_db(db, frozenset())
        assert result == {}
