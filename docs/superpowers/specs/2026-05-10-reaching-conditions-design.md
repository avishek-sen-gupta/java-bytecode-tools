# Reaching Conditions Analysis — Design

## Overview

Extract the conditions required to reach a specific sink line within a method. For each
distinct path from the method entry to the sink, emit:

- **Explicit branch conditions** — `JIfStmt` predicates with polarity (true/false branch taken)
- **Implicit null conditions** — variables/fields that are dereferenced on the path and must
  therefore be non-null, including chained field access

This is a two-part change:

1. Fix `IntraproceduralSlicer` to enumerate parallel paths instead of merging them
2. New `reaching-conditions` CLI command — forward DFS on the CFG with a known sink

---

## Part 1 — Fix `IntraproceduralSlicer` path enumeration

### Problem

`IntraproceduralSlicer.backtrack()` currently does BFS and accumulates all statements from
all paths into a single merged `List<Stmt>`. This loses path identity — two paths with
opposite branch polarities are indistinguishable in the output.

### Change

Convert `backtrack()` from BFS (merged accumulation) to DFS (path tracking):

- Maintain current path as a stack of `Stmt`
- When a node has no more predecessors (reached method entry), emit the current stack as a
  complete `List<Stmt>` (reversed to entry→sink order)
- Return type: `List<List<Stmt>>` — one inner list per distinct path

### Impact on `ftrace-intra-slice` output

Before:
```json
{ "statements": [ ... ] }
```

After:
```json
{
  "paths": [
    { "statements": [ ... ] },
    { "statements": [ ... ] }
  ]
}
```

---

## Part 2 — `reaching-conditions` command

### Inputs

```
reaching-conditions --class com.example.Foo --method bar --to 42
```

- `--class` — fully qualified class name
- `--method` — method name
- `--to` — sink line number (1-based source line)

The tool verifies that the sink line exists in the CFG; if not, it exits with a clear error.

### Algorithm

Forward DFS from the method's first CFG statement to the target sink statement.

At each node on the current path:

**Explicit conditions** — if the node is a `JIfStmt`:
- Record the condition expression (`getCondition().toString()`)
- Record polarity: `true` if the DFS continues via the true-branch successor, `false` otherwise
- Translate the Jimple variable names to source-level names (best-effort via debug info)

**Implicit null conditions** — for every `JInstanceFieldRef` (field dereference) on the node:
- Walk the receiver chain: `a.b.c` → add `a != null`, then `a.b != null`
- Each implicit condition uses `polarity: not_null`
- Translate base names to source-level names

**Cycle guard** — track visited statements per path to avoid infinite loops in looping CFGs.

When DFS reaches the sink, emit the current path's accumulated conditions.

### Output schema

```json
[
  {
    "path_index": 0,
    "conditions": [
      {
        "type": "explicit",
        "jimple": "$stack3 > 0",
        "source": "x > 0",
        "polarity": "true"
      },
      {
        "type": "implicit_null",
        "jimple": "r0.<com.example.Foo: com.example.Bar b>",
        "source": "this.b",
        "polarity": "not_null"
      },
      {
        "type": "implicit_null",
        "jimple": "$stack2.<com.example.Bar: int c>",
        "source": "this.b.c",
        "polarity": "not_null"
      }
    ]
  },
  {
    "path_index": 1,
    "conditions": [
      {
        "type": "explicit",
        "jimple": "$stack3 > 0",
        "source": "x > 0",
        "polarity": "false"
      }
    ]
  }
]
```

### Source name translation

Use SootUp debug information (local variable tables) to map Jimple names (`r0`, `$stack3`)
to source-level names. Where debug info is absent, fall back to the Jimple name in both
fields.

---

## Module placement

| Component | Module |
|---|---|
| `IntraproceduralSlicer` (fix) | `bytecode-analysis` |
| `ReachingConditionsExtractor` (new) | `bytecode-analysis` |
| `ReachingConditionsCommand` (new CLI) | `bytecode-cli` |
| `reaching-conditions` script entry | `scripts/` |

---

## Inter-procedural extension (future)

Once intra-procedural is stable, the inter-procedural variant collects conditions across the
full call chain to the sink. Each frame on the call stack contributes its own conditions;
the result is a per-call-path conjunction of all per-frame condition lists.

---

## Testing

- Unit tests for `ReachingConditionsExtractor` on a fixture class with known branch structure
- Test: single path (no branches) → empty conditions list
- Test: diamond CFG (two paths) → two condition objects with opposite polarities
- Test: field dereference on path → implicit null condition emitted
- Test: chained field access `a.b.c` → two implicit null conditions (`a`, `a.b`)
- Test: loop in CFG → cycle guard prevents infinite DFS
- E2E test: `reaching-conditions --class` on fixture → compare JSON output against fixture
