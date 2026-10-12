# xtrace-validate — Check a semantic graph's structure

Is this semantic graph well-formed? `xtrace-validate` checks the invariants of
[`xtrace-semantic`](xtrace-semantic.md) output, exits non-zero on a violation, and passes valid
input through unchanged — so it can sit in the middle of a pipeline.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. test-fixtures/classes cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder --cfg-output forward.json
uv run --project python xtrace-slice --expand-refs --input forward.json \
  --to com.example.app.JdbcOrderRepository \
  | uv run --project python xtrace-semantic \
  | uv run --project python xtrace-validate \
  | uv run --project python xtrace-semantic-to-dot --output trace.svg
```

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | Semantic graph JSON. Reads stdin if omitted. |
| `--output <file>` | On success, write the unchanged input here instead of stdout. |

## Output

On success, the input unchanged. On failure, exit non-zero with one violation per stderr line:

```text
[dangling_edge_ref] OrderService.processOrder:nBOGUS — Edge references non-existent node 'nBOGUS' (to)
[non_branch_edge_violation] OrderService.processOrder:n0 — Non-branch node has 2 outgoing edges, expected at most 1
```

Method-level violations (no node) omit `:node_id`: `[kind] method — message`.

## Related tools

- [`xtrace-semantic`](xtrace-semantic.md) — produces the input, and defines the node kinds checked.
- [`xtrace-semantic-to-dot`](xtrace-semantic-to-dot.md) — the usual next step.
