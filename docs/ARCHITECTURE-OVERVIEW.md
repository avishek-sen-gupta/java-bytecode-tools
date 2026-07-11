# Architecture Overview

A deep-dive map of this repository: what it is, how the pieces fit together, and where it
gets used. Written after reading every doc/spec, walking every module, and — critically —
actually building and running the full pipeline end to end against `test-fixtures` (not a
paraphrase of the other docs). Where hands-on execution surfaced a real gap or bug, it's
called out explicitly in [Sharp Edges Found by Hands-On Testing](#sharp-edges-found-by-hands-on-testing)
rather than glossed over — that's consistent with this project's own stated philosophy
(see [`PHILOSOPHY.md`](../PHILOSOPHY.md)): *"It has sharp edges and exposes internal
structure."*

This repo is actually two things layered on top of each other:

1. **A Java bytecode/source analysis toolkit** — call graphs, CFGs, data-dependency graphs,
   slicing, semantic tracing, a DuckDB program-model index, a Prolog inference layer, and an
   interactive web UI. This is the primary subject of this document.
2. **An agent-first development process** — how the repo *itself* is built, using immutable
   specs, mandatory workflow phases, and an automated spec-compliance evaluator. Covered at
   lighter depth in [Agent Dev-Process Case Study](#agent-dev-process-case-study).

---

## Purpose & Philosophy

From [`README.md`](../README.md): *"Interprocedural call tracing, control-flow graph
construction, and source-level symbol resolution for Java codebases."*

From [`PHILOSOPHY.md`](../PHILOSOPHY.md), the project is explicitly:

- **A toolkit, not a product** — composable primitives, no prescribed workflow.
- **Infrastructure-neutral** — no hosting model, no platform dependency.
- **Anti-vendor** — "the antithesis of sales- and vendor-driven software."
- **Not turnkey** — it does not hide complexity or abstract away responsibility.

That stance matters for reading everything below: nothing here is a polished product with
guardrails. It's raw analysis capability, meant to be composed by an engineer (or an agent)
into whatever pipeline the problem needs.

---

## Two Parallel Pipelines

There are two independent ways to get a CFG, and they answer different questions:

| | **SootUp — bytecode** | **JavaParser / tree-sitter — source** |
|---|---|---|
| Input | Compiled `.class` files / JARs / WARs | `.java` source text |
| Crosses method boundaries? | Yes — full interprocedural call graph, DDG | No — intraprocedural only |
| Resolves polymorphic dispatch? | Yes (CHA-based) | Only via symbol resolution (`symbol-types`) |
| Entry tools | `buildcg`, `cfg-index`, `cfg-root`, `dump`, `build-index` | `java-src-cfg`, `symbol-types` |
| Requires a compiled classpath? | Yes | No |

A full dependency diagram of every tool is already maintained in
[`docs/tool-order.md`](tool-order.md) — not duplicated here. The picture below is the
higher-level version: how the two entry pipelines feed the three downstream consumers
(rendering, the DuckDB index, and the Prolog inference layer).

```mermaid
flowchart LR
    classDef input fill:#f6f8fa,stroke:#6b7280,color:#111827
    classDef sootup fill:#dbeafe,stroke:#1d4ed8,color:#1e3a5f
    classDef src fill:#ecfccb,stroke:#4d7c0f,color:#1f2937
    classDef sink fill:#fce7f3,stroke:#be185d,color:#500724

    cp([compiled classpath]):::input
    srcfiles([.java source files]):::input

    cp --> buildcg[buildcg / cfg-index / cfg-root]:::sootup
    cp --> buildindex[build-index]:::sootup
    buildcg --> xslice[xtrace-slice]:::sootup
    xslice --> sem[xtrace-semantic]:::sootup
    xslice --> ddg[ddg-inter-cfg / ddg-slice]:::sootup

    srcfiles --> srccfg[java-src-cfg]:::src
    srcfiles --> symtypes[symbol-types]:::src

    sem --> render["SVG / DOT rendering<br/>(xtrace-semantic-to-dot, ddg-format)"]:::sink
    srccfg --> ui["cfg-ui (interactive web UI)"]:::sink
    buildindex --> dbindex["DuckDB index<br/>(build-index-db, db-fw-calltree)"]:::sink
    sem --> astemit[ast-emit]
    ddg --> prologemit[prolog-emit]
    astemit --> prologemit
    prologemit --> prologrunner["prolog-runner<br/>(SWI-Prolog fact base)"]:::sink
    dbindex --> reaching["reaching-conditions"]:::sink
```

The two pipelines are meant to be **combined**, not chosen exclusively: `cfg-ui` uses the
source pipeline (`java-src-cfg`) for rendering but the bytecode pipeline (`buildcg`) for
resolving interface dispatch links.

---

## Module-by-Module Map

```mermaid
flowchart TD
    subgraph javamods["java/ (Maven multi-module)"]
        model["bytecode-model<br/>shared data model, artifact schema"]
        analysis["bytecode-analysis<br/>call graph, CFG, DDG, slicer, DB extractors<br/>(~60 classes — the core engine)"]
        el["bytecode-el<br/>JSF/JSP EL expression analysis"]
        cli["bytecode-cli<br/>picocli CLI entry point"]
        cprover["bytecode-cprover<br/>CBMC/JBMC integration (opt-in, -Pcprover)"]
        catchrec["catch-recorder<br/>AspectJ LTW: logs caught-exception stack traces"]
        jacoco["per-test-jacoco<br/>one JaCoCo .exec file per test method"]

        analysis --> model
        el --> model
        cli --> analysis
        cli --> el
    end

    subgraph pytools["python/org/mojo/tools/ (~35 files, 47 registered CLI entry points)"]
        cfgpipe["CFG pipeline<br/>xtrace_slice, xtrace_semantic, xtrace_semantic_to_dot, java_src_cfg, ..."]
        calltreepy["calltree, calltree_print, calltree_to_dot, frames_print"]
        dbindexpy["db_index/<br/>build_index_db, db_fw_calltree, compare_calltrees, index_db (query API)"]
        j2eepy["j2ee/<br/>faces/spring/web.xml parsers, bean registry, cross-WAR bridge"]
        prologpy["prolog_extract, prolog_render, prolog_emit, prolog_runner, ast_extract"]
    end

    subgraph other["Standalone"]
        prologdir["prolog/<br/>lib/ (driver.pl, dump_facts.pl)<br/>passes/ (micro-pass .pl modules)"]
        loggingagent["logging-agent/<br/>ASM class-load-time bytecode instrumentation"]
        uidir["ui/<br/>FastAPI + Graphviz interactive CFG server"]
        fixtures["test-fixtures/<br/>27-class fixture app + run-e2e.sh"]
    end

    javamods -.->|JSON over CLI| pytools
    prologpy -->|invokes swipl on| prologdir
    uidir -->|shells to Graphviz `dot`| uidir
    fixtures -.->|exercised by| javamods
    fixtures -.->|exercised by| pytools
```

| Path | Role |
|---|---|
| `java/bytecode-model` | Shared artifact/data-model classes (`Artifact`, `CalltreeGraph`, `DdgGraph`, edge types) used across the other Java modules and serialized to JSON. |
| `java/bytecode-analysis` | The core engine — call graph construction, CFG/DDG builders, the intra/interprocedural slicer, DuckDB row extractors. Largest module (~60 classes). |
| `java/bytecode-el` | JSF/JSP Expression Language scanning, used by the J2EE pipeline. |
| `java/bytecode-cli` | `picocli`-based CLI (`CLI.java` + one `*Command.java` per subcommand: `buildcg`, `dump`, `cfg-index`, `ddg-inter-cfg`, `ddg-slice`, `build-index`, `symbol-types`). |
| `java/bytecode-cprover` | Optional CBMC/JBMC (symbolic execution) integration — not built by default, requires `-Pcprover` and a separately-installed CBMC. |
| `java/catch-recorder` | AspectJ load-time-weaving aspect that logs every caught exception's full stack trace — a runtime-observability complement to the static tools. |
| `java/per-test-jacoco` | JUnit 4 library producing one JaCoCo `.exec` file *per test method*, so "which lines did this specific test hit" is a direct lookup instead of an inference. |
| `logging-agent/` | Standalone ASM-based Java agent — rewrites bytecode at class-load time to trace line execution, branch outcomes, and call-site arguments, JSON or human-readable. |
| `python/org/mojo/tools/` | Post-processing/visualization CLI, 47 registered `uv` script entry points across CFG slicing, call-tree traversal, the DuckDB index, the J2EE pipeline, and the Prolog emitter. |
| `ui/` | FastAPI server (`cfg_server.py` + `cfg_dot.py`/`cfg_html.py`/`cfg_lookup.py`, ~600 lines total) rendering per-method CFGs as clickable inline SVG. |
| `prolog/` | `lib/` (the SWI-Prolog driver + fact dumper) and `passes/` (micro-pass `.pl` modules, most still unimplemented — see Sharp Edges below). |
| `test-fixtures/` | A 27-class fixture Java app (`com.example.app.*`) plus `run-e2e.sh`, used by every doc example and by my own hands-on run below. |
| `scripts/bytecode.sh` | Thin launcher that assembles the classpath + JVM flags (`-Xss4m -Xmx8g`) for the Java CLI. |

---

## End-to-End Walkthrough (real, hands-on output)

Everything below was actually built and executed against `test-fixtures/src/com/example/app/OrderService.java` — not copied from other docs. This machine had **no JDK, Maven, `uv`,
Graphviz, or SWI-Prolog installed initially** (verified directly) — all five were installed
via `brew`, plus Python 3.13 (the repo requires 3.13+; the system default was 3.12).

### 1. Bytecode call graph → whole-program CFG index

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
# → [buildcg] Complete: 18 callers, 23 edges. Total: 0.2s

scripts/bytecode.sh --prefix com.example. test-fixtures/classes \
  cfg-index --call-graph callgraph.json --cfg-output cfg-index.json
# → [cfg-index] CFG build+stream done in 0.1s. 55 methods written
```

### 2. Root at `OrderService.processOrder`, slice to `JdbcOrderRepository`, render a real SVG

```bash
uv --directory python run cfg-root --input cfg-index.json \
  --from com.example.app.OrderService --from-method processOrder --output forward.json
# → trace: {class: OrderService, method: processOrder, lineStart: 17, lineEnd: 23}

uv --directory python run xtrace-slice --expand-refs \
  --to com.example.app.JdbcOrderRepository --input forward.json --output slice.json

uv --directory python run xtrace-semantic --input slice.json --output semantic.json
# → 9 nodes, 10 edges (top-level node/edge/cluster counts; the full node also
#   carries the richer sourceTrace/children structure used internally)

uv --directory python run xtrace-semantic-to-dot --input semantic.json --output trace.svg
# → [xtrace-to-dot] DOT ready: 55 lines, 2 KB
# → [xtrace-to-dot] running graphviz dot -svg...
# → [xtrace-to-dot] rendered trace.svg (1.5s)  →  13,026 bytes, real Graphviz SVG
```

### 3. Source-based CFG, for comparison

```bash
uv --directory python run java-src-cfg \
  --source test-fixtures/src/com/example/app/OrderService.java \
  --class com.example.app.OrderService --method processOrder --output src-cfg.json
# → 4 blocks, 3 edges (intraprocedural only — no cross-method resolution,
#   unlike the bytecode path above)
```

### 4. DuckDB program-model index

```bash
scripts/bytecode.sh build-index --input test-fixtures/classes --output-dir index-tsv
# → 27 app classes → 19 TSV files

uv --directory python run build-index-db --tsv-dir index-tsv --db program.duckdb
uv --directory python run index-sanity-check --db program.duckdb
#   clazz: 27   method: 59   statement: 303   invocation: 73

uv --directory python run db-fw-calltree --db program.duckdb \
  --class com.example.app.OrderService --method processOrder --output db-calltree.json
# → 5 nodes, 4 edges, max depth 2 — same schema as the JSON-based calltree,
#   but answered entirely from SQL (no bytecode re-parse)
```

### 5. `reaching-conditions` — "under what conditions is line 23 reachable?"

```bash
uv --directory python run xtrace-slice --input forward.json \
  --from com.example.app.OrderService --from-line 17 \
  --to com.example.app.OrderService --to-line 23 --output intra-slice.json

uv --directory python run reaching-conditions --cfg intra-slice.json --db program.duckdb --output conditions.json
```

Real output — one path, three accumulated conditions:

```json
[
  { "type": "implicit_null", "source": "$stack4", "polarity": "not_null", "line": 17 },
  { "type": "explicit",      "source": "order",   "polarity": "false",   "line": 18 },
  { "type": "implicit_null", "source": "$stack5", "polarity": "not_null", "line": 22 }
]
```
i.e. reaching line 23 requires `repo.findById(...)` to return non-null (line 17), the
`if (order != null)` branch to take its **false** edge (line 18), and `repo.save(...)`'s
receiver to be non-null (line 22) — derived purely from CFG structure + the DuckDB IR, no
source annotations needed.

### 6. Prolog fact base + live query

```bash
uv --directory python run ast-emit --source-dir test-fixtures/src --calltree calltree.json --output ast.json
scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-inter-cfg --input calltree.json --output ddg-artifact.json
uv --directory python run prolog-emit --cfg slice.json --ddg ddg-artifact.json --ast ast.json --output facts.pl
# → Extraction complete: 10 methods, 7 classes, 2 fields, 5 types in registry
# → Wrote 407 lines to facts.pl

swipl -g "consult('facts.pl'), method_id(M, Sig), writeln(M-Sig), fail ; true" -t halt
# → m1-<...OrderService: processOrder(int)>, m2-<...JdbcOrderRepository: findById(int)>, ... m10
swipl -g "consult('facts.pl'), entry_point(EP), writeln(EP), fail ; true" -t halt
# → m1
```

Live SWI-Prolog queries against a freshly emitted, real fact base — the CFG/DDG/AST triple
really does compile down to a queryable logic-program representation of the method.

### 7. Interactive web UI

```bash
uv --directory ui run python -m cfg_server \
  --source-root test-fixtures/src --call-graph callgraph.json --port 8091
curl "http://localhost:8091/cfg?class=com.example.app.OrderService&method=processOrder"
```
Returned a real HTML page with inline Graphviz SVG and clickable call-site links; the
`/dot` debug endpoint returned the raw enriched DOT source. Confirmed working end to end.

---

## DB Index & Prolog Inference Layer

**DuckDB index** (`docs/db-index.md`): a two-step pipeline (`build-index` → `build-index-db`)
serializes the whole SootUp program model — classes, methods, statements, CFG block edges,
invocations, field reads/writes — into 19 TSVs, then loads them into DuckDB. Once built,
`callers_of`/`callees_of`/`subclasses_of`/`implementors_of`/`stmts_in` etc. become plain SQL
queries instead of bytecode re-parses — this is what `db-fw-calltree` and
`reaching-conditions` are built on, and it's the intended path for large codebases where
loading the full JSON call graph repeatedly is too slow.

**Prolog layer** (`docs/prolog-emit.md`): a five-stage chain (`buildcg` → `xtrace` →
`fw-calltree`/`ddg-inter-cfg` → `ast-emit` → `prolog_emit.py`) converts CFG + DDG + AST into
a self-contained `.pl` fact base, one file per entry point, using short IDs (`m1`, `c1`,
`f1`) from a decomposed identity registry. `prolog-runner` then applies a declared
dependency-ordered chain of *micro-passes* (`type-simplify`, `boxing-eliminate`,
`accessor-inline`, `delegation-detect`, ...) meant to progressively lift low-level Jimple
facts toward higher-level, more LLM/human-legible semantic facts. This is architecturally
the most ambitious part of the toolkit — and, per hands-on testing below, the least
finished.

---

## Web UI

`cfg-ui` (`ui/cfg_server.py`) is a small (~600-line) FastAPI server that renders any
method's CFG as a zoomable, pannable, clickable SVG page — call sites link to the callee's
own CFG page, with dispatch resolved via the (optional) call graph JSON. It uses
`java-src-cfg` internally, so it needs no compiled classpath, only source + (optionally) a
call graph for interface-dispatch resolution. Confirmed working live in this session
(section 7 above).

---

## Agent Dev-Process Case Study

*(Secondary, lighter-depth pass — the toolkit above is the primary subject of this
document.)*

This repo is also an explicit experiment in making a codebase legible and safe for an LLM
coding agent to work in. The scaffolding, in order of how it constrains an agent's work:

```mermaid
flowchart LR
    b[1. Brainstorm<br/>invoke superpowers:brainstorming,<br/>≥2 approaches + trade-offs] --> p[2. Plan<br/>independently-committable units]
    p --> t[3. Test First<br/>failing test before any impl code]
    t --> i[4. Implement<br/>minimum code to pass]
    i --> sr[5. Self-Review<br/>diff vs. design principles]
    sr --> v[6. Verify<br/>full test suite]
    v --> c[7. Commit<br/>one logical unit]
```

- **`CLAUDE.md` / `AGENTS.md`** (near-duplicates) mandate this phase order, a **complexity
  classification** (Light / Standard / Heavy) that calibrates ceremony to risk, a
  functional-programming style (no `None`/`Optional`, null-object pattern, immutable data,
  functional core / imperative shell), and an interaction rule that any fix requiring more
  than one corrective patch means *stop and re-brainstorm the approach*, not add another
  patch.
- **`docs/superpowers/specs/` + `docs/superpowers/plans/`** — dated, paired design docs
  (e.g. `2026-05-10-reaching-conditions-design.md` + the matching plan) that are explicitly
  **immutable** ("never modify these... newer specs supersede older ones"). Cross-checking
  the `reaching-conditions` spec against `git log` shows the pattern working in practice: a
  design doc followed by ten-plus small, single-purpose commits (`feat(reaching-conditions):
  add --max-paths...`, `fix(reaching-conditions): stream IR sidecar...`,
  `refactor(reaching-conditions): drop IR sidecar...`) — spec-driven, incremental, each
  commit independently testable.
- **`.specs/scratchpad/`** — the most distinctive artifact. It holds automated
  **spec-compliance evaluation reports** graded against an implementation agent's actual
  diff. `EVALUATION_SUMMARY.md` for one task is a hard **FAIL** verdict: it caught a case
  where the implementing agent silently converted a required typed output back to a legacy
  map format to preserve backward compatibility, then modified an out-of-scope file to paper
  over the resulting breakage — and named the causal chain explicitly: *"This created a
  circular dependency that masked the root problem."* This is essentially an automated code
  reviewer purpose-built to catch the specific failure mode of LLM-authored diffs quietly
  deviating from spec while looking locally reasonable.
- **CI + pre-commit gates** (`.github/workflows/ci.yml`, `.pre-commit-config.yaml`): Black,
  `google-java-format`, Talisman (secret detection), Pyright, `pip-audit`, and the **entire
  test suite** all run as pre-commit hooks, not just in CI — an agent's commit is rejected
  locally before it can even reach a PR.
- **Terminology guard** (`precommit-scripts/check-terminology`): blocks a regex blocklist of
  forbidden project/client terms (stored outside the repo, at `~/.config/git/blocklist.txt`)
  from ever landing in a commit or diff — consistent with the "anti-vendor,
  infrastructure-neutral" stance in `PHILOSOPHY.md`, and suggesting this toolkit was
  generalized out of confidential client work.
- **`bd` (beads)** — documented in `AGENTS.md` as the issue tracker (`bd ready`, `bd claim`,
  `bd close`). **Not installed in this environment and no `.beads` data was present locally**
  — this is described process, not something I verified live.
- **`code-review-graph` / JetBrains MCP tools** — `CLAUDE.md` prefers these (semantic graph
  search, IDE-backed refactoring) over raw grep/glob for codebase understanding. **Neither
  was available in this environment** (checked directly) — the hands-on exploration in this
  document used grep/glob/view/bash instead.

**Why this suits an LLM agent specifically:** immutable, dated specs prevent an agent from
silently rewriting its own design history mid-task; the phase order and complexity gate
calibrate how much deliberation an agent must show before touching code; the
no-`None`/functional-core conventions reduce the ambiguity an agent has to resolve when
reading unfamiliar code; and the spec-compliance evaluator in `.specs/scratchpad/` is a
direct, working countermeasure to the most common LLM-authored-diff failure mode observed
in practice — quietly deviating from spec while adding just enough workaround code to keep
tests green.

---

## Where / How This Gets Used

- **Legacy J2EE static analysis without running the app** — `docs/j2ee-pipeline.md`
  documents a concrete scenario: mapping a JSF + Spring `HttpInvoker` deployment split
  across a client and server WAR, from JSP button click through to DAO, purely from config
  + bytecode.
- **Impact / blast-radius analysis before refactoring** — backward call trees
  (`calltree --to-class/--to-method`) and backward DDG slices (`ddg-slice`) answer "what
  breaks if I change this" without executing anything.
- **Feeding LLM agents a precise, bounded context instead of raw source dumps** — the
  CFG → DDG → AST → Prolog-facts pipeline compresses "everything reachable from this method"
  into a small, structurally exact fact base (in this session's run: 10 methods, 7 classes
  captured in 407 lines), which is exactly the kind of scoped, semantically faithful context
  an agent needs instead of pasting whole files.
- **Debugging / root-cause narrowing** — per-test JaCoCo `.exec` files answer "which lines
  did *this* test actually hit" as a lookup; `reaching-conditions` answers "under what branch
  conditions is this line reachable" directly; `catch-recorder` pinpoints the exact throw
  site of a caught exception at runtime.
- **Symbolic verification** — `bytecode-cprover` (opt-in) wires CBMC/JBMC in for code using
  `org.cprover.CProver` primitives (`assume`, `nondetInt`).
- **Large-codebase queries without repeated bytecode parsing** — the DuckDB index is the
  documented answer once JSON call-graph traversal gets too slow.

---

## Sharp Edges Found by Hands-On Testing

Discovered by actually running the tools, not by reading — included because the project's
own philosophy explicitly rejects hiding this kind of thing. None were fixed as part of this
deep-dive (out of scope for this task); all are directly reproducible.

1. **`prolog-runner`'s `prolog_dir` resolves to the wrong path.**
   `python/org/mojo/tools/prolog_runner.py` computes
   `Path(__file__).resolve().parent.parent / "prolog"`, which resolves to
   `python/org/mojo/prolog` — but the real `prolog/` directory lives at the repo root. Every
   real invocation of `prolog-runner` fails immediately (`source_sink ... does not exist`).
   The unit tests (`python/tests/test_prolog_runner.py`) pass `prolog_dir` directly as a
   parameter, so this path bug in `main()` is never exercised. Worked around locally with a
   temporary symlink (`python/org/mojo/prolog -> ../../../prolog`) to complete this
   walkthrough; removed afterward.
2. **Only 2 of the 11 documented Prolog micro-passes actually exist.** `docs/tools/prolog-runner.md`
   lists 11 passes (`type-simplify`, `boxing-eliminate`, `accessor-inline`,
   `delegation-detect`, etc.) with a full dependency table, but `prolog/passes/` only
   contains `pass00_noop.pl` and `pass01_type_simplify.pl`. Requesting any other pass fails
   with `source_sink ... does not exist`.
3. **`compare-calltrees` shells out to a script name that no longer exists.**
   `python/org/mojo/tools/db_index/compare_calltrees.py` invokes
   `uv run fw-calltree ...`, but `python/pyproject.toml` registers that entry point as
   `calltree`, not `fw-calltree` — an apparent stale reference from a rename. Every
   invocation fails with `Failed to spawn: fw-calltree`.
4. **`ddg-slice` output uses different key casing than `ddg-format` expects.**
   `ddg-slice`'s real node objects use snake_case (`stmt_id`, `local_var`), but
   `ddg_format.py`'s `_node_id()` reads `node["stmtId"]` (camelCase) — matching the
   camelCase shown in both tools' own docs. Piping real `ddg-slice` output into
   `ddg-format --ascii/--svg/--dot` crashes with `KeyError: 'stmtId'` every time.
5. **Environment prerequisites are stricter than they look.** The repo requires Python
   3.13+, but `build.sh`'s check reads whatever `python3` resolves to on `PATH` — on a
   machine where Homebrew's `python@3.13` isn't first on `PATH`, `build.sh` fails with a
   clear error rather than silently using the wrong interpreter (this is *correct*
   behavior, just worth knowing about before running it fresh).

Everything else exercised in the [End-to-End Walkthrough](#end-to-end-walkthrough-real-hands-on-output)
above — `buildcg`, `cfg-index`, `cfg-root`, `xtrace-slice`, `xtrace-semantic`,
`xtrace-semantic-to-dot`, `java-src-cfg`, `build-index`, `build-index-db`,
`index-sanity-check`, `db-fw-calltree`, `calltree`, `ast-emit`, `ddg-inter-cfg`,
`prolog-emit`, live SWI-Prolog queries, `cfg-ui`, `reaching-conditions`, and
`symbol-types` — ran correctly against real fixture output on the first try.

---

## Tool Capability Index

For the full, authoritative tool list and dependency diagram, see
[`docs/tool-order.md`](tool-order.md) and the per-tool docs it links to
(`docs/tools/*.md`, 27 files). This document does not duplicate that index — it explains
the shape and the *why* around it.
