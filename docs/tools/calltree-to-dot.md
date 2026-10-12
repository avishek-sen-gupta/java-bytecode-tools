# calltree-to-dot — Render a call tree as DOT, SVG or PNG

Want a picture of a call tree? `calltree-to-dot` renders any flat `{nodes, calls, metadata}` graph —
forward or backward `calltree` output, or `jspmap` output — with Graphviz.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
uv run --project python calltree --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder --pattern 'com\.example' \
  | uv run --project python calltree-to-dot --svg --output calltree.svg
```

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | Flat graph JSON. Reads stdin if omitted. |
| `-o`, `--output <file>` | Write here instead of stdout. |
| `--svg` | Render SVG via Graphviz `dot`. |
| `--png` | Render PNG via Graphviz `dot`. |

Without `--svg` or `--png` the output is DOT text, whatever the file extension.

## Known limitations

- **The format comes only from the flag**, never from the `--output` extension: `--output x.svg`
  without `--svg` writes DOT into `x.svg`.
- **`--svg`/`--png` need Graphviz** (`dot` on the `PATH`).

## Related tools

- [`calltree`](calltree.md), [`jspmap`](jspmap.md) — produce the input.
- [`calltree-print`](calltree-print.md), [`frames-print`](frames-print.md) — text renderings.
- Recipe: [who calls X](../recipes.md#who-calls-x--what-does-x-reach).
