# xtrace-src-flat-paths — Every path as a list of source lines

Which routes can execution take between two lines, and which way does each `if` go?
`xtrace-src-flat-paths` enumerates every path through a sliced CFG as a flat list of source
statements, marking the outcome at each branch.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. test-fixtures/classes cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder --cfg-output forward.json
uv run --project python xtrace-slice --input forward.json \
  --from com.example.app.OrderService:17 --to com.example.app.OrderService:23 \
  | uv run --project python xtrace-src-flat-paths --source-dir test-fixtures/src --output paths.json
jq '.paths[0].steps' paths.json
```

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | An `xtrace-slice` envelope that has `sliceParams`. Reads stdin if omitted. |
| `--output <file>` | Write paths here instead of stdout. |
| `--source-dir <dir>` | A Java source root. Repeatable. |
| `--source-root <dir>` | Walk this directory for `src/main/java` roots. Repeatable. |
| `--max-paths <n>` | Keep only the first N paths. |

`--source-root` and `--source-dir` are mutually exclusive; one is required.

## Output

From the Quick use above:

```json
{
  "sliceParams": {"fromClass": "com.example.app.OrderService", "fromLine": 17,
                  "toClass": "com.example.app.OrderService", "toLine": 23},
  "paths": [
    {"steps": [
      {"line": 17, "class": "com.example.app.OrderService", "source": "String order = repo.findById(id);"},
      {"line": 18, "class": "com.example.app.OrderService", "source": "if (order == null) {", "branchOutcome": "False"},
      {"line": 21, "class": "com.example.app.OrderService", "source": "String result = transform(order);"},
      {"line": 22, "class": "com.example.app.OrderService", "source": "repo.save(result);"},
      {"line": 23, "class": "com.example.app.OrderService", "source": "return result;"}
    ]}
  ]
}
```

`branchOutcome` (`"True"`/`"False"`) appears only on branch steps.

## Known limitations

- **Paths that cross into a callee are not found on real `cfg-root` output.** Slicing
  `OrderService:17` → `JdbcOrderRepository:7`, with or without `--expand-refs`, fails with
  `no paths found between line 17 and line 7`, although inlining callee steps at call sites is the
  intended behaviour. Within one method it works, as above.
- **Input must carry `sliceParams`.** An `xtrace-slice --expand-refs` run without `--from`/`--to`
  has none, and this tool exits with an error.
- **No path is an error** (exit 1), not an empty result.

## Related tools

- [`xtrace-slice`](xtrace-slice.md) — produces the input.
- [`dump`](dump.md) — find the line numbers to slice between.
- Recipe: [control flow](../recipes.md#show-me-the-control-flow-from-x-to-y).
