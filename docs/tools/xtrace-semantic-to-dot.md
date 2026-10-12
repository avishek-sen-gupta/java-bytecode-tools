# xtrace-semantic-to-dot — Render a semantic graph

Want to see the control flow? `xtrace-semantic-to-dot` draws [`xtrace-semantic`](xtrace-semantic.md)
output as DOT, SVG or PNG: one cluster per method, branch diamonds with T/F edges, and red
drilldown edges from call sites into callees.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. test-fixtures/classes cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder --cfg-output forward.json
uv run --project python xtrace-slice --expand-refs --input forward.json \
  --to com.example.app.JdbcOrderRepository \
  | uv run --project python xtrace-semantic \
  | uv run --project python xtrace-semantic-to-dot --output trace.svg --splines ortho
```

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | Semantic graph JSON. Reads stdin if omitted. |
| `--output <file>` | Output file; the extension picks the format: `.svg`, `.png`, or DOT for anything else. DOT on stdout if omitted. |
| `--splines <mode>` | Graphviz spline mode, e.g. `ortho` for orthogonal edges. |

## Output

| Node kind | Drawn as |
|---|---|
| `plain` | White rounded box |
| `branch` | Light-blue diamond (`#cce5ff`) |
| `cycle` | Light-red box, red dashed border |
| `ref` | Grey box, dashed border |
| `extern` | Light-yellow box, dashed border |

- Branch edges: `T` green (`#28a745`), `F` red (`#dc3545`). Drilldown edges: bold `#e05050`.
- Try regions: orange dashed sub-cluster `try (<Type>)`; handlers: blue dashed
  `catch (<Type>)`, or `finally` for `Throwable`/`Any`. Exception edges are orange dashed,
  drawn between cluster boundaries.

## Known limitations

- **`.svg`/`.png` need Graphviz** (`dot` on the `PATH`).

## Related tools

- [`xtrace-semantic`](xtrace-semantic.md) — produces the input.
- [`xtrace-to-dot`](xtrace-to-dot.md) — render the raw, unsliced `cfg-root` output instead.
- Recipe: [control flow](../recipes.md#show-me-the-control-flow-from-x-to-y).
