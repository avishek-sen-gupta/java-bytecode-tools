# xtrace-src-flat-paths — Every path as a list of source lines

Which routes can execution take between two lines, and which way does each `if` go?
`xtrace-src-flat-paths` enumerates every path through a sliced CFG as a flat list of source
statements, marking the outcome at each branch.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. test-fixtures/classes cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder --cfg-output forward.json

# From a line in processOrder to a line inside the repository it calls
uv run --project python xtrace-slice --expand-refs --input forward.json \
  --from com.example.app.OrderService:17 --to com.example.app.JdbcOrderRepository:7 \
  | uv run --project python xtrace-src-flat-paths --source-dir test-fixtures/src --output paths.json
jq -c '.paths[].steps | map("\(.class | split(".") | last):\(.line)")' paths.json

# Within processOrder, with every callee on the way inlined
uv run --project python xtrace-slice --expand-refs --input forward.json \
  --from com.example.app.OrderService:17 --to com.example.app.OrderService:23 \
  | uv run --project python xtrace-src-flat-paths --source-dir test-fixtures/src --output paths.json
jq '.paths | length' paths.json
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

Each path runs from the `--from` line in the root to the `--to` line, which may be inside any
callee. A call on the way is inlined as one whole path through the callee, so a callee with two
arms gives two paths; the callee is entered once per call, at its own call statement. From the
second Quick use command, one of the two paths (`findById` returns early in the other):

```json
{
  "sliceParams": {"fromClass": "com.example.app.OrderService", "fromLine": 17,
                  "toClass": "com.example.app.OrderService", "toLine": 23},
  "paths": [
    {"steps": [
      {"line": 17, "class": "com.example.app.OrderService", "source": "String order = repo.findById(id);"},
      {"line": 7, "class": "com.example.app.JdbcOrderRepository", "source": "if (id <= 0) {", "branchOutcome": "False"},
      {"line": 10, "class": "com.example.app.JdbcOrderRepository", "source": "return \"order-\" + id;"},
      {"line": 18, "class": "com.example.app.OrderService", "source": "if (order == null) {", "branchOutcome": "False"},
      {"line": 21, "class": "com.example.app.OrderService", "source": "String result = transform(order);"},
      {"line": 33, "class": "com.example.app.OrderService", "source": "return order.toUpperCase();"},
      {"line": 22, "class": "com.example.app.OrderService", "source": "repo.save(result);"},
      {"line": 15, "class": "com.example.app.JdbcOrderRepository", "source": "System.out.println(\"Saving: \" + order);"},
      {"line": 16, "class": "com.example.app.JdbcOrderRepository", "source": "}"},
      {"line": 23, "class": "com.example.app.OrderService", "source": "return result;"}
    ]}
  ]
}
```

`branchOutcome` (`"True"`/`"False"`) appears only on branch steps.

## Known limitations

- **Paths multiply through callees.** Every call inlines each path through its callee, so two
  calls to a callee with 21 paths give 441. Cap the output with `--max-paths`.
- **Identical paths are reported more than once.** javac splits one source line across several
  bytecode blocks, and different block routes collapse to the same sequence of lines: on the
  fixture `ExceptionService.handleException` 12 paths are 4 distinct ones.
- **Statements with no source line appear as `"line": -1` steps** with empty `source`.
- **Exception paths are not followed** — handlers are entered only by exceptions, which the block
  graph does not carry.
- **Input must carry `sliceParams` with a `toLine`.** An `xtrace-slice --expand-refs` run without
  `--from`/`--to`, or with a class-only `--to`, has none, and this tool exits with an error.
- **Inlining needs `--expand-refs`**, and needs each call's `callSiteStmtId`; envelopes written by
  an `xtrace-slice` that predates it are not inlined.
- **No path is an error** (exit 1), not an empty result.

## Related tools

- [`xtrace-slice`](xtrace-slice.md) — produces the input.
- [`dump`](dump.md) — find the line numbers to slice between.
- Recipe: [control flow](../recipes.md#show-me-the-control-flow-from-x-to-y).
