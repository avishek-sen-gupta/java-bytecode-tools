# xtrace-semantic-to-dot — Render Semantic Graph to DOT/SVG/PNG

Renders a semantic CFG graph to DOT, SVG, or PNG. Produces one subgraph cluster per method, per-line nodes colored by `NodeKind` (white=plain, light-blue diamond=branch, red dashed=cycle, grey dashed=ref, yellow dashed=extern), T/F edge labels (green=T, red=F), and red/bold drilldown edges linking call-site nodes to callee entry nodes (including across method-cluster boundaries).

**Invocation:** `uv --directory python run xtrace-semantic-to-dot [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | Semantic graph JSON (reads stdin if omitted) |
| `--output <file>` | no | Output file path. Format inferred from extension (`.dot`, `.svg`, `.png`) |
| `--splines <mode>` | no | Graphviz spline mode, e.g. `ortho` for orthogonal edges |

## Input

`xtrace-semantic` output — semantic graph JSON (see [`xtrace-semantic`](xtrace-semantic.md) for
the recursive `MethodSemanticCFG` shape this tool renders).

## Node and edge styling

Node fill/border style is keyed by `NodeKind` (`NODE_STYLE` in `xtrace_semantic_to_dot.py`):

| Kind | Shape | Fill | Border/style |
|------|-------|------|--------------|
| `plain` | box, rounded | white | — |
| `branch` | diamond | `#cce5ff` (light blue) | — |
| `cycle` | box, rounded | `#ffcccc` (light red) | red, dashed |
| `ref` | box, rounded | `#e8e8e8` (grey) | `#999999`, dashed |
| `extern` | box, rounded | `#fff3cd` (light yellow) | `#cc9900`, dashed |

Branch edges are colored by outcome: `T` = `#28a745` (green), `F` = `#dc3545` (red). Drilldown
edges (call-site node → callee `entryNodeId`, including leaf `ref`/`cycle`/`filtered` children
rendered as their own node) are bold and colored `#e05050`.

### Exception/trap clusters

Each `SemanticCluster` in a method's `clusters[]` is rendered as its own dashed `subgraph`
nested inside that method's cluster, distinct from the drilldown-edge coloring above:

- `role: "try"` — orange (`#ffa500`) dashed border, labeled `try (<TrapType>)`
- `role: "handler"` — blue (`#007bff`) dashed border, labeled `catch (<TrapType>)`, or
  `finally` when `trapType` is `Throwable`/`Any`

`exceptionEdges[]` are drawn as orange dashed edges between the two clusters (using Graphviz
`ltail`/`lhead` to originate/terminate at the cluster boundary rather than a specific node, when
the cluster has member nodes).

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
