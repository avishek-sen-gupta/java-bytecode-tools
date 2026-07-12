# xtrace-validate — Validate Semantic Graph Output

Validates semantic graph output produced by [`xtrace-semantic`](xtrace-semantic.md). Exits non-zero if validation fails.

**Invocation:** `uv --directory python run xtrace-validate [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | Semantic graph JSON (reads stdin if omitted) |
| `--output <file>` | no | Write the (unchanged) input JSON here on success (writes stdout if omitted) |

## Input

`xtrace-semantic` output — semantic graph JSON.

## Output

On success (no violations), the input JSON is passed through **unchanged** to stdout (or
`--output`) — this makes `xtrace-validate` safe to splice into the middle of a pipeline purely
for its side effect (a non-zero exit / stderr violations on failure), without altering the data
flowing to the next stage:

```bash
uv --directory python run xtrace-slice --expand-refs --input forward.json \
  | uv --directory python run xtrace-semantic \
  | uv --directory python run xtrace-validate \
  | uv --directory python run xtrace-semantic-to-dot --output trace.svg
```

Violations are logged to stderr, one per line, in the form:

```
[kind] method:node_id — message
```

for example:

```
[dangling_edge_ref] OrderService.processOrder:nBOGUS — Edge references non-existent node 'nBOGUS' (to)
[non_branch_edge_violation] OrderService.processOrder:n0 — Non-branch node has 2 outgoing edges, expected at most 1
```

Method-level violations (no specific node, e.g. a leaf node carrying forbidden graph fields)
omit the `:node_id` suffix and print as `[kind] method — message`.

## Examples

```bash
uv --directory python run xtrace-validate --input semantic.json

# Piped
uv --directory python run xtrace-slice --expand-refs --input forward.json \
  | uv --directory python run xtrace-semantic \
  | uv --directory python run xtrace-validate
```
