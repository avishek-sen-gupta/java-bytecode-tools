# cfg-root — Root a CFG Index at an Entry Point

Picks a root method from a [`cfg-index`](cfg-index.md) flat dump, performs reachability analysis (DFS following `ref: true` children), and produces the standard `{ trace, refIndex }` envelope consumed by [`xtrace-slice`](xtrace-slice.md).

**Invocation:** `uv --directory python run cfg-root [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no** | `cfg-index` JSON (mutually exclusive with `--db`; reads stdin if neither is given) |
| `--db <path>` | no** | DuckDB program model index built by [`build-index-db`](build-index-db.md) (mutually exclusive with `--input`) |
| `--from <fqcn>` | yes | Fully-qualified class name of the entry method |
| `--from-method <name>` | no* | Method name (mutually exclusive with `--from-line`) |
| `--from-line <n>` | no* | Source line number (use when method name is overloaded; obtain from [`dump`](dump.md)) |
| `--output <file>` | no | Write envelope JSON to file (writes stdout if omitted) |

\* Exactly one of `--from-method` or `--from-line` is required.

\** `--input` and `--db` are mutually exclusive. If neither is given, `cfg-index` JSON is read from stdin.

## Input

One of two sources, selected by which option is passed:

- `--input` — `cfg-index` JSON produced by [`cfg-index`](cfg-index.md)
- `--db` — a DuckDB database built by [`build-index-db`](build-index-db.md) from `build-index` TSV output; `cfg-root` reconstructs the equivalent `refIndex` from the `statement`, `cfg_block_edge`, `cfg_trap`, `cfg_trap_covers`, `method`, and `invocation` tables

## Output Schema

```json
{
  "trace": {
    "class": "com.example.app.OrderService",
    "method": "processOrder",
    "methodSignature": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
    "lineStart": 17,
    "lineEnd": 23,
    "sourceLineCount": 7,
    "fromClass": "com.example.app.OrderService",
    "fromLine": 0,
    "sourceTrace": [
      { "line": 17, "calls": ["com.example.app.OrderRepository.findById"] },
      { "line": 19 }
    ],
    "blocks": [...],
    "edges": [...],
    "traps": [...],
    "children": [
      {
        "class": "com.example.app.OrderService",
        "method": "transform",
        "methodSignature": "<com.example.app.OrderService: java.lang.String transform(java.lang.String)>",
        "callSiteLine": 21,
        "ref": true
      },
      {
        "class": "com.example.app.OrderRepository",
        "method": "findById",
        "methodSignature": "<com.example.app.OrderRepository: java.lang.String findById(int)>",
        "callSiteLine": 17,
        "filtered": true
      }
    ]
  },
  "refIndex": {
    "<com.example.app.OrderService: java.lang.String transform(java.lang.String)>": { ... }
  }
}
```

- `trace` — the root method's full `MethodCFG`
- `fromClass` — the class passed via `--from`
- `fromLine` — the source line passed via `--from-line`, or `0` when `--from-method` was used instead
- `sourceLineCount` / `sourceTrace` — see [`cfg-index`](cfg-index.md#output-schema) for their shape
- `refIndex` — all transitively reachable project methods (those reachable via `ref: true` DFS from root)
- `children` with `ref: true` — project callees (`methodSignature`, `callSiteLine`); their bodies live in `refIndex`
- `children` with `filtered: true` — out-of-scope callees (`methodSignature`, `callSiteLine`, but no body in `refIndex`)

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

# From a DuckDB index instead of cfg-index JSON
uv --directory python run cfg-root \
  --db program.duckdb \
  --from com.example.app.OrderService \
  --from-method processOrder \
  --output forward.json

# Inspect
jq '.trace | {class, method, lineStart, lineEnd}' forward.json
jq '.refIndex | keys | length' forward.json
```

## Notes

- Required by: [`xtrace-slice`](xtrace-slice.md)
- `ref` leaves in the raw output have no `lineStart` key at all (it is omitted, not present with a `null` value) — pass `--expand-refs` to `xtrace-slice` before using `--to-line` matching
