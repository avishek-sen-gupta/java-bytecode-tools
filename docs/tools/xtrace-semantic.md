# xtrace-semantic — Build Semantic CFG Graph

Merges duplicate source-line statements, assigns exception clusters, and emits a graph-friendly representation of the sliced CFG with method clusters, per-line nodes, diamond branch nodes, T/F edges, and red cross-cluster edges linking call sites to callee entries.

**Invocation:** `uv --directory python run xtrace-semantic [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | Sliced CFG envelope JSON (reads stdin if omitted) |
| `--output <file>` | no | Write semantic graph JSON to file (writes stdout if omitted) |

## Input

`xtrace-slice` output — `{ trace, refIndex }` envelope (typically with refs expanded).

## Output Schema

The output is a recursive `MethodSemanticCFG` tree — one object per method in the expanded
call tree, with non-leaf callees nested under `children`. Node IDs (`n0`, `n1`, ...) are
globally unique across the *entire* tree, not just within one method, so drilldown edges from
a caller's call-site node to a callee's `entryNodeId` can cross method boundaries.

```json
{
  "class": "com.example.app.OrderService",
  "method": "processOrder",
  "methodSignature": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
  "lineStart": 17,
  "lineEnd": 23,
  "entryNodeId": "n0",
  "nodes": [
    {
      "id": "n1",
      "lines": [18],
      "kind": "branch",
      "label": ["L18"],
      "className": "com.example.app.OrderService",
      "stmtId": "<com.example.app.OrderService: java.lang.String processOrder(int)>#s4"
    }
  ],
  "edges": [
    { "from": "n1", "to": "n5", "branch": "T" },
    { "from": "n1", "to": "n2", "branch": "F" },
    { "from": "n1", "to": "n6", "kind": "drilldown" }
  ],
  "clusters": [],
  "exceptionEdges": [],
  "children": [
    {
      "class": "com.example.app.OrderRepository",
      "method": "findById",
      "methodSignature": "<com.example.app.OrderRepository: java.lang.String findById(int)>",
      "callSiteLine": 17,
      "filtered": true
    },
    {
      "class": "com.example.app.OrderService",
      "method": "transform",
      "methodSignature": "<com.example.app.OrderService: java.lang.String transform(java.lang.String)>",
      "callSiteLine": 21,
      "lineStart": 33,
      "lineEnd": 33,
      "entryNodeId": "n9",
      "nodes": [ "..." ],
      "edges": [ "..." ],
      "clusters": [],
      "exceptionEdges": [],
      "children": [ "..." ]
    }
  ]
}
```

- `nodes[]` — one per merged source line in this method's blocks (plus placeholder nodes for
  empty blocks, labeled `Rn`). Fields:
  - `id` — globally unique node ID (`n0`, `n1`, ...)
  - `lines` — a **list** of source line numbers merged into this node (usually one element)
  - `kind` — one of `plain`, `branch`, `cycle`, `ref`, `extern` (see below; there is no `call`
    or `assign` kind)
  - `label` — a **list** of display strings (e.g. `["L18"]`), not a single string
  - `className` — fully-qualified class name (there is no separate `method` or `stmt` field on
    a node — the enclosing `MethodSemanticCFG`'s `class`/`method` supply that context)
  - `stmtId` — optional, present when the node maps to a specific bytecode statement
- `edges[]` — `from`/`to` node IDs, optional `branch` (`"T"`/`"F"`), optional `kind`
  (`"drilldown"` for a call-site node → callee `entryNodeId` edge, `"trap"` for a
  block-to-handler control edge; absent for ordinary intra-method flow)
- `clusters[]` — exception try/catch regions, **not** per-method groupings. Each is a
  `SemanticCluster`: `trapType` (exception class, short name), `role` (`"try"` or `"handler"`),
  `nodeIds`, and an optional `entryNodeId` (present on `"handler"` clusters). A method with no
  `try`/`catch` has an empty `clusters` list.
- `exceptionEdges[]` — one per trap, from the first try-block node to the handler's entry node:
  `from`, `to`, `trapType`, `fromCluster`/`toCluster` (indices into `clusters[]`)
- `entryNodeId` — the method's first node ID; absent/empty on leaf children
- `children[]` — recursive `MethodSemanticCFG` for callees. **Leaf** children (no CFG to
  descend into) carry only identity fields plus one of:
  - `ref: true` — a project method excluded because it would form a call cycle
  - `filtered: true` — a callee outside the sliced scope (e.g. `java.lang.String.toUpperCase`,
    or another project method not reachable from `refIndex`)
  - `cycle: true` — a recursive call back to an ancestor in this same expansion

### Node kinds (`NodeKind`)

Defined in `xtrace_types.py`; used by both `xtrace-semantic-to-dot` (rendering) and
`xtrace-validate`:

| Kind | Meaning |
|------|---------|
| `plain` | Ordinary statement node |
| `branch` | Conditional node with exactly one `T` and one `F` outgoing edge |
| `cycle` | Leaf rendering for a `cycle: true` child |
| `ref` | Leaf rendering for a `ref: true` child |
| `extern` | Leaf rendering for a `filtered: true` child |

See [`xtrace-semantic-to-dot`](xtrace-semantic-to-dot.md) for the actual rendered colors —
there is no `call`/`assign` distinction and no green/beige styling.

## Examples

```bash
uv --directory python run xtrace-semantic --input slice.json --output semantic.json

# Piped
uv --directory python run xtrace-slice --expand-refs --input forward.json \
  | uv --directory python run xtrace-semantic \
  > semantic.json

# Inspect top-level keys
jq 'keys' semantic.json

# Inspect this method's own nodes/edges/clusters (excluding children)
jq '{nodes, edges, clusters, exceptionEdges}' semantic.json

# Count nodes across the whole recursive tree
jq '[.. | .nodes? // empty | length] | add' semantic.json
```

## Notes

- Required by: [`xtrace-semantic-to-dot`](xtrace-semantic-to-dot.md), [`xtrace-validate`](xtrace-validate.md), [`xtrace-source-enrich`](xtrace-source-enrich.md)
