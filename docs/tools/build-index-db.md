# DuckDB Program Model Index

Two-step pipeline: [`build-index`](build-index.md) (Java CLI) serializes the SootUp program model to 19 TSV files; the Python tools below load and query them.

See [docs/db-index.md](../db-index.md) for the full flag reference, schema, and Python query API.

---

## build-index-db

Loads the 19 TSV files produced by `build-index` into a DuckDB database.

**Invocation:** `uv --directory python run build-index-db [options]`

| Option | Required | Description |
|--------|----------|-------------|
| `--tsv-dir <dir>` | yes | Directory containing the 19 TSV files |
| `--db <file>` | yes | Output DuckDB database path |

```bash
uv --directory python run build-index-db \
  --tsv-dir /tmp/index-tsv \
  --db /tmp/program.duckdb
```

---

## index-sanity-check

Prints row counts for key tables — quick validation that the load succeeded.

**Invocation:** `uv --directory python run index-sanity-check [options]`

| Option | Required | Description |
|--------|----------|-------------|
| `--db <file>` | yes | DuckDB database path |

```bash
uv --directory python run index-sanity-check --db /tmp/program.duckdb
```

---

## db-fw-calltree

DB-backed forward call tree. Emits the same `{nodes, calls, metadata}` flat graph schema as [`calltree`](calltree.md) but queries DuckDB instead of the JSON call graph. Use this for large codebases where the JSON call graph traversal is too slow.

**Invocation:** `uv --directory python run db-fw-calltree [options]`

| Option | Required | Description |
|--------|----------|-------------|
| `--db <file>` | yes | DuckDB database path |
| `--class <fqcn>` | yes | Entry class |
| `--method <name>` | yes | Entry method |
| `--pattern <regex>` | no | Restrict traversal to matching methods (repeatable, ORed; default: all) |
| `--max-depth <n>` | no | Stop the DFS at this depth (default: `0`, meaning unlimited) |
| `--output <file>`, `-o` | no | Write flat graph JSON to file (writes stdout if omitted) |

```bash
uv --directory python run db-fw-calltree \
  --db /tmp/program.duckdb \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
  --max-depth 5 \
  > calltree.json
```

---

## compare-calltrees

Runs both `calltree` (JSON-based) and `db-fw-calltree` (DuckDB-based) and prints a node/edge diff. Useful for validating that the DB index matches the JSON call graph.

**Invocation:** `uv --directory python run compare-calltrees [options]`

| Option | Required | Description |
|--------|----------|-------------|
| `--callgraph <file>` | yes | Call graph JSON from [`buildcg`](buildcg.md) |
| `--db <file>` | yes | DuckDB database path |
| `--class <fqcn>` | yes | Entry class |
| `--method <name>` | yes | Entry method |
| `--pattern <regex>` | no | Restrict traversal (repeatable, ORed) |
| `--max-depth <n>` | no | Stop both DFS traversals at this depth (default: `0`, meaning unlimited) |

```bash
uv --directory python run compare-calltrees \
  --callgraph callgraph.json \
  --db /tmp/program.duckdb \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
  --max-depth 5
```

---

## Not affected by `buildcg` rooted mode

`build-index` reads bytecode straight from the classpath — it never reads `callgraph.json` — so
`build-index-db`, `index-sanity-check`, and `db-fw-calltree` are structurally immune to
[`buildcg`'s root-seeded CHA](buildcg.md#rooted-mode-root-seeded-cha): there is nothing for a
rooted graph to truncate. `compare-calltrees` is the one exception in that it also takes
`--callgraph`, but only for the JSON-based half of the diff; see
[calltree.md](calltree.md#root-seeded-call-graphs) for what happens if that graph is rooted.
