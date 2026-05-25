# Program Model Index Design

Date: 2026-05-20

## Goal

Serialize the complete SootUp program model (symbols, Jimple IR, CFG, usages) to a queryable DuckDB database, with a thin Python API layer for traversal queries. The index eliminates repeated JAR loading across tools and enables analytical queries over the full corpus without an entry-point constraint.

## Non-Goals

- No changes to existing Java tools (`xtrace`, `buildcg`, `ddg`, `reaching-conditions`). The index is additive.
- No Datalog/Soufflé integration.
- No streaming or incremental update — the index is rebuilt from scratch each run.

## Architecture

```
JARs
  └─► [Java: BuildIndexCommand]
            │ parallel class processing
            ▼
       TSV files (one per table, id column first)
            │
            ▼
  [Python: build-index-db]
            │ two-wave parallel COPY FROM
            ▼
       index.duckdb
            │
            ▼
  [Python API: index_db.py]
  callers_of(), stmts_in(), ...
```

## Two-Phase Pipeline

### Phase 1 — Java: `BuildIndexCommand`

New Picocli command in `bytecode-cli/src/main/java/tools/bytecode/cli/BuildIndexCommand.java`. Same pattern as `XtraceCommand`.

**Inputs:**
- `--input` / `-i`: application JARs (repeatable)
- `--dependency` / `-ld`: dependency JARs (repeatable)
- `--output-dir` / `-d`: directory to write TSV files
- `--scope`: `app` or `app+deps` (default: `app+deps`)

**Processing:**
1. Load JARs via `CallGraphBuilder` (existing — reuse JAR loading pattern).
2. Stream all in-scope classes via `view.getClasses().parallel()`.
3. For each class: extract symbol rows, field rows, method rows, local rows, statement rows, CFG edge rows, usage rows.
4. Rows collected per-class into local lists; merged and written serially to per-table TSV writers after parallel phase completes.
5. UUIDs generated in Java via `UUID.randomUUID()` — stable IDs travel in the TSV files.

**Reused infrastructure:**
- `StatementIdIndex` — for `stmt_id` generation (`<methodSig>#sN`)
- `JimpleStmtJsonSerializer` — for `statement.ast` JSON column
- `XtraceStmtAstSidecarBuilder` — pattern for iterating method bodies

**Output:** one TSV file per table in `--output-dir`, named `<table_name>.tsv`, tab-delimited, no header row.

### Phase 2 — Python: `build-index-db`

CLI in `python/j2ee/index/build_index_db.py`.

```bash
build-index-db --tsv-dir ./index-tsv --db ./index.duckdb
```

- Idempotent: drops and recreates all tables on each run.
- Two-wave parallel `COPY FROM` using `concurrent.futures.ThreadPoolExecutor`:
  - **Wave 1** (parallel): `clazz`, `method`, `field`
  - **Wave 2** (parallel): `class_interface`, `class_annotation`, `method_param`, `method_annotation`, `local`, `statement`, `cfg_edge`, `basic_block_edge`, `trap`, `invocation`, `invocation_arg`, `field_read`, `field_write`, `static_field_read`, `static_field_write`
- Wave ordering ensures parent tables exist before child tables are loaded (not strictly required for DuckDB without FK enforcement, but keeps the load predictable).

### Python API: `index_db.py`

`python/j2ee/index/index_db.py` — thin query layer over DuckDB. All functions accept a `duckdb.DuckDBPyConnection` and return typed dicts or lists of typed dicts. No traversal logic in callers.

```python
def callers_of(db, method_sig: str) -> list[str]
def callees_of(db, method_sig: str) -> list[str]
def stmts_in(db, method_sig: str) -> list[StatementRow]
def locals_of(db, method_sig: str) -> list[LocalRow]
def methods_of(db, class_name: str) -> list[str]
def fields_of(db, class_name: str) -> list[FieldRow]
def subclasses_of(db, class_name: str) -> list[str]   # recursive CHA via WITH RECURSIVE
def implementors_of(db, interface_name: str) -> list[str]  # CHA via class_interface join
```

Cross-table joins use **natural keys** (`method_sig`, `stmt_id`, `class_name`) — self-describing, no ID lookup needed. The `id` UUID column is for row identity and external tool references.

## Schema — 18 Tables

All tables have `id UUID` as the first column (generated in Java, written to TSV).

### Column conventions

- `method_sig`: Soot signature format `<fully.qualified.ClassName: returnType methodName(param1,param2)>` — always includes the class name, self-describing.
- `stmt_id`: `<methodSig>#sN` where N is 0-based ordinal from `StatementIdIndex`. Deterministic across repeated runs on unchanged bytecode.
- `class_name`: fully-qualified Java class name, dot-separated.
- `scope`: `app` or `dep` — populated during Java extraction based on `--scope` and which JAR the class came from.
- `ast`: JSON column (only on `statement`). DuckDB `->>` and `->` operators used for field extraction.
- Absent string values: `""` (empty string). Absent line numbers: `-1`.

---

### Symbol Tables (app + deps)

#### `clazz`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| class_name | TEXT | fully-qualified |
| superclass | TEXT | `""` for `java.lang.Object` |
| is_interface | BOOLEAN | |
| is_abstract | BOOLEAN | |
| is_enum | BOOLEAN | |
| scope | TEXT | `app` or `dep` |

#### `class_interface`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| class_name | TEXT | |
| interface_name | TEXT | |

#### `class_annotation`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| class_name | TEXT | |
| annotation_type | TEXT | |

#### `method`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| method_sig | TEXT | |
| class_name | TEXT | |
| method_name | TEXT | |
| return_type | TEXT | |
| is_static | BOOLEAN | |
| is_abstract | BOOLEAN | |
| is_native | BOOLEAN | |
| visibility | TEXT | `public`, `protected`, `private`, `""` for package |
| scope | TEXT | |

#### `method_param`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| method_sig | TEXT | |
| position | INTEGER | 0-based |
| param_type | TEXT | |

#### `method_annotation`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| method_sig | TEXT | |
| annotation_type | TEXT | |

#### `field`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| field_sig | TEXT | `<ClassName: type fieldName>` |
| class_name | TEXT | |
| field_name | TEXT | |
| field_type | TEXT | |
| is_static | BOOLEAN | |
| visibility | TEXT | |
| scope | TEXT | |

#### `local`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| method_sig | TEXT | |
| local_name | TEXT | Jimple local name, e.g. `$r1`, `$stack2` |
| local_type | TEXT | |

---

### IR/CFG Tables (app + deps)

#### `statement`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| stmt_id | TEXT | `<methodSig>#sN` |
| method_sig | TEXT | |
| ordinal | INTEGER | N in `#sN` |
| line | INTEGER | source line, `-1` if unavailable |
| stmt_kind | TEXT | `JIfStmt`, `JAssignStmt`, etc. |
| jimple | TEXT | stringified Jimple for debugging |
| ast | JSON | structured Jimple from `JimpleStmtJsonSerializer` |
| block_id | TEXT | stmt_id of block leader (= own stmt_id if this is the leader) |

#### `cfg_edge`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| method_sig | TEXT | |
| from_stmt_id | TEXT | |
| to_stmt_id | TEXT | |
| edge_kind | TEXT | `normal`, `true_branch`, `false_branch`, `exception` |

#### `basic_block_edge`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| method_sig | TEXT | |
| from_block_id | TEXT | stmt_id of from-block leader |
| to_block_id | TEXT | stmt_id of to-block leader |
| edge_kind | TEXT | same values as `cfg_edge.edge_kind` |

#### `trap`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| method_sig | TEXT | |
| exception_type | TEXT | |
| begin_stmt_id | TEXT | |
| end_stmt_id | TEXT | |
| handler_stmt_id | TEXT | |

---

### Usage Tables (app + deps)

#### `invocation`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| stmt_id | TEXT | containing statement |
| method_sig | TEXT | caller |
| invoke_kind | TEXT | `virtual`, `static`, `interface`, `special`, `dynamic` |
| target_sig | TEXT | static target (pre-dispatch) |

#### `invocation_arg`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| stmt_id | TEXT | |
| position | INTEGER | 0-based |
| arg_local | TEXT | Jimple local name |
| arg_type | TEXT | |

#### `field_read`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| stmt_id | TEXT | |
| method_sig | TEXT | containing method |
| field_sig | TEXT | |
| base_local | TEXT | receiver local name |

#### `field_write`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| stmt_id | TEXT | |
| method_sig | TEXT | |
| field_sig | TEXT | |
| base_local | TEXT | receiver local name |
| rhs_local | TEXT | right-hand-side local name |

#### `static_field_read`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| stmt_id | TEXT | |
| method_sig | TEXT | |
| field_sig | TEXT | |

#### `static_field_write`
| column | type | notes |
|--------|------|-------|
| id | UUID | PK |
| stmt_id | TEXT | |
| method_sig | TEXT | |
| field_sig | TEXT | |
| rhs_local | TEXT | |

---

## CHA Queries (no additional schema needed)

Interproc CFG via Class Hierarchy Analysis — all resolvable with recursive CTEs:

```sql
-- All concrete implementors of an interface (direct + inherited)
WITH RECURSIVE hier(class_name) AS (
  SELECT class_name FROM class_interface WHERE interface_name = ?
  UNION
  SELECT c.class_name FROM clazz c JOIN hier h ON c.superclass = h.class_name
)
SELECT class_name FROM hier WHERE class_name IN (SELECT class_name FROM clazz WHERE NOT is_abstract);

-- All virtual dispatch targets for a call
SELECT m.method_sig
FROM method m
WHERE m.method_name = ? AND m.return_type = ? -- match name+descriptor
  AND m.class_name IN (/* implementors/subclasses of receiver type */);
```

## Testing Strategy

### Java unit/integration tests

Fixture JAR: `OrderService` + `OrderRepository` already in `bytecode-analysis` test fixtures.

- `BuildIndexCommandTest`: assert all 18 TSV files are created in output dir
- `ClassRowExtractorTest`: spot-check `class.tsv` has expected `class_name`, `superclass`, `is_interface` for fixture classes
- `StatementRowExtractorTest`: assert `stmt_id` format, `stmt_kind` correct for `JIfStmt` and `JAssignStmt`, `ast` is valid JSON
- `UUIDUniquenessTest`: assert no duplicate `id` values within each TSV file
- `DeterminismTest`: run `BuildIndexCommand` twice on same fixture, assert `stmt_id` values and row counts are identical across runs (UUIDs will differ — that is expected)

> Note on determinism: random UUIDs are not identical across runs. The determinism guarantee is for `stmt_id` values (from `StatementIdIndex`), not UUID values. Tests should assert `stmt_id` stability, not UUID stability.

### Python tests

- `test_build_index_db.py`: load fixture TSVs into in-memory DuckDB (`:memory:`), assert row counts per table
- `test_index_db.py`: `callers_of`, `callees_of`, `stmts_in`, `locals_of` return expected values for fixture data
- `test_cha_queries.py`: `subclasses_of` and `implementors_of` return correct transitive results for fixture class hierarchy

### End-to-end

Run against application JARs:
1. `BuildIndexCommand` produces 18 TSV files, no errors
2. `build-index-db` produces `index.duckdb`
3. Spot-check: `SELECT count(*) FROM method` returns > 0; `SELECT * FROM invocation LIMIT 5` returns rows with valid `method_sig` format

## File Layout

```
java-bytecode-tools/
  bytecode-cli/src/main/java/tools/bytecode/cli/
    BuildIndexCommand.java            (new)
  bytecode-analysis/src/main/java/tools/bytecode/
    index/
      ClassRowExtractor.java          (new)
      MethodRowExtractor.java         (new)
      FieldRowExtractor.java          (new)
      StatementRowExtractor.java      (new — wraps JimpleStmtJsonSerializer + StatementIdIndex)
      UsageRowExtractor.java          (new)
      TsvTableWriter.java             (new — thread-safe TSV output)
  bytecode-analysis/src/test/java/tools/bytecode/
    index/
      BuildIndexCommandTest.java      (new)
      StatementRowExtractorTest.java  (new)
      ... (one test class per extractor)

python/j2ee/index/
  __init__.py
  build_index_db.py                   (new — CLI)
  index_db.py                         (new — Python API)
  schema.sql                          (new — CREATE TABLE statements)
  tests/
    test_build_index_db.py
    test_index_db.py
    test_cha_queries.py
    fixtures/
      (small TSV files for 3-4 fixture classes)
```

## Risks

### UUID non-determinism
Random UUIDs change on every run. External tools that store UUIDs from a previous index run will have stale references. Mitigation: document that UUIDs are valid only within a single index build; `stmt_id` and `method_sig` are the stable cross-run identifiers.

### SootUp parallel safety
`JavaView.getClasses()` iterates lazily. Parallel stream over it requires that `SootClass` field access is read-only after view construction. Validate with a parallel stream stress test on the fixture JAR before assuming it's safe; fall back to sequential if races are observed.

### TSV scale
app+deps produces ~108k calltree nodes. Full IR (all statements for all dep classes) could be 10-50x larger. Monitor TSV file sizes during the end-to-end test; add a `--scope app` fallback if dep extraction is prohibitively slow.

## Success Criteria

- `BuildIndexCommand` writes 18 TSV files with correct schema for app+deps JARs
- `build-index-db` loads all tables into DuckDB without errors
- `index_db.callers_of(db, sig)` returns correct callers for a known method
- `index_db.subclasses_of(db, cls)` returns correct transitive subclasses
- All Java and Python tests pass
- Existing tools (`xtrace`, `buildcg`, etc.) are unmodified
