# Java Bytecode Tools

[![CI](https://github.com/avishek-sen-gupta/java-bytecode-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/avishek-sen-gupta/java-bytecode-tools/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE.md)

Interprocedural call tracing and control-flow graph construction from compiled Java bytecode. Given any code path you want to understand — "what happens when this method fires?" or "what calls this DAO method?" — these tools build structural call graphs and CFGs from `.class` files and let you trace through them in both directions, producing JSON trees and SVG visualizations.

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
- Java commands write JSON to stdout by default; `xtrace` is the exception and requires `--cfg-output <file>` plus `--stmt-ast-output <file>`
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
  xtrace --call-graph callgraph.json \
  --from com.example.app.OrderService --from-method processOrder \
  --cfg-output forward.json \
  --stmt-ast-output forward-stmts.json
uv --directory python run ftrace-expand-refs --input forward.json \
  | uv --directory python run ftrace-inter-slice --to com.example.app.JdbcOrderRepository \
  | uv --directory python run ftrace-semantic \
  | uv --directory python run ftrace-semantic-to-dot --output trace.svg
```

## Tool Pipeline Overview

There are three main artifact families:

- `buildcg` produces the call-graph JSON that feeds all method-level tools
- `xtrace` produces a CFG-rich trace envelope that feeds the slicing/semantic pipeline
- `fw-calltree`, `rev-calltree`, and `jspmap` all converge on the same flat `{nodes, calls, metadata}` schema for printing and rendering

```mermaid
flowchart LR
    classDef artifact fill:#f6f8fa,stroke:#6b7280,color:#111827
    classDef entry fill:#e0f2fe,stroke:#0369a1,color:#0f172a
    classDef view fill:#ecfccb,stroke:#4d7c0f,color:#1f2937

    subgraph inputs["Inputs"]
        cp[(classpath)]:::artifact
        jsp[(JSP files)]:::artifact
        webxml[(web.xml)]:::artifact
        src[(Java source)]:::artifact
    end

    dump[dump]:::entry
    buildcg[buildcg]:::entry
    xtrace[xtrace]:::entry

    ranges[(method ranges JSON)]:::artifact
    cg[(call graph JSON)]:::artifact
    trace[(trace envelope JSON<br/>trace + refIndex)]:::artifact
    flat[(flat graph JSON<br/>nodes + calls + metadata)]:::artifact
    semantic[(semantic graph JSON)]:::artifact

    fw[fw-calltree]:::entry
    rev[rev-calltree]:::entry
    beanreg[bean-registry]:::entry
    jspmap[jspmap]:::entry
    beansjson[(bean registry JSON)]:::artifact

    inter[ftrace-inter-slice]:::entry
    intra[ftrace-intra-slice]:::entry
    expand[ftrace-expand-refs]:::entry
    sem[ftrace-semantic]:::entry

    cpview[calltree-print]:::view
    fpview[frames-print]:::view
    dotview[calltree-to-dot]:::view
    semdot[ftrace-semantic-to-dot]:::view
    validate[ftrace-validate]:::view

    cp --> dump
    cp --> buildcg
    cp --> xtrace

    dump --> ranges
    buildcg --> cg
    cg --> xtrace
    cg --> fw
    cg --> rev
    cg --> jspmap
    webxml --> beanreg
    beanreg --> beansjson
    beansjson --> jspmap
    jsp --> jspmap

    xtrace --> trace
    trace --> expand
    expand --> expanded[(expanded trace JSON)]:::artifact
    expanded --> inter
    expanded --> intra
    expanded --> sem
    inter --> sem
    intra --> sem
    sem --> semantic
    semantic --> semdot
    semantic --> validate

    flatpaths[ftrace-src-flat-paths]:::view
    flatpathsjson[(flat paths JSON<br/>steps + branchOutcome)]:::artifact

    inter --> flatpaths
    intra --> flatpaths
    src --> flatpaths
    flatpaths --> flatpathsjson

    fw --> flat
    rev --> flat
    jspmap --> flat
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
    expanded --> prologemit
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
| `xtrace` | Forward trace from an entry point; produces CFG-rich trace envelope + statement AST sidecar | `buildcg` |
| `reaching-conditions` | Enumerate paths to a sink line with accumulated branch conditions | _(classpath only)_ |
| `ddg-inter-cfg` | Build interprocedural data dependency graph (DDG) artifact | `fw-calltree` / `rev-calltree` / `jspmap` (flat graph) |
| `ddg-slice` | Backward data dependency slice from a seed variable | `ddg-inter-cfg` |
| `build-index` | Serialize SootUp program model to 18 TSV files for DuckDB ingestion | _(classpath only)_ |

### Python (`uv --directory python run <tool>`)

#### Analysis
| Tool | Purpose | Consumes output of |
|---|---|---|
| `fw-calltree` | Forward call tree (methods only) from a named entry point | `buildcg` |
| `rev-calltree` | Backward BFS — all call chains that reach a target method | `buildcg` |
| `jspmap` | Map JSP EL actions through the call graph | `buildcg`, `merge-beans` |

#### CFG post-processing
| Tool | Purpose | Consumes output of |
|---|---|---|
| `ftrace-expand-refs` | Expand `ref` nodes with full method bodies from `refIndex` | `xtrace` |
| `ftrace-inter-slice` | Interprocedural CFG slice (from/to class or line) | `ftrace-expand-refs` |
| `ftrace-intra-slice` | Intraprocedural CFG slice between two source lines | `ftrace-expand-refs` |
| `ftrace-semantic` | Build semantic graph from an expanded trace | `ftrace-expand-refs`, `ftrace-inter-slice` |
| `ftrace-src-flat-paths` | Enumerate all execution paths with source text and branch outcomes | `ftrace-inter-slice` / `ftrace-intra-slice` |
| `ftrace-validate` | Validate semantic graph output | `ftrace-semantic` |

#### Rendering and printing
| Tool | Purpose | Consumes output of |
|---|---|---|
| `ftrace-semantic-to-dot` | Render semantic graph to DOT/SVG | `ftrace-semantic` |
| `calltree-print` | Print flat call tree as ASCII | `fw-calltree` / `rev-calltree` / `jspmap` |
| `calltree-to-dot` | Render flat call tree to DOT/SVG | `fw-calltree` / `rev-calltree` / `jspmap` |
| `frames-print` | Print backward trace chains | `rev-calltree` |
| `ddg-format` | Render DDG slice as ASCII tree, SVG, or DOT | `ddg-slice` |

#### Prolog / inference
| Tool | Purpose | Consumes output of |
|---|---|---|
| `ast-emit` | Extract AST facts from Java source files | `fw-calltree` / `rev-calltree` / `jspmap` (flat graph) |
| `prolog-emit` | Emit CFG, DDG, and AST as a Prolog fact base | `ftrace-expand-refs`, `ddg-inter-cfg`, `ast-emit` |
| `prolog-runner` | Execute Prolog micro-pass pipeline over a fact base | `prolog-emit` |

#### Utilities
| Tool | Purpose | Consumes output of |
|---|---|---|
| `jacoco-coverage` | Parse JaCoCo XML and report uncovered lines | _(JaCoCo XML only)_ |

#### DuckDB Program Model Index

Two-step pipeline: `build-index` (Java) serializes the SootUp program model to TSV files; `build-index-db` (Python) loads them into DuckDB. The database then backs fast call tree traversal and class hierarchy queries without re-parsing bytecode. See [docs/db-index.md](docs/db-index.md) for flags, schema, and the Python query API.

| Tool | Purpose | Consumes output of |
|------|---------|-------------------|
| `build-index-db` | Load 18 TSV files into a DuckDB database (two parallel waves) | `build-index` |
| `index-sanity-check` | Print row counts for key tables — quick load validation | `build-index-db` |
| `db-fw-calltree` | DB-backed forward call tree; same `{nodes, calls, metadata}` schema as `fw-calltree` | `build-index-db` |
| `compare-calltrees` | Run both `fw-calltree` and `db-fw-calltree`, print node/edge diff | `buildcg`, `build-index-db` |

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

The `lineStart` and `lineEnd` values are how `xtrace` and `rev-calltree` identify methods when you use `--from-line` or `--to-line`.

### 3. Forward Trace from an Entry Point (xtrace)

```bash
# By method name (simpler when unambiguous)
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json \
  --from com.example.app.OrderService --from-method processOrder \
  --cfg-output forward.json \
  --stmt-ast-output forward-stmts.json

# By source line (use dump to find it; required when the name is overloaded)
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json \
  --from com.example.app.OrderService --from-line 17 \
  --cfg-output forward.json \
  --stmt-ast-output forward-stmts.json
```

`--from-line` and `--from-method` are mutually exclusive. If the method name is overloaded, the error message lists all overloads with their line numbers.

`xtrace` runs a two-pass pipeline:

1. **Discover** — DFS over the call graph from the entry point, classifying each reachable method as normal, cycle, or filtered
2. **Build** — construct the CFG-rich body for the root method; emit all other methods as lightweight `ref` nodes with full bodies in a flat `refIndex`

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

Non-root callees are `ref` leaves in `children`; their full bodies live in `refIndex`. Recursive edges become `cycle` leaves. Filtered or unresolved callees become `filtered` leaves.

`xtrace` also writes a second artifact via `--stmt-ast-output`: a sidecar keyed by global statement IDs. Each entry carries the serialized Jimple statement AST plus best-effort source-name mappings for anonymized locals. Downstream CFG tools still consume the main CFG artifact from `--cfg-output`.

### 4. Filters

`xtrace` accepts `--filter <json-file>`:

```json
{
  "allow": ["com.example.app"],
  "stop": ["com.example.app.JdbcOrderRepository"]
}
```

- **`allow`**: if non-empty, only matching class prefixes are eligible for recursion
- **`stop`**: matching class prefixes are emitted as `filtered` leaves instead of being expanded
- **Precedence**: `allow` is checked first; a class matching both is stopped

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json \
  --from com.example.app.OrderService --from-method processOrder \
  --filter test-fixtures/filter.json \
  --cfg-output filtered.json \
  --stmt-ast-output filtered-stmts.json
```

### 5. Slice, Expand, and Render (post-processing pipeline)

All post-processing Python tools compose as Unix filters — they read stdin when `--input` is omitted and write stdout when `--output` is omitted. `xtrace` itself is file-based and must run first.

#### Inter-procedural slice

```bash
uv --directory python run ftrace-inter-slice \
  --input forward.json \
  --to com.example.app.JdbcOrderRepository \
  --output slice.json
```

Slice modes:

- `--from CLASS [--from-line N]`: subtree rooted at that method
- `--to CLASS [--to-line N]`: paths from root that reach the target
- `--from ... --to ...`: find the `--from` subtree, then prune to paths reaching `--to`

The output has the same envelope shape as `xtrace` output, with `refIndex` reduced to only the signatures still referenced.

#### Intra-procedural CFG slice

`ftrace-intra-slice` slices a single method's CFG to blocks on the path between two source lines (blocks forward-reachable from `--from-line` intersected with blocks backward-reachable from `--to-line`):

```bash
uv --directory python run ftrace-intra-slice \
  --input forward.json \
  --class com.example.app.OrderService \
  --from-line 17 \
  --to-line 23 \
  --output intra.json
```

#### Expand ref nodes

```bash
uv --directory python run ftrace-expand-refs --input forward.json --output expanded.json
```

Replaces `ref: true` leaves with full method bodies from `refIndex`. Accepts raw `xtrace` envelopes; avoids cyclic expansion. **Run `ftrace-expand-refs` before `ftrace-inter-slice`** — ref nodes in the raw xtrace output have `lineStart: null`, so `--to-line` matching fails on unexpanded traces.

#### Build a semantic graph and render SVG

```bash
uv --directory python run ftrace-semantic --input expanded.json --output semantic.json
uv --directory python run ftrace-semantic-to-dot --input semantic.json --output trace.svg
```

The semantic pass merges duplicate source-line statements, assigns exception clusters, and emits graph-friendly nodes and edges. The renderer produces DOT/SVG with method clusters, per-line nodes (green=call, blue=branch, beige=assignment), diamond branch nodes, T/F edges, and red cross-cluster edges linking call sites to callee entries.

#### Validate semantic output

```bash
uv --directory python run ftrace-validate --input semantic.json
```

#### Full pipeline piped end-to-end

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json \
  --from com.example.app.OrderService --from-line 17 \
  --cfg-output forward.json \
  --stmt-ast-output forward-stmts.json
uv --directory python run ftrace-expand-refs --input forward.json \
  | uv --directory python run ftrace-inter-slice --to com.example.app.JdbcOrderRepository \
  | uv --directory python run ftrace-semantic \
  | uv --directory python run ftrace-semantic-to-dot --output trace.svg
```

### 6. Flat Execution Paths

`ftrace-src-flat-paths` enumerates all source-to-sink execution paths through a sliced CFG, producing source-enriched step sequences with branch outcome indicators. Consumes `ftrace-inter-slice` or `ftrace-intra-slice` output and requires Java source files for source-line text.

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

`fw-calltree` walks the call graph from a named entry point and emits a flat `{nodes, calls, metadata}` graph of all transitively reachable methods — method nodes and caller→callee edges only, no CFG blocks. Use this when you want a clean "what does this method call?" diagram.

```bash
uv --directory python run fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderService \
  --method processOrder \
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
uv --directory python run fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
  | uv --directory python run calltree-print

# Piped — SVG
uv --directory python run fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
  | uv --directory python run calltree-to-dot --svg -o calltree.svg
```

> **Note:** Do not pipe `fw-calltree` output through `ftrace-semantic`. That pipeline is for CFG-level (`xtrace`) output.

---

## Backward Trace

`rev-calltree` performs a backward BFS over the call graph and finds all call chains that reach a target method.

```bash
uv --directory python run rev-calltree \
  --call-graph callgraph.json \
  --to-class com.example.app.JdbcOrderRepository \
  --to-line 7 \
  > backward.json

uv --directory python run frames-print < backward.json
```

Constrain to a known entry point:

```bash
uv --directory python run rev-calltree \
  --call-graph callgraph.json \
  --from-class com.example.app.OrderController \
  --from-line 15 \
  --to-class com.example.app.JdbcOrderRepository \
  --to-line 7
```

Finds all chains from the `--from-class` method down to the `--to-class` method. Both forms emit the same flat `{nodes, calls, metadata}` schema. `--max-depth` caps backward BFS depth; `--max-chains` caps the number of returned chains (default: 50).

---

## Backward Data Dependency Slice

`ddg-inter-cfg` enriches a `fw-calltree` artifact with per-method data dependency graphs (DDGs) and CFG edges. `ddg-slice` then performs an interprocedural backward slice: given a seed method and a local variable, it walks DDG edges backward and crosses method boundaries via parameter identity statements and return values.

`--local-var` accepts bare Java names (`exportData`) or exact SSA-renamed Jimple names (`exportData#0`).

### 1. Build the DDG Artifact

```bash
uv --directory python run fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderController \
  --method handleGet \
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

`merge-beans` combines JSF and Spring bean definitions into a unified registry. `jspmap` maps JSP EL actions through the call graph, consuming the unified beans and emitting the same flat `{nodes, calls, metadata}` schema as `fw-calltree` and `rev-calltree`.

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

`logging-agent` is a self-contained Java instrumentation agent that rewrites bytecode at class-load time to capture runtime behavior without modifying source code. It complements the static analysis tools: where `xtrace` reasons about structure, the logging agent records what actually executes.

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

# Forward trace (by method name or line)
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json --from com.example.app.OrderService --from-method processOrder \
  --cfg-output forward.json --stmt-ast-output forward-stmts.json
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json --from com.example.app.OrderService --from-line 17 \
  --cfg-output forward.json --stmt-ast-output forward-stmts.json

# Backward trace
uv --directory python run rev-calltree \
  --call-graph callgraph.json --to-class com.example.app.JdbcOrderRepository --to-line 7

# Call tree (methods only)
uv --directory python run fw-calltree \
  --callgraph callgraph.json --class com.example.app.OrderService --method processOrder \
  --pattern 'com\.example' \
  | uv --directory python run calltree-to-dot --svg -o calltree.svg
uv --directory python run fw-calltree \
  --callgraph callgraph.json --class com.example.app.OrderService --method processOrder \
  --pattern 'com\.example' \
  | uv --directory python run calltree-print

# CFG post-processing steps
uv --directory python run ftrace-expand-refs   --input forward.json --output expanded.json
uv --directory python run ftrace-inter-slice   --input expanded.json --to com.example.app.JdbcOrderRepository --output slice.json
uv --directory python run ftrace-intra-slice   --input expanded.json --class com.example.app.OrderService --from-line 17 --to-line 23 --output intra.json
uv --directory python run ftrace-semantic      --input expanded.json --output semantic.json
uv --directory python run ftrace-semantic-to-dot --input semantic.json --output trace.svg
uv --directory python run ftrace-validate      --input semantic.json
uv --directory python run ftrace-src-flat-paths --source-root /path/to/project --input sliced.json --output paths.json
uv --directory python run frames-print         --input backward.json

# Full CFG pipeline
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json --from com.example.app.OrderService --from-line 17 \
  --cfg-output forward.json --stmt-ast-output forward-stmts.json
uv --directory python run ftrace-expand-refs --input forward.json \
  | uv --directory python run ftrace-inter-slice --to com.example.app.JdbcOrderRepository \
  | uv --directory python run ftrace-semantic \
  | uv --directory python run ftrace-semantic-to-dot --output trace.svg

# Reaching conditions (paths to a sink line)
scripts/bytecode.sh --prefix com.example. "$CP" \
  reaching-conditions --from com.example.app.OrderService --method processOrder --to-line 42

# Backward data dependency slice (piped)
uv --directory python run fw-calltree \
  --callgraph callgraph.json --class com.example.app.OrderController --method handleGet \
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

# JaCoCo coverage
uv --directory python run jacoco-coverage \
  --input target/site/jacoco/jacoco.xml --package com/example/app --class OrderService.java

# Build logging agent
cd logging-agent && mvn package && cd ..
```

## Notes

- Java launchers set `-Xss4m -Xmx8g`
- The CLI expects compiled bytecode (`.class` files), not source files
- Most JSON-writing commands create parent directories for `--output` automatically; `xtrace` does the same for both `--cfg-output` and `--stmt-ast-output`
