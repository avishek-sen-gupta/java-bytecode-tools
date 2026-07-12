# ddg-format — Render DDG Slice as ASCII / DOT / SVG

Renders a data dependency slice produced by [`ddg-slice`](ddg-slice.md) as an ASCII tree, DOT graph, or SVG. SVG output uses method clusters and colored edges (LOCAL=black, PARAM=blue, RETURN=green, HEAP=orange).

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

The tree is rooted at data-origin nodes — nodes with **no incoming edge** in the slice, i.e.
the deepest definitions/parameters the seed variable transitively depends on — and walks
**toward** the seed usage site, not the other way around. Edge-kind tags reflect the raw
`edge_info.kind` string exactly as `ddg-slice` emits it (currently `LOCAL`/`PARAM`/`RETURN`,
uppercase); the renderer does not normalize case. Below is genuine output from
`ddg-slice --method '<...OrderController: java.lang.String handleGet(int)>' --local-var id`,
piped through `ddg-format --ascii`, against the `calltree`→`ddg-inter-cfg`→`ddg-slice` pipeline
on `test-fixtures`:

```
[OrderController.handleGet L15] id := @parameter0: int
└── --PARAM--> [OrderService.processOrder L17] id := @parameter0: int
    ├── --LOCAL--> [OrderService.processOrder L17] order = interfaceinvoke $stack4.<com.example.app.OrderRepository: java.lang.String findById(int)>(id)
    └── --PARAM--> [JdbcOrderRepository.findById L7] id := @parameter0: int
        └── --LOCAL--> [JdbcOrderRepository.findById L10] $stack2 = dynamicinvoke "makeConcatWithConstants" <java.lang.String (int)>(id) <java.lang.invoke.StringConcatFactory: java.lang.invoke.CallSite makeConcatWithConstants(java.lang.invoke.MethodHandles$Lookup,java.lang.String,java.lang.invoke.MethodType,java.lang.String,java.lang.Object[])>("order-")
            └── --LOCAL--> [JdbcOrderRepository.findById L10] return $stack2
                └── --RETURN--> [OrderService.processOrder L17] order = interfaceinvoke $stack4.<com.example.app.OrderRepository: java.lang.String findById(int)>(id)
```

A slice can have more than one root (one per independent origin the seed depends on) — each
root and its subtree is printed one after another, not merged into a single tree.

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
