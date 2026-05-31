# xtrace-validate — Validate Semantic Graph Output

Validates semantic graph output produced by [`xtrace-semantic`](xtrace-semantic.md). Exits non-zero if validation fails.

**Invocation:** `uv --directory python run xtrace-validate [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | Semantic graph JSON (reads stdin if omitted) |

## Input

`xtrace-semantic` output — semantic graph JSON.

## Examples

```bash
uv --directory python run xtrace-validate --input semantic.json

# Piped
uv --directory python run xtrace-slice --expand-refs --input forward.json \
  | uv --directory python run xtrace-semantic \
  | uv --directory python run xtrace-validate
```
