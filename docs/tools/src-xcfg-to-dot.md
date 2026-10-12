# src-xcfg-to-dot — Render a src-xcfg graph as DOT

Want to see a source-level CFG? `src-xcfg-to-dot` renders [`src-xcfg`](src-xcfg.md) JSON as
Graphviz DOT: one cluster per method, opaque callees outside the clusters, and call, return and
exception edges styled apart from ordinary flow.

## Quick use

```bash
scripts/src-xcfg.sh --src test-fixtures/src \
  --root com.example.app.OrderController#handleGet --output xcfg.json
uv run --project python src-xcfg-to-dot --input xcfg.json --output xcfg.dot
dot -Tsvg xcfg.dot -o xcfg.svg
```

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | `src-xcfg` JSON. Reads stdin if omitted. |
| `--output <file>` | Write DOT here instead of stdout. |

## Output

| Element | Meaning |
|---|---|
| Diamond | A condition (`if`, loop header, `switch` selector, `when` guard, `assert`) |
| Oval | Method entry or exit |
| Box | Any other statement, labelled `startLine: text` |
| Grey filled box | Opaque callee (no source), labelled with its signature |
| Red dashed edge | Call, call site → callee entry |
| Grey dotted edge | Return, callee exit → call site |
| Orange edge | Exception path (`exc:<type>` into a catch or cleanup copy; `throw` out of the method) |
| Edge label | Branch outcome: `T`, `F`, `next`, `case …`, `default` |

## Known limitations

- **More than a few dozen methods renders poorly.** Use [`src-xcfg-webgl`](src-xcfg-webgl.md), or
  query the JSON with `jq` (see [`src-xcfg`](src-xcfg.md#quick-use)).

## Related tools

- [`src-xcfg`](src-xcfg.md) — produces the input.
- [`src-xcfg-webgl`](src-xcfg-webgl.md) — interactive rendering for large graphs.
