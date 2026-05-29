# calltree — Forward and Backward Call Tree Traversal

Walks the call graph from a named entry point (forward) or toward a target method (backward) and emits a flat `{nodes, calls, metadata}` graph. Method nodes and caller→callee edges only — no CFG blocks.

**Invocation:** `uv --directory python run calltree [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--callgraph <file>` | yes | Call graph JSON from [`buildcg`](buildcg.md) |
| `--from-class <fqcn>` | no* | Entry class for forward or bidirectional traversal |
| `--from-method <name>` | no* | Entry method for forward or bidirectional traversal |
| `--to-class <fqcn>` | no* | Target class for backward or bidirectional traversal |
| `--to-method <name>` | no* | Target method for backward or bidirectional traversal |
| `--pattern <regex>` | no | Restrict traversal to methods matching this regex |
| `--max-depth <n>` | no | Cap backward BFS depth |
| `--max-chains <n>` | no | Cap number of returned chains (default: 50) |
| `--input <file>` | no | Read from file instead of callgraph option |
| `--output <file>` | no | Write to file instead of stdout |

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

```json
{
  "metadata": { "root": "<com.example.app.OrderService: void processOrder()>" },
  "nodes": [
    {
      "id": "<com.example.app.OrderService: void processOrder()>",
      "className": "OrderService",
      "methodName": "processOrder",
      "filtered": false,
      "cycle": false
    }
  ],
  "calls": [
    {
      "from": "<com.example.app.OrderService: void processOrder()>",
      "to":   "<com.example.app.JdbcOrderRepository: Order findById(int)>",
      "filtered": false,
      "cycle": false
    }
  ]
}
```

- `filtered: true` — callee was out of scope (not matching `--pattern`)
- `cycle: true` — recursive call, not expanded further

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
- Do not pipe `calltree` output through `ftrace-semantic` — that pipeline is for CFG-level (`cfg-root`) output
