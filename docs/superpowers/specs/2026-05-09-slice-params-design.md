# sliceParams Metadata for Slice Tool Output

## Goal

Add a `sliceParams` key to the output envelope of `ftrace-inter-slice` and `ftrace-intra-slice` so downstream tools can determine which slice parameters were used without requiring the user to re-specify them.

## Architecture

Both slice tools already emit `{"trace": ..., "refIndex": ...}`. This change adds an optional `sliceParams` dict alongside those keys. The key is purely additive — downstream tools (`ftrace-expand-refs`, `ftrace-semantic`, `ftrace-semantic-to-dot`, `ftrace-validate`) access `trace` and/or `refIndex` and ignore unknown keys.

## Output Shape

```json
{
  "sliceParams": {
    "fromClass": "com.example.OrderService",
    "fromLine": 17,
    "toClass": "com.example.JdbcOrderRepository",
    "toLine": 42
  },
  "trace": { "..." },
  "refIndex": { "..." }
}
```

## Field Rules

### ftrace-inter-slice

| Field | Source | Present when |
|-------|--------|-------------|
| `fromClass` | `--from` flag | `--from` supplied |
| `fromLine` | `--from-line` flag | `--from-line` supplied and non-zero |
| `toClass` | `--to` flag | `--to` supplied |
| `toLine` | `--to-line` flag | `--to-line` supplied and non-zero |

Only supplied fields are included. A `--from`-only slice produces `{"fromClass": "...", "fromLine": N}` with no `toClass`/`toLine`.

### ftrace-intra-slice

| Field | Source | Present when |
|-------|--------|-------------|
| `fromClass` | Extracted from `--method` signature | Always |
| `fromLine` | `--from-line` flag | Always (required) |
| `toClass` | Extracted from `--method` signature | Always |
| `toLine` | `--to-line` flag | Always (required) |
| `method` | `--method` flag | Always (required) |

The owning class is extracted from the method signature format `<pkg.Class: ReturnType methodName(args)>`.

## Testing

- `ftrace-inter-slice`: test `sliceParams` present with correct values for `--from`+`--to`, and test `--from`-only produces no `toClass`/`toLine`.
- `ftrace-intra-slice`: test `sliceParams` present with correct values including `method` and derived class.
