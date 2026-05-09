# Java Bytecode Tools

[![CI](https://github.com/avishek-sen-gupta/java-bytecode-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/avishek-sen-gupta/java-bytecode-tools/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE.md)

Interprocedural call tracing and control-flow graph construction from Java source and bytecode. Given any code path you want to understand — "what happens when this method fires?" or "what calls this DAO method?" — these tools build structural call graphs and CFGs from compiled `.class` files and let you trace through them in both directions, producing JSON trees and SVG visualizations.

The repository combines:

- A Java CLI built on SootUp for call-graph construction and interprocedural tracing
- A Java instrumentation agent (`logging-agent`) for dynamic runtime tracing via bytecode instrumentation
- A small Python toolchain for method-level call-graph views, trace slicing, ref expansion, semantic graph building, validation, and DOT/SVG rendering
- A fixture project plus end-to-end tests that exercise the full pipeline

**Forward trace of `OrderService.processOrder`** — branches, calls to repository and internal methods, resolved down to source lines:

<p align="center">
  <img src="docs/forward-trace-example.svg" alt="Forward trace visualization" width="700">
</p>

Key Java commands:

- `buildcg`: build caller → callee edges for project classes
- `dump`: list methods in a class with source line ranges
- `xtrace`: forward interprocedural trace from an entry point
- `ddg-inter-cfg`: enrich a `fw-calltree` artifact with per-method data dependency graphs (DDGs) and CFG edges
- `ddg-slice`: backward interprocedural data dependency slice — given a method signature and a local variable name (bare Java name or exact SSA-renamed Jimple name), walk DDG edges and method boundaries to produce the upstream dependency subgraph

Key Python commands:

- `fw-calltree`: walk call-graph JSON and emit a flat `{nodes, calls, metadata}` call graph reachable from a named method (methods only, no CFG)
- `calltree-print`: render `fw-calltree` output as an ASCII call tree
- `calltree-to-dot`: render `fw-calltree` output as a DOT/SVG call-tree diagram
- `rev-calltree`: backward interprocedural trace to a target method; emits flat `{nodes, calls, metadata}` graph
- `frames-print`: pretty-print backward trace chains
- `ftrace-inter-slice`: extract a subtree or path-constrained slice from `xtrace` output
- `ftrace-intra-slice`: slice a single method's CFG to the blocks on the path between two source lines
- `ftrace-expand-refs`: replace `ref` leaves with full method bodies
- `ftrace-semantic`: normalize raw `xtrace` JSON into a semantic graph (CFG-level)
- `ftrace-semantic-to-dot`: render semantic graph JSON as DOT/SVG
- `ftrace-validate`: validate semantic graph output
- `ftrace-src-flat-paths`: enumerate all source-to-sink execution paths through a sliced CFG, producing source-enriched step sequences with branch outcome indicators for LLM-based test generation
- `ddg-format`: render backward-slice DDG output as ASCII tree, DOT, or SVG — with edge-kind labels and method clusters
- `bean-registry`: merge JSF + Spring bean definitions into a single JSON registry; auto-discovers configs from `web.xml` and/or accepts explicit `--spring-configs` paths
- `jspmap`: map JSP EL actions through a call graph; consumes bean registry JSON (from `bean-registry` CLI); emits flat {nodes, calls, metadata} consumable by calltree-print, frames-print, calltree-to-dot
- `ast-emit`: extract source-level AST facts from Java source files using tree-sitter, scoped to the classes discovered in CFG/DDG inputs
- `prolog-emit`: emit a self-contained Prolog/Datalog fact base from CFG, DDG, and AST JSON — one `.pl` file per entry point, queryable with SWI-Prolog
- `jacoco-coverage`: parse a JaCoCo XML report and emit uncovered lines as JSON, optionally filtered by package, class, and line range

## Tool Combinations

There are three main output families in this repo:

- `buildcg` produces the shared call-graph JSON that feeds method-level tools
- `xtrace` produces a CFG-rich trace envelope that feeds the trace/semantic pipeline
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
    trace --> inter
    trace --> intra
    inter --> expand
    intra --> expand
    expand --> expanded[(expanded trace JSON)]:::artifact
    expanded --> sem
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

## Logging Agent (Dynamic Instrumentation)

`logging-agent` is a self-contained Java instrumentation agent that rewrites bytecode at class-load time to capture runtime behavior without modifying source code. It complements the static analysis tools: where `xtrace` and `fw-calltree` reason about structure, the logging agent records what actually executes.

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

Additional agent args (all optional):

```
methods=prepareStatement,executeQuery   # JDBC methods to intercept (default: prepareStatement)
```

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

## Setup

```bash
./build.sh
```

Requirements checked by the build script:

- Java 21+
- Maven
- Python 3.13+
- `uv`
- `jq` for the end-to-end test suite

`build.sh` compiles the Java project, copies Maven runtime dependencies into `java/target/dependency/`, and creates the Python environment in `python/.venv`.

### Pre-Commit Hooks

```bash
pre-commit install
```

Hooks run automatically on commit:

- [Black](https://github.com/psf/black) — Python formatting
- [google-java-format](https://github.com/google/google-java-format) — Java formatting
- [Talisman](https://github.com/thoughtworks/talisman) — secret detection
- [Pyright](https://github.com/microsoft/pyright) — Python type checking
- [pip-audit](https://github.com/pypa/pip-audit) — Python dependency vulnerability scanning
- E2E test suite

## Command Shape

All bytecode commands go through `scripts/bytecode.sh`:

```bash
scripts/bytecode.sh [--prefix <package-prefix>] <classpath> <subcommand> [options]
```

Notes:

- `--prefix` limits analysis to classes whose fully qualified name starts with the given prefix. Without it, every class visible on the classpath is analyzed.
- `<classpath>` is a colon-separated classpath of compiled classes and jars
- Java JSON-producing commands write to stdout by default; use `--output <file>` to write a file instead
- Python tools that accept `--input` also read from stdin when `--input` is omitted
- Python tools that accept `--output` write to stdout when `--output` is omitted

Example shape:

```bash
scripts/bytecode.sh --prefix com.example. /path/to/classes buildcg --output callgraph.json
```

## Quick Start

The repository ships a small fixture application under `test-fixtures/src/com/example/app`. To generate fixture classes manually:

```bash
mkdir -p test-fixtures/classes
javac -g -d test-fixtures/classes test-fixtures/src/com/example/app/*.java
```

Then use:

```bash
CP=test-fixtures/classes
```

### 1. Build The Call Graph

Scans all project classes matching the prefix, extracts invoke statements, and records caller-to-callee edges. Resolves polymorphic dispatch by mapping interfaces to concrete implementations.

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  buildcg --output callgraph.json
```

The result is a JSON object with two keys:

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

`callees` maps each caller to the list of methods it calls. `callsites` maps each caller to a `{callee: line}` map recording the source line where each call is made.

### 2. Find A Method And Its Source Lines

Use `dump` to resolve a class to method ranges:

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  dump com.example.app.OrderService --output order-service.json
```

The output includes each method's `lineStart` and `lineEnd`. Those line numbers are how `xtrace` and `rev-calltree` identify entry and target methods.

### 3. Forward Trace From An Entry Point

Identify the entry method by source line or by method name:

```bash
# By line number (use `dump` to find the line)
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json \
  --from com.example.app.OrderService --from-line 17 \
  --output forward.json

# By method name (simpler when the name is unambiguous)
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json \
  --from com.example.app.OrderService --from-method processOrder \
  --output forward.json
```

`--from-line` and `--from-method` are mutually exclusive; exactly one is required. If the method name is overloaded, the error message lists all overloads with their line numbers so you can switch to `--from-line` to disambiguate.

`xtrace` is implemented as a two-pass pipeline:

1. **Discover** — DFS over the call graph from the entry point, classifying each reachable method as normal, cycle, or filtered
2. **Build** — construct CFG-rich method bodies for the root; emit all other methods as lightweight `ref` nodes with their full bodies in a flat `refIndex`

The output is an envelope:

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

Important details:

- The root method body is stored under `trace`
- Non-root normal callees are emitted as lightweight `ref` nodes in `children`
- Full bodies for those `ref` nodes live in `refIndex`
- Recursive edges become `cycle` leaves
- Filtered or unresolved callees become `filtered` leaves

### 4. Backward Trace To A Target Method

First, build the call graph:

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  buildcg --output callgraph.json
```

Then use the Python `rev-calltree` command to find all call chains that reach a target method:

```bash
uv --directory python run rev-calltree \
  --call-graph callgraph.json \
  --to-class com.example.app.JdbcOrderRepository \
  --to-line 7 \
  > backward.json
```

`rev-calltree` performs a backward BFS over the call graph and emits a flat `{nodes, calls, metadata}` graph:

```json
{
  "nodes": {
    "<com.example.app.OrderController: void handleGet(javax.servlet.http.HttpServletRequest)>": {
      "class": "com.example.app.OrderController",
      "method": "handleGet",
      "methodSignature": "<com.example.app.OrderController: void handleGet(javax.servlet.http.HttpServletRequest)>",
      "lineStart": 15,
      "lineEnd": 20,
      "sourceLineCount": 6
    }
  },
  "calls": [
    {
      "from": "<com.example.app.OrderController: void handleGet(javax.servlet.http.HttpServletRequest)>",
      "to": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "callSiteLine": 17
    }
  ],
  "metadata": {
    "tool": "rev-calltree",
    "toClass": "com.example.app.JdbcOrderRepository",
    "toLine": 7
  }
}
```

Pretty-print the chain view with:

```bash
uv --directory python run frames-print < backward.json
```

You can also constrain the backward search to a known entry point:

```bash
uv --directory python run rev-calltree \
  --call-graph callgraph.json \
  --from-class com.example.app.OrderController \
  --from-line 15 \
  --to-class com.example.app.JdbcOrderRepository \
  --to-line 7
```

This finds all call chains from the `--from-class` method down to the `--to-class` method, emitting the same flat `{nodes, calls, metadata}` schema with additional `fromClass` and `fromLine` fields in metadata.

## Call Tree (Methods Only)

`fw-calltree` walks a call-graph JSON file and emits a flat `{nodes, calls, metadata}` graph of all methods transitively reachable from a named entry point — method nodes and caller→callee edges only, no CFG blocks or source lines. `calltree-to-dot` renders that graph as DOT/SVG; `calltree-print` renders it as an ASCII tree.

This is the right tool when you want to answer "what does this method transitively call?" as a clean method-level diagram.

### 1. Build The Call Graph

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  buildcg --output callgraph.json
```

### 2. Emit The Call Tree

```bash
uv --directory python run fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
  > calltree.json
```

The output is a flat `{nodes, calls, metadata}` graph where each node carries `class`, `method`, `methodSignature`, and (when available) `lineStart`, `lineEnd`, `sourceLineCount`. Each call edge carries `from`, `to`, and optionally `callSiteLine`. Out-of-scope callees appear as `filtered: true` edges; recursive calls appear as `cycle: true` edges and are not expanded further.

The `fw-calltree` artifact now includes `metadata.root` — the entry method signature used as the Qilin pointer analysis entry point.

### 3. Render The Call Tree

```bash
# ASCII tree (stdout)
uv --directory python run calltree-print --input calltree.json

# To SVG
uv --directory python run calltree-to-dot --input calltree.json --svg -o calltree.svg

# To DOT
uv --directory python run calltree-to-dot --input calltree.json > calltree.dot

# Piped end-to-end
uv --directory python run fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
  | uv --directory python run calltree-to-dot --svg -o calltree.svg
```

> **Note:** Do not pipe `fw-calltree` output through `ftrace-semantic`. That pipeline is for CFG-level (`xtrace`) output; `fw-calltree` nodes have no `blocks` or `sourceTrace`, so `ftrace-semantic` produces empty graphs.

## Backward Data Dependency Slice

`ddg-inter-cfg` enriches a `fw-calltree` artifact with per-method data dependency graphs (DDGs) and CFG edges. `ddg-slice` then performs an interprocedural backward slice: given a seed method and a local variable name, it walks DDG edges backward and crosses method boundaries via parameter identity statements and return values, producing a subgraph of all upstream dependencies.

`--local-var` accepts both bare Java variable names (`exportData`) and exact SSA-renamed Jimple names (`exportData#0`). When a bare name is given, it matches any SSA-renamed definition of that variable.

### 1. Build The DDG Artifact

Pipe `fw-calltree` output through `ddg-inter-cfg`:

```bash
uv --directory python run fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderController \
  --method handleGet \
  --pattern 'com\.example' \
  | scripts/bytecode.sh --prefix com.example. "$CP" ddg-inter-cfg \
  > ddg-artifact.json
```

Or write to a file:

```bash
scripts/bytecode.sh --prefix com.example. "$CP" ddg-inter-cfg \
  --input calltree.json \
  --output ddg-artifact.json
```

### ddg-inter-cfg artifact schema (v2)

**Breaking change**: The v2 schema separates the calltree and DDG into distinct subgraphs.

```json
{
  "metadata": { "root": "<com.example.app.OrderService: java.lang.String processOrder(int)>" },
  "calltree": {
    "nodes": [
      { "id": "<sig>", "className": "OrderService", "methodName": "processOrder" }
    ],
    "edges": [
      { "from": "<caller-sig>", "to": "<callee-sig>" }
    ]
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

**Edge kinds**: `LOCAL` (def-use on Jimple local), `HEAP` (field read/write via may-alias), `PARAM` (argument → parameter), `RETURN` (callee return → caller).

**Node IDs**: Globally unique compound keys `"<methodSig>#<stmtId>"`. Cross-method and intra-method edges are structurally identical.

Existing artifacts on disk must be regenerated after upgrading.

### 2. Run The Backward Slice

Seed the slice with a method signature and a Jimple local variable name:

```bash
scripts/bytecode.sh --prefix com.example. "$CP" ddg-slice \
  --input ddg-artifact.json \
  --method '<com.example.app.OrderController: java.lang.String handleGet(int)>' \
  --local-var '$stack3' \
  --output slice.json
```

Or pipe end-to-end:

```bash
uv --directory python run fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderController \
  --method handleGet \
  --pattern 'com\.example' \
  | scripts/bytecode.sh --prefix com.example. "$CP" ddg-inter-cfg \
  | scripts/bytecode.sh --prefix com.example. "$CP" ddg-slice \
      --method '<com.example.app.OrderController: java.lang.String handleGet(int)>' \
      --local-var '$stack3'
```

### Output

```json
{
  "seed": { "method": "<com.example.app.OrderController: java.lang.String handleGet(int)>", "local_var": "$stack3" },
  "nodes": [
    { "method": "<...handleGet...>", "stmtId": "s3", "stmt": "$stack3 = virtualinvoke ...", "local_var": "$stack3", "line": 15, "kind": "assign_invoke" },
    { "method": "<...processOrder...>", "stmtId": "s9", "stmt": "return result", "local_var": "result", "line": 21, "kind": "return" }
  ],
  "edges": [
    { "from": { "method": "<...processOrder...>", "stmtId": "s9" }, "to": { "method": "<...handleGet...>", "stmtId": "s3" }, "edge_info": { "kind": "return" } },
    { "from": { "method": "<...handleGet...>", "stmtId": "s1" }, "to": { "method": "<...processOrder...>", "stmtId": "s1" }, "edge_info": { "kind": "param" } }
  ]
}
```

Edge kinds:

- `ddg` — intra-method data dependency (definition flows to use)
- `param` — call site argument flows to the callee's `@parameterN` identity statement
- `return` — callee return statement flows back to the call site assignment in the caller

The slice crosses as many method boundaries as the call graph reaches. In the example above, seeding at `$stack3` in `handleGet` produces a 3-method chain through `processOrder` and into `transform`, with both `return` and `param` edges at each boundary.

### 3. Render The Slice

`ddg-format` renders backward-slice output as an ASCII dependency tree, raw DOT, or SVG:

```bash
# ASCII tree with edge-kind labels
scripts/bytecode.sh --prefix com.example. "$CP" ddg-slice \
  --input ddg-artifact.json \
  --method '<com.example.app.OrderController: java.lang.String handleGet(int)>' \
  --local-var '$stack3' \
  | uv --directory python run ddg-format --ascii

# SVG with method clusters and colored edges (LOCAL=black, PARAM=blue, RETURN=green)
uv --directory python run ddg-format --svg --input slice.json -o slice.svg

# Raw DOT
uv --directory python run ddg-format --dot --input slice.json
```

ASCII output shows the dependency chain as a tree rooted at origin nodes, with edge kinds inline:

```
[OrderController.handleGet L15] $stack3 = virtualinvoke svc.<OrderService: String processOrder(int)>(i0)
└── --RETURN--> [OrderService.processOrder L21] return result
    └── --LOCAL--> [OrderService.processOrder L17] result = virtualinvoke repo.<JdbcOrderRepository: String findById(int)>(id)
        └── --PARAM--> [JdbcOrderRepository.findById L7] id := @parameter0: int
```

DOT/SVG output groups nodes into per-method subgraph clusters, with node shapes reflecting statement kind (invhouse for IDENTITY, house for RETURN, box3d for INVOKE/ASSIGN_INVOKE).

## Prolog Fact Emission

The `prolog-emit` pipeline converts CFG, DDG, and AST analysis into a self-contained Prolog/Datalog fact base queryable with SWI-Prolog. The full chain is: bytecode → call graph → CFG trace → DDG artifact → AST extraction → Prolog facts.

### 1. Extract AST Facts

`ast-emit` uses tree-sitter to parse Java source files for the classes discovered in the CFG/DDG inputs:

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

All three inputs are required. Progress is logged to stderr; output contains only Prolog facts. The emitter uses short IDs (`m1`, `c1`, `f1`, `e1`, `s1`) from a decomposed identity registry, scoped to the entry point.

### 3. Query With SWI-Prolog

```bash
# List all methods
swipl -g "consult('facts.pl'), method_id(M, Sig), writeln(M-Sig), fail ; true" -t halt

# Structured dataflow trace
swipl -g "consult('facts.pl')" \
      -g "consult('trace_field.pl')" \
      -g "run('OrderService', 'processOrder', 'orderDao')" \
      -t halt
```

Full fact vocabulary and design rationale: `docs/prolog-emit.md`.

### 4. Run Micro-Pass Pipeline

`prolog-runner` executes a sequence of Prolog micro-passes that transform and lift the fact base:

```bash
# Run all passes
uv --directory python run prolog-runner \
  --input facts.pl \
  --output transformed.pl

# Run specific passes (validates that all dependencies are included)
uv --directory python run prolog-runner \
  --input facts.pl \
  --output transformed.pl \
  --passes type-simplify,boxing-eliminate

# Keep intermediate files for debugging
uv --directory python run prolog-runner \
  --input facts.pl \
  --output transformed.pl \
  --keep-intermediates
```

Each pass is a `.pl` module in `prolog/passes/` exporting `run_pass/0`. Currently registered passes:

- `type-simplify`: Normalize type representations
- `boxing-eliminate`: Remove object-wrapping abstractions
- `string-builder-collapse`: Flatten StringBuilder chains to string literals
- `null-check-extract`: Identify and extract null-safety guards
- `iterator-canonicalize`: Rewrite loop constructs as canonical iterators
- `accessor-detect`: Find getter/setter method pairs
- `accessor-inline`: Inline accessor bodies (requires `accessor-detect`)
- `guard-group`: Group related null checks (requires `null-check-extract`)
- `entity-shape-extract`: Extract object initialization and field patterns (requires `type-simplify`)
- `data-flow-direction`: Identify data-flow polarity (requires `accessor-inline`, `entity-shape-extract`)
- `delegation-detect`: Detect delegation patterns (requires `type-simplify`, `accessor-inline`)

The `--passes` flag accepts a comma-separated list. The runner validates that all transitive dependencies are included in the selection.

## Post-Processing Pipeline

The Python tools operate on `xtrace` output or on derivatives of that output.

### Piping And Streaming

The post-processing tools are designed to compose as Unix filters.

- `fw-calltree`, `calltree-print`, `calltree-to-dot`, `ftrace-inter-slice`, `ftrace-intra-slice`, `ftrace-expand-refs`, `ftrace-semantic`, `ftrace-validate`, `ftrace-semantic-to-dot`, `ftrace-src-flat-paths`, and `frames-print` read stdin if `--input` is omitted
- Those same tools write stdout if `--output` is omitted
- Java CLI commands such as `buildcg`, `dump`, and `xtrace` write JSON to stdout when `--output` is omitted
- The Python `rev-calltree` command writes JSON to stdout (pipe-friendly)

Examples:

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json \
  --from com.example.app.OrderService --from-line 17 \
  > forward.json
```

```bash
uv --directory python run rev-calltree \
  --call-graph callgraph.json \
  --to-class com.example.app.JdbcOrderRepository \
  --to-line 7 \
  | uv --directory python run frames-print
```

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json \
  --from com.example.app.OrderService --from-line 17 \
  | uv --directory python run ftrace-inter-slice --to com.example.app.JdbcOrderRepository \
  | uv --directory python run ftrace-expand-refs \
  | uv --directory python run ftrace-semantic \
  | uv --directory python run ftrace-semantic-to-dot \
  > trace.dot
```

If you want a rendered SVG directly, keep the upstream stages on stdout and give only the final renderer an output path:

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json \
  --from com.example.app.OrderService --from-line 17 \
  | uv --directory python run ftrace-inter-slice --to com.example.app.JdbcOrderRepository \
  | uv --directory python run ftrace-expand-refs \
  | uv --directory python run ftrace-semantic \
  | uv --directory python run ftrace-semantic-to-dot --output trace.svg
```

### Slice A Trace

```bash
uv --directory python run ftrace-inter-slice \
  --input forward.json \
  --from com.example.app.OrderService --from-line 17 \
  --output slice.json
```

Common modes:

- `--from CLASS [--from-line N]`: return the subtree rooted at that method
- `--to CLASS [--to-line N]`: keep only paths from the root that reach the target
- `--from ... --to ...`: find the `--from` subtree, then prune it to paths that reach `--to`

The sliced output has the same envelope shape as `xtrace` output:

```json
{
  "trace": {
    "class": "com.example.app.OrderService",
    "method": "processOrder",
    "methodSignature": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
    "lineStart": 16,
    "lineEnd": 24,
    "children": [
      {
        "class": "com.example.app.JdbcOrderRepository",
        "method": "findById",
        "methodSignature": "<com.example.app.JdbcOrderRepository: java.lang.String findById(int)>",
        "callSiteLine": 17,
        "ref": true
      }
    ]
  },
  "refIndex": {
    "<com.example.app.JdbcOrderRepository: java.lang.String findById(int)>": {
      "class": "com.example.app.JdbcOrderRepository",
      "method": "findById",
      "lineStart": 6,
      "lineEnd": 11,
      "blocks": [],
      "edges": [],
      "traps": [],
      "children": []
    }
  }
}
```

The bundled `refIndex` is reduced to only the signatures still referenced by the slice.

### Intra-Procedural CFG Slice

`ftrace-intra-slice` slices a single method's CFG to the blocks that lie on a path between two source lines, using a reachability-intersection algorithm: it keeps every block that is both forward-reachable from `--from-line`'s block and backward-reachable from `--to-line`'s block.

```bash
uv --directory python run ftrace-intra-slice \
  --input forward.json \
  --class com.example.app.OrderService \
  --from-line 17 \
  --to-line 23 \
  --output intra.json
```

The tool searches the trace tree for a method in `--class` whose line range contains `--from-line`. The output is the same `SlicedTrace` envelope, so it feeds directly into the rest of the pipeline:

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json \
  --from com.example.app.OrderService --from-line 17 \
  | uv --directory python run ftrace-intra-slice \
      --class com.example.app.OrderService \
      --from-line 17 --to-line 23 \
  | uv --directory python run ftrace-expand-refs \
  | uv --directory python run ftrace-semantic \
  | uv --directory python run ftrace-semantic-to-dot --output intra.svg
```

Dead branches — blocks that cannot reach `--to-line` — are pruned from `blocks`, `edges`, `traps`, `sourceTrace`, and `children`.

### Expand Ref Nodes

```bash
uv --directory python run ftrace-expand-refs --input slice.json --output expanded.json
```

This replaces `ref: true` leaves with full method bodies from `refIndex` while preserving `callSiteLine` metadata and avoiding cyclic expansion. Both sliced traces (from `ftrace-inter-slice`) and raw envelopes (from `xtrace`) are accepted — so you can expand the whole trace without slicing first:

```bash
uv --directory python run ftrace-expand-refs --input forward.json --output expanded.json
```

### Build A Semantic Graph And Render SVG

```bash
uv --directory python run ftrace-semantic --input expanded.json --output semantic.json
uv --directory python run ftrace-semantic-to-dot --input semantic.json --output trace.svg
```

The semantic pass merges duplicate source-line statements, assigns exception clusters, and emits graph-friendly nodes and edges. The renderer maps that JSON into DOT/SVG with:

- **Method clusters** — one subgraph per method, labeled `Class.method [lines X–Y]`
- **Per-line nodes** — green for calls, blue for branches, beige for assignments
- **Diamond nodes** for branch decisions with resolved conditions
- **T/F edges** for true/false branch paths
- **Red cross-cluster edges** linking call sites to callee entry nodes
- **Leaf nodes**: red dashed (cycle), grey dashed (ref), yellow dashed (filtered)

### Validate Semantic Output

```bash
uv --directory python run ftrace-validate --input semantic.json
```

## Flat Execution Paths

`ftrace-src-flat-paths` enumerates all source-to-sink execution paths through a sliced CFG and outputs them as sequences of source-enriched steps. Each step carries the source line number, owning class, and the actual source text. Branch steps include a `branchOutcome` field (`"True"` or `"False"`) indicating which direction was taken.

The tool consumes `ftrace-inter-slice` or `ftrace-intra-slice` output (which includes `sliceParams` metadata) and requires access to Java source files for source-line enrichment.

### Usage

```bash
# With auto-discovered source directories
uv --directory python run ftrace-src-flat-paths \
  --source-root /path/to/project \
  --input sliced.json \
  --output paths.json

# With explicit source directories
uv --directory python run ftrace-src-flat-paths \
  --source-dir src/main/java \
  --source-dir module-b/src/main/java \
  --input sliced.json \
  --output paths.json
```

Piped from the slicing pipeline:

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json \
  --from com.example.app.OrderService --from-line 17 \
  | uv --directory python run ftrace-inter-slice \
      --from com.example.app.OrderService --from-line 17 \
      --to com.example.app.JdbcOrderRepository --to-line 7 \
  | uv --directory python run ftrace-src-flat-paths \
      --source-root /path/to/project \
      --output paths.json
```

### Output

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

Each path is a sequence of steps from the source line to the sink line. Steps at branch points include `branchOutcome` indicating which edge was taken; non-branch steps have no `branchOutcome` key. Inter-procedural paths inline child method steps at call sites.

## Filters

`xtrace` accepts `--filter <json-file>` with this shape:

```json
{
  "allow": ["com.example.app"],
  "stop": ["com.example.app.JdbcOrderRepository"]
}
```

Behavior:

- **`allow`**: if present and non-empty, only matching class prefixes are eligible for recursion. An empty list or omitting the key disables allow-filtering.
- **`stop`**: matching class prefixes are emitted as `filtered` leaves instead of being expanded.
- **Precedence**: `allow` is checked first, then `stop`. A class matching both is **stopped** (stop wins). Both filters match on class-name prefixes, not individual methods.

Without `--filter`, recursion follows every reachable method that has a body and is present in the analyzed project set.

Example:

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json \
  --from com.example.app.OrderService --from-method processOrder \
  --filter test-fixtures/filter.json \
  --output filtered.json
```

## JaCoCo Coverage Report

`jacoco-coverage` parses a JaCoCo XML report (`jacoco.xml`) and emits uncovered lines as JSON. Filter by package, class, and line range to focus on the code you care about.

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

All filters are optional — omit `--package` and `--class` to report across all classes, omit `--from-line`/`--to-line` to cover the full file.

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

The end-to-end suite:

- compiles the fixture classes
- builds a shared call graph
- exercises `buildcg`, `dump`, `xtrace`, and `rev-calltree`
- checks the slice, expand, semantic, and render pipeline (both file-based and fully piped via stdin/stdout)
- validates outputs with `jq`

The [full-pipeline test](test-fixtures/tests/test_full_pipeline.sh) chains every major tool in one flow — from bytecode through call graphs, CFG traces, data-dependency slicing, and AST extraction to Prolog fact emission — and is the best place to see how all the pieces fit together.

## Quick Reference

```bash
./build.sh

# Build logging agent
cd logging-agent && mvn package && cd ..

# All bytecode commands:
#   scripts/bytecode.sh [--prefix <pkg.>] <classpath> <subcommand> [options]

# Build call graph
scripts/bytecode.sh --prefix com.example. "$CP" buildcg --output callgraph.json

# Inspect a class
scripts/bytecode.sh --prefix com.example. "$CP" dump com.example.app.OrderService

# Forward trace (by line or by method name)
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json --from com.example.app.OrderService --from-line 17
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json --from com.example.app.OrderService --from-method processOrder

# Backward trace
uv --directory python run rev-calltree \
  --call-graph callgraph.json \
  --to-class com.example.app.JdbcOrderRepository \
  --to-line 7

# Call tree (methods only, no CFG)
uv --directory python run fw-calltree \
  --callgraph callgraph.json --class com.example.app.OrderService --method processOrder \
  --pattern 'com\.example' \
  | uv --directory python run calltree-to-dot --svg -o calltree.svg
uv --directory python run fw-calltree \
  --callgraph callgraph.json --class com.example.app.OrderService --method processOrder \
  --pattern 'com\.example' \
  | uv --directory python run calltree-print

# Python CFG post-processing pipeline
uv --directory python run ftrace-inter-slice            --input forward.json --from com.example.app.OrderService --output slice.json
uv --directory python run ftrace-intra-slice      --input forward.json --class com.example.app.OrderService --from-line 17 --to-line 23 --output intra.json
uv --directory python run ftrace-expand-refs      --input slice.json --output expanded.json
uv --directory python run ftrace-semantic         --input expanded.json --output semantic.json
uv --directory python run ftrace-semantic-to-dot  --input semantic.json --output trace.svg
uv --directory python run ftrace-validate         --input semantic.json
uv --directory python run ftrace-src-flat-paths   --source-root /path/to/project --input sliced.json --output paths.json
uv --directory python run frames-print            --input backward.json

# Full CFG pipeline piped end-to-end
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json --from com.example.app.OrderService --from-line 17 \
  | uv --directory python run ftrace-inter-slice --to com.example.app.JdbcOrderRepository \
  | uv --directory python run ftrace-expand-refs \
  | uv --directory python run ftrace-semantic \
  | uv --directory python run ftrace-semantic-to-dot --output trace.svg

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

# Render backward slice as ASCII / DOT / SVG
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
uv --directory python run jacoco-coverage --input target/site/jacoco/jacoco.xml --package com/example/app --class OrderService.java
```

## Practical Notes

- The Java launchers set `-Xss4m -Xmx8g`
- The CLI expects compiled bytecode (`.class` files), not source files
- The Python `rev-calltree` command supports `--max-depth` to cap backward BFS depth and `--max-chains` to cap the number of returned call chains (default: 50)
- Most JSON-writing commands create parent directories for `--output` automatically
