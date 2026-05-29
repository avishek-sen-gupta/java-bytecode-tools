# frames-print — Pretty-Print Backward Call Chains

Pretty-prints the backward call chains emitted by `calltree` in backward mode.

**Invocation:** `uv --directory python run frames-print [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | `calltree` backward graph JSON (reads stdin if omitted) |
| `--output <file>` | no | Write text output to file (writes stdout if omitted) |

## Input

`calltree` flat graph JSON in backward mode — produced with `--to-class`/`--to-method`.

## Examples

```bash
uv --directory python run frames-print --input backward.json

# Write to file
uv --directory python run frames-print --input backward.json --output backward.txt

# Piped from calltree backward mode
uv --directory python run calltree \
  --callgraph callgraph.json \
  --to-class com.example.app.JdbcOrderRepository \
  --to-method findById \
  | uv --directory python run frames-print
```
