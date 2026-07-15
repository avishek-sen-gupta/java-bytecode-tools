# calltree-print — Print Call Tree as ASCII

Renders a flat `{nodes, calls, metadata}` call tree graph as an ASCII tree.

**Invocation:** `uv run --project python calltree-print [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | Flat graph JSON (reads stdin if omitted) |

## Input

`calltree` or `jspmap` flat graph JSON — `{nodes, calls, metadata}`.

## Examples

```bash
uv run --project python calltree-print --input calltree.json

# Piped from calltree
uv run --project python calltree \
  --callgraph callgraph.json \
  --from-class com.example.app.OrderService \
  --from-method processOrder \
  --pattern 'com\.example' \
  | uv run --project python calltree-print
```
