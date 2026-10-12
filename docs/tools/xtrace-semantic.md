# xtrace-semantic — Turn a sliced CFG into a readable graph

Want a CFG you can actually look at? `xtrace-semantic` merges statements per source line, marks
branches and exception regions, and nests callees under their call sites — the input for
[`xtrace-semantic-to-dot`](xtrace-semantic-to-dot.md).

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. test-fixtures/classes cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder --cfg-output forward.json
uv run --project python xtrace-slice --expand-refs --input forward.json \
  --to com.example.app.JdbcOrderRepository \
  | uv run --project python xtrace-semantic --output semantic.json
jq '[.. | .nodes? // empty | length] | add' semantic.json
```

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | `xtrace-slice` envelope (usually with refs expanded). Reads stdin if omitted. |
| `--output <file>` | Write the graph here instead of stdout. |

## Output

A recursive tree with one object per method:

- `nodes[]` — one per merged source line: `id` (`n0`, `n1`, … unique across the whole tree),
  `lines` (a list), `kind` (`plain`, `branch`, `cycle`, `ref`, `extern`), `label` (a list).
- `edges[]` — `from`, `to`; `branch` `T`/`F` on branch edges; `kind` `drilldown` from a call site
  to a callee's `entryNodeId`, or `trap` into a handler.
- `clusters[]` — try/catch regions (not per-method groups); `exceptionEdges[]` — try → handler.
- `children[]` — callees, recursively; leaves carry `ref`, `filtered` or `cycle` instead of a body.

## Related tools

- [`xtrace-slice`](xtrace-slice.md) — produces the input.
- [`xtrace-semantic-to-dot`](xtrace-semantic-to-dot.md) — render it;
  [`xtrace-validate`](xtrace-validate.md) — check it;
  [`xtrace-source-enrich`](xtrace-source-enrich.md) — add source text.
- Recipe: [control flow](../recipes.md#show-me-the-control-flow-from-x-to-y).

## Details

### Output schema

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

- Empty blocks become placeholder nodes labelled `Rn`. `stmtId` is present when a node maps to
  one bytecode statement. Nodes carry `className` but no method field; the enclosing object
  supplies it.
- A cluster is a `SemanticCluster`: `trapType` (short exception name), `role` (`try` or
  `handler`), `nodeIds`, and `entryNodeId` on handlers. An exception edge has `from`, `to`,
  `trapType`, and `fromCluster`/`toCluster` indices.
- Leaf children: `ref: true` — a project method left out to avoid a call cycle;
  `filtered: true` — outside the slice (library, or unreachable from `refIndex`);
  `cycle: true` — a recursive call back to an ancestor.

### Node kinds

Defined as `NodeKind` in `xtrace_types.py` and shared by the renderer and validator:

| Kind | Meaning |
|---|---|
| `plain` | An ordinary statement. |
| `branch` | A condition with exactly one `T` and one `F` outgoing edge. |
| `cycle` | A `cycle: true` leaf. |
| `ref` | A `ref: true` leaf. |
| `extern` | A `filtered: true` leaf. |
