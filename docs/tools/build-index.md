# build-index — Serialize SootUp Program Model to TSV

Serializes the SootUp program model to 19 TSV files for DuckDB ingestion. The TSV files are then loaded by [`build-index-db`](build-index-db.md) to create a queryable database for call tree traversal and class hierarchy queries without re-parsing bytecode.

**Invocation:** `scripts/bytecode.sh build-index --input <path> [options]`

`build-index` does not extend the shared `bytecode` base command, so it ignores the
top-level `--prefix`/`<classpath>` — pass the classes/jars to index directly via
`--input`.

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input`, `-i <path>` | yes | Application JAR or class directory (repeatable) |
| `--dependency`, `-ld <path>` | no | Dependency JAR (repeatable) |
| `--output-dir`, `-d <dir>` | yes | Directory to write TSV files |
| `--scope <app\|app+deps>` | no | Scope to index (default: `app+deps`) |

See [docs/db-index.md](../db-index.md) for the full schema and Python query API.

## Input

Compiled `.class` files or JARs passed via `--input`. No prior tool output required.

## Output

19 TSV files in the specified output directory. Loaded by [`build-index-db`](build-index-db.md).

## Examples

```bash
scripts/bytecode.sh build-index \
  --input test-fixtures/classes \
  --output-dir /tmp/index-tsv

# Then load into DuckDB
uv --directory python run build-index-db \
  --tsv-dir /tmp/index-tsv \
  --db /tmp/program.duckdb
```

## Notes

- Required by: [`build-index-db`](build-index-db.md)
- See [docs/db-index.md](../db-index.md) for the full schema and query API
