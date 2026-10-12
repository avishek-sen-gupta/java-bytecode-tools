# xtrace-source-enrich — Add Java source text to semantic graph nodes

Want the actual statement on each node, not just a line number? `xtrace-source-enrich` adds a
`source` field to every [`xtrace-semantic`](xtrace-semantic.md) node: the Java statement at that
line, collapsed to one line and truncated to 120 characters.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. test-fixtures/classes cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder --cfg-output forward.json
uv run --project python xtrace-slice --expand-refs --input forward.json \
  --to com.example.app.JdbcOrderRepository \
  | uv run --project python xtrace-semantic \
  | uv run --project python xtrace-source-enrich --source-dir test-fixtures/src --output enriched.json
jq '[.nodes[] | {lines, source}]' enriched.json
```

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | Semantic graph JSON. Reads stdin if omitted. |
| `--output <file>` | Write the enriched graph here instead of stdout. |
| `--source-dir <dir>` | A Java source root. Repeatable; combines with `--source-root` results. |
| `--source-root <dir>` | Walk this directory for source roots matching `--source-pattern`. Repeatable. |
| `--source-pattern <glob>` | The pattern `--source-root` looks for. Default `src/main/java`; use e.g. `*/src` for other layouts. |

At least one of `--source-root` and `--source-dir` is required.

## Output

The input graph, with `source` added in place to every node that has a statement at its line:

```json
{ "id": "n0", "lines": [17], "kind": "plain", "label": ["L17"],
  "className": "com.example.app.OrderService",
  "source": "String order = repo.findById(id);" }
```

Placeholder `Rn` nodes and other nodes with no statement at their line get no `source`.

## Known limitations

- **Unresolved classes and lines are silent at the default log level.** Per-file `[parsed]`,
  `[not-found]` and `[no-stmt]` messages, and the end summary, are logged at DEBUG.

## Related tools

- [`xtrace-semantic`](xtrace-semantic.md) — produces the input.
- [`xtrace-src-flat-paths`](xtrace-src-flat-paths.md) — source text along each path instead.
