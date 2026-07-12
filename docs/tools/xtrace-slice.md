# xtrace-slice — Slice and Expand CFG Traces

Consolidates ref expansion, interprocedural slicing, and intraprocedural slicing into a single command. Operations execute in this order: `--expand-refs` → navigate to `--from` subtree → prune/slice to `--to`.

**Invocation:** `uv --directory python run xtrace-slice [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | `cfg-root` envelope JSON (reads stdin if omitted) |
| `--output <file>` | no | Write result envelope JSON to file (writes stdout if omitted) |
| `--expand-refs` | no | Replace `ref: true` leaves with full method bodies from `refIndex`. Avoids cyclic expansion. **Pass this before `--to-line`** — raw `ref` nodes have `lineStart: null`. |
| `--from <fqcn>` | no | Subtree rooted at this class |
| `--from-line <n>` | no | Combined with `--from`: subtree rooted at the method containing this line |
| `--to <fqcn>` | no | Keep only paths from root reaching this class |
| `--to-line <n>` | no | Combined with `--to`: keep paths reaching this specific line |

## Slice Modes

| Flags | Mode |
|-------|------|
| `--expand-refs` only | Inline all `ref` bodies, no pruning |
| `--to CLASS` | Interprocedural: keep paths reaching the target class |
| `--from CLASS` | Interprocedural: subtree rooted at the named class/method |
| `--from C --to C --from-line N --to-line M` (same class) | **Intraprocedural**: slice within one class between two source lines |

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

When any of `--from`, `--from-line`, `--to`, `--to-line` is supplied, a `sliceParams` key is
prepended to the envelope recording the flags actually used (only the supplied ones — e.g.
`--to` alone yields `{"toClass": "..."}` with no `fromClass`/`fromLine`/`toLine` keys):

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
uv --directory python run xtrace-slice --expand-refs --input forward.json --output expanded.json

# Interprocedural slice: paths reaching a class
uv --directory python run xtrace-slice \
  --input forward.json \
  --to com.example.app.JdbcOrderRepository \
  --output slice.json

# Expand refs + interprocedural slice in one step
uv --directory python run xtrace-slice --expand-refs \
  --to com.example.app.JdbcOrderRepository \
  --input forward.json --output slice.json

# Intraprocedural slice (same class, between two lines)
uv --directory python run xtrace-slice \
  --input forward.json \
  --from com.example.app.OrderService \
  --to com.example.app.OrderService \
  --from-line 17 --to-line 23 \
  --output intra.json

# Full pipeline piped
uv --directory python run xtrace-slice --expand-refs \
  --to com.example.app.JdbcOrderRepository \
  --input forward.json \
  | uv --directory python run xtrace-semantic \
  | uv --directory python run xtrace-semantic-to-dot --output trace.svg
```

## Notes

- Required by: [`xtrace-semantic`](xtrace-semantic.md), [`xtrace-src-flat-paths`](xtrace-src-flat-paths.md), [`prolog-emit`](prolog-emit.md)
