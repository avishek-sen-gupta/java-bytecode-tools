# reaching-conditions — Enumerate Branch Conditions to a Sink Line

Enumerates every DFS path from a method's entry to a given sink line and reports the branch conditions accumulated on each path. Useful for answering "under what conditions is this line reachable?".

**Invocation:** `scripts/bytecode.sh [--prefix <pkg>] <classpath> reaching-conditions [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--from <fqcn>` | yes | Fully-qualified class name |
| `--method <name>` | yes | Method name |
| `--to-line <n>` | yes | Sink line number |
| `--output <file>` | no | Write JSON to file instead of stdout |

## Input

Compiled `.class` files on the classpath. No prior tool output required. Use [`dump`](dump.md) to find line numbers.

## Output Schema

JSON array, one object per distinct path:

```json
[
  {
    "path_index": 0,
    "conditions": [
      {
        "type": "explicit",
        "jimple": "if $z0 == 0 goto label1",
        "source": "if $z0 == 0 goto label1",
        "polarity": "true",
        "class": "com.example.app.OrderService",
        "line": 27
      },
      {
        "type": "implicit_null",
        "jimple": "$r1 = order.<Order: String id>",
        "source": "order",
        "polarity": "not_null",
        "class": "com.example.app.OrderService",
        "line": 34
      }
    ]
  }
]
```

### Condition types

| `type` | `polarity` values | Description |
|--------|-------------------|-------------|
| `explicit` | `"true"`, `"false"` | A `JIfStmt` branch; polarity indicates whether the branch was taken |
| `implicit_null` | `"not_null"` | A field dereference that implicitly requires the receiver to be non-null |

Every condition includes `class` (fully-qualified declaring class) and `line` (source line number).

## Examples

```bash
# Find all paths to line 42 of processOrder
scripts/bytecode.sh --prefix com.example. test-fixtures/classes \
  reaching-conditions \
  --from com.example.app.OrderService \
  --method processOrder \
  --to-line 42 \
  --output conditions.json

# Find the last line first using dump
scripts/bytecode.sh --prefix com.example. test-fixtures/classes \
  dump com.example.app.OrderService \
  | jq '.methods[] | select(.method == "processOrder") | .lineEnd'

# Count paths
jq '. | length' conditions.json

# See conditions on path 0
jq '.[0].conditions' conditions.json
```
