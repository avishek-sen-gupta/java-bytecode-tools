# xtrace-semantic-to-dot — Render Semantic Graph to DOT/SVG/PNG

Renders a semantic CFG graph to DOT, SVG, or PNG. Produces method clusters, per-line nodes colored by kind (green=call, blue=branch, beige=assignment), diamond branch nodes, T/F edge labels, and red cross-cluster edges linking call sites to callee entries.

**Invocation:** `uv --directory python run xtrace-semantic-to-dot [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | Semantic graph JSON (reads stdin if omitted) |
| `--output <file>` | no | Output file path. Format inferred from extension (`.dot`, `.svg`, `.png`) |
| `--splines <mode>` | no | Graphviz spline mode, e.g. `ortho` for orthogonal edges |

## Input

`xtrace-semantic` output — semantic graph JSON.

## Examples

```bash
# Write SVG
uv --directory python run xtrace-semantic-to-dot --input semantic.json --output trace.svg

# Write PNG
uv --directory python run xtrace-semantic-to-dot --input semantic.json --output trace.png

# Write DOT
uv --directory python run xtrace-semantic-to-dot --input semantic.json --output trace.dot

# Orthogonal edges
uv --directory python run xtrace-semantic-to-dot \
  --input semantic.json \
  --output trace.svg \
  --splines ortho

# Piped from semantic generation
uv --directory python run xtrace-slice --expand-refs --input forward.json \
  | uv --directory python run xtrace-semantic \
  | uv --directory python run xtrace-semantic-to-dot --output trace.svg
```
