# dump — Inspect Class Methods and Line Ranges

Lists every method in a class with its source line range. Use this to find the `lineStart`/`lineEnd` values needed by `cfg-root --from C:line` and `reaching-conditions --to-line`.

**Invocation:** `scripts/bytecode.sh [--prefix <pkg>]... <classpath> dump <fully-qualified-class> [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--output <file>` | no | Write JSON to file instead of stdout |

## Input

Compiled `.class` files on the classpath. No prior tool output required.

## Output Schema

```json
{
  "class": "com.example.app.OrderService",
  "methodCount": 4,
  "methods": [
    {
      "method": "processOrder",
      "signature": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "lineStart": 17,
      "lineEnd": 23,
      "stmtCount": 10,
      "sourceLines": 6,
      "lineMap": {
        "17": 4,
        "18": 1,
        "19": 1,
        "21": 1,
        "22": 2,
        "23": 1
      }
    }
  ]
}
```

- `methodCount` — number of methods in `methods`
- `signature` — full SootUp method signature
- `stmtCount` — total bytecode statement count for the method
- `sourceLines` — number of distinct source lines the method's bytecode maps to
- `lineMap` — map from source line number (string) to the count of bytecode instructions attributed to that line

## Examples

```bash
# Print to stdout
scripts/bytecode.sh --prefix com.example. test-fixtures/classes dump com.example.app.OrderService

# Write to file
scripts/bytecode.sh --prefix com.example. test-fixtures/classes \
  dump com.example.app.OrderService --output order-service.json

# Find line range for a named method
jq '.methods[] | select(.method == "processOrder") | {method, lineStart, lineEnd}' order-service.json

# List all methods with line ranges
jq '.methods[] | {method, lineStart, lineEnd}' order-service.json

# Find the last line of a method (useful for --to-line)
scripts/bytecode.sh --prefix com.example. test-fixtures/classes \
  dump com.example.app.OrderService \
  | jq '.methods[] | select(.method == "processOrder") | .lineEnd'
```
