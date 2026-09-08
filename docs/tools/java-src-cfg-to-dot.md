# java-src-cfg-to-dot — Render a source CFG

Renders [`java-src-cfg`](java-src-cfg.md) JSON as a Graphviz DOT or image control-flow graph. Each
block is a table of its statements, labelled with the source text `java-src-cfg` embedded in each
stmt's `text` field — so the picture shows the actual source, not statement ids.

**Invocation:** `uv run --project python java-src-cfg-to-dot [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | yes | `java-src-cfg` JSON file |
| `--output <file>` | yes | Output file. `.dot` writes DOT; any other extension renders through `dot -T<ext>`. |

## Examples

```bash
uv run --project python java-src-cfg \
  --source-file src/main/java/com/example/app/OrderService.java \
  --class com.example.app.OrderService \
  --method processOrder \
  --output cfg.json

uv run --project python java-src-cfg-to-dot --input cfg.json --output cfg.svg
uv run --project python java-src-cfg-to-dot --input cfg.json --output cfg.dot
```

## Notes

- Requires Graphviz `dot` on `PATH` for anything but `.dot` output.
- Accepts either `{"trace": {...}}` or a bare `{blocks, edges}` object.
- Blocks inside a `try` are outlined steelblue and inside a `finally` forestgreen, with the region
  kind printed in the block header, so exception structure is visible at a glance. See
  [docs/src-cfg-sample.png](../src-cfg-sample.png) for what the output looks like.
