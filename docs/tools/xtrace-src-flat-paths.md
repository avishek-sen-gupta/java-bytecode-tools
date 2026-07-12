# xtrace-src-flat-paths — Enumerate Execution Paths with Source Text

Enumerates all source-to-sink execution paths through a sliced CFG, producing source-enriched step sequences with branch outcome indicators. Inlines child method steps at call sites for interprocedural paths.

**Invocation:** `uv --directory python run xtrace-src-flat-paths [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | Sliced CFG envelope JSON (reads stdin if omitted) |
| `--output <file>` | no | Write paths JSON to file (writes stdout if omitted) |
| `--source-root <dir>` | no* | Walk DIR and discover source roots matching `src/main/java` (repeatable) |
| `--source-dir <dir>` | no* | Explicit Java source root (repeatable) |
| `--max-paths <n>` | no | Cap the number of enumerated paths |

\* `--source-root` and `--source-dir` are mutually exclusive; one is required.

## Input

`xtrace-slice` output — `{ sliceParams, trace, refIndex }` envelope. Requires `sliceParams` to
be present and non-empty; errors out otherwise. See the [`xtrace-slice`](xtrace-slice.md) notes
on when `sliceParams` is populated (only when `--from`/`--to` are supplied — an
`--expand-refs`-only invocation is not sufficient input for this tool).

## Output Schema

```json
{
  "sliceParams": {
    "fromClass": "com.example.app.OrderService",
    "fromLine": 17,
    "toClass": "com.example.app.JdbcOrderRepository",
    "toLine": 7
  },
  "paths": [
    {
      "steps": [
        {
          "line": 17,
          "class": "com.example.app.OrderService",
          "source": "Order o = repo.findById(id);"
        },
        {
          "line": 18,
          "class": "com.example.app.OrderService",
          "source": "if (o != null) {",
          "branchOutcome": "True"
        },
        {
          "line": 7,
          "class": "com.example.app.JdbcOrderRepository",
          "source": "return jdbc.query(sql, id);"
        }
      ]
    }
  ]
}
```

- Branch steps include `branchOutcome` (`"True"` or `"False"`)
- Non-branch steps omit `branchOutcome`

## Examples

```bash
uv --directory python run xtrace-src-flat-paths \
  --source-root /path/to/project \
  --input sliced.json \
  --output paths.json

# Piped from xtrace-slice
uv --directory python run xtrace-slice --expand-refs \
  --to com.example.app.JdbcOrderRepository \
  --input forward.json \
  | uv --directory python run xtrace-src-flat-paths \
      --source-root /path/to/project \
      --output paths.json

# Inspect
jq '.paths | length' paths.json
jq '.paths[0].steps[:5]' paths.json
jq '[.paths[].steps[] | select(.branchOutcome)] | length' paths.json
```
