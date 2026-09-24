# src-xcfg-to-dot — Render a src-xcfg Graph as DOT

Renders the `{root, nodes, edges}` JSON written by [`src-xcfg`](src-xcfg.md) as Graphviz DOT: one
cluster per method (labelled with its signature), opaque callees outside every cluster, and call,
return and exception edges styled apart from ordinary flow. It is a dumb renderer — every graph
decision is made upstream in `src-xcfg`.

**Invocation:** `uv run --project python src-xcfg-to-dot [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | src-xcfg JSON (reads stdin if omitted) |
| `--output <file>` | no | DOT output (writes stdout if omitted) |

## Legend

| Element | Meaning |
|---|---|
| Diamond | A condition (`if`, loop header, `switch` selector, `when` guard, `assert`) |
| Oval | Method entry / exit |
| Box | Any other statement; label is `startLine: text` |
| Grey filled box | Opaque callee (no source), labelled with its signature |
| Red dashed edge | Call (call site → callee entry) |
| Grey dotted edge | Return (callee exit → call site) |
| Orange edge | Exception path (`exc:<type>` into a catch or cleanup copy, `throw` out of the method) |
| Edge label | Branch outcome: `T`, `F`, `next`, `case …`, `default` |

## Example

```bash
scripts/src-xcfg.sh --src test-fixtures/src \
  --root com.example.app.OrderController#handleGet --output /tmp/xcfg.json
uv run --project python src-xcfg-to-dot --input /tmp/xcfg.json --output /tmp/xcfg.dot
dot -Tsvg /tmp/xcfg.dot -o /tmp/xcfg.svg
```

A graph with more than a few dozen methods renders poorly; query the JSON with `jq` instead (see
[`src-xcfg`](src-xcfg.md#example)).
