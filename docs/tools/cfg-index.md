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
    "<com.example.app.OrderService: void processOrder()>": {
      "class": "com.example.app.OrderService",
      "method": "processOrder",
      "lineStart": 12,
      "lineEnd": 30,
      "blocks": [
        {
          "id": "<sig>#s1",
          "stmts": [
            { "id": "<sig>#s1", "line": 12, "text": "...", "kind": "..." }
          ]
        }
      ],
      "edges": [
        { "from": "<sig>#s1", "to": "<sig>#s3", "label": "T" }
      ],
      "traps": [
        { "exception": "java.lang.Exception", "handler": "<sig>#s7" }
      ],
      "children": [
        { "class": "com.example.app.Repo", "method": "findById", "ref": true },
        { "class": "java.util.List", "method": "add", "filtered": true }
      ]
    }
  }
}
```

- `refIndex` — map from method signature to full `MethodCFG`. No `trace` key.
- Each `MethodCFG` has `blocks`, `edges`, `traps`, and `children`
- `children` with `ref: true` — project methods; their bodies are in `refIndex`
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
