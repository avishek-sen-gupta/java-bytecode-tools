# Java Bytecode Tools

[![CI](https://github.com/avishek-sen-gupta/java-bytecode-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/avishek-sen-gupta/java-bytecode-tools/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE.md)

Interprocedural call tracing, control-flow graph construction, and source-level symbol resolution for Java codebases. There are two complementary analysis layers:

- **SootUp** (bytecode) — call graphs, interprocedural CFGs, data dependency graphs. Operates on compiled `.class` files; resolves polymorphic dispatch and crosses method boundaries.
- **JavaParser + JavaSymbolSolver** (source) — per-method symbol tables, type resolution, and call-site resolution. Operates on `.java` source files; resolves declared types, scopes, and method signatures without compilation.

**Forward trace of `OrderService.processOrder`** — branches, calls to repository and internal methods, resolved down to source lines:

<p align="center">
  <img src="docs/forward-trace-example.svg" alt="Forward trace visualization" width="700">
</p>

## Setup

```bash
./build.sh
```

Requirements:

- Java 21+
- Maven
- Python 3.13+
- `uv`
- `jq` (required by the end-to-end test suite)

`build.sh` compiles the Java project (populating `java/bytecode-cli/target/dependency/` with all runtime JARs) and creates the Python virtual environment in `python/.venv`.

### Pre-Commit Hooks

```bash
pre-commit install
```

Hooks run on every commit: Black (Python formatting), google-java-format (Java formatting), Talisman (secret detection), Pyright (type checking), pip-audit (dependency audit), and the full E2E test suite.

## Repo Layout

```
java/
  bytecode-model/       shared data model: artifact types, type trees
  bytecode-analysis/    call graph, DDG, forward tracing, slicer (SootUp)
  bytecode-el/          JSF/JSP EL expression analysis
  bytecode-cli/         picocli CLI entry point
  per-test-jacoco/      JUnit 4 RunListener for per-test JaCoCo .exec dumps
logging-agent/          ASM-based bytecode instrumentation agent
python/                 post-processing, visualization, and analysis pipeline
ui/                     interactive CFG web UI (FastAPI + Graphviz)
test-fixtures/          fixture application + end-to-end test suite
scripts/
  bytecode.sh           thin launcher for the Java CLI
```

The Java side is a 5-module Maven project (`java/pom.xml` is the parent). All Python tools are managed with `uv` from `python/`.

## Command Shape

All Java bytecode commands go through `scripts/bytecode.sh`:

```bash
scripts/bytecode.sh [--prefix <package-prefix>] <classpath> <subcommand> [options]
```

- `--prefix` limits analysis to classes whose fully-qualified name starts with the given prefix. Without it, every class visible on the classpath is analyzed.
- `<classpath>` is a colon-separated list of directories or JARs
- Java commands write JSON to stdout by default; use `--output <file>` to write a file
- Python tools read from stdin when `--input` is omitted and write to stdout when `--output` is omitted

## Quick Start

The repo ships a small fixture application under `test-fixtures/src/com/example/app`. Compile it:

```bash
mkdir -p test-fixtures/classes
javac -g -d test-fixtures/classes test-fixtures/src/com/example/app/*.java
CP=test-fixtures/classes
```

Then run the full forward-trace-to-SVG pipeline:

```bash
scripts/bytecode.sh --prefix com.example. "$CP" buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. "$CP" \
  cfg-index --call-graph callgraph.json --cfg-output cfg-index.json
uv --directory python run cfg-root \
  --input cfg-index.json \
  --from com.example.app.OrderService --from-method processOrder \
  --output forward.json
uv --directory python run xtrace-slice --expand-refs --to com.example.app.JdbcOrderRepository \
  --input forward.json \
  | uv --directory python run ftrace-semantic \
  | uv --directory python run ftrace-semantic-to-dot --output trace.svg
```

## Tool Pipeline Overview

There are three main artifact families:

- `buildcg` produces the call-graph JSON that feeds all method-level tools
- `cfg-index` + `cfg-root` produce the CFG-rich trace envelope that feeds the slicing/semantic pipeline
- `calltree` and `jspmap` all converge on the same flat `{nodes, calls, metadata}` schema for printing and rendering

```mermaid
flowchart LR
    classDef artifact fill:#f6f8fa,stroke:#6b7280,color:#111827
    classDef entry fill:#e0f2fe,stroke:#0369a1,color:#0f172a
    classDef view fill:#ecfccb,stroke:#4d7c0f,color:#1f2937

    subgraph inputs["Inputs"]
        cp[(classpath)]:::artifact
        src[(Java source)]:::artifact
    end

    dump[dump]:::entry
    buildcg[buildcg]:::entry
    cfgindex[cfg-index]:::entry
    cfgroot[cfg-root]:::entry

    ranges[(method ranges JSON)]:::artifact
    cg[(call graph JSON)]:::artifact
    cfgindexout[(cfg-index JSON<br/>refIndex)]:::artifact
    trace[(trace envelope JSON<br/>trace + refIndex)]:::artifact
    flat[(flat graph JSON<br/>nodes + calls + metadata)]:::artifact
    semantic[(semantic graph JSON)]:::artifact

    calltree[calltree]:::entry

    xslice[xtrace-slice]:::entry
    sem[ftrace-semantic]:::entry

    cpview[calltree-print]:::view
    fpview[frames-print]:::view
    dotview[calltree-to-dot]:::view
    semdot[ftrace-semantic-to-dot]:::view
    validate[ftrace-validate]:::view

    cp --> dump
    cp --> buildcg
    cp --> cfgindex

    dump --> ranges
    buildcg --> cg
    cg --> calltree
    cg --> cfgindex

    cfgindex --> cfgindexout
    cfgindexout --> cfgroot
    cfgroot --> trace
    trace --> xslice
    xslice --> sliced[(sliced trace JSON)]:::artifact
    sliced --> sem
    sem --> semantic
    semantic --> semdot
    semantic --> validate

    flatpaths[ftrace-src-flat-paths]:::view
    flatpathsjson[(flat paths JSON<br/>steps + branchOutcome)]:::artifact

    xslice --> flatpaths
    src --> flatpaths
    flatpaths --> flatpathsjson

    calltree --> flat
    flat --> cpview
    flat --> fpview
    flat --> dotview

    ddgcfg[ddg-inter-cfg]:::entry
    ddgslice[ddg-slice]:::entry
    ddgartifact[(ddg-inter-cfg artifact JSON<br/>ddgs + nodes + calls)]:::artifact
    sliceresult[(slice JSON<br/>seed + nodes + edges)]:::artifact
    ddgfmt[ddg-format]:::view

    cp --> ddgcfg
    cp --> ddgslice
    flat --> ddgcfg
    ddgcfg --> ddgartifact
    ddgartifact --> ddgslice
    ddgslice --> sliceresult
    sliceresult --> ddgfmt

    symtypes[symbol-types]:::entry
    symbolsjson[(symbols JSON<br/>methods + symbols + calls)]:::artifact

    src --> symtypes
    symtypes --> symbolsjson

    astemit[ast-emit]:::entry
    astjson[(AST JSON)]:::artifact
    prologemit[prolog-emit]:::entry
    plfacts[(facts.pl)]:::artifact
    prologrunner[prolog-runner]:::entry
    transformedpl[(transformed facts.pl)]:::artifact
    swipl[swipl]:::view

    src --> astemit
    flat --> astemit
    astemit --> astjson
    sliced --> prologemit
    ddgartifact --> prologemit
    astjson --> prologemit
    prologemit --> plfacts
    plfacts --> prologrunner
    prologrunner --> transformedpl
    transformedpl --> swipl
```

## Tools at a Glance

### Java CLI (`scripts/bytecode.sh … <subcommand>`)

| Subcommand | Purpose | Consumes output of |
|---|---|---|
| `buildcg` | Build whole-program call graph from `.class` files | _(classpath only)_ |
| `dump` | Inspect a class: method names and source line ranges | _(classpath only)_ |
| `cfg-index` | Whole-program CFG dump — full `MethodCFG` for every project method, no entry point; output feeds `cfg-root` | `buildcg` |
| `reaching-conditions` | Enumerate paths to a sink line with accumulated branch conditions | _(classpath only)_ |
| `ddg-inter-cfg` | Build interprocedural data dependency graph (DDG) artifact | `calltree` / `jspmap` (flat graph) |
| `ddg-slice` | Backward data dependency slice from a seed variable | `ddg-inter-cfg` |
| `build-index` | Serialize SootUp program model to 19 TSV files for DuckDB ingestion | _(classpath only)_ |
| `symbol-types` | Resolve types and scopes for all symbols in a Java source file; emit per-method symbol tables and resolved call-site signatures (JavaParser + JavaSymbolSolver) | _(Java source + optional JARs)_ |

### Python (`uv --directory python run <tool>`)

#### Analysis
| Tool | Purpose | Consumes output of |
|---|---|---|
| `calltree` | Forward (`--from-class`/`--from-method`), backward (`--to-class`/`--to-method`), or bidirectional call tree traversal | `buildcg` |
| `jspmap` | Map JSP EL actions through the call graph | `buildcg`, `merge-beans` |

#### CFG post-processing
| Tool | Purpose | Consumes output of |
|---|---|---|
| `java-src-cfg` | Build an intraprocedural CFG from a Java source file using tree-sitter. Handles if/else, while, for, enhanced-for, do-while, try/catch/finally, switch (colon and arrow style), and switch expressions. | _(Java source only)_ |
| `cfg-root` | Pick a root method from a `cfg-index` flat dump and produce a rooted `{ trace, refIndex }` envelope for `xtrace-slice` | `cfg-index` |
| `xtrace-slice` | Expand ref nodes (`--expand-refs`), inter-slice to `--from`/`--to` class, or intra-slice between source lines (`--from C --to C --from-line N --to-line M`) | `cfg-root` |
| `ftrace-semantic` | Build semantic graph from a sliced/expanded trace | `xtrace-slice` |
| `ftrace-source-enrich` | Add Java source text to each semantic graph node | `ftrace-semantic` |
| `ftrace-src-flat-paths` | Enumerate all execution paths with source text and branch outcomes | `xtrace-slice` |
| `ftrace-validate` | Validate semantic graph output | `ftrace-semantic` |

#### Rendering and printing
| Tool | Purpose | Consumes output of |
|---|---|---|
| `ftrace-semantic-to-dot` | Render semantic graph to DOT/SVG | `ftrace-semantic` |
| `calltree-print` | Print flat call tree as ASCII | `calltree` / `jspmap` |
| `calltree-to-dot` | Render flat call tree to DOT/SVG | `calltree` / `jspmap` |
| `frames-print` | Print backward trace chains | `calltree` (backward mode) |
| `ddg-format` | Render DDG slice as ASCII tree, SVG, or DOT | `ddg-slice` |

#### Prolog / inference
| Tool | Purpose | Consumes output of |
|---|---|---|
| `ast-emit` | Extract AST facts from Java source files | `calltree` / `jspmap` (flat graph) |
| `prolog-emit` | Emit CFG, DDG, and AST as a Prolog fact base | `xtrace-slice`, `ddg-inter-cfg`, `ast-emit` |
| `prolog-runner` | Execute Prolog micro-pass pipeline over a fact base | `prolog-emit` |

#### Utilities
| Tool | Purpose | Consumes output of |
|---|---|---|
| `jacoco-coverage` | Parse JaCoCo XML and report uncovered lines | _(JaCoCo XML only)_ |

### Interactive CFG Web UI (`ui/`)

`cfg-ui` is a FastAPI server that renders per-method CFGs as inline SVG pages in the browser. Each call-site statement is a clickable link that navigates to the callee's CFG. Interface dispatch is resolved via the call graph index.

```bash
cd ui && uv run python -m cfg_server \
  --source-root /path/to/src \
  --jar /path/to/app.jar \
  --call-graph /path/to/callgraph.json \
  --port 8080
```

Then open `http://localhost:8080/cfg?class=com.example.Foo&method=bar`.

**Features:**
- Mouse-wheel zoom and drag-to-pan
- Call-site links resolved in priority order: call-graph concrete target → JavaParser declared type
- Interface/abstract method pages list all known concrete implementations from the call graph
- `GET /dot` debug endpoint returns the raw enriched DOT source

**Setup:**
```bash
cd ui && uv sync
```

Requires `graphviz` (`dot`) on `PATH`.

#### DuckDB Program Model Index

Two-step pipeline: `build-index` (Java) serializes the SootUp program model to TSV files; `build-index-db` (Python) loads them into DuckDB. The database then backs fast call tree traversal and class hierarchy queries without re-parsing bytecode. See [docs/db-index.md](docs/db-index.md) for flags, schema, and the Python query API.

| Tool | Purpose | Consumes output of |
|------|---------|-------------------|
| `build-index-db` | Load 19 TSV files into a DuckDB database | `build-index` |
| `index-sanity-check` | Print row counts for key tables — quick load validation | `build-index-db` |
| `db-fw-calltree` | DB-backed forward call tree; same `{nodes, calls, metadata}` schema as `calltree` | `build-index-db` |
| `compare-calltrees` | Run both `calltree` and `db-fw-calltree`, print node/edge diff | `buildcg`, `build-index-db` |

#### J2EE Static Analysis

Tools for building a static stack map of a J2EE application (JSF + Spring HttpInvoker) without running it. See [docs/j2ee-pipeline.md](docs/j2ee-pipeline.md) for the full dependency diagram and composition example.

| Tool | Purpose | Consumes output of |
|---|---|---|
| `parse-faces-config` | Parse `faces-config.xml` → JSF managed beans in UnifiedBeans format (fqcn, scope, entry-point metadata) | _(XML + optional ctags JSON)_ |
| `parse-jsf-navigation` | Parse `faces-config.xml` → navigation rules `{from, outcome, to_view}` | _(XML only)_ |
| `parse-spring-beans` | Parse `applicationContext_*.xml` (following `<import>`) → UnifiedBeans with explicit wiring from `<property ref>` | _(XML only)_ |
| `extract-http-invokers` | Filter spring-beans to `HttpInvokerProxyFactoryBean` entries → URL tails + service interfaces | `parse-spring-beans` |
| `parse-remoting-config` | Parse `remoting-servlet.xml` → URL tail → service interface + implementation ref | _(XML only)_ |
| `bridge-cross-war` | Join client-side HttpInvoker proxies with server-side remoting endpoints on URL tail | `extract-http-invokers`, `parse-remoting-config` |
| `scan-getbean` | Scan Spring bean source files for `getBean("literal")` calls (tree-sitter AST, no regex) → UnifiedBeans with implicit wiring | `parse-spring-beans` or `parse-faces-config` |
| `merge-beans` | Merge multiple UnifiedBeans inputs (JSF + Spring) with JSF-first conflict resolution | `parse-faces-config`, `scan-getbean` |
| `parse-web-xml` | Extract `faces-config.xml` or Spring config paths declared in `web.xml` | _(web.xml only)_ |
| `jspmap` | Map JSP EL actions through the call graph | `buildcg`, `merge-beans` |

### Java Agent

| Artifact | Entry point | Purpose |
|---|---|---|
| `logging-agent` | `-javaagent:logging-agent/target/logging-agent-1.0.jar` | Instrument bytecode at load time for SQL, line, and branch tracing |

---

## Forward Trace

### 1. Build the Call Graph

Scans all project classes matching the prefix, extracts invoke statements, and records caller-to-callee edges. Resolves polymorphic dispatch by mapping interfaces to concrete implementations.

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  buildcg --output callgraph.json
```

Output:

```json
{
  "callees": {
    "<com.example.app.OrderController: void handleGet()>": [
      "<com.example.app.OrderService: void processOrder()>"
    ]
  },
  "callsites": {
    "<com.example.app.OrderController: void handleGet()>": {
      "<com.example.app.OrderService: void processOrder()>": 42
    }
  }
}
```

### 2. Inspect a Class (dump)

Use `dump` to resolve a class to method names and source line ranges:

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  dump com.example.app.OrderService --output order-service.json
```

The `lineStart` and `lineEnd` values are how `cfg-root` identifies methods when you use `--from-line`.

### 3. Build a Whole-Program CFG Index (cfg-index)

`cfg-index` extracts CFGs for every project method without needing an entry point. All methods are included; callees in the project are marked as `ref` leaves, callees outside as `filtered` leaves.

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  cfg-index --call-graph callgraph.json --cfg-output cfg-index.json
```

Output envelope: `{ "refIndex": { "<sig>": MethodCFG, ... } }` — no `trace` key.

### 4. Root at an Entry Point (cfg-root)

`cfg-root` picks a root method from the flat `cfg-index` output, performs reachability analysis, and produces the standard `{ trace, refIndex }` envelope consumed by `xtrace-slice`.

```bash
# By method name
uv --directory python run cfg-root \
  --input cfg-index.json \
  --from com.example.app.OrderService --from-method processOrder \
  --output forward.json

# By source line (use dump to find it; required when the name is overloaded)
uv --directory python run cfg-root \
  --input cfg-index.json \
  --from com.example.app.OrderService --from-line 17 \
  --output forward.json
```

Output envelope:

```json
{
  "trace": {
    "class": "com.example.app.OrderService",
    "method": "processOrder",
    "blocks": [],
    "edges": [],
    "traps": [],
    "children": []
  },
  "refIndex": {}
}
```

Non-root callees are `ref` leaves in `children`; their full bodies live in `refIndex`. Unresolved callees become `filtered` leaves.

### 5. Slice, Expand, and Render (post-processing pipeline)

All post-processing Python tools compose as Unix filters — they read stdin when `--input` is omitted and write stdout when `--output` is omitted.

#### `xtrace-slice` — slice and expand in one tool

`xtrace-slice` consolidates ref expansion, inter-procedural slicing, and intra-procedural slicing into a single command. Operations execute in this order: `--expand-refs` → navigate to `--from` subtree → prune/slice to `--to`.

**Inter-procedural slice:**

```bash
uv --directory python run xtrace-slice \
  --input forward.json \
  --to com.example.app.JdbcOrderRepository \
  --output slice.json
```

Slice modes:

- `--from CLASS [--from-line N]`: subtree rooted at that class/method
- `--to CLASS [--to-line N]`: paths from root that reach the target
- `--from ... --to ...`: find the `--from` subtree, then prune to paths reaching `--to`
- `--from C --to C --from-line N --to-line M`: intra-procedural slice within one class between two source lines

**Expand ref nodes** (pass `--expand-refs`):

Replaces `ref: true` leaves with full method bodies from `refIndex`. Avoids cyclic expansion. **Pass `--expand-refs` before using `--to-line`** — ref nodes in the raw `cfg-root` output have `lineStart: null`, so `--to-line` matching fails on unexpanded traces.

```bash
# Expand refs only (no slice)
uv --directory python run xtrace-slice --expand-refs --input forward.json --output expanded.json

# Expand refs + inter-slice in one step
uv --directory python run xtrace-slice --expand-refs \
  --to com.example.app.JdbcOrderRepository \
  --input forward.json --output slice.json
```

The output has the same envelope shape as `cfg-root` output, with `refIndex` reduced to only the signatures still referenced.

#### Build a semantic graph and render SVG

```bash
uv --directory python run ftrace-semantic --input slice.json --output semantic.json
uv --directory python run ftrace-semantic-to-dot --input semantic.json --output trace.svg
```

The semantic pass merges duplicate source-line statements, assigns exception clusters, and emits graph-friendly nodes and edges. The renderer produces DOT/SVG with method clusters, per-line nodes (green=call, blue=branch, beige=assignment), diamond branch nodes, T/F edges, and red cross-cluster edges linking call sites to callee entries.

#### Validate semantic output

```bash
uv --directory python run ftrace-validate --input semantic.json
```

#### Enrich semantic graph with Java source text

`ftrace-source-enrich` adds a `source` field to every semantic graph node containing the collapsed single-line text of the Java statement at that node's source line (truncated to 120 characters). Useful for producing human-readable graph output without a separate source lookup step.

```bash
# Standard Maven multi-module project
uv --directory python run ftrace-source-enrich \
  --input semantic.json \
  --output semantic-enriched.json \
  --source-root /path/to/project

# Non-standard layout (e.g. src/ directly, not src/main/java)
uv --directory python run ftrace-source-enrich \
  --input semantic.json \
  --output semantic-enriched.json \
  --source-root /path/to/project \
  --source-pattern "*/src"

# Explicit source dirs (mix freely with --source-root)
uv --directory python run ftrace-source-enrich \
  --input semantic.json \
  --output semantic-enriched.json \
  --source-dir /path/to/module-a/src/main/java \
  --source-dir /path/to/module-b/src/main/java
```

| Flag | Description |
|------|-------------|
| `--source-root DIR` | Walk DIR and discover source roots matching `--source-pattern` (repeatable) |
| `--source-pattern GLOB` | Glob pattern used by `--source-root` discovery (default: `src/main/java`) |
| `--source-dir DIR` | Explicit Java source root (repeatable; combined with any `--source-root` results) |

Progress is logged to stderr at DEBUG level by default: `[parsed]` per file loaded, `[not-found]` per missing class, `[no-stmt]` per node with no statement at the given line, and a summary line at the end.

#### Full pipeline piped end-to-end

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  cfg-index --call-graph callgraph.json --cfg-output cfg-index.json
uv --directory python run cfg-root \
  --input cfg-index.json \
  --from com.example.app.OrderService --from-line 17 \
  --output forward.json
uv --directory python run xtrace-slice --expand-refs \
  --to com.example.app.JdbcOrderRepository \
  --input forward.json \
  | uv --directory python run ftrace-semantic \
  | uv --directory python run ftrace-semantic-to-dot --output trace.svg
```

### 6. Flat Execution Paths

`ftrace-src-flat-paths` enumerates all source-to-sink execution paths through a sliced CFG, producing source-enriched step sequences with branch outcome indicators. Consumes `xtrace-slice` output and requires Java source files for source-line text.

```bash
uv --directory python run ftrace-src-flat-paths \
  --source-root /path/to/project \
  --input sliced.json \
  --output paths.json
```

Output:

```json
{
  "sliceParams": {
    "fromClass": "com.example.app.OrderService",
    "fromLine": 17,
    "toClass": "com.example.app.JdbcOrderRepository",
    "toLine": 7
  },
  "paths": [
    {
      "steps": [
        {"line": 17, "class": "com.example.app.OrderService", "source": "Order o = repo.findById(id);"},
        {"line": 18, "class": "com.example.app.OrderService", "source": "if (o != null) {", "branchOutcome": "True"},
        {"line": 7, "class": "com.example.app.JdbcOrderRepository", "source": "return jdbc.query(sql, id);"}
      ]
    }
  ]
}
```

Branch steps include `branchOutcome` (`"True"` or `"False"`); non-branch steps do not. Use `--max-paths N` to cap enumeration.

---

## Call Tree (Methods Only)

`calltree` walks the call graph from a named entry point and emits a flat `{nodes, calls, metadata}` graph of all transitively reachable methods — method nodes and caller→callee edges only, no CFG blocks. Use this when you want a clean "what does this method call?" diagram.

```bash
uv --directory python run calltree \
  --callgraph callgraph.json \
  --from-class com.example.app.OrderService \
  --from-method processOrder \
  --pattern 'com\.example' \
  > calltree.json
```

Out-of-scope callees appear as `filtered: true` edges; recursive calls appear as `cycle: true` and are not expanded further.

Render:

```bash
# ASCII tree
uv --directory python run calltree-print --input calltree.json

# SVG
uv --directory python run calltree-to-dot --input calltree.json --svg -o calltree.svg

# Piped — ASCII tree
uv --directory python run calltree \
  --callgraph callgraph.json \
  --from-class com.example.app.OrderService \
  --from-method processOrder \
  --pattern 'com\.example' \
  | uv --directory python run calltree-print

# Piped — SVG
uv --directory python run calltree \
  --callgraph callgraph.json \
  --from-class com.example.app.OrderService \
  --from-method processOrder \
  --pattern 'com\.example' \
  | uv --directory python run calltree-to-dot --svg -o calltree.svg
```

> **Note:** Do not pipe `calltree` output through `ftrace-semantic`. That pipeline is for CFG-level (`cfg-root`) output.

---

## Backward Trace

`calltree` with `--to-class`/`--to-method` performs a backward BFS over the call graph and finds all call chains that reach a target method.

```bash
uv --directory python run calltree \
  --callgraph callgraph.json \
  --to-class com.example.app.JdbcOrderRepository \
  --to-method findById \
  > backward.json

uv --directory python run frames-print < backward.json
```

Constrain to a known entry point (bidirectional):

```bash
uv --directory python run calltree \
  --callgraph callgraph.json \
  --from-class com.example.app.OrderController \
  --from-method handleGet \
  --to-class com.example.app.JdbcOrderRepository \
  --to-method findById
```

Finds all chains from the `--from-class` method down to the `--to-class` method. Both forms emit the same flat `{nodes, calls, metadata}` schema. `--max-depth` caps backward BFS depth; `--max-chains` caps the number of returned chains (default: 50).

---

## Backward Data Dependency Slice

`ddg-inter-cfg` enriches a `calltree` artifact with per-method data dependency graphs (DDGs) and CFG edges. `ddg-slice` then performs an interprocedural backward slice: given a seed method and a local variable, it walks DDG edges backward and crosses method boundaries via parameter identity statements and return values.

`--local-var` accepts bare Java names (`exportData`) or exact SSA-renamed Jimple names (`exportData#0`).

### 1. Build the DDG Artifact

```bash
uv --directory python run calltree \
  --callgraph callgraph.json \
  --from-class com.example.app.OrderController \
  --from-method handleGet \
  --pattern 'com\.example' \
  | scripts/bytecode.sh --prefix com.example. "$CP" ddg-inter-cfg \
  > ddg-artifact.json
```

#### ddg-inter-cfg artifact schema (v2)

```json
{
  "metadata": { "root": "<com.example.app.OrderService: java.lang.String processOrder(int)>" },
  "calltree": {
    "nodes": [{ "id": "<sig>", "className": "OrderService", "methodName": "processOrder" }],
    "edges": [{ "from": "<caller-sig>", "to": "<callee-sig>" }]
  },
  "ddg": {
    "nodes": [
      { "id": "<sig>#s1", "method": "<sig>", "stmtId": "s1",
        "stmt": "i0 := @parameter0: int", "line": -1, "kind": "IDENTITY" }
    ],
    "edges": [
      { "from": "<sig>#s1", "to": "<sig>#s6", "edge_info": { "kind": "LOCAL" } },
      { "from": "<sigA>#s5", "to": "<sigB>#s2",
        "edge_info": { "kind": "HEAP", "field": "<com.example.app.Order: java.lang.String status>" } }
    ]
  }
}
```

Edge kinds: `LOCAL` (def-use on Jimple local), `HEAP` (field read/write via may-alias), `PARAM` (argument → parameter), `RETURN` (callee return → caller). Node IDs are compound keys `"<methodSig>#<stmtId>"`.

Existing artifacts on disk must be regenerated after upgrading.

### 2. Run the Backward Slice

```bash
scripts/bytecode.sh --prefix com.example. "$CP" ddg-slice \
  --input ddg-artifact.json \
  --method '<com.example.app.OrderController: java.lang.String handleGet(int)>' \
  --local-var '$stack3' \
  --output slice.json
```

Slice output:

```json
{
  "seed": { "method": "<...handleGet...>", "local_var": "$stack3" },
  "nodes": [
    { "method": "<...handleGet...>", "stmtId": "s3", "stmt": "$stack3 = virtualinvoke ...", "line": 15, "kind": "assign_invoke" },
    { "method": "<...processOrder...>", "stmtId": "s9", "stmt": "return result", "line": 21, "kind": "return" }
  ],
  "edges": [
    { "from": { "method": "<...processOrder...>", "stmtId": "s9" },
      "to":   { "method": "<...handleGet...>",    "stmtId": "s3" },
      "edge_info": { "kind": "return" } }
  ]
}
```

Intra-method edge kind: `ddg`. Cross-method kinds: `param` and `return`.

### 3. Render the Slice

```bash
# ASCII tree with edge-kind labels
uv --directory python run ddg-format --ascii --input slice.json

# SVG with method clusters and colored edges (LOCAL=black, PARAM=blue, RETURN=green)
uv --directory python run ddg-format --svg --input slice.json -o slice.svg

# Raw DOT
uv --directory python run ddg-format --dot --input slice.json
```

ASCII example:

```
[OrderController.handleGet L15] $stack3 = virtualinvoke svc.<OrderService: String processOrder(int)>(i0)
└── --RETURN--> [OrderService.processOrder L21] return result
    └── --LOCAL--> [OrderService.processOrder L17] result = virtualinvoke repo.<JdbcOrderRepository: String findById(int)>(id)
        └── --PARAM--> [JdbcOrderRepository.findById L7] id := @parameter0: int
```

---

## Reaching Conditions

`reaching-conditions` enumerates every DFS path from a method's entry to a given sink line and reports the branch conditions accumulated on each path. It is useful for answering "under what conditions is this line reachable?".

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  reaching-conditions \
  --from com.example.app.OrderService \
  --method processOrder \
  --to-line 42 \
  --output conditions.json
```

Options:

| Option | Required | Description |
|--------|----------|-------------|
| `--from` | yes | Fully-qualified class name |
| `--method` | yes | Method name |
| `--to-line` | yes | Sink line number |
| `--output` | no | Write JSON to file instead of stdout |

Output is a JSON array, one object per distinct path:

```json
[
  {
    "path_index": 0,
    "conditions": [
      {
        "type": "explicit",
        "jimple": "if $z0 == 0 goto label1",
        "source": "if $z0 == 0 goto label1",
        "polarity": "true",
        "class": "com.example.app.OrderService",
        "line": 27
      },
      {
        "type": "implicit_null",
        "jimple": "$r1 = order.<Order: String id>",
        "source": "order",
        "polarity": "not_null",
        "class": "com.example.app.OrderService",
        "line": 34
      }
    ]
  }
]
```

Condition types:

- **`explicit`** — a `JIfStmt` branch; `polarity` is `"true"` (branch taken) or `"false"` (branch not taken)
- **`implicit_null`** — a field dereference that implicitly requires the receiver to be non-null; `polarity` is always `"not_null"`

Every condition includes `class` (fully-qualified declaring class) and `line` (source line number).

Use `dump` first to find method line ranges when you need a concrete `--to-line` value:

```bash
scripts/bytecode.sh --prefix com.example. "$CP" dump com.example.app.OrderService \
  | jq '.methods[] | select(.method == "processOrder") | .lineEnd'
```

---

## JSP/EL Analysis

`merge-beans` combines JSF and Spring bean definitions into a unified registry. `jspmap` maps JSP EL actions through the call graph, consuming the unified beans and emitting the same flat `{nodes, calls, metadata}` schema as `calltree`.

```bash
uv --directory python run parse-faces-config \
  --faces-config /path/to/faces-config.xml \
  > jsf-beans.json

uv --directory python run scan-getbean \
  --beans spring-beans.json \
  --source-root /path/to/src \
  > spring-beans-wired.json

uv --directory python run merge-beans \
  --jsf jsf-beans.json \
  --spring spring-beans-wired.json \
  --output unified-beans.json

uv --directory python run jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --jsp /path/to/views \
  | uv --directory python run calltree-print
```

---

## Prolog Fact Emission

`prolog-emit` converts CFG, DDG, and AST analysis into a self-contained Prolog/Datalog fact base queryable with SWI-Prolog.

### 1. Extract AST Facts

```bash
uv --directory python run ast-emit \
  --source-root /path/to/source \
  --calltree expanded.json \
  --output ast.json
```

`--source-root` auto-discovers `src/main/java` directories. For multi-module projects, use `--source-dir` (repeatable) to specify source directories explicitly.

### 2. Emit Prolog Facts

```bash
python python/prolog_emit.py \
  --cfg expanded.json \
  --ddg ddg-artifact.json \
  --ast ast.json \
  --output facts.pl
```

All three inputs are required. Full fact vocabulary and design rationale: `docs/prolog-emit.md`.

### 3. Query with SWI-Prolog

```bash
swipl -g "consult('facts.pl'), method_id(M, Sig), writeln(M-Sig), fail ; true" -t halt
```

### 4. Run the Micro-Pass Pipeline

`prolog-runner` executes a sequence of Prolog micro-passes that transform and lift the fact base:

```bash
uv --directory python run prolog-runner \
  --input facts.pl \
  --output transformed.pl

# Run specific passes
uv --directory python run prolog-runner \
  --input facts.pl \
  --output transformed.pl \
  --passes type-simplify,boxing-eliminate

# Keep intermediates for debugging
uv --directory python run prolog-runner \
  --input facts.pl \
  --output transformed.pl \
  --keep-intermediates
```

Currently registered passes: `type-simplify`, `boxing-eliminate`, `string-builder-collapse`, `null-check-extract`, `iterator-canonicalize`, `accessor-detect`, `accessor-inline` (requires `accessor-detect`), `guard-group` (requires `null-check-extract`), `entity-shape-extract` (requires `type-simplify`), `data-flow-direction` (requires `accessor-inline`, `entity-shape-extract`), `delegation-detect` (requires `type-simplify`, `accessor-inline`).

The `--passes` flag accepts a comma-separated list and validates transitive dependencies.

---

## Source-Level Symbol Analysis (`symbol-types`)

`symbol-types` uses JavaParser + JavaSymbolSolver to resolve types and scopes for every symbol inside each method of a class, and to resolve the declaring type and signature of every method call site. It works from source files and optional JARs — no compiled bytecode required.

```bash
scripts/bytecode.sh symbol-types \
  --source-root /path/to/src/main/java \
  --class com.example.app.OrderService \
  --jar /path/to/lib.jar \
  --output symbols.json
```

No `classpath` argument is needed before `symbol-types` — omit it or pass an empty string.

### Options

| Option | Required | Description |
|--------|----------|-------------|
| `--source-root` | yes | Root directory of the Java source tree (searched recursively for the class) |
| `--class` | yes | Fully-qualified class name to analyze |
| `--jar` | no | Additional JARs for type resolution (repeatable) |
| `--tab-size` | no | Tab width for column number calculation (default: `4`) |
| `--output` | no | Write JSON to file instead of stdout |

### Output Schema

```json
{
  "class": "com.example.app.OrderService",
  "methods": [
    {
      "method": "processOrder",
      "symbols": [
        { "name": "this",    "type": "com.example.app.OrderService",  "scope": [12, 5, 30, 5] },
        { "name": "name",    "type": "java.lang.String",               "scope": [12, 5, 30, 5] },
        { "name": "orderId", "type": "java.lang.String",               "scope": [12, 5, 30, 5] },
        { "name": "result",  "type": "java.lang.String",               "scope": [14, 9, 30, 5] }
      ],
      "calls": [
        {
          "line": 15, "col": 24, "name": "findById",
          "resolved": {
            "declaring_type": "com.example.app.JdbcOrderRepository",
            "signature": "findById(java.lang.String)",
            "return_type": "com.example.app.Order"
          }
        },
        { "line": 18, "col": 12, "name": "doSomethingExternal", "resolved": null }
      ]
    }
  ]
}
```

### Symbol list ordering and scope

Each method's `symbols` list contains, in order:

1. `this` — present only for instance (non-static) methods; scope spans the full method body
2. **Referenced fields** — only class fields actually referenced in the method body (via bare name or `this.field`); scope spans the full method body
3. **Parameters** — scope spans the full method body
4. **Local variables** — scope starts at the declaration line, ends at the closing brace of the enclosing block

Scope is `[startLine, startCol, endLine, endCol]` (1-based, tab-expanded according to `--tab-size`).

Types resolve to fully-qualified names (`java.lang.String`, `int`) when JavaSymbolSolver can reach them. When a type cannot be resolved (missing JAR, external dependency) the field `"type"` is `"unknown"`.

### Call site resolution

`calls` is a flat list of every method call expression inside the method body. Each entry has:

- `line`, `col` — position of the method **name token** (not the start of the expression, so chained calls on the same line get distinct columns)
- `name` — the unqualified method name
- `resolved` — resolved declaration (`declaring_type`, `signature`, `return_type`), or `null` if JavaSymbolSolver cannot resolve it (e.g. the declaring type's JAR is not on the solver path)

---

## JaCoCo Coverage Report

`jacoco-coverage` parses a JaCoCo XML report and emits uncovered lines as JSON, optionally filtered by package, class, and line range.

```bash
uv --directory python run jacoco-coverage \
  --input target/site/jacoco/jacoco.xml \
  --package com/example/app \
  --class OrderService.java \
  --from-line 100 --to-line 200
```

Output:

```json
{
  "sourcefiles": [
    {
      "sourcefile": "OrderService.java",
      "missed_lines": [
        {"line": 142, "missed_instructions": 3},
        {"line": 157, "missed_instructions": 1}
      ]
    }
  ],
  "total_uncovered_lines": 2
}
```

All filters are optional.

---

## Dynamic Instrumentation (Logging Agent)

`logging-agent` is a self-contained Java instrumentation agent that rewrites bytecode at class-load time to capture runtime behavior without modifying source code. It complements the static analysis tools: where `cfg-index` + `cfg-root` reason about structure, the logging agent records what actually executes.

### Build

```bash
cd logging-agent && mvn package
# produces: logging-agent/target/logging-agent-1.0.jar (ASM shaded in)
```

### Modes

| Flag | Mode |
|---|---|
| `-Dlogging.agent.enabled=true` | SQL call-site logging — logs the first String arg of configured JDBC methods |
| `-Dlogging.agent.trace=true` | Line execution trace — logs every source line executed |
| `-Dlogging.agent.branch=true` | Branch decision trace — logs every conditional jump with runtime operand values and TAKEN/NOT TAKEN outcome |
| `-Dlogging.agent.json=true` | JSON output — replaces human-readable text with newline-delimited JSON prefixed `[J]` |
| `-Dlogging.agent.stack=true` | Include call stack (up to 12 frames) in every JSON event |

Modes compose: you can combine `trace`, `branch`, and `json` in a single run.

### Configuration

`prefix` is **required** — the agent instruments nothing and warns if it is not set.

```bash
# Via agent arg (slash-separated, comma for multiple)
-javaagent:logging-agent.jar=prefix=com/example,com/other

# Via system property (takes precedence over agent arg)
-Dlogging.agent.prefix=com/example
```

Additional optional agent arg: `methods=prepareStatement,executeQuery` (JDBC methods to intercept; default: `prepareStatement`).

### Usage Examples

```bash
# JSON trace with call stacks
java -javaagent:logging-agent/target/logging-agent-1.0.jar=prefix=com/example \
    -Dlogging.agent.json=true -Dlogging.agent.stack=true \
    -jar myapp.jar

# Human-readable line + branch trace
java -javaagent:logging-agent/target/logging-agent-1.0.jar=prefix=com/example \
    -Dlogging.agent.trace=true -Dlogging.agent.branch=true \
    -jar myapp.jar

# SQL audit only
java -javaagent:logging-agent/target/logging-agent-1.0.jar=prefix=com/example \
    -Dlogging.agent.enabled=true \
    -jar myapp.jar
```

### JSON Event Schema

All events are written to stderr, one per line, prefixed `[J]`:

```
[J] {"t":"enter","cls":"com.example.MyClass","m":"myMethod","depth":1}
[J] {"t":"trace","cls":"com.example.MyClass","m":"myMethod","l":42,"depth":1}
[J] {"t":"branch","cls":"...","m":"...","l":58,"op":"IFEQ","val":0,"taken":true,"depth":1}
[J] {"t":"branch","cls":"...","m":"...","l":96,"op":"IFNONNULL","ref_null":false,"taken":true,"depth":1}
[J] {"t":"branch","cls":"...","m":"...","l":111,"op":"IF_ICMPNE","lhs":10,"rhs":6,"taken":true,"depth":1}
[J] {"t":"sql","method":"prepareStatement","sql":"SELECT ...","depth":1}
[J] {"t":"exit","cls":"com.example.MyClass","m":"myMethod","depth":1}
```

The `depth` field tracks call nesting. The optional `stk` field is an array of up to 12 frame strings.

---

## J2EE Static Analysis

A suite of composable CLI tools that derive a full static stack map of a JSF + Spring HttpInvoker application — from JSP button click to DAO — without running the app. Each tool reads and writes JSON so they can be piped together.

See **[docs/j2ee-pipeline.md](docs/j2ee-pipeline.md)** for the full dependency diagram, tool reference table, and end-to-end composition example.

### Stack map in one pipeline

```bash
WEB=ClientWar/WEB-INF
APP=ServerWar/WEB-INF

# Entry points: which JSF managed beans handle which actions
parse-faces-config --faces-config $WEB/faces-config.xml --ctags ctags.json \
  > jsf-beans.json

# Web-layer Spring beans + cross-WAR bridge
parse-web-xml --web-xml $WEB/web.xml --spring | parse-spring-configs.sh > spring-beans-web.json
extract-http-invokers --beans spring-beans-web.json > proxies.json
parse-remoting-config --remoting-config $APP/remoting-servlet.xml > endpoints.json
bridge-cross-war --proxies proxies.json --endpoints endpoints.json > bridges.json

# Server-layer beans (scan for implicit getBean() deps + merge)
parse-web-xml --web-xml $APP/web.xml --spring | parse-spring-configs.sh > spring-beans-server.json
scan-getbean --beans spring-beans-server.json --source-root ServerWar/src > server-scanned.json
merge-beans --spring spring-beans-server.json --spring server-scanned.json > unified-beans-server.json

# First merge: combine JSF + web-layer Spring beans
merge-beans --jsf jsf-beans.json --spring spring-beans-web.json > merged-pre-scan.json

# Scan merged beans for implicit getBean() deps (tree-sitter AST, no regex)
scan-getbean --beans merged-pre-scan.json --source-root ClientWar/src > merged-scanned.json

# Second merge: layer implicit wiring back onto the pre-scan registry
merge-beans --spring merged-pre-scan.json --spring merged-scanned.json > unified-beans-web.json
```

The outputs compose: first `merge-beans` combines JSF + web-layer Spring beans so `scan-getbean` can scan all of them together → second `merge-beans` layers the discovered implicit wiring back in → `unified-beans-web.json` is the complete web-layer registry consumed by `jspmap` → `bridges.json` maps client-side `getBean()` deps to server-WAR refs → `unified-beans-server.json` shows full server-side wiring (including implicit `getBean()` deps) down to DAO.

---

## Testing

Run everything:

```bash
bash run-all-tests.sh
```

Or run suites individually:

```bash
cd java && mvn test -q
uv --directory python run pytest tests/ -q
bash test-fixtures/run-e2e.sh
```

The end-to-end suite compiles fixture classes, builds a shared call graph, and exercises the full pipeline from `buildcg` through trace slicing, DDG, AST extraction, and Prolog fact emission. The [full-pipeline test](test-fixtures/tests/test_full_pipeline.sh) chains every major tool in one flow and is the best place to see how the pieces fit together.

---

## Quick Reference

```bash
./build.sh

# All Java commands: scripts/bytecode.sh [--prefix <pkg.>] <classpath> <subcommand> [options]

# Build call graph
scripts/bytecode.sh --prefix com.example. "$CP" buildcg --output callgraph.json

# Inspect a class
scripts/bytecode.sh --prefix com.example. "$CP" dump com.example.app.OrderService

# Forward trace (build index, then root at entry point)
scripts/bytecode.sh --prefix com.example. "$CP" \
  cfg-index --call-graph callgraph.json --cfg-output cfg-index.json
uv --directory python run cfg-root \
  --input cfg-index.json --from com.example.app.OrderService --from-method processOrder \
  --output forward.json
# By source line:
uv --directory python run cfg-root \
  --input cfg-index.json --from com.example.app.OrderService --from-line 17 \
  --output forward.json

# Backward trace
uv --directory python run calltree \
  --callgraph callgraph.json --to-class com.example.app.JdbcOrderRepository --to-method findById

# Call tree (methods only)
uv --directory python run calltree \
  --callgraph callgraph.json --from-class com.example.app.OrderService --from-method processOrder \
  --pattern 'com\.example' \
  | uv --directory python run calltree-to-dot --svg -o calltree.svg
uv --directory python run calltree \
  --callgraph callgraph.json --from-class com.example.app.OrderService --from-method processOrder \
  --pattern 'com\.example' \
  | uv --directory python run calltree-print

# CFG post-processing steps
uv --directory python run xtrace-slice         --expand-refs --input forward.json --output expanded.json
uv --directory python run xtrace-slice         --input expanded.json --to com.example.app.JdbcOrderRepository --output slice.json
uv --directory python run xtrace-slice         --input forward.json --from com.example.app.OrderService --to com.example.app.OrderService --from-line 17 --to-line 23 --output intra.json
uv --directory python run ftrace-semantic      --input slice.json --output semantic.json
uv --directory python run ftrace-semantic-to-dot --input semantic.json --output trace.svg
uv --directory python run ftrace-validate      --input semantic.json
uv --directory python run ftrace-src-flat-paths --source-root /path/to/project --input slice.json --output paths.json
uv --directory python run frames-print         --input backward.json

# Full CFG pipeline
scripts/bytecode.sh --prefix com.example. "$CP" \
  cfg-index --call-graph callgraph.json --cfg-output cfg-index.json
uv --directory python run cfg-root \
  --input cfg-index.json --from com.example.app.OrderService --from-line 17 --output forward.json
uv --directory python run xtrace-slice --expand-refs \
  --to com.example.app.JdbcOrderRepository \
  --input forward.json \
  | uv --directory python run ftrace-semantic \
  | uv --directory python run ftrace-semantic-to-dot --output trace.svg

# Reaching conditions (paths to a sink line)
scripts/bytecode.sh --prefix com.example. "$CP" \
  reaching-conditions --from com.example.app.OrderService --method processOrder --to-line 42

# Backward data dependency slice (piped)
uv --directory python run calltree \
  --callgraph callgraph.json --from-class com.example.app.OrderController --from-method handleGet \
  --pattern 'com\.example' \
  | scripts/bytecode.sh --prefix com.example. "$CP" ddg-inter-cfg \
  | scripts/bytecode.sh --prefix com.example. "$CP" ddg-slice \
      --method '<com.example.app.OrderController: java.lang.String handleGet(int)>' \
      --local-var '$stack3'

# Backward data dependency slice (file-based)
scripts/bytecode.sh --prefix com.example. "$CP" ddg-inter-cfg \
  --input calltree.json --output ddg-artifact.json
scripts/bytecode.sh --prefix com.example. "$CP" ddg-slice \
  --input ddg-artifact.json \
  --method '<com.example.app.OrderService: java.lang.String processOrder(int)>' \
  --local-var 'result' \
  --output slice.json

# Render backward slice
uv --directory python run ddg-format --ascii --input slice.json
uv --directory python run ddg-format --svg --input slice.json -o slice.svg
uv --directory python run ddg-format --dot --input slice.json

# AST extraction and Prolog fact emission
uv --directory python run ast-emit \
  --source-root /path/to/source --calltree expanded.json --output ast.json
python python/prolog_emit.py \
  --cfg expanded.json --ddg ddg-artifact.json --ast ast.json --output facts.pl
swipl -g "consult('facts.pl'), method_id(M, Sig), writeln(M-Sig), fail ; true" -t halt

# Symbol types (source-level: types, scopes, call-site resolution)
scripts/bytecode.sh symbol-types \
  --source-root /path/to/src/main/java \
  --class com.example.app.OrderService \
  --jar /path/to/lib.jar \
  --output symbols.json

# JaCoCo coverage
uv --directory python run jacoco-coverage \
  --input target/site/jacoco/jacoco.xml --package com/example/app --class OrderService.java

# Build logging agent
cd logging-agent && mvn package && cd ..
```

## Notes

- Java launchers set `-Xss4m -Xmx8g`
- The CLI expects compiled bytecode (`.class` files), not source files
- Most JSON-writing commands create parent directories for `--output` automatically
