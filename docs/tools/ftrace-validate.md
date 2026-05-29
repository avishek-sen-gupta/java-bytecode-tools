# ftrace-validate — Validate Semantic Graph Output

Validates semantic graph output produced by [`ftrace-semantic`](ftrace-semantic.md). Exits non-zero if validation fails.

**Invocation:** `uv --directory python run ftrace-validate [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | Semantic graph JSON (reads stdin if omitted) |

## Input

`ftrace-semantic` output — semantic graph JSON.

## Examples

```bash
uv --directory python run ftrace-validate --input semantic.json

# Piped
uv --directory python run xtrace-slice --expand-refs --input forward.json \
  | uv --directory python run ftrace-semantic \
  | uv --directory python run ftrace-validate
```
