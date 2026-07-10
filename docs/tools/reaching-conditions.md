# reaching-conditions — Enumerate Branch Conditions to a Sink Line

Enumerates every path from a slice's source to sink line and reports the branch
conditions accumulated on each path. Useful for answering "under what conditions is
this line reachable?".

This is a Python tool, not a Java CLI subcommand — it consumes a `xtrace-slice`
artifact plus a DuckDB program-model index (from [`build-index`](build-index.md) +
[`build-index-db`](build-index-db.md)) instead of running against bytecode directly.

**Invocation:** `uv --directory python run reaching-conditions --cfg <file> --db <file> [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--cfg <file>` | yes | `xtrace-slice` output JSON (must contain `sliceParams`, `trace.blocks`, `trace.edges`) |
| `--db <file>` | yes | DuckDB program-model index (from `build-index` + `build-index-db`) |
| `--max-paths <n>` | no | Cap on paths explored (default: `0` = unlimited) |
| `--output <file>` | no | Write JSON to file instead of stdout |

## Input

- A `xtrace-slice` artifact with `sliceParams.fromLine`/`sliceParams.toLine` and
  `trace.blocks`/`trace.edges`
- A DuckDB index built via `build-index` → `build-index-db`, used to look up IR
  (Jimple statements, ASTs) for each statement referenced by the slice

## Output Schema

JSON array, one object per distinct path:

```json
[
  {
    "path_index": 0,
    "conditions": [
      {
        "type": "implicit_null",
        "jimple": "this.<com.example.app.OrderService: com.example.app.OrderRepository repo>.<com.example.app.OrderRepository: java.lang.String findById(int)>()",
        "source": "$stack4",
        "sourceName": "$stack4",
        "polarity": "not_null",
        "class": "com.example.app.OrderService",
        "line": 17
      },
      {
        "type": "explicit",
        "jimple": "order != ",
        "source": "order",
        "sourceName": "order",
        "polarity": "false",
        "class": "com.example.app.OrderService",
        "line": 18
      }
    ]
  }
]
```

### Condition types

| `type` | `polarity` values | Description |
|--------|-------------------|-------------|
| `explicit` | `"true"`, `"false"` | A `JIfStmt` branch; polarity indicates whether the branch was taken |
| `implicit_null` | `"not_null"` | A field dereference or virtual/interface invoke that implicitly requires the receiver to be non-null |

Every condition includes `class` (fully-qualified declaring class) and `line` (source
line number).

## Examples

```bash
# Build the program-model index once
scripts/bytecode.sh build-index --input test-fixtures/classes --output-dir /tmp/index-tsv
uv --directory python run build-index-db --tsv-dir /tmp/index-tsv --db /tmp/program.duckdb

# Build the whole-program call graph and cfg-index
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. test-fixtures/classes \
  cfg-index --call-graph callgraph.json --cfg-output cfg-index.json

# Root the trace at processOrder, then intraprocedural-slice from
# its entry (line 17) to the sink line (23) — --from and --to are the same class
uv --directory python run cfg-root \
  --input cfg-index.json \
  --from com.example.app.OrderService --from-method processOrder \
  --output forward.json

uv --directory python run xtrace-slice \
  --input forward.json \
  --from com.example.app.OrderService --from-line 17 \
  --to com.example.app.OrderService --to-line 23 \
  --output slice.json

# Enumerate reaching conditions
uv --directory python run reaching-conditions \
  --cfg slice.json \
  --db /tmp/program.duckdb \
  --output conditions.json

# Count paths
jq '. | length' conditions.json

# See conditions on path 0
jq '.[0].conditions' conditions.json
```
