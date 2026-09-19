# frames-print — Pretty-Print Backward Call Chains

Pretty-prints the backward call chains emitted by `calltree` in backward mode.

**Invocation:** `uv run --project python frames-print [options]`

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

## Backward-Slice Note

When any node in the input carries a `note` key set to `backward slice — non-path calls omitted`
(the marker `calltree` stamps on every node of a graph built from `buildcg-to`'s output), the
header gains one extra line:

```
Target: com.example.app.JdbcOrderRepository  (line ?)
Note:   backward slice — non-path calls omitted
Found:  3 chains
```

This tells the reader the chains below are drawn from a call graph shaped entirely around
reaching the target — a caller's other callees that don't lie on a path to it are already absent
from the input, not filtered here. Input with no `note` on any node prints no `Note:` line.

## Examples

```bash
uv run --project python frames-print --input backward.json

# Write to file
uv run --project python frames-print --input backward.json --output backward.txt

# Piped from calltree backward mode
uv run --project python calltree \
  --callgraph callgraph.json \
  --to-class com.example.app.JdbcOrderRepository \
  --to-method findById \
  | uv run --project python frames-print
```
