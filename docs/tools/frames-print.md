# frames-print — Print backward call chains

Who calls this method, and through what? `frames-print` prints each backward chain from
`calltree --to` as a stack of frames, entry point first.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
uv run --project python calltree --callgraph callgraph.json \
  --to com.example.app.JdbcOrderRepository#findById \
  | uv run --project python frames-print
```

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | Backward `calltree` JSON. Reads stdin if omitted. |
| `--output <file>` | Write the text here instead of stdout. |

## Output

From the Quick use above (first two of four chains):

```text
Target: com.example.app.JdbcOrderRepository  (line ?)
Found:  4 chains
Chain 1:
  com.example.app.OrderController.handleCheck  L19-20  (2 lines)
  └─ @L19  com.example.app.OrderService.orderExists  L28-29  (2 lines)
       └─ @L28  com.example.app.JdbcOrderRepository.findById  L7-10  (4 lines)

Chain 2:
  com.example.app.OrderController.handleGet  L15-15  (1 lines)
  └─ @L15  com.example.app.OrderService.processOrder  L17-23  (7 lines)
       └─ @L17  com.example.app.JdbcOrderRepository.findById  L7-10  (4 lines)
```

- Each frame is a method with its line range; `@Lnn` is the call-site line in the frame above. An
  arrow without `@Lnn` means the call graph had no line for that call.
- For a graph built by [`buildcg-to`](buildcg-to.md), the header adds
  `Note:   backward slice — non-path calls omitted`: callers' other callees were never in the
  input.

## Related tools

- [`calltree`](calltree.md) — produces the chains (`--to`, optionally with `--from`).
- [`calltree-to-dot`](calltree-to-dot.md) — the same chains as a picture.
- Recipe: [who calls X](../recipes.md#who-calls-x--what-does-x-reach).
