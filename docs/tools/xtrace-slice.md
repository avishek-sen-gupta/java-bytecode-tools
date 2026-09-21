# xtrace-slice — Slice and Expand CFG Traces

Consolidates ref expansion, interprocedural slicing, and intraprocedural slicing into a single command. Operations execute in this order: `--expand-refs` → navigate to `--from` subtree → prune/slice to `--to`.

**Invocation:** `uv run --project python xtrace-slice [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | `cfg-root` envelope JSON (reads stdin if omitted) |
| `--output <file>` | no | Write result envelope JSON to file (writes stdout if omitted) |
| `--expand-refs` | no | Replace `ref: true` leaves with full method bodies from `refIndex`. Avoids cyclic expansion. **Pass this before a `--to C:line`** — raw `ref` nodes have `lineStart: null`. |
| `--from <spec>` | no | Subtree rooted at the first node (DFS) matching the spec |
| `--to <spec>` | no | Keep only paths from root reaching nodes matching the spec |

### Node specs

`--from` and `--to` take the same method spec as [`calltree`](calltree.md#method-specs) and
[`buildcg --from`](buildcg.md), plus a bare class. Each is matched against trace nodes:

| Form | Example | Matches a node |
|------|---------|----------------|
| `C` | `com.example.Foo` | of class `Foo` (the slice starts/stops at method entry) |
| `C:line` | `com.example.Foo:42` | of class `Foo` whose `lineStart`–`lineEnd` spans 42 |
| `C#m` | `com.example.Foo#bar` | for method `bar` of `Foo` |
| `<C: R m(A)>` | `'<com.example.Foo: void bar(int)>'` | with exactly that `methodSignature` |

The line of a `C:line` spec does a second job: it bounds the intraprocedural slice below.

## Slice Modes

| Flags | Mode |
|-------|------|
| `--expand-refs` only | Inline all `ref` bodies, no pruning |
| `--to SPEC` | Interprocedural: keep paths reaching the matching nodes |
| `--from SPEC` | Interprocedural: subtree rooted at the matching node |
| `--from C:N --to C:M`, where the `--from` node itself matches `--to` | **Intraprocedural**: slice within that one method between lines N and M |

Intraprocedural slicing is chosen when the node `--from` navigated to (the trace root when
there is no `--from`) itself matches `--to`. Two methods of the same class are therefore an
interprocedural slice, not an intraprocedural one.

## Input

`cfg-root` envelope JSON — `{ trace, refIndex }` produced by [`cfg-root`](cfg-root.md).

## Output Schema

Same envelope shape as the input, with `refIndex` reduced to only the signatures still referenced in the sliced result:

```json
{
  "trace": { ... },
  "refIndex": {
    "<sig>": { ... }
  }
}
```

When `--from` or `--to` is supplied, a `sliceParams` key is prepended to the envelope recording
the class of each spec, and its line when the spec was `C:line` (only the supplied ones — e.g.
`--to C` alone yields `{"toClass": "..."}` with no `fromClass`/`fromLine`/`toLine` keys):

```json
{
  "sliceParams": {
    "fromClass": "com.example.app.OrderService",
    "fromLine": 17,
    "toClass": "com.example.app.JdbcOrderRepository",
    "toLine": 7
  },
  "trace": { ... },
  "refIndex": { "<sig>": { ... } }
}
```

`--expand-refs` used alone (no `--from`/`--to`) does **not** populate `sliceParams` — the
output is just `{ trace, refIndex }`. This matters because
[`xtrace-src-flat-paths`](xtrace-src-flat-paths.md) requires `sliceParams` in its input and
errors out if it's absent, so an `--expand-refs`-only invocation is not sufficient input for
that downstream tool; add `--to`/`--from` (even a broad one) to produce `sliceParams`.

## Examples

```bash
# Expand refs only
uv run --project python xtrace-slice --expand-refs --input forward.json --output expanded.json

# Interprocedural slice: paths reaching a class
uv run --project python xtrace-slice \
  --input forward.json \
  --to com.example.app.JdbcOrderRepository \
  --output slice.json

# Expand refs + interprocedural slice in one step
uv run --project python xtrace-slice --expand-refs \
  --to com.example.app.JdbcOrderRepository \
  --input forward.json --output slice.json

# Intraprocedural slice (same class, between two lines)
uv run --project python xtrace-slice \
  --input forward.json \
  --from com.example.app.OrderService:17 \
  --to com.example.app.OrderService:23 \
  --output intra.json

# Full pipeline piped
uv run --project python xtrace-slice --expand-refs \
  --to com.example.app.JdbcOrderRepository \
  --input forward.json \
  | uv run --project python xtrace-semantic \
  | uv run --project python xtrace-semantic-to-dot --output trace.svg
```

## Notes

- Required by: [`xtrace-semantic`](xtrace-semantic.md), [`xtrace-src-flat-paths`](xtrace-src-flat-paths.md), [`prolog-emit`](prolog-emit.md)
