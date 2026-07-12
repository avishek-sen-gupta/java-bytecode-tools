# cfg-index — Whole-Program CFG Dump

Extracts a `MethodCFG` for every project method without requiring an entry point. All methods are included; callees within the project are marked as `ref` leaves, callees outside (library calls, filtered-out classes) as `filtered` leaves. The output feeds [`cfg-root`](cfg-root.md).

**Invocation:** `scripts/bytecode.sh [--prefix <pkg>]... <classpath> cfg-index [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--call-graph <file>` | no | Call graph JSON from [`buildcg`](buildcg.md). When omitted, callees are computed on-demand from bytecode (includes library calls, producing `filtered` leaves for them) |
| `--cfg-output <file>` | yes | Write the cfg-index JSON to this file |

## Input

- Compiled `.class` files on the classpath
- `buildcg` output (call graph JSON)

## Output Schema

```json
{
  "refIndex": {
    "<com.example.app.OrderService: java.lang.String processOrder(int)>": {
      "class": "com.example.app.OrderService",
      "method": "processOrder",
      "methodSignature": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "lineStart": 17,
      "lineEnd": 23,
      "sourceLineCount": 7,
      "sourceTrace": [
        { "line": 21, "calls": ["com.example.app.OrderService.transform"] },
        { "line": 18, "branch": "order != null" },
        { "line": 17 }
      ],
      "blocks": [
        {
          "id": "<sig>#s0",
          "kind": "cfg_block",
          "stmts": [
            { "stmtId": "<sig>#s0", "line": 17 }
          ]
        }
      ],
      "edges": [
        { "fromBlock": "<sig>#s0", "toBlock": "<sig>#s9", "label": "T" },
        { "fromBlock": "<sig>#s0", "toBlock": "R0", "kind": "drilldown" }
      ],
      "traps": [
        {
          "handler": "<sig>#s20",
          "type": "java.lang.RuntimeException",
          "coveredBlocks": ["<sig>#s2", "<sig>#s3"],
          "handlerBlocks": ["<sig>#s20"]
        }
      ],
      "children": [
        {
          "class": "com.example.app.JdbcOrderRepository",
          "method": "findById",
          "methodSignature": "<com.example.app.JdbcOrderRepository: java.lang.String findById(int)>",
          "callSiteLine": 17,
          "ref": true
        },
        { "class": "java.util.List", "method": "add", "filtered": true }
      ]
    }
  }
}
```

- `refIndex` — map from method signature to full `MethodCFG`. No `trace` key.
- Each `MethodCFG` has `class`, `method`, `methodSignature`, `lineStart`, `lineEnd`, `sourceLineCount`, `sourceTrace`, `blocks`, `edges`, `traps`, and `children`
- `sourceLineCount` — number of distinct source lines covered by the method
- `sourceTrace` — per-source-line summary; each entry has `line` and, when applicable, `calls` (callee names on that line) or `branch` (condition text)
- `blocks[].stmts[]` — each stmt has `stmtId` and `line`
- `edges[]` — `fromBlock`/`toBlock`, plus either `label` (branch edge, e.g. `T`/`F`) or `kind: "drilldown"` (edge into a call's own CFG)
- `traps[]` — `handler` (handler block id), `type` (exception type), `coveredBlocks`, `handlerBlocks`
- `children` with `ref: true` — project methods; their bodies are in `refIndex`. Include `methodSignature` and `callSiteLine` (the source line of the call)
- `children` with `filtered: true` — out-of-scope callees (library methods, outside prefix)

## Examples

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes \
  cfg-index --call-graph callgraph.json --cfg-output cfg-index.json

# Inspect keys
jq '.refIndex | keys[:5]' cfg-index.json

# Count methods indexed
jq '.refIndex | length' cfg-index.json
```

## Notes

- Required by: [`cfg-root`](cfg-root.md)
- Takes `buildcg` output — rebuild whenever the call graph changes
