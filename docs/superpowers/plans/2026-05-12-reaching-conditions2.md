# reaching-conditions2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement `ftrace-reaching-conditions2` — a pure Python tool that takes an `xtrace-intra-slice` output and an IR AST sidecar and produces per-path reaching conditions (explicit branch conditions + implicit null conditions).

**Architecture:** Functional core in `python/reaching_conditions2.py` with pure functions for building indexes, rendering condition expressions, and walking CFG paths. The CLI shell reads files, calls `extract_conditions`, and writes JSON output. Tests written first (TDD).

**Tech Stack:** Python 3.13+, `xtrace_src_flat_paths_core.enumerate_block_paths`, `xtrace_types.RawBlock / RawBlockEdge`, `argparse`, `json`, `uv`, `pytest`

---

## File Map

| File | Action | Responsibility |
|------|--------|----------------|
| `python/reaching_conditions2.py` | Create | Pure functional core + CLI shell |
| `python/tests/test_reaching_conditions2.py` | Create | Unit tests (TDD) |
| `test-fixtures/tests/test_reaching_conditions2.sh` | Create | E2E test |
| `python/pyproject.toml` | Modify | Add `ftrace-reaching-conditions2` script entry |

---

## Task 1: Indexing helpers

**Files:**
- Create: `python/tests/test_reaching_conditions2.py`
- Create: `python/reaching_conditions2.py`

**Background:** `build_edge_label_index` turns a list of CFG edges into `{(fromBlock, toBlock): label}` — used to determine branch polarity for `JIfStmt` conditions. `build_block_index` turns blocks into `{block_id: block}` for O(1) lookup. `extract_class_from_method_sig` parses `"<com.example.app.Foo: void bar()>"` → `"com.example.app.Foo"`.

- [ ] **Step 1: Write the failing tests**

Create `python/tests/test_reaching_conditions2.py`:

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest tests/test_reaching_conditions2.py -v 2>&1 | head -30
```

Expected: `ModuleNotFoundError: No module named 'reaching_conditions2'`

- [ ] **Step 3: Write minimal implementation**

Create `python/reaching_conditions2.py`:

```python
"""reaching-conditions2: per-path reaching conditions from xtrace-intra-slice + IR sidecar.

Pure functional core — all functions are stateless and do not mutate their inputs.
Imperative shell is in main().
"""

import argparse
import json
import sys
from pathlib import Path

from xtrace_src_flat_paths_core import enumerate_block_paths
from xtrace_types import RawBlock, RawBlockEdge


def build_edge_label_index(edges: list[RawBlockEdge]) -> dict[tuple[str, str], str]:
    """Build {(fromBlock, toBlock): label} index. Label is "T", "F", or "" for unlabeled."""
    return {(e["fromBlock"], e["toBlock"]): e.get("label", "") for e in edges}


def build_block_index(blocks: list[RawBlock]) -> dict[str, RawBlock]:
    """Build {block_id: block} index for O(1) lookup."""
    return {b["id"]: b for b in blocks}


def extract_class_from_method_sig(method_sig: str) -> str:
    """Extract FQCN from '<com.example.app.Foo: returnType name(params)>'."""
    return method_sig[1 : method_sig.index(":")]
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest tests/test_reaching_conditions2.py -v 2>&1 | tail -20
```

Expected: all 10 tests pass.

- [ ] **Step 5: Commit**

```bash
git add python/reaching_conditions2.py python/tests/test_reaching_conditions2.py
git commit -m "feat(rc2): add indexing helpers with tests"
```

---

## Task 2: Condition expression rendering helpers

**Files:**
- Modify: `python/tests/test_reaching_conditions2.py`
- Modify: `python/reaching_conditions2.py`

**Background:** Three rendering helpers produce the `jimple` string for each condition type. `render_condition_expr` renders a Jimple binary expression like `"x != 0"` from `{op1, op2, symbol}`. `render_field_access_jimple` renders a field reference like `"obj.<com.example.Foo: int bar>"`. `render_invoke_jimple` renders a virtual call like `"obj.<com.example.Foo: void doIt()>()"`.

- [ ] **Step 1: Write the failing tests**

Append to `python/tests/test_reaching_conditions2.py`:

```python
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
        assert render_invoke_jimple(invoke_expr) == "svc.<com.example.Svc: void run()>()"

    def test_renders_virtual_call_with_params(self):
        from reaching_conditions2 import render_invoke_jimple

        invoke_expr = {
            "base": {"name": "repo"},
            "methodSignature": {
                "declClassType": {"fullyQualifiedName": "com.example.Repo"},
                "type": {"fullyQualifiedName": "java.lang.String"},
                "name": "findById",
                "parameterTypes": [
                    {"fullyQualifiedName": "int", "className": "int", "packageName": {"name": ""}}
                ],
            },
        }
        assert (
            render_invoke_jimple(invoke_expr)
            == "repo.<com.example.Repo: java.lang.String findById(int)>()"
        )
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest tests/test_reaching_conditions2.py::TestRenderConditionExpr tests/test_reaching_conditions2.py::TestRenderFieldAccessJimple tests/test_reaching_conditions2.py::TestRenderInvokeJimple -v 2>&1 | head -20
```

Expected: `ImportError` for missing functions.

- [ ] **Step 3: Write minimal implementation**

Append to `python/reaching_conditions2.py`:

```python

def render_condition_expr(condition: dict) -> str:
    """Render a Jimple binary condition to 'op1 symbol op2'.

    op1/op2 may be locals (with 'name') or constants (with 'value').
    symbol already includes surrounding spaces (e.g. ' != ').
    """
    op1 = condition["op1"]
    op2 = condition["op2"]
    op1_str = op1.get("name", str(op1.get("value", "")))
    op2_str = op2.get("name", str(op2.get("value", "")))
    return f"{op1_str}{condition['symbol']}{op2_str}"


def render_field_access_jimple(right_op: dict) -> str:
    """Render a Jimple field reference: 'base.<FQCN: type fieldName>'."""
    base_name = right_op["base"]["name"]
    fs = right_op["fieldSignature"]
    fqcn = fs["declClassType"]["fullyQualifiedName"]
    field_type = fs["type"]["fullyQualifiedName"]
    field_name = fs["name"]
    return f"{base_name}.<{fqcn}: {field_type} {field_name}>"


def _render_param_types(param_types: list) -> str:
    return ", ".join(
        t.get("fullyQualifiedName", str(t)) if isinstance(t, dict) else str(t)
        for t in param_types
    )


def render_invoke_jimple(invoke_expr: dict) -> str:
    """Render a Jimple virtual/interface invoke: 'base.<FQCN: retType name(params)>()'."""
    base_name = invoke_expr["base"]["name"]
    ms = invoke_expr["methodSignature"]
    fqcn = ms["declClassType"]["fullyQualifiedName"]
    ret_type = ms["type"]["fullyQualifiedName"]
    method_name = ms["name"]
    params_str = _render_param_types(ms.get("parameterTypes", []))
    return f"{base_name}.<{fqcn}: {ret_type} {method_name}({params_str})>()"
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest tests/test_reaching_conditions2.py -v 2>&1 | tail -20
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add python/reaching_conditions2.py python/tests/test_reaching_conditions2.py
git commit -m "feat(rc2): add condition expression rendering helpers with tests"
```

---

## Task 3: `conditions_for_stmt`

**Files:**
- Modify: `python/tests/test_reaching_conditions2.py`
- Modify: `python/reaching_conditions2.py`

**Background:** `conditions_for_stmt` takes a single IR sidecar entry, the current and next block IDs, and the edge-label index. It dispatches on `stmtKind` and returns zero or more condition dicts. It is the core pattern-matching function — the spec defines exactly three rules (explicit JIfStmt, implicit_null field read, implicit_null virtual invoke).

- [ ] **Step 1: Write the failing tests**

Append to `python/tests/test_reaching_conditions2.py`:

```python
# ── helpers for conditions_for_stmt tests ───────────────────────────────────

_METHOD_SIG = "<com.example.app.MyService: void myMethod()>"
_CLASS = "com.example.app.MyService"


def _ir(stmt_kind: str, ast: dict, source_names: dict | None = None, line: int = 10) -> dict:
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


def _field_ast(base_name: str, fqcn: str = "com.example.Foo", field_type: str = "int", field_name: str = "val") -> dict:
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


def _invoke_ast(base_name: str, method_name: str = "doIt", fqcn: str = "com.example.Foo") -> dict:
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
        from reaching_conditions2 import conditions_for_stmt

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
        from reaching_conditions2 import conditions_for_stmt

        ir_entry = _ir("JIfStmt", _if_ast("flag"))
        result = conditions_for_stmt(ir_entry, "b0", "b2", {("b0", "b2"): "F"})
        assert result[0]["polarity"] == "false"

    def test_explicit_condition_unlabeled_edge_skipped(self):
        from reaching_conditions2 import conditions_for_stmt

        ir_entry = _ir("JIfStmt", _if_ast("x"))
        result = conditions_for_stmt(ir_entry, "b0", "b1", {("b0", "b1"): ""})
        assert result == []

    def test_explicit_condition_last_block_skipped(self):
        from reaching_conditions2 import conditions_for_stmt

        ir_entry = _ir("JIfStmt", _if_ast("x"))
        result = conditions_for_stmt(ir_entry, "b0", "", {})
        assert result == []

    def test_implicit_null_field_read(self):
        from reaching_conditions2 import conditions_for_stmt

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
        from reaching_conditions2 import conditions_for_stmt

        ir_entry = _ir("JAssignStmt", _field_ast("this"))
        result = conditions_for_stmt(ir_entry, "b0", "", {})
        assert result == []

    def test_implicit_null_virtual_invoke_assign(self):
        from reaching_conditions2 import conditions_for_stmt

        ir_entry = _ir("JAssignStmt", _invoke_ast("svc"))
        result = conditions_for_stmt(ir_entry, "b0", "", {})
        assert len(result) == 1
        cond = result[0]
        assert cond["type"] == "implicit_null"
        assert cond["polarity"] == "not_null"
        assert "svc." in cond["jimple"]
        assert cond["source"] == "svc"

    def test_implicit_null_virtual_invoke_stmt(self):
        from reaching_conditions2 import conditions_for_stmt

        ir_entry = _ir("JInvokeStmt", _invoke_ast("svc"))
        result = conditions_for_stmt(ir_entry, "b0", "", {})
        assert len(result) == 1
        assert result[0]["type"] == "implicit_null"

    def test_implicit_null_skips_this_invoke(self):
        from reaching_conditions2 import conditions_for_stmt

        ir_entry = _ir("JInvokeStmt", _invoke_ast("this"))
        result = conditions_for_stmt(ir_entry, "b0", "", {})
        assert result == []

    def test_implicit_null_skips_init_invoke(self):
        from reaching_conditions2 import conditions_for_stmt

        ir_entry = _ir("JInvokeStmt", _invoke_ast("obj", method_name="<init>"))
        result = conditions_for_stmt(ir_entry, "b0", "", {})
        assert result == []

    def test_sourcename_resolved_when_present(self):
        from reaching_conditions2 import conditions_for_stmt

        ir_entry = _ir("JIfStmt", _if_ast("$stack3"), source_names={"$stack3": "count"})
        result = conditions_for_stmt(ir_entry, "b0", "b1", {("b0", "b1"): "T"})
        assert result[0]["sourceName"] == "count"
        assert result[0]["source"] == "$stack3"

    def test_sourcename_falls_back_to_jimple_name(self):
        from reaching_conditions2 import conditions_for_stmt

        ir_entry = _ir("JIfStmt", _if_ast("$stack5"), source_names={})
        result = conditions_for_stmt(ir_entry, "b0", "b1", {("b0", "b1"): "T"})
        assert result[0]["sourceName"] == "$stack5"

    def test_non_if_non_assign_stmt_returns_empty(self):
        from reaching_conditions2 import conditions_for_stmt

        ir_entry = _ir("JGotoStmt", {})
        result = conditions_for_stmt(ir_entry, "b0", "b1", {("b0", "b1"): "T"})
        assert result == []

    def test_does_not_mutate_input(self):
        from reaching_conditions2 import conditions_for_stmt

        ir_entry = _ir("JIfStmt", _if_ast("x"))
        original = copy.deepcopy(ir_entry)
        edge_idx = {("b0", "b1"): "T"}
        conditions_for_stmt(ir_entry, "b0", "b1", edge_idx)
        assert ir_entry == original
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest tests/test_reaching_conditions2.py::TestConditionsForStmt -v 2>&1 | head -20
```

Expected: `ImportError` for missing `conditions_for_stmt`.

- [ ] **Step 3: Write minimal implementation**

Append to `python/reaching_conditions2.py`:

```python

def conditions_for_stmt(
    ir_entry: dict,
    current_block_id: str,
    next_block_id: str,
    edge_label_index: dict[tuple[str, str], str],
) -> list[dict]:
    """Extract conditions from a single IR sidecar entry.

    Returns zero or more condition dicts. next_block_id is "" for the last block in a path.
    """
    stmt_kind = ir_entry.get("stmtKind", "")
    ast = ir_entry.get("ast", {}) or {}
    source_names = ir_entry.get("sourceNames", {}) or {}
    cls = extract_class_from_method_sig(ir_entry.get("methodSignature", "<: >"))
    line = ir_entry.get("line", 0)

    conditions: list[dict] = []

    # Explicit condition: JIfStmt on a labeled edge
    if stmt_kind == "JIfStmt" and next_block_id:
        label = edge_label_index.get((current_block_id, next_block_id), "")
        if label in ("T", "F"):
            condition_ast = ast.get("condition", {})
            source = condition_ast.get("op1", {}).get("name", "")
            conditions.append(
                {
                    "type": "explicit",
                    "jimple": render_condition_expr(condition_ast),
                    "source": source,
                    "sourceName": source_names.get(source, source),
                    "polarity": "true" if label == "T" else "false",
                    "class": cls,
                    "line": line,
                }
            )

    # Implicit null: instance field read (base != "this")
    right_op = ast.get("rightOp") or {}
    if (
        stmt_kind == "JAssignStmt"
        and right_op.get("base")
        and right_op.get("fieldSignature")
        and right_op["base"].get("name", "this") != "this"
    ):
        source = right_op["base"]["name"]
        conditions.append(
            {
                "type": "implicit_null",
                "jimple": render_field_access_jimple(right_op),
                "source": source,
                "sourceName": source_names.get(source, source),
                "polarity": "not_null",
                "class": cls,
                "line": line,
            }
        )

    # Implicit null: virtual/interface invoke (base != "this", not <init>)
    invoke_expr = ast.get("invokeExpr") or {}
    if (
        stmt_kind in ("JAssignStmt", "JInvokeStmt")
        and invoke_expr
        and invoke_expr.get("base")
        and invoke_expr["base"].get("name", "this") != "this"
        and (invoke_expr.get("methodSignature") or {}).get("name") != "<init>"
    ):
        source = invoke_expr["base"]["name"]
        conditions.append(
            {
                "type": "implicit_null",
                "jimple": render_invoke_jimple(invoke_expr),
                "source": source,
                "sourceName": source_names.get(source, source),
                "polarity": "not_null",
                "class": cls,
                "line": line,
            }
        )

    return conditions
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest tests/test_reaching_conditions2.py -v 2>&1 | tail -20
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add python/reaching_conditions2.py python/tests/test_reaching_conditions2.py
git commit -m "feat(rc2): add conditions_for_stmt with full test coverage"
```

---

## Task 4: `conditions_for_path` and `extract_conditions`

**Files:**
- Modify: `python/tests/test_reaching_conditions2.py`
- Modify: `python/reaching_conditions2.py`

**Background:** `conditions_for_path` walks a single path (list of block IDs), looks up each stmt in the IR sidecar, and calls `conditions_for_stmt` for each resolved stmt. `extract_conditions` is the top-level function: it calls `enumerate_block_paths`, builds indexes, and maps `conditions_for_path` over all paths.

- [ ] **Step 1: Write the failing tests**

Append to `python/tests/test_reaching_conditions2.py`:

```python
class TestConditionsForPath:
    def _make_sidecar(self, entries: dict[str, dict]) -> dict:
        return entries

    def test_explicit_condition_on_t_edge(self):
        from reaching_conditions2 import (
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
        from reaching_conditions2 import (
            build_block_index,
            build_edge_label_index,
            conditions_for_path,
        )

        blocks = [{"id": "b0", "stmts": [{"line": 5}]}]  # no stmtId
        result = conditions_for_path(["b0"], build_block_index(blocks), {}, {})
        assert result == []

    def test_skips_stmt_not_in_sidecar(self):
        from reaching_conditions2 import (
            build_block_index,
            build_edge_label_index,
            conditions_for_path,
        )

        blocks = [{"id": "b0", "stmts": [{"line": 5, "stmtId": "m#s99"}]}]
        result = conditions_for_path(["b0"], build_block_index(blocks), {}, {})
        assert result == []

    def test_does_not_mutate_input(self):
        from reaching_conditions2 import (
            build_block_index,
            build_edge_label_index,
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


class TestExtractConditions:
    def test_two_paths_from_branch(self):
        from reaching_conditions2 import extract_conditions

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
        from reaching_conditions2 import extract_conditions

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
        from reaching_conditions2 import extract_conditions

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
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest tests/test_reaching_conditions2.py::TestConditionsForPath tests/test_reaching_conditions2.py::TestExtractConditions -v 2>&1 | head -20
```

Expected: `ImportError` for missing `conditions_for_path` and `extract_conditions`.

- [ ] **Step 3: Write minimal implementation**

Append to `python/reaching_conditions2.py`:

```python

def conditions_for_path(
    path: list[str],
    block_index: dict[str, RawBlock],
    ir_sidecar: dict[str, dict],
    edge_label_index: dict[tuple[str, str], str],
) -> list[dict]:
    """Extract all conditions along a single CFG path.

    Walks blocks and stmts in path order. Skips stmts without a stmtId or whose
    stmtId is absent from the IR sidecar.
    """
    return [
        condition
        for block_pos, block_id in enumerate(path)
        for stmt in block_index.get(block_id, {}).get("stmts", [])
        if stmt.get("stmtId", "") in ir_sidecar
        for condition in conditions_for_stmt(
            ir_sidecar[stmt["stmtId"]],
            block_id,
            path[block_pos + 1] if block_pos + 1 < len(path) else "",
            edge_label_index,
        )
    ]


def extract_conditions(cfg_artifact: dict, ir_sidecar: dict[str, dict]) -> list[dict]:
    """Top-level function: enumerate all paths and extract conditions for each.

    Reads sliceParams.fromLine and sliceParams.toLine from the CFG artifact.
    Returns [] if there are no paths between source and sink.
    """
    slice_params = cfg_artifact.get("sliceParams", {})
    from_line: int = slice_params["fromLine"]
    to_line: int = slice_params["toLine"]
    trace = cfg_artifact.get("trace", {})
    blocks = trace.get("blocks", [])
    edges = trace.get("edges", [])

    paths = enumerate_block_paths(blocks, edges, from_line, to_line)
    edge_label_index = build_edge_label_index(edges)
    block_index = build_block_index(blocks)

    return [
        {
            "path_index": i,
            "conditions": conditions_for_path(path, block_index, ir_sidecar, edge_label_index),
        }
        for i, path in enumerate(paths)
    ]
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest tests/test_reaching_conditions2.py -v 2>&1 | tail -25
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add python/reaching_conditions2.py python/tests/test_reaching_conditions2.py
git commit -m "feat(rc2): add conditions_for_path and extract_conditions with tests"
```

---

## Task 5: CLI shell and pyproject.toml

**Files:**
- Modify: `python/reaching_conditions2.py`
- Modify: `python/pyproject.toml`

**Background:** The CLI reads `--cfg` (xtrace-intra-slice output) and `--ir` (IR sidecar), calls `extract_conditions`, and writes JSON. Exits with error if no paths are found (the slice has no paths between source and sink).

- [ ] **Step 1: Append `main()` to `reaching_conditions2.py`**

```python

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Per-path reaching conditions from an xtrace-intra-slice artifact and IR AST sidecar."
    )
    parser.add_argument(
        "--cfg",
        type=Path,
        required=True,
        help="xtrace-intra-slice output JSON (contains sliceParams, trace.blocks, trace.edges)",
    )
    parser.add_argument("--ir", type=Path, required=True, help="IR AST sidecar JSON")
    parser.add_argument("--output", type=Path, help="Output file (default: stdout)")
    args = parser.parse_args()

    cfg_artifact = json.loads(args.cfg.read_text())
    ir_sidecar = json.loads(args.ir.read_text())

    paths_conditions = extract_conditions(cfg_artifact, ir_sidecar)
    if not paths_conditions:
        print(
            "Error: no paths found between source and sink in the CFG artifact.",
            file=sys.stderr,
        )
        sys.exit(1)

    output = json.dumps(paths_conditions, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output)
        print(f"Wrote reaching conditions to {args.output}", file=sys.stderr)
    else:
        print(output)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Add script entry to `python/pyproject.toml`**

In `python/pyproject.toml`, add the line after the last `ftrace-*` entry in `[project.scripts]`:

```toml
ftrace-reaching-conditions2 = "reaching_conditions2:main"
```

The `[project.scripts]` section should now include:
```toml
xtrace-src-flat-paths = "xtrace_src_flat_paths:main"
jacoco-coverage = "jacoco_coverage:main"
ftrace-reaching-conditions2 = "reaching_conditions2:main"
```

- [ ] **Step 3: Verify the CLI is installed**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run ftrace-reaching-conditions2 --help
```

Expected output includes `--cfg`, `--ir`, `--output`.

- [ ] **Step 4: Run all unit tests to verify nothing broke**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest tests/test_reaching_conditions2.py -v 2>&1 | tail -10
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add python/reaching_conditions2.py python/pyproject.toml
git commit -m "feat(rc2): add CLI shell and pyproject.toml script entry"
```

---

## Task 6: E2E test

**Files:**
- Create: `test-fixtures/tests/test_reaching_conditions2.sh`

**Background:** The E2E test runs against pre-compiled test fixture classes. It uses `run_xtrace` to produce a CFG + IR sidecar, then pipes through `xtrace-intra-slice` and `ftrace-reaching-conditions2`. Two fixture methods are tested: `branchThenSink` (explicit conditions) and `fieldAccess` (implicit_null from virtual invoke on `repo`).

- [ ] **Step 1: Create the E2E test script**

Create `test-fixtures/tests/test_reaching_conditions2.sh`:

```bash
#!/usr/bin/env bash
# Test: ftrace-reaching-conditions2 produces per-path conditions from intra-slice + IR sidecar.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup

echo "ftrace-reaching-conditions2"

FIXTURE_CLASS="com.example.app.ReachingConditionsFixture"

BRANCH_START=$(jq -r '.methods[] | select(.method == "branchThenSink") | .lineStart' "$OUT/dump-fixture.json")
BRANCH_SINK=$(jq -r '.methods[] | select(.method == "branchThenSink") | .lineEnd' "$OUT/dump-fixture.json")
FIELD_START=$(jq -r '.methods[] | select(.method == "fieldAccess") | .lineStart' "$OUT/dump-fixture.json")
FIELD_SINK=$(jq -r '.methods[] | select(.method == "fieldAccess") | .lineEnd' "$OUT/dump-fixture.json")

# ── branchThenSink: diamond CFG with explicit conditions ─────────────────────

run_xtrace "$OUT/rc2-branch-trace.json" "$OUT/rc2-branch-sidecar.json" \
  --call-graph "$OUT/callgraph.json" \
  --from "$FIXTURE_CLASS" --from-method branchThenSink

$UV xtrace-intra-slice \
  --input "$OUT/rc2-branch-trace.json" \
  --class "$FIXTURE_CLASS" \
  --from-line "$BRANCH_START" \
  --to-line "$BRANCH_SINK" \
  --output "$OUT/rc2-branch-slice.json"

$UV ftrace-reaching-conditions2 \
  --cfg "$OUT/rc2-branch-slice.json" \
  --ir "$OUT/rc2-branch-sidecar.json" \
  --output "$OUT/rc2-branch-result.json"

assert_json_contains "$OUT/rc2-branch-result.json" \
  '. | type == "array"' \
  "branchThenSink: output is a JSON array"

assert_json_contains "$OUT/rc2-branch-result.json" \
  'length >= 1' \
  "branchThenSink: at least one path returned"

assert_json_contains "$OUT/rc2-branch-result.json" \
  '.[0] | has("path_index") and has("conditions")' \
  "branchThenSink: path entry has path_index and conditions"

assert_json_contains "$OUT/rc2-branch-result.json" \
  '[.[].conditions[] | select(.type == "explicit")] | length >= 1' \
  "branchThenSink: at least one explicit condition"

assert_json_contains "$OUT/rc2-branch-result.json" \
  '[.[].conditions[] | select(.type == "explicit") | .polarity] | (contains(["true"]) and contains(["false"]))' \
  "branchThenSink: explicit conditions include both true and false polarities"

assert_json_contains "$OUT/rc2-branch-result.json" \
  '[.[].conditions[] | select(.type == "explicit") | has("type") and has("jimple") and has("source") and has("sourceName") and has("polarity") and has("class") and has("line")] | all' \
  "branchThenSink: every explicit condition has all required fields"

# ── fieldAccess: virtual invoke produces implicit_null condition ──────────────

run_xtrace "$OUT/rc2-field-trace.json" "$OUT/rc2-field-sidecar.json" \
  --call-graph "$OUT/callgraph.json" \
  --from "$FIXTURE_CLASS" --from-method fieldAccess

$UV xtrace-intra-slice \
  --input "$OUT/rc2-field-trace.json" \
  --class "$FIXTURE_CLASS" \
  --from-line "$FIELD_START" \
  --to-line "$FIELD_SINK" \
  --output "$OUT/rc2-field-slice.json"

$UV ftrace-reaching-conditions2 \
  --cfg "$OUT/rc2-field-slice.json" \
  --ir "$OUT/rc2-field-sidecar.json" \
  --output "$OUT/rc2-field-result.json"

assert_json_contains "$OUT/rc2-field-result.json" \
  'length >= 1' \
  "fieldAccess: at least one path returned"

assert_json_contains "$OUT/rc2-field-result.json" \
  '[.[].conditions[] | select(.type == "implicit_null")] | length >= 1' \
  "fieldAccess: at least one implicit_null condition"

assert_json_contains "$OUT/rc2-field-result.json" \
  '[.[].conditions[] | select(.type == "implicit_null") | .polarity == "not_null"] | all' \
  "fieldAccess: all implicit_null conditions have not_null polarity"

assert_json_contains "$OUT/rc2-field-result.json" \
  '[.[].conditions[] | has("type") and has("jimple") and has("source") and has("sourceName") and has("polarity") and has("class") and has("line")] | all' \
  "fieldAccess: every condition has all required fields"

report
```

- [ ] **Step 2: Make the script executable**

```bash
chmod +x /home/dev/code/java-bytecode-tools/test-fixtures/tests/test_reaching_conditions2.sh
```

- [ ] **Step 3: Run the E2E test**

```bash
cd /home/dev/code/java-bytecode-tools
bash test-fixtures/tests/test_reaching_conditions2.sh
```

Expected: `Results: N/N passed. All tests passed.`

If tests fail, diagnose by looking at the intermediate output files in `test-fixtures/target/`. Common issues:
- `stmtId` fields absent → the fixture class was not compiled with the sidecar-enabled `xtrace`; rebuild with `mvn package -pl java/bytecode-cli`
- `sliceParams` missing in slice output → `xtrace-intra-slice` ran but returned no blocks; check `--from-line`/`--to-line` against actual bytecode line numbers in `dump-fixture.json`

- [ ] **Step 4: Commit**

```bash
git add test-fixtures/tests/test_reaching_conditions2.sh
git commit -m "feat(rc2): add E2E test for ftrace-reaching-conditions2"
```

---

## Self-Review

**Spec coverage:**

| Spec requirement | Task |
|-----------------|------|
| `--cfg`, `--ir`, `--output` CLI flags | Task 5 |
| `sliceParams.fromLine`/`toLine` read from CFG | Task 4 (`extract_conditions`) |
| `enumerate_block_paths` reuse | Task 4 |
| Edge-label index `{(from,to): label}` | Task 1 |
| `JIfStmt` → explicit condition with T/F polarity | Task 3 |
| `JAssignStmt` field read → implicit_null (base != this) | Task 3 |
| `JAssignStmt`/`JInvokeStmt` virtual invoke → implicit_null (base != this, not init) | Task 3 |
| `sourceName` resolved from `sourceNames` with fallback | Task 3 |
| Output: `[{path_index, conditions[]}]` | Task 4 |
| `test_explicit_condition_true_branch` | Task 3 |
| `test_explicit_condition_false_branch` | Task 3 |
| `test_implicit_null_field_read` | Task 3 |
| `test_implicit_null_virtual_invoke` | Task 3 |
| `test_implicit_null_skips_this` | Task 3 |
| `test_implicit_null_skips_init` | Task 3 |
| `test_sourcename_resolved` | Task 3 |
| `test_sourcename_fallback` | Task 3 |
| `test_does_not_mutate_input` | Tasks 1, 3, 4 |
| E2E: output is array, ≥1 path, explicit + implicit_null, all fields present | Task 6 |
| `ftrace-reaching-conditions2` script entry in `pyproject.toml` | Task 5 |

All spec requirements covered.

**Type consistency:** All functions use `dict` for IR entries (no `TypedDict` needed — the shape is validated by the E2E test). `conditions_for_stmt` returns `list[dict]`. `extract_conditions` returns `list[dict]` with keys `path_index` (int) and `conditions` (list). Consistent across all tasks.

**No placeholder scan:** All code blocks are complete and runnable.
