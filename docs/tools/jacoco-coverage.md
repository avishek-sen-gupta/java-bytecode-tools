# jacoco-coverage — Report Uncovered Lines from JaCoCo XML

Parses a JaCoCo XML coverage report and emits uncovered lines as JSON, optionally filtered by package, class, and line range.

**Invocation:** `uv --directory python run jacoco-coverage [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | yes | JaCoCo XML report (typically `target/site/jacoco/jacoco.xml`) |
| `--package <path>` | no | Filter to this package (slash-separated: `com/example/app`) |
| `--class <name>` | no | Filter to this class file name (e.g. `OrderService.java`) |
| `--from-line <n>` | no | Start of line range |
| `--to-line <n>` | no | End of line range |

All filters are optional and combinable.

## Input

JaCoCo XML report. No prior tool output required.

## Output Schema

```json
{
  "sourcefiles": [
    {
      "sourcefile": "OrderService.java",
      "missed_lines": [
        { "line": 142, "missed_instructions": 3 },
        { "line": 157, "missed_instructions": 1 }
      ]
    }
  ],
  "total_uncovered_lines": 2
}
```

## Examples

```bash
# All uncovered lines
uv --directory python run jacoco-coverage \
  --input target/site/jacoco/jacoco.xml

# Filter to a class and line range
uv --directory python run jacoco-coverage \
  --input target/site/jacoco/jacoco.xml \
  --package com/example/app \
  --class OrderService.java \
  --from-line 100 --to-line 200

# Inspect
jq '.total_uncovered_lines' coverage.json
jq '.sourcefiles[0].missed_lines' coverage.json
```

## Notes

- `--class` uses JaCoCo's internal slash-separated path format for packages, but the class name itself (e.g. `OrderService.java`) without slashes
- Combine with `xtrace-slice --from-line --to-line` to cross-reference uncovered lines with CFG paths
