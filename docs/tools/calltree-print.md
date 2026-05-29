# calltree-print — Print Call Tree as ASCII

Renders a flat `{nodes, calls, metadata}` call tree graph as an ASCII tree.

**Invocation:** `uv --directory python run calltree-print [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | Flat graph JSON (reads stdin if omitted) |

## Input

`calltree` or `jspmap` flat graph JSON — `{nodes, calls, metadata}`.

## Examples

```bash
uv --directory python run calltree-print --input calltree.json

# Piped from calltree
uv --directory python run calltree \
  --callgraph callgraph.json \
  --from-class com.example.app.OrderService \
  --from-method processOrder \
  --pattern 'com\.example' \
  | uv --directory python run calltree-print
```
