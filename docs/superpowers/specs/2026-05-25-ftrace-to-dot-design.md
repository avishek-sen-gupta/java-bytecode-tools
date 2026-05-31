# xtrace-to-dot Implementation Design

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Python CLI tool that reads raw `/ftrace` API JSON and renders it as a Graphviz DOT string (optionally SVG/PNG), with methods as subgraph clusters, blocks as nodes, control-flow edges within clusters, and cross-cluster call edges.

**Architecture:** Single new file `python/xtrace_to_dot.py`. Pure functions following the project's FP style. Reuses `short_class` from `xtrace_types`. Registered as `xtrace-to-dot` in `pyproject.toml`. No dependency on `xtrace_semantic.py`.

**Tech Stack:** Python 3.13+, graphviz `dot` CLI (subprocess), existing `xtrace_types.short_class`.

---

## Input Format

The tool reads the raw `/ftrace` API envelope:

```json
{
  "trace": {
    "class": "com.example.OrderService",
    "method": "processOrder",
    "methodSignature": "...",
    "lineStart": 18,
    "lineEnd": 30,
    "blocks": [
      {"id": "B0", "stmts": [{"line": 18, "text": "..."}], "branchCondition": "x > 0"}
    ],
    "edges": [{"fromBlock": "B0", "toBlock": "B1", "label": "T"}],
    "traps": [],
    "children": [
      {
        "class": "com.example.PaymentService",
        "method": "charge",
        "callSiteLine": 22,
        "ref": true
      }
    ]
  },
  "refIndex": {}
}
```

The tool reads `data["trace"]` from the envelope. `refIndex` is ignored — unexpanded ref children are rendered as leaf nodes.

---

## Rendering Model

### Concrete method nodes
Each method node that is not a `ref: true` leaf is rendered as a `subgraph cluster_N`:
- **Label:** `ShortClass.method [lineStart-lineEnd]`
- **Style:** `style="rounded,filled"; fillcolor="#f0f0f0"; color="#4a86c8"`
- **Blocks** inside the cluster: one DOT node per block
- **Control-flow edges** inside the cluster: `fromBlock → toBlock` with T/F labels

### Block nodes
Each block → one DOT node inside its method's cluster:
- **Label:** up to 5 stmt lines (as `line: text`), then `branchCondition` if present
- **Shape:** `box`, `style="filled,rounded"`, `fillcolor="white"`
- If the block has a `branchCondition`: `fillcolor="#cce5ff"` (blue tint), `shape="diamond"`

### Control-flow edges
- `label="T"`, `color="#28a745"` (green) for true branches
- `label="F"`, `color="#dc3545"` (red) for false branches
- No label for unconditional edges

### Ref leaf nodes
Children with `ref: true` (unexpanded callees) → a plain DOT node (not a cluster):
- **Label:** `ShortClass.method\n(ref)`
- **Style:** `shape=box, fillcolor="#e8e8e8", style="filled,rounded,dashed", color="#999999"`

### Call edges (cross-cluster)
Drawn at the top level (outside all subgraphs), with `compound=true`:
- **Source:** block node in the parent method whose lines include `callSiteLine`. Fall back to first block of the parent method if no match.
- **Target:** first block of the callee cluster (or the ref leaf node for `ref: true` children)
- **Style:** `color="#e05050", style=bold, penwidth=1.5`
- Use `ltail="cluster_N"` and `lhead="cluster_M"` for compound edges between clusters

### Recursion
`render_method` is called recursively on each non-ref child. The return value carries:
- `lines: list[str]` — DOT lines for this method and all descendants
- `cross_edges: list[str]` — call edge statements to emit at global scope
- `entry_block_id: str` — first block's DOT node ID (for incoming call edges)
- `next_counter: int` — counter threaded through to generate unique IDs

---

## Node ID Generation

All DOT node IDs are `b_{counter}_{block_id}` where `counter` is the method counter and `block_id` is the raw block ID (e.g. `B0`). This avoids collisions when the same block ID appears in multiple methods.

---

## CLI

```
xtrace-to-dot [--input FILE] [-o OUTPUT] [--svg | --png]
```

| Flag | Description |
|---|---|
| `--input FILE` | Input JSON file (default: stdin) |
| `-o / --output FILE` | Output file (default: stdout as DOT) |
| `--svg` | Render to SVG via `dot -Tsvg` |
| `--png` | Render to PNG via `dot -Tpng` |

`--svg` and `--png` are mutually exclusive. Output format is inferred from `--output` extension if neither flag is set and `-o` ends in `.svg` or `.png`.

---

## Module Structure

**`python/xtrace_to_dot.py`** — single file, all logic here.

Public functions (importable for tests):
- `short_label(node: dict) -> str` — `ShortClass.method`
- `block_label(block: dict) -> str` — formatted block label (stmts + branch condition)
- `find_block_for_line(blocks: list[dict], line: int) -> str` — block ID containing `line`, or `""` if none
- `render_method(node: dict, counter: int) -> tuple[list[str], list[str], str, int]` — `(lines, cross_edges, entry_block_id, next_counter)`
- `build_dot(root: dict) -> str` — full DOT string from trace root

Private helpers: `_sanitize_id`, `_node_id`, `_render_block`, `_render_cf_edges`, `_render_ref_leaf`

---

## Testing

Tests in `python/tests/test_xtrace_to_dot.py`. All tests use inline fixture dicts — no file I/O.

Key cases:
- `short_label` extracts last class component + method name
- `block_label` includes stmt lines and branch condition; truncates at 5 stmts
- `find_block_for_line` returns matching block ID; returns `""` when no match
- `render_method` single method: cluster in output, block nodes, CF edges present
- `render_method` with `ref: true` child: ref leaf node present, dashed style present, cross edge present
- `render_method` with concrete child: child cluster present, cross edge from call-site block
- `build_dot` output starts with `digraph`, contains `compound=true`, ends with `}`
- `build_dot` does not mutate its input
