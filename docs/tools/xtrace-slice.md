# xtrace-slice — Slice and expand a CFG trace

Only want the control flow that leads to a particular method or line? `xtrace-slice` inlines callee
bodies into a [`cfg-root`](cfg-root.md) envelope and cuts it down to the paths you ask for.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. test-fixtures/classes cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder --cfg-output forward.json

# Paths from processOrder that reach the repository, callee bodies inlined
uv run --project python xtrace-slice --expand-refs --input forward.json \
  --to com.example.app.JdbcOrderRepository --output slice.json

# Within one method, between two lines
uv run --project python xtrace-slice --input forward.json \
  --from com.example.app.OrderService:17 --to com.example.app.OrderService:23 --output intra.json
```

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | `cfg-root` envelope. Reads stdin if omitted. |
| `--output <file>` | Write the result here instead of stdout. |
| `--expand-refs` | Replace `ref` leaves with their bodies from `refIndex` (cycles are not re-expanded). |
| `--from <spec>` | Start at the first node (depth-first) matching the spec. |
| `--to <spec>` | Keep only paths reaching nodes matching the spec. |

Steps run in this order: expand refs, navigate to `--from`, slice to `--to`. Specs are under
[Node specs](#node-specs).

## Output

The same `{trace, refIndex}` envelope, with `refIndex` reduced to signatures still referenced.
An expanded `ref` keeps the call-site fields of the `ref` node it replaces — `callSiteLine` and
`callSiteStmtId`, which tells apart two calls on one line — never those of the callee's own entry.
With `--from` or `--to`, a `sliceParams` key records each supplied spec's class and, for `C:line`
specs, its line:

```json
{ "sliceParams": { "fromClass": "com.example.app.OrderService", "fromLine": 17,
                   "toClass": "com.example.app.OrderService", "toLine": 23 } }
```

## Known limitations

- **Expand refs before slicing to a line inside a callee.** Unexpanded `ref` leaves have no line
  range, so `--to C:line` cannot match inside them.
- **`--expand-refs` alone writes no `sliceParams`**, which
  [`xtrace-src-flat-paths`](xtrace-src-flat-paths.md) requires. Add a `--from`/`--to`.
- **Two methods of one class slice interprocedurally**, not intraprocedurally — see
  [Slice modes](#slice-modes).

## Related tools

- [`cfg-root`](cfg-root.md) — produces the input.
- [`xtrace-semantic`](xtrace-semantic.md), [`xtrace-src-flat-paths`](xtrace-src-flat-paths.md),
  [`reaching-conditions`](reaching-conditions.md), [`prolog-emit`](prolog-emit.md) — consume it.
- Recipe: [control flow](../recipes.md#show-me-the-control-flow-from-x-to-y).

## Details

### Node specs

The same forms as [`calltree`](calltree.md#method-specs), plus a bare class:

| Form | Example | Matches a node |
|---|---|---|
| `C` | `com.example.Foo` | of class `Foo` (the slice starts or stops at method entry) |
| `C:line` | `com.example.Foo:42` | of class `Foo` whose line range spans 42 |
| `C#m` | `com.example.Foo#bar` | for method `bar` of `Foo` |
| `<C: R m(A)>` | `'<com.example.Foo: void bar(int)>'` | with exactly that signature |

### Slice modes

| Flags | Mode |
|---|---|
| `--expand-refs` only | Inline every `ref` body; no pruning. |
| `--to SPEC` | Keep paths reaching the matching nodes. |
| `--from SPEC` | The subtree rooted at the matching node. |
| `--from C:N --to C:M`, where the `--from` node itself matches `--to` | **Intraprocedural**: slice within that one method between lines N and M. |

Intraprocedural mode is chosen only when the node `--from` navigated to (the root, without
`--from`) itself matches `--to`.
