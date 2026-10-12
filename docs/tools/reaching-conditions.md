# reaching-conditions — Branch conditions on every path to a line

Under what conditions is this line reached? `reaching-conditions` enumerates every path through an
intraprocedural slice and lists the conditions each path needs: explicit branch outcomes, and the
implicit "this receiver is not null" behind every dereference.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. test-fixtures/classes cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder --cfg-output forward.json --ir-output ir.json
uv run --project python xtrace-slice --input forward.json \
  --from com.example.app.OrderService:17 --to com.example.app.OrderService:23 --output slice.json
uv run --project python reaching-conditions --cfg slice.json --ir ir.json --output conditions.json
jq '.[0].conditions[] | {type, polarity, line, source}' conditions.json
```

## Options

| Option | Meaning |
|---|---|
| `--cfg <file>` | Required. An intraprocedural `xtrace-slice` result (with `sliceParams` from and to lines). |
| `--ir <file>` | Required. The IR sidecar `cfg-root` writes (see Related tools). |
| `--max-paths <n>` | Stop after this many paths. Default 0, unlimited. |
| `--output <file>` | Write JSON here instead of stdout. |

## Output

A JSON array with one object per path, each with `path_index` and `conditions`. Each condition
has:

- `type` — `explicit` (an `if` branch; `polarity` `"true"`/`"false"`) or `implicit_null` (a
  dereference or virtual call that needs a non-null receiver; `polarity` `"not_null"`).
- `class`, `line` — where the condition sits.
- `source` / `sourceName` — the variable tested; `jimple` — the condition's statement text.

From the Quick use above, path 0's middle condition — the `if (order == null)` on line 18 taken
the false way:

```json
{"type": "explicit", "jimple": "order != ", "source": "order", "sourceName": "order",
 "polarity": "false", "class": "com.example.app.OrderService", "line": 18}
```

## Known limitations

- **The `jimple` text is malformed.** A null comparison drops its operand (`order != ` above), and
  a call's parameter types render as Python dicts (`findById({'name': 'int'})`). Read `type`,
  `polarity`, `line` and `source`; do not parse `jimple`.
- **Intraprocedural only.** The slice must start and end in one method (`--from C:N --to C:M`).
- **Runtime exceptions other than null dereference** (bounds, casts, arithmetic) are not listed
  as conditions.

## Related tools

- [`cfg-root`](cfg-root.md) — writes the [IR sidecar](cfg-root.md#the---ir-output-sidecar);
  [`xtrace-slice`](xtrace-slice.md) — writes the slice; [`dump`](dump.md) — find line numbers.
- Recipe: [reaching conditions](../recipes.md#under-what-conditions-is-line-n-reached).
