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

## Output Example

Live output from `calltree --to-class com.example.app.JdbcOrderRepository --to-method findById
| frames-print` against `test-fixtures`:

```
Target: com.example.app.JdbcOrderRepository  (line ?)
Found:  3 chains
Chain 1:
  com.example.app.OrderController.handleCheck  L19-20  (2 lines)
  └─ @L19  com.example.app.OrderService.orderExists  L28-29  (2 lines)
       └─ com.example.app.JdbcOrderRepository.findById  L7-10  (4 lines)

Chain 2:
  com.example.app.OrderController.handleGet  L15-15  (1 lines)
  └─ @L15  com.example.app.OrderService.processOrder  L17-23  (7 lines)
       └─ com.example.app.JdbcOrderRepository.findById  L7-10  (4 lines)

Chain 3:
  com.example.app.ReachingConditionsFixture.fieldAccess  L32-32  (1 lines)
  └─ com.example.app.JdbcOrderRepository.findById  L7-10  (4 lines)
```

Each chain walks from an entry point down to the target method; `@Lnn` on an intermediate arrow
is the call-site line in the caller above it. A chain with no `@Lnn` arrow (see Chain 3) means
the call graph didn't resolve a specific call-site line for that edge.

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
