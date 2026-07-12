# xtrace-source-enrich — Add Java Source Text to Semantic Graph Nodes

Adds a `source` field to every semantic graph node containing the collapsed single-line text of the Java statement at that node's source line (truncated to 120 characters). Useful for producing human-readable graph output without a separate source lookup step.

**Invocation:** `uv --directory python run xtrace-source-enrich [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | Semantic graph JSON (reads stdin if omitted) |
| `--output <file>` | no | Write enriched semantic graph JSON to file (writes stdout if omitted) |
| `--source-root <dir>` | no* | Walk DIR and discover source roots matching `--source-pattern` (repeatable) |
| `--source-pattern <glob>` | no | Glob pattern used by `--source-root` discovery (default: `src/main/java`) |
| `--source-dir <dir>` | no* | Explicit Java source root (repeatable; combined with any `--source-root` results) |
| `--db <path>` | no | DuckDB database path for Jimple-text lookup on branch nodes |

\* At least one of `--source-root` or `--source-dir` is required.

## Input

`xtrace-semantic` output — semantic graph JSON.

## Output Schema

Same recursive `MethodSemanticCFG` structure as [`xtrace-semantic`](xtrace-semantic.md) output
(or a flat `{nodes, edges, ...}` graph if that's what's passed in), with a `source` field added
in place to each node that has a resolved statement at its line:

```json
{
  "nodes": [
    {
      "id": "n0",
      "lines": [17],
      "kind": "plain",
      "label": ["L17"],
      "className": "com.example.app.OrderService",
      "stmtId": "<com.example.app.OrderService: java.lang.String processOrder(int)>#s0",
      "source": "String order = repo.findById(id);"
    }
  ]
}
```

Note `lines` (a list) and `className`, not `line`/`class` — see
[`xtrace-semantic`](xtrace-semantic.md) for the full node shape this tool enriches. Nodes with
no statement at their line (e.g. placeholder `Rn` nodes) are left without a `source` field.

Progress is logged to stderr at DEBUG level: `[parsed]` per file loaded, `[not-found]` per missing class, `[no-stmt]` per node with no statement at the given line, and a summary at the end.

## Examples

```bash
# Standard Maven multi-module project
uv --directory python run xtrace-source-enrich \
  --input semantic.json \
  --output semantic-enriched.json \
  --source-root /path/to/project

# Non-standard layout (src/ directly, not src/main/java)
uv --directory python run xtrace-source-enrich \
  --input semantic.json \
  --output semantic-enriched.json \
  --source-root /path/to/project \
  --source-pattern "*/src"

# Explicit source dirs (multi-module)
uv --directory python run xtrace-source-enrich \
  --input semantic.json \
  --output semantic-enriched.json \
  --source-dir /path/to/module-a/src/main/java \
  --source-dir /path/to/module-b/src/main/java
```
