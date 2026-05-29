# build-index — Serialize SootUp Program Model to TSV

Serializes the SootUp program model to 19 TSV files for DuckDB ingestion. The TSV files are then loaded by [`build-index-db`](build-index-db.md) to create a queryable database for call tree traversal and class hierarchy queries without re-parsing bytecode.

**Invocation:** `scripts/bytecode.sh [--prefix <pkg>] <classpath> build-index [options]`

## Options

See [docs/db-index.md](../db-index.md) for the full flag reference, schema, and Python query API.

## Input

Compiled `.class` files on the classpath. No prior tool output required.

## Output

19 TSV files in the specified output directory. Loaded by [`build-index-db`](build-index-db.md).

## Examples

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes \
  build-index --output-dir /tmp/index-tsv

# Then load into DuckDB
uv --directory python run build-index-db \
  --tsv-dir /tmp/index-tsv \
  --db /tmp/program.duckdb
```

## Notes

- Required by: [`build-index-db`](build-index-db.md)
- See [docs/db-index.md](../db-index.md) for the full schema and query API
