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

```json
{
  "nodes": [
    {
      "id": "n1",
      "line": 15,
      "class": "com.example.app.OrderService",
      "method": "processOrder",
      "kind": "call",
      "stmt": "..."
    }
  ],
  "edges": [
    { "from": "n1", "to": "n2", "label": "T", "cross_cluster": false }
  ],
  "clusters": [
    { "id": "c1", "class": "com.example.app.OrderService", "method": "processOrder" }
  ]
}
```

Node kinds:
- `call` — rendered green
- `branch` — rendered blue (diamond shape)
- `assign` — rendered beige

## Examples

```bash
uv --directory python run xtrace-semantic --input slice.json --output semantic.json

# Piped
uv --directory python run xtrace-slice --expand-refs --input forward.json \
  | uv --directory python run xtrace-semantic \
  > semantic.json

# Inspect top-level keys
jq 'keys' semantic.json
```

## Notes

- Required by: [`xtrace-semantic-to-dot`](xtrace-semantic-to-dot.md), [`xtrace-validate`](xtrace-validate.md), [`xtrace-source-enrich`](xtrace-source-enrich.md)
