# xtrace-to-dot — Render a raw cfg-root envelope

What did `cfg-root` actually produce? `xtrace-to-dot` draws its envelope as-is — basic blocks per
method, no slicing or semantic rewriting. For the polished picture of a sliced trace use
[`xtrace-semantic-to-dot`](xtrace-semantic-to-dot.md).

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. test-fixtures/classes cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder --cfg-output forward.json
uv run --project python xtrace-to-dot --input forward.json --output forward.svg
```

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | The `cfg-root` envelope. Reads stdin if omitted. |
| `-o`, `--output <file>` | Write here. DOT on stdout if omitted. |
| `--svg` | Render via `dot -Tsvg`. Exclusive with `--png`. |
| `--png` | Render via `dot -Tpng`. Exclusive with `--svg`. |

With `--output` and neither flag, the extension decides: `.svg`/`.png` render through `dot`,
anything else writes DOT.

## Output

One labelled cluster per method, holding its basic blocks and control-flow edges; call edges run
between clusters from the block holding the call site.

## Known limitations

- **`ref` callees render as leaf stubs** — their bodies live in `refIndex`, which this tool does
  not read. Pipe through `xtrace-slice --expand-refs` first to inline them.
- **Input without a `trace` field exits 1.**
- **`--svg`/`--png` need Graphviz** (`dot` on the `PATH`).

## Related tools

- [`cfg-root`](cfg-root.md) — produces the input; [`xtrace-slice`](xtrace-slice.md) — expand refs.
- [`xtrace-semantic-to-dot`](xtrace-semantic-to-dot.md) — the sliced, semantic rendering.
