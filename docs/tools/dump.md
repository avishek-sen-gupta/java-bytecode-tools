# dump — Inspect Class Methods and Line Ranges

Lists every method in a class with its source line range. Use this to find the `lineStart`/`lineEnd` values needed by `cfg-root --from-line` and `reaching-conditions --to-line`.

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
  "methods": [
    {
      "method": "processOrder",
      "lineStart": 12,
      "lineEnd": 30
    }
  ]
}
```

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
