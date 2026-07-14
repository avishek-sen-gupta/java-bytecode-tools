# DuckDB Program Model Index

A two-step pipeline that serializes the SootUp program model to 19 TSV files and loads them into a DuckDB database. The resulting database supports fast, SQL-backed analysis: call tree traversal, class hierarchy queries, statement inspection, and data dependency lookup — without re-parsing bytecode on every query.

## Pipeline Overview

```
classpath
   │
   ▼
build-index (Java)           ──► output/tsv/*.tsv   (19 files)
   │
   ▼
build-index-db (Python)      ──► output/index.duckdb
   │
   ▼
index-sanity-check           ──► row counts to stdout
db-fw-calltree               ──► {nodes, calls, metadata} JSON (same schema as calltree)
compare-calltrees            ──► diff summary: calltree vs db-fw-calltree
```

`build-index` reads bytecode directly from the classpath (`--input`) — it never reads
`callgraph.json`. This whole pipeline (`build-index` → `build-index-db` → `index-sanity-check` /
`db-fw-calltree` / `compare-calltrees`) is therefore structurally independent of `buildcg`'s
[rooted mode](tools/buildcg.md#rooted-mode-root-seeded-cha): there is no `callgraph.json` input
for a root-seeded graph to silently truncate. `compare-calltrees` does take a `--callgraph` flag,
but only to diff against `calltree`'s JSON-based traversal — feeding it a rooted graph there
produces the same refusal `calltree` would give (see [calltree.md](tools/calltree.md#root-seeded-call-graphs)),
it just doesn't affect the DuckDB side of the comparison.

The convenience script `scripts/build-index.sh` runs steps 1–3 end to end.

---

## Step 1 — Extract TSVs (`build-index`)

Java subcommand. Runs SootUp over the app classpath, emits 19 TSV files.

```bash
java -Xmx4g \
  -cp bytecode-cli-1.0-SNAPSHOT.jar:dependency/* \
  org.mojo.tools.bytecode.cli.CLI \
  <first-app-entry> \
  build-index \
  -i <app-entry> [-i <app-entry> ...] \
  [-ld <dep-jar> ...] \
  -d <output-tsv-dir> \
  --scope app
```

**Options:**

| Flag | Required | Description |
|------|----------|-------------|
| `-i / --input` | yes (repeatable) | Application JAR or class directory to analyze |
| `-ld / --dependency` | no (repeatable) | Dependency JAR for type resolution only — not indexed |
| `-d / --output-dir` | yes | Directory to write TSV files |
| `--scope` | no | `app` (only app classes) or `app+deps` (default) |

**Note:** The `<first-app-entry>` positional before `build-index` is the base classpath required by the CLI runner. In practice it duplicates the first `-i` entry — see `build-index.sh` for the exact invocation pattern.

**TSV files produced (19):**

| File | Content |
|------|---------|
| `clazz.tsv` | Classes: id, class_name, superclass, is_interface, is_abstract, is_enum, scope |
| `class_interface.tsv` | Class → interface links |
| `class_annotation.tsv` | Class → annotation links |
| `method.tsv` | Methods: sig, class_name, name, return_type, is_static, is_abstract, is_native, visibility, scope |
| `method_param.tsv` | Method parameter types with position |
| `method_annotation.tsv` | Method → annotation links |
| `field.tsv` | Fields: sig, class_name, name, type, is_static, visibility, scope |
| `local.tsv` | Local variables per method |
| `statement.tsv` | Jimple statements: ordinal, line, stmt_kind, jimple text, AST JSON, block_id |
| `cfg_block_edge.tsv` | Block-level CFG edges: from_block_id, to_block_id, kind (`normal`\|`trap`), label (`T`\|`F`\|empty) |
| `cfg_trap.tsv` | Exception handler regions: exception_type, handler_block_id |
| `cfg_trap_covers.tsv` | Which blocks each trap handler covers: handler_block_id → covered_block_id |
| `trap.tsv` | Raw SootUp trap regions: begin/end/handler stmt IDs |
| `invocation.tsv` | Method-call edges: caller sig → callee sig, invoke kind |
| `invocation_arg.tsv` | Per-call argument expressions |
| `field_read.tsv` | Field read accesses per statement |
| `field_write.tsv` | Field write accesses per statement |
| `static_field_read.tsv` | Static field reads |
| `static_field_write.tsv` | Static field writes |

---

## Step 2 — Load into DuckDB (`build-index-db`)

```bash
uv --directory python run build-index-db \
  --tsv-dir <output-tsv-dir> \
  --db <path/to/output.duckdb>
```

Drops existing tables, recreates the schema, and loads all 19 TSV files sequentially.

---

## Step 3 — Validate (`index-sanity-check`)

```bash
uv --directory python run index-sanity-check --db <path/to/output.duckdb>
```

Prints row counts for key tables to stdout. Non-zero counts confirm the load succeeded.

---

## End-to-End Script

`scripts/build-index.sh` wraps all three steps:

```bash
./scripts/build-index.sh <app-classpath> [<dep-classpath>]
```

- `app-classpath` — colon-separated app JARs / class directories  
- `dep-classpath` — (optional) colon-separated dependency JARs for type resolution

Outputs to `output/index.duckdb` and `output/tsv/`.

---

## DB-Backed Call Tree (`db-fw-calltree`)

Replaces `calltree` for large codebases where loading the full JSON call graph is slow. Reads the call graph directly from the DuckDB index. Produces identical `{nodes, calls, metadata}` output.

```bash
uv --directory python run db-fw-calltree \
  --db <path/to/index.duckdb> \
  --class <FQCN> \
  --method <method-name> \
  [--pattern <regex>] \
  [--max-depth <N>] \
  [--output <file.json>]
```

**Options:**

| Flag | Description |
|------|-------------|
| `--db` | DuckDB index file path |
| `--class` | Fully-qualified class name of the entry point |
| `--method` | Method name (partial match; first overload wins with a warning) |
| `--pattern` | Regex to restrict in-scope class names (repeatable, OR'd); default: all |
| `--max-depth` | Stop DFS at this depth (default: unlimited) |
| `--output` | Write JSON to file instead of stdout |

Output schema is identical to `calltree`: `{nodes, calls, metadata}`.

---

## Call Tree Comparison (`compare-calltrees`)

Runs both `calltree` (JSON call graph) and `db-fw-calltree` (DuckDB) on the same entry point and prints a node/edge diff. Useful for validating that the DB index matches the call graph.

```bash
uv --directory python run compare-calltrees \
  --callgraph <callgraph.json> \
  --db <index.duckdb> \
  --class <FQCN> \
  --method <method-name> \
  [--pattern <regex>] \
  [--max-depth <N>]
```

Output:

```
============================================================
Entry: com.example.app.OrderService.processOrder
============================================================

NODES
  calltree     :    142
  db-calltree  :    142
  common       :    142
  only in fw   :      0
  only in db   :      0

EDGES
  calltree     :    189
  db-calltree  :    189
  ...
```

Any nodes/edges that appear in only one source are listed by name.

---

## Python Query API (`db_index.index_db`)

Low-level query functions for use in Python analysis scripts. All accept a `duckdb.DuckDBPyConnection`.

```python
import duckdb
from org.mojo.tools.db_index.index_db import (
    callers_of, callees_of, stmts_in, locals_of,
    methods_of, fields_of, subclasses_of, implementors_of,
)

db = duckdb.connect("output/index.duckdb", read_only=True)
```

| Function | Signature | Returns |
|----------|-----------|---------|
| `callers_of` | `(db, method_sig)` | `list[str]` — all method sigs that call the given method |
| `callees_of` | `(db, method_sig)` | `list[str]` — all method sigs called by the given method |
| `stmts_in` | `(db, method_sig)` | `list[StatementRow]` — Jimple statements ordered by ordinal |
| `locals_of` | `(db, method_sig)` | `list[LocalRow]` — local variables |
| `methods_of` | `(db, class_name)` | `list[str]` — method sigs declared in the class |
| `fields_of` | `(db, class_name)` | `list[FieldRow]` — field descriptors |
| `subclasses_of` | `(db, class_name)` | `list[str]` — full transitive subclass hierarchy |
| `implementors_of` | `(db, interface_name)` | `list[str]` — all classes that implement the interface (transitively, including subclasses) |

`StatementRow` fields: `stmt_id`, `method_sig`, `ordinal`, `line`, `stmt_kind`, `jimple`, `ast`, `block_id`.

`stmt_kind` values are Jimple statement type names: `JAssignStmt`, `JIfStmt`, `JInvokeStmt`, `JReturnStmt`, etc. — see `StmtKind` in `db_index/index_db.py`.

---

## Schema

The full SQL schema is in `python/org/mojo/tools/db_index/schema.sql`. Key tables:

- `clazz` — one row per class/interface
- `method` — one row per method
- `invocation` — one row per call site (many-to-many between methods)
- `statement` — one row per Jimple statement with its `block_id`
- `cfg_block_edge` — block-level CFG edges with kind (`normal`/`trap`) and branch label (`T`/`F`/NULL)
- `cfg_trap` — one row per exception handler: exception type and handler block ID
- `cfg_trap_covers` — which blocks each trap handler guards
- `field`, `local`, `trap` — supporting tables
