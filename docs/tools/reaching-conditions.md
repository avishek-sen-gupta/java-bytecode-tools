# reaching-conditions — Enumerate Branch Conditions to a Sink Line

Enumerates every path from a slice's source to sink line and reports the branch
conditions accumulated on each path. Useful for answering "under what conditions is
this line reachable?".

This is a Python tool, not a Java CLI subcommand — it consumes a `xtrace-slice` artifact
plus the reaching-conditions IR sidecar (from [`cfg-root --ir-output`](cfg-root.md#the---ir-output-sidecar))
instead of running against bytecode directly.

**Invocation:** `uv run --project python reaching-conditions --cfg <file> --ir <file> [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--cfg <file>` | yes | `xtrace-slice` output JSON (must contain `sliceParams`, `trace.blocks`, `trace.edges`) |
| `--ir <file>` | yes | IR sidecar JSON from [`cfg-root --ir-output`](cfg-root.md#the---ir-output-sidecar) |
| `--max-paths <n>` | no | Cap on paths explored (default: `0` = unlimited) |
| `--output <file>` | no | Write JSON to file instead of stdout |

## Input

- A `xtrace-slice` artifact with `sliceParams.fromLine`/`sliceParams.toLine` and
  `trace.blocks`/`trace.edges`
- The `--ir-output` sidecar from `cfg-root`, keyed by `stmtId`, used to look up IR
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
# Build the whole-program call graph, then a rooted cfg-root run that also emits
# the IR sidecar
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. test-fixtures/classes \
  cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService --from-method processOrder \
  --cfg-output forward.json --ir-output ir.json

# Intraprocedural-slice from processOrder's entry (line 17) to the sink line (23) —
# --from and --to are the same class
uv run --project python xtrace-slice \
  --input forward.json \
  --from com.example.app.OrderService --from-line 17 \
  --to com.example.app.OrderService --to-line 23 \
  --output slice.json

# Enumerate reaching conditions
uv run --project python reaching-conditions \
  --cfg slice.json \
  --ir ir.json \
  --output conditions.json

# Count paths
jq '. | length' conditions.json

# See conditions on path 0
jq '.[0].conditions' conditions.json
```
