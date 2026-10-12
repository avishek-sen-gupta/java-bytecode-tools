# ddg-format — Render a data dependency slice

Want to read a [`ddg-slice`](ddg-slice.md) result? `ddg-format` prints it as an ASCII tree from each
origin down to the seed, or renders DOT/SVG with one cluster per method and coloured edges.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
uv run --project python calltree --callgraph callgraph.json \
  --from com.example.app.OrderController#handleGet --pattern 'com\.example' \
  | scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-inter-cfg --unbounded \
  | scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-slice \
      --method '<com.example.app.OrderService: java.lang.String processOrder(int)>' \
      --local-var result --output slice.json
uv run --project python ddg-format --ascii --input slice.json
uv run --project python ddg-format --svg --input slice.json -o slice.svg
```

## Options

| Option | Meaning |
|---|---|
| `--ascii` | ASCII tree with edge-kind labels. |
| `--dot` | Graphviz DOT. |
| `--svg` | SVG via Graphviz `dot`. |
| `--input <file>` | `ddg-slice` JSON. Reads stdin if omitted. |
| `-o`, `--output <file>` | Write here instead of stdout. |

Exactly one of `--ascii`, `--dot`, `--svg` is required.

## Output

`--ascii` on the Quick use slice (the first two of its three trees):

```text
[JdbcOrderRepository.findById L8] return null
└── --RETURN--> [OrderService.processOrder L17] order = interfaceinvoke $stack4.<com.example.app.OrderRepository: java.lang.String findById(int)>(id)
    └── --LOCAL--> [OrderService.processOrder L21] result = virtualinvoke this.<com.example.app.OrderService: java.lang.String transform(java.lang.String)>(order)
[OrderService.transform L33] $stack2 = virtualinvoke order.<java.lang.String: java.lang.String toUpperCase()>()
└── --LOCAL--> [OrderService.transform L33] return $stack2
    └── --RETURN--> [OrderService.processOrder L21] result = virtualinvoke this.<com.example.app.OrderService: java.lang.String transform(java.lang.String)>(order)
```

- Each tree starts at an origin — a node with no incoming edge in the slice — and walks toward
  the seed. A slice with several origins prints one tree per origin.
- Each line is `[Class.method Lline] <Jimple statement>`; the arrow label is the edge kind exactly
  as `ddg-slice` emits it (`LOCAL`, `PARAM`, `RETURN`, …).
- In SVG/DOT, edges are coloured by kind: `LOCAL` black, `PARAM` blue, `RETURN` green, `HEAP`
  orange.

## Known limitations

- **`--svg` needs Graphviz** (`dot` on the `PATH`).

## Related tools

- [`ddg-slice`](ddg-slice.md) — produces the input.
- Recipe: [where does this value come from](../recipes.md#where-does-this-value-come-from).
