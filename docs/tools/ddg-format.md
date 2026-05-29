# ddg-format — Render DDG Slice as ASCII / DOT / SVG

Renders a data dependency slice produced by [`ddg-slice`](ddg-slice.md) as an ASCII tree, DOT graph, or SVG. SVG output uses method clusters and colored edges (LOCAL=black, PARAM=blue, RETURN=green).

**Invocation:** `uv --directory python run ddg-format [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | `ddg-slice` JSON (reads stdin if omitted) |
| `--ascii` | no* | Render as ASCII tree with edge-kind labels |
| `--svg` | no* | Render as SVG with method clusters and colored edges |
| `--dot` | no* | Render as raw DOT |
| `-o <file>` | no | Output file (writes stdout if omitted) |

\* Exactly one of `--ascii`, `--svg`, or `--dot` is required.

## Input

`ddg-slice` output — `{seed, nodes, edges}`.

## ASCII Output Example

```
[OrderController.handleGet L15] $stack3 = virtualinvoke svc.<OrderService: String processOrder(int)>(i0)
└── --RETURN--> [OrderService.processOrder L21] return result
    └── --LOCAL--> [OrderService.processOrder L17] result = virtualinvoke repo.<JdbcOrderRepository: String findById(int)>(id)
        └── --PARAM--> [JdbcOrderRepository.findById L7] id := @parameter0: int
```

## Examples

```bash
# ASCII tree
uv --directory python run ddg-format --ascii --input slice.json

# SVG
uv --directory python run ddg-format --svg --input slice.json -o slice.svg

# Raw DOT
uv --directory python run ddg-format --dot --input slice.json

# Piped from ddg-slice
scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-slice \
  --input ddg-artifact.json \
  --method "<com.example.app.OrderService: java.lang.String processOrder(int)>" \
  --local-var "orderId" \
  | uv --directory python run ddg-format --ascii
```
