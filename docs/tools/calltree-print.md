# calltree-print — Print a call tree as ASCII

Want to read a call tree in the terminal? `calltree-print` renders a flat `{nodes, calls,
metadata}` graph from `calltree` or `jspmap` as an indented ASCII tree.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
uv run --project python calltree --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder --pattern 'com\.example' \
  | uv run --project python calltree-print
```

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | Flat graph JSON. Reads stdin if omitted. |

## Output

One method per line, indented by depth. A callee called from several statements is drawn once,
labelled with all its call-site lines (`B.bar:1639,1808,1849,1881`, long runs elided as
`(+N more)`).

## Related tools

- [`calltree`](calltree.md), [`jspmap`](jspmap.md) — produce the input.
- [`frames-print`](frames-print.md) — backward chains instead of a tree;
  [`calltree-to-dot`](calltree-to-dot.md) — a picture instead of text.
- Recipe: [who calls X](../recipes.md#who-calls-x--what-does-x-reach).
