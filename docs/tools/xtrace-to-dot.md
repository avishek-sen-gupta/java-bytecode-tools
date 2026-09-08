# xtrace-to-dot — Render a raw CFG envelope

Renders the raw `{trace: {...}}` envelope from [`cfg-root`](cfg-root.md) directly as Graphviz DOT,
SVG or PNG — no slicing, no semantic normalization. Use it to look at what `cfg-root` actually
produced before the rest of the pipeline reshapes it.

For the polished rendering of a sliced, semantic graph, use
[`xtrace-semantic-to-dot`](xtrace-semantic-to-dot.md) instead.

**Invocation:** `uv run --project python xtrace-to-dot [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | Input JSON (default: stdin) |
| `-o`, `--output <file>` | no | Output file (default: DOT on stdout) |
| `--svg` | no | Render via `dot -Tsvg`. Exclusive with `--png`. |
| `--png` | no | Render via `dot -Tpng`. Exclusive with `--svg`. |

With `--output` and neither `--svg` nor `--png`, the format is taken from the file extension:
`.svg` and `.png` render through `dot`, anything else writes DOT.

## Input

`{"trace": {"blocks": [...], "children": [...]}}` — the `trace` field of `cfg-root --cfg-output`.
An input with no `trace` field exits 1.

## Examples

```bash
uv run --project python xtrace-to-dot --input forward.json --output forward.svg

uv run --project python xtrace-to-dot --input forward.json > forward.dot
```

## Notes

- Requires Graphviz `dot` on `PATH` for `--svg`/`--png`.
- Each method becomes a labelled `subgraph cluster` of its basic blocks, with control-flow edges
  inside and call edges between clusters, drawn from the block holding the call site.
- Children are rendered recursively, but a `ref` child renders as a **leaf stub**: its body lives
  in `refIndex`, which this tool does not read. Pipe through
  [`xtrace-slice --expand-refs`](xtrace-slice.md) first to inline callee bodies.
