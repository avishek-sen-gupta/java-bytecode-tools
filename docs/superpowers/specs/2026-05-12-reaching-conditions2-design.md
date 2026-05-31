# reaching-conditions2 Design Spec

**Date:** 2026-05-12
**Status:** Approved

## Context

`reaching-conditions` (Java) extracts per-path conditions by operating on SootUp bytecode directly. It requires a live Java class path and cannot be used on pre-computed artifacts. `reaching-conditions2` is a pure artifact-to-artifact Python tool: it takes the output of `xtrace-intra-slice` plus the IR AST sidecar and produces the same per-path condition output without any bytecode access.

This enables the reaching-conditions analysis to be run offline, composed with other Python pipeline tools, and applied to any pre-computed slice artifact.

---

## Inputs

| Argument | Description |
|----------|-------------|
| `--cfg <path>` | Output of `xtrace-intra-slice` — contains `sliceParams`, `trace.blocks`, `trace.edges` |
| `--ir <path>` | IR AST sidecar — keyed by `<methodSig>#sN`, each entry has `stmtKind`, `jimple`, `ast`, `line`, `sourceNames` |
| `--output <path>` | Output JSON file (default: stdout) |

`sliceParams.fromLine` and `sliceParams.toLine` are read directly from the CFG artifact — no extra CLI flags needed.

---

## Output

A JSON array, one entry per distinct CFG path from source to sink:

```json
[
  {
    "path_index": 0,
    "conditions": [
      {
        "type": "implicit_null",
        "jimple": "this.<com.example.app.MyAction: com.example.app.MyData data>",
        "source": "this",
        "sourceName": "this",
        "polarity": "not_null",
        "class": "com.example.app.MyAction",
        "line": 100
      },
      {
        "type": "explicit",
        "jimple": "accountOrder != 0",
        "source": "accountOrder",
        "sourceName": "accountOrder",
        "polarity": "true",
        "class": "com.example.app.MyAction",
        "line": 120
      }
    ]
  }
]
```

The shape is the same as `reaching-conditions` output. `sourceName` is the source-level variable name from `sourceNames` in the IR entry; falls back to the Jimple name when no debug info is available.

---

## Algorithm

### Step 1: Path enumeration

Reuse `enumerate_block_paths(blocks, edges, from_line, to_line)` from `xtrace_src_flat_paths_core.py`. Returns a list of paths, each a list of block IDs.

### Step 2: Condition extraction per path

For each path (list of block IDs), walk blocks in order. For each block, walk `stmts` in order. For each `stmtId`:

1. Look up the IR entry in the sidecar. If not found, skip.
2. Determine `next_block_id` — the next block ID in the path (None for the last block).

Apply the following rules:

#### Explicit condition — `JIfStmt`

- Condition: `stmtKind == "JIfStmt"` and `next_block_id` is not None
- Polarity: look up the edge `(current_block_id → next_block_id)` in the edge-label index. Label `"T"` → polarity `"true"`, label `"F"` → polarity `"false"`.
- `jimple`: the `ast.condition` rendered as `"<op1> <symbol> <op2>"`
- `source`: `ast.condition.op1.name` (the left operand, typically a local or stack var)
- `sourceName`: `sourceNames.get(source, source)`

#### Implicit null — instance field read

- Condition: `stmtKind == "JAssignStmt"` and `ast.rightOp` has both `base` and `fieldSignature`, and `base.name != "this"`
- `jimple`: the full `ast.rightOp` rendered (field access expression)
- `source`: `ast.rightOp.base.name`
- `sourceName`: `sourceNames.get(source, source)`
- `polarity`: `"not_null"`

#### Implicit null — virtual/interface method call

- Condition: `stmtKind in ("JAssignStmt", "JInvokeStmt")` and `ast.invokeExpr` is non-null, `invokeExpr.base` exists, `base.name != "this"`, and `invokeExpr.methodSignature.name != "<init>"` (excludes constructor calls on freshly allocated objects)
- `jimple`: `ast.invokeExpr.methodSignature` rendered as `base.<method>()`
- `source`: `invokeExpr.base.name`
- `sourceName`: `sourceNames.get(source, source)`
- `polarity`: `"not_null"`

### Step 3: Emit

Output `[{path_index, conditions}]` for all paths. No deduplication within or across paths.

---

## Infrastructure Reuse

| Existing component | How it is reused |
|-------------------|-----------------|
| `xtrace_src_flat_paths_core.enumerate_block_paths` | DFS path enumeration over CFG blocks — used as-is |
| `xtrace_types.RawBlock`, `RawBlockEdge` | Type annotations for CFG structures |

No changes to existing files.

---

## Edge-Label Index

Built at startup from `trace.edges`:

```python
{(fromBlock, toBlock): label}  # label is "T", "F", or "" (unlabeled)
```

Branch edges in the intra-slice output carry `label: "T"` or `label: "F"`. Unlabeled edges are unconditional — they do not affect branch polarity.

---

## Files

| File | Action |
|------|--------|
| `python/reaching_conditions2.py` | New — pure functional core + imperative CLI shell |
| `python/tests/test_reaching_conditions2.py` | New — unit tests (TDD, written first) |
| `test-fixtures/tests/test_reaching_conditions2.sh` | New — E2E test using `test-fixtures/target/` |
| `python/pyproject.toml` | Modify — add `ftrace-reaching-conditions2 = "reaching_conditions2:main"` script entry |

---

## CLI

```
ftrace-reaching-conditions2 --cfg <intra-slice.json> --ir <sidecar.json> [--output <out.json>]
```

Reads `sliceParams.fromLine` / `sliceParams.toLine` from the CFG file. Exits with error if the slice has no blocks or no paths.

---

## Testing

### Unit tests (`test_reaching_conditions2.py`)

- `test_explicit_condition_true_branch` — JIfStmt on T edge emits `polarity: "true"`
- `test_explicit_condition_false_branch` — JIfStmt on F edge emits `polarity: "false"`
- `test_implicit_null_field_read` — JAssignStmt with field read emits `implicit_null`
- `test_implicit_null_virtual_invoke` — JInvokeStmt/JAssignStmt with virtual invoke emits `implicit_null`
- `test_implicit_null_skips_this` — base == "this" is not emitted
- `test_implicit_null_skips_init` — `<init>` invoke is not emitted
- `test_sourcename_resolved` — `sourceName` uses `sourceNames` map when present
- `test_sourcename_fallback` — `sourceName` falls back to Jimple name for stack vars
- `test_does_not_mutate_input` — pure function leaves input dicts unchanged

### E2E test (`test_reaching_conditions2.sh`)

Runs `ftrace-reaching-conditions2` on `test-fixtures/target/` artifacts:
- Asserts output is a JSON array
- Asserts at least one path is returned
- Asserts at least one `explicit` condition exists across paths
- Asserts at least one `implicit_null` condition exists across paths
- Asserts every condition has `type`, `jimple`, `source`, `sourceName`, `polarity`, `class`, `line`
