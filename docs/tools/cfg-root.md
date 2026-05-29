# cfg-root — Root a CFG Index at an Entry Point

Picks a root method from a [`cfg-index`](cfg-index.md) flat dump, performs reachability analysis (DFS following `ref: true` children), and produces the standard `{ trace, refIndex }` envelope consumed by [`xtrace-slice`](xtrace-slice.md).

**Invocation:** `uv --directory python run cfg-root [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | yes | `cfg-index` JSON |
| `--from <fqcn>` | yes | Fully-qualified class name of the entry method |
| `--from-method <name>` | no* | Method name (mutually exclusive with `--from-line`) |
| `--from-line <n>` | no* | Source line number (use when method name is overloaded; obtain from [`dump`](dump.md)) |
| `--output <file>` | no | Write envelope JSON to file (writes stdout if omitted) |

\* Exactly one of `--from-method` or `--from-line` is required.

## Input

`cfg-index` JSON — produced by [`cfg-index`](cfg-index.md).

## Output Schema

```json
{
  "trace": {
    "class": "com.example.app.OrderService",
    "method": "processOrder",
    "lineStart": 12,
    "lineEnd": 30,
    "blocks": [...],
    "edges": [...],
    "traps": [...],
    "children": [
      { "class": "com.example.app.JdbcOrderRepository", "method": "findById", "ref": true },
      { "class": "java.util.List", "method": "add", "filtered": true }
    ]
  },
  "refIndex": {
    "<com.example.app.JdbcOrderRepository: Order findById(int)>": { ... }
  }
}
```

- `trace` — the root method's full `MethodCFG`
- `refIndex` — all transitively reachable project methods (those reachable via `ref: true` DFS from root)
- `children` with `ref: true` — project callees; their bodies live in `refIndex`
- `children` with `filtered: true` — out-of-scope callees

## Examples

```bash
# By method name
uv --directory python run cfg-root \
  --input cfg-index.json \
  --from com.example.app.OrderService \
  --from-method processOrder \
  --output forward.json

# By source line (use dump to find it; required when the name is overloaded)
uv --directory python run cfg-root \
  --input cfg-index.json \
  --from com.example.app.OrderService \
  --from-line 17 \
  --output forward.json

# Inspect
jq '.trace | {class, method, lineStart, lineEnd}' forward.json
jq '.refIndex | keys | length' forward.json
```

## Notes

- Required by: [`xtrace-slice`](xtrace-slice.md)
- `ref` leaves in the raw output have `lineStart: null` — pass `--expand-refs` to `xtrace-slice` before using `--to-line` matching
