# cfg-root: Rooted-Only Rework + DB Path Removal — Design

**Date:** 2026-07-24
**Status:** Approved for planning

## Problem

Whole-program `cfg-index` OOMs on large codebases. On an 85k-class production corpus it exhausts a
12 GB heap, and separately its runtime is dominated by SootUp's type-hierarchy work (`subtypesOf`
misses computing enormous subtype sets during `TypeAssigner`). Diagnosis (JFR, 95,906-method corpus)
attributed the memory to three whole-program-sized structures held at once — every parsed body
(SootUp's non-evicting `FullCache`), every `MethodCfg` result, and the whole-program `calleeMap` —
plus the fact that nothing evicts bodies once touched.

We explored bounding memory in place (LRU eviction) and process-per-shard map-reduce. Both are real
but costly: eviction correctness depends on SootUp internals we can't guarantee, and process-per-shard
pays SootUp's whole-classpath hierarchy scan **once per shard** (it can't be sharded — `ViewTypeHierarchy`
scans the entire view on first query, and `getClasses()` force-resolves the whole classpath).

The decisive realization made both moot: **nothing actually needs the whole-program index.** Every
real consumer is rooted or sliced.

- `xtrace-slice` only expands `ref` nodes that appear in *its* trace — a bounded set from one entry point.
- `cfg-root` (the current Python tool) already discards everything not reachable from the root
  (`collect_reachable`) before anything reaches `xtrace-slice`.

So today's pipeline builds the entire program's CFGs and then throws almost all of them away:

```
buildcg → cfg-index (WHOLE PROGRAM ← the OOM) → cfg-root --from X (keeps only reachable) → xtrace-slice
```

A **forward-rooted** `cfg-index --from X` already produces exactly the reachable-from-X set — verified
equivalent to whole-program-then-pruned ("0 missing, 0 extra"; `RootedDiscovery` never emits `cycle`
specifically so the two match). Building rooted from the start makes the OOM structurally impossible:
the whole program is never materialized.

Separately, the DuckDB **program-model DB** (`build-index` + `db_index/`) was an experiment in
serializing SootUp analysis "for a scenario that may or may not come." It is unsustainable
maintenance — externalized SootUp state, extra Java + Python infra — and is being removed.

## Design

Collapse `cfg-index` (whole + rooted) and the Python `cfg-root` into **one rooted-only Java command
named `cfg-root`**, and delete the DB path entirely.

### End state

**`cfg-root`** (Java, was `cfg-index`)
- `--from` is **mandatory**. Whole-program mode is gone.
- Emits the `{trace, refIndex}` envelope directly (absorbing the Python `cfg-root`'s job), where
  `trace` is the root method's `MethodCfg` entry plus `fromClass`/`fromLine`, and `refIndex` is the
  reachable set **excluding the root** — mirroring the current `build_envelope` (cfg_root.py:126,
  which keeps root out of `refIndex` so a recursive call to root stays an unexpandable leaf).
- Bounded by the reachable set, not the program → no OOM, and the hierarchy `scanView` floor is paid
  once for a small body set.
- Under `--with-ir` (default off), enriches each statement with inline IR fields (see below) for
  `reaching-conditions`.

**`xtrace-slice`** — **unchanged**. Consumes the envelope; expands the tree lazily via `expand_refs`.
It keeps whole block dicts through slicing (`slice_blocks`) and never touches per-statement fields,
so inline IR flows through the slice untouched — no code change needed to carry it.

**`reaching-conditions`** — same algorithm; its IR source changes from the DuckDB (`--db`,
`stmts_in`) to the **inline IR fields already present on the sliced artifact's statements**. Drops
its `--db` argument, its stmtId→row join, and its `duckdb` and `db_index.index_db` imports.

### Inline IR (re-sourcing reaching-conditions from SootUp)

`reaching-conditions` needs three SootUp-derived fields per statement, keyed by `stmtId`: `jimple`
(text), `ast` (a **structured** expression object it walks via `.get("condition")`/`.get("base")`/…),
and `stmt_kind`. These are exactly what `StatementRowExtractor` + `JimpleStmtJsonSerializer` already
produce from SootUp `Stmt` objects to populate the DB's `statement` table.

The DB was only ever a cache of this. Collapse the path:

```
was:  SootUp → StatementRowExtractor → TSV → DuckDB → stmts_in() → (join by stmtId) → reaching-conditions
now:  SootUp → StatementRowExtractor → inline stmt fields in the envelope → (slice) → reaching-conditions
```

Under `--with-ir`, each statement in the envelope's blocks grows from `{stmtId, line}` to
`{stmtId, line, jimple, ast, stmtKind}`, reusing `StatementRowExtractor`/`JimpleStmtJsonSerializer`
unchanged. `ast` is emitted as the structured object, not flattened text. Because the fields ride on
the statements, they flow through `xtrace-slice` automatically and arrive on the **sliced** artifact
pruned to exactly the kept statements — so `reaching-conditions` reads them straight off
`block.stmts`, with no second file and no join.

The flag keeps the two paths cleanly separated: lean CFG (`{stmtId, line}`, the shape Task 1's
`toSourceLines` deliberately produces) by default for `xtrace-slice`-only use; IR-augmented only when
`reaching-conditions` needs it. Bounded regardless, since `cfg-root` is rooted.

### What is deleted

- Whole-program cfg-index: `CfgIndexCommand.runWholeProgram`, `indexProjectMethods`,
  `ForwardTracer.writeCfgIndex`.
- Python `cfg-root` (`cfg_root.py`) — envelope logic absorbed into Java; `--db` reconstruction path
  gone with it.
- The DB path: `BuildIndexCommand` (`build-index`), `IndexBuilder`, `TsvTableWriter`,
  `CfgBlockRowExtractor`/`UsageRowExtractor` (DB-only), `schema.sql`, the `db_index/` Python package
  (`index_db`, `build_index_db`, `calltree_loader`, `db_fw_calltree`, `compare_calltrees`,
  `sanity_check`), the `scripts/build-index.sh` launcher, DB e2e tests
  (`test_db_json_calltree_parity.sh`, DB assertions in others), and `docs/tools/db-index.md`.

### What survives, relocated

- `StatementRowExtractor` + `JimpleStmtJsonSerializer` — the SootUp-`Stmt`→`{jimple, ast, stmtKind}`
  extraction. Repurposed from TSV-row emission to inline per-statement fields in the envelope. Keep
  the extraction, drop the DuckDB.

## Units (independently committable, in order)

1. **`cfg-root` = rooted cfg-index + envelope emission.** Make `--from` mandatory, emit
   `{trace, refIndex}` (root as `trace`, reachable-minus-root as `refIndex`), rename the command
   `cfg-index` → `cfg-root`, delete whole-program mode, delete Python `cfg-root`. Update
   `xtrace-slice`'s upstream wiring. Guard: `xtrace-slice` still consumes the output; existing
   cfg-index/cfg-root e2e tests re-pointed and green.
2. **Inline IR + reaching-conditions re-sourcing.** `cfg-root` gains `--with-ir` (default off); under
   it, reuse `StatementRowExtractor`/`JimpleStmtJsonSerializer` to enrich each envelope statement with
   `{jimple, ast, stmtKind}`. Switch `reaching-conditions` from `--db`/`stmts_in` to reading those
   fields off the sliced artifact's statements (drop the join). Guard: `reaching-conditions` e2e
   produces identical reaching-condition output from the inline fields as it did from the DB.
3. **Delete the orphaned DB path.** Remove `build-index`, `IndexBuilder`, `TsvTableWriter`, DB-only
   extractors, `db_index/`, `schema.sql`, `scripts/build-index.sh`, DB e2e tests, `db-index.md`.
   Must land *after* unit 2 — reaching-conditions depends on `db_index` until then.
4. **Docs / CLI / tool-order sweep.** `cfg-index.md` → `cfg-root.md` (rewritten rooted-only), delete
   `cfg-root.md` (Python) content into it, update `tool-order.md`, `CHEATSHEET.md`, `README.md`,
   `buildcg.md` consumer lists, CLI subcommand help/`CLI.java` banner.

**Ordering is load-bearing:** unit 2 before unit 3, or `reaching-conditions` breaks in the gap
(`reaching_conditions.py` imports `StatementRow, stmts_in` from `db_index.index_db` until re-sourced).

## Verification

- **Equivalence (unit 1):** for a fixture root, `cfg-root --from X` output must equal the old
  `cfg-index (whole) | cfg-root --from X` envelope, compared order-insensitively (refIndex keyed by
  signature; key order is not significant). Prove the check can fail (corrupt one entry → non-zero)
  before trusting a clean pass; report counts with denominators.
- **reaching-conditions parity (unit 2):** the reaching conditions computed from the inline IR fields
  must match those computed from the DB for the same slice, field for field — not just "runs without
  error." This is the gate that the IR re-sourcing is faithful; it must be shown failing against
  deliberately corrupted inline IR first.
- **No orphans (unit 3):** after deletion, `grep -rn db_index python` returns nothing outside
  removed files; Java builds with no references to the deleted index classes; full E2E suite
  (`test-fixtures/run-e2e.sh`) green.
- **Memory (whole effort):** `cfg-root --from X` on the 85k-class corpus completes in a bounded heap
  where whole-program cfg-index OOMed — the original motivation, confirmed end-to-end.

## Non-goals / out of scope

- **Sink-rooted (backward/ancestor) CFG trees.** Not built now. The design does not foreclose it: a
  future "build CFGs for a given signature set" generalization (set computed forward or backward from
  the call graph) would subsume rooted `cfg-root`. Explicitly deferred.
- **Streaming / sharded / LRU-evicting whole-program cfg-index.** Made unnecessary by removing the
  whole-program path. Abandoned.
- **The `[buildcg]` log prefix in `CachingTypeHierarchy`** (misleading during a rooted run) — cosmetic,
  not required here.
- **Task 1's `toSourceLines`** (committed, `0978388`) stays; it is orthogonal and still used by the
  rooted `buildFrame` path.

## Risks

- **`ast` fidelity.** `reaching-conditions` walks `ast` as a structured object. The inline field must
  carry `JimpleStmtJsonSerializer`'s structure faithfully as JSON; a flattened/stringified `ast`
  would silently break reaching-conditions. The unit-2 parity gate is what catches this.
- **Hidden whole-program cfg-index consumers.** Plan assumes only the (deleted) Python `cfg-root`
  reads the whole-program flat index. Unit 1 must confirm nothing else (cfg-ui, jspmap, scripts)
  depends on an unscoped all-methods index before deleting the mode.
- **DB-path fan-out.** `db_index/` has several modules (`db_fw_calltree`, `calltree_loader`,
  `compare_calltrees`, `sanity_check`). Unit 3 must confirm each is DB-only and unreferenced by the
  DB-less `calltree` before removal.
