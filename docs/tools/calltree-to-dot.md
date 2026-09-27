# calltree-to-dot — Render Call Tree to DOT/SVG/PNG

Renders a flat `{nodes, calls, metadata}` call tree graph to DOT, SVG, or PNG. Works with forward call trees, backward call trees, and `jspmap` output — all share the same flat graph schema.

**Invocation:** `uv run --project python calltree-to-dot [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | Flat graph JSON (reads stdin if omitted) |
| `--output <file>` / `-o <file>` | yes | Output file path |
| `--svg` | no* | Write SVG output |
| `--png` | no* | Write PNG output |
| `--dot` | no* | Write DOT output (default if no format flag) |

\* At most one format flag; format can also be inferred from the `--output` file extension.

## Input

`calltree` or `jspmap` flat graph JSON — `{nodes, calls, metadata}`.

## Examples

```bash
# SVG
uv run --project python calltree-to-dot --input calltree.json --svg --output calltree.svg

# PNG
uv run --project python calltree-to-dot --input calltree.json --png --output calltree.png

# DOT
uv run --project python calltree-to-dot --input calltree.json --output calltree.dot

# Piped from calltree
uv run --project python calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  | uv run --project python calltree-to-dot --svg -o calltree.svg

# Backward call tree
uv run --project python calltree \
  --callgraph callgraph.json \
  --to com.example.app.JdbcOrderRepository#findById \
  | uv run --project python calltree-to-dot --svg --output backward.svg

# JSP map
uv run --project python jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --classpath app.jar:WEB-INF/lib/some.jar \
  --jsp-dir /path/to/jsps \
  | uv run --project python calltree-to-dot --svg --output jspmap.svg
```
