# calltree — Forward and Backward Call Tree Traversal

Walks the call graph from a named entry point (forward) or toward a target method (backward) and emits a flat `{nodes, calls, metadata}` graph. Method nodes and caller→callee edges only — no CFG blocks.

**Invocation:** `uv --directory python run calltree [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--callgraph <file>`, `-g <file>` | yes | Call graph JSON from [`buildcg`](buildcg.md) |
| `--from-class <fqcn>` | no* | Entry class for forward or bidirectional traversal |
| `--from-method <name>` | no* | Entry method for forward or bidirectional traversal |
| `--to-class <fqcn>` | no* | Target class for backward or bidirectional traversal |
| `--to-method <name>` | no* | Target method for backward or bidirectional traversal |
| `--pattern <regex>` | no | Restrict traversal to methods matching this regex (repeatable; patterns are ORed) |
| `--max-depth <n>` | no | Cap backward BFS depth |
| `--max-chains <n>` | no | Cap number of returned chains (default: 50) |
| `--output <file>`, `-o <file>` | no | Write to file instead of stdout |

\* At least one of `--from-*` or `--to-*` is required.

## Traversal Modes

| Flags | Mode |
|-------|------|
| `--from-class` + `--from-method` | **Forward** — all transitively reachable methods |
| `--to-class` + `--to-method` | **Backward** — all call chains reaching the target |
| Both `--from-*` and `--to-*` | **Bidirectional** — chains from entry to target |

## Input

`buildcg` call graph JSON.

## Output Schema — flat `{nodes, calls, metadata}` graph

`nodes` is a DICT keyed by method signature, not an array. Each edge in `calls` carries
`edge_info` (always present, possibly empty) plus an optional `callSiteLine`.

```json
{
  "nodes": {
    "<com.example.app.OrderService: java.lang.String processOrder(int)>": {
      "node_type": "java_method",
      "class": "com.example.app.OrderService",
      "method": "processOrder",
      "methodSignature": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "lineStart": 17,
      "lineEnd": 23
    }
  },
  "calls": [
    {
      "from": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "to": "<com.example.app.JdbcOrderRepository: java.lang.String findById(int)>",
      "edge_info": {}
    },
    {
      "from": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "to": "<com.example.app.OrderService: java.lang.String transform(java.lang.String)>",
      "edge_info": {},
      "callSiteLine": 21
    },
    {
      "from": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "to": "<com.example.app.JdbcOrderRepository: java.lang.String findById(int)>",
      "filtered": true,
      "edge_info": {}
    }
  ],
  "metadata": {
    "tool": "calltree",
    "entryClass": "com.example.app.OrderService",
    "entryMethod": "processOrder",
    "root": "<com.example.app.OrderService: java.lang.String processOrder(int)>"
  }
}
```

- `nodes[sig]` — one entry per method reached, keyed by its method signature; `node_type` is
  always `"java_method"`
- `calls[].edge_info` — edge-level metadata object, always present (empty `{}` unless populated
  by a later pass such as `ddg-inter-cfg`)
- `calls[].filtered: true` — top-level flag on the edge; callee was out of scope (not matching
  `--pattern`) and was not expanded further
- `calls[].cycle: true` — top-level flag on the edge; recursive call, not expanded further
- `calls[].callSiteLine` — source line of the call site, when known

## Examples

```bash
# Forward call tree
uv --directory python run calltree \
  --callgraph callgraph.json \
  --from-class com.example.app.OrderService \
  --from-method processOrder \
  --pattern 'com\.example' \
  > calltree.json

# Backward trace (all callers reaching a target)
uv --directory python run calltree \
  --callgraph callgraph.json \
  --to-class com.example.app.JdbcOrderRepository \
  --to-method findById \
  > backward.json

# Bidirectional (from entry to target)
uv --directory python run calltree \
  --callgraph callgraph.json \
  --from-class com.example.app.OrderController \
  --from-method handleGet \
  --to-class com.example.app.JdbcOrderRepository \
  --to-method findById

# Pipe to ASCII print
uv --directory python run calltree \
  --callgraph callgraph.json \
  --from-class com.example.app.OrderService \
  --from-method processOrder \
  --pattern 'com\.example' \
  | uv --directory python run calltree-print

# Pipe to SVG
uv --directory python run calltree \
  --callgraph callgraph.json \
  --from-class com.example.app.OrderService \
  --from-method processOrder \
  --pattern 'com\.example' \
  | uv --directory python run calltree-to-dot --svg -o calltree.svg
```

## Notes

- Output feeds: [`calltree-print`](calltree-print.md), [`calltree-to-dot`](calltree-to-dot.md), [`frames-print`](frames-print.md), [`ddg-inter-cfg`](ddg-inter-cfg.md), [`ast-emit`](ast-emit.md)
- Do not pipe `calltree` output through `xtrace-semantic` — that pipeline is for CFG-level (`cfg-root`) output
