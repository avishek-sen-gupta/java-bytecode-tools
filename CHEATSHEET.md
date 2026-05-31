# Bytecode Tools — Cheatsheet

Copy-paste oriented quick reference for the bytecode CLI plus the Python post-processing tools.

All Java commands go through `scripts/bytecode.sh`. Python tools run via `uv --directory python run <tool>`.

## Shell Setup

```bash
CP=test-fixtures/classes

B() { scripts/bytecode.sh --prefix com.example. "$CP" "$@"; }
UV() { uv --directory python run "$@"; }
```

Compile the fixture app if you need a local test target:

```bash
mkdir -p test-fixtures/classes
javac -g -d test-fixtures/classes test-fixtures/src/com/example/app/*.java
```

## Java CLI

### `buildcg` — Build the call graph

Basic:

```bash
$B buildcg --output callgraph.json
```

Stream to stdout:

```bash
$B buildcg > callgraph.json
```

Inspect a few callers:

```bash
jq '.callees | to_entries[:5]' callgraph.json
```

Inspect callsite lines for one method:

```bash
jq '.callsites["<com.example.app.OrderController: void handleGet()>"]' callgraph.json
```

Notes:

- Output contains `callees`, `callsites`, and `methodLines`
- Rebuild when compiled classes change

### `dump` — List methods and line ranges

Basic:

```bash
$B dump com.example.app.OrderService
```

Write to a file:

```bash
$B dump com.example.app.OrderService --output order-service.json
```

Find the line range for a named method:

```bash
jq '.methods[] | select(.method == "processOrder") | {method, lineStart, lineEnd}' order-service.json
```

List all methods in a class with line ranges:

```bash
jq '.methods[] | {method, lineStart, lineEnd}' order-service.json
```

### `xtrace` — Forward interprocedural trace

By source line:

```bash
$B xtrace \
  --call-graph callgraph.json \
  --from com.example.app.OrderService \
  --from-line 17 \
  --cfg-output forward.json \
  --stmt-ast-output forward-stmts.json
```

By method name:

```bash
$B xtrace \
  --call-graph callgraph.json \
  --from com.example.app.OrderService \
  --from-method processOrder \
  --cfg-output forward.json \
  --stmt-ast-output forward-stmts.json
```

With a filter file:

```bash
$B xtrace \
  --call-graph callgraph.json \
  --from com.example.app.OrderService \
  --from-line 17 \
  --filter test-fixtures/filter.json \
  --cfg-output forward-filtered.json \
  --stmt-ast-output forward-filtered-stmts.json
```

`xtrace` always writes two files: the CFG artifact and a stmt-AST sidecar keyed by stmt ID.

Quick inspection:

```bash
jq '.trace | {class, method, lineStart, lineEnd}' forward.json
jq 'keys' forward.json
jq '.refIndex | keys[:10]' forward.json
```

Notes:

- `--from-line` and `--from-method` are mutually exclusive
- Output shape is `{ "trace": ..., "refIndex": ... }`
- Non-root callees are usually emitted as `ref` leaves

### `ddg-inter-cfg` — Build interprocedural data dependency graph

Read a `fw-calltree` artifact and emit a typed `{metadata, calltree, ddg}` artifact:

```bash
$UV fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg > artifact.json
```

With heap edge analysis (field read/write dependencies across methods):

```bash
$UV fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg --unbounded > artifact.json
```

Read from file:

```bash
$B ddg-inter-cfg --input calltree.json > artifact.json
$B ddg-inter-cfg --input calltree.json --unbounded > artifact.json
```

Inspect the output:

```bash
jq '.metadata' artifact.json
jq '.ddg.nodes | length' artifact.json
jq '.ddg.edges | map(.edge_info.kind) | unique' artifact.json
```

Notes:

- Input: `fw-calltree` JSON (with `metadata.root` and `nodes`/`calls` fields)
- Output: typed artifact with `metadata`, `calltree`, and `ddg` keys
- `ddg.nodes` have compound IDs: `"<methodSig>#sN"` (globally unique)
- Without `--unbounded`, only LOCAL, PARAM, and RETURN edges are emitted
- `--unbounded` adds HEAP edges for field read/write pairs (conservative may-alias)

### `ddg-slice` — Backward interprocedural data dependency slice

Slice backward from a seed variable in a given method:

```bash
$B ddg-slice \
  --method "<com.example.app.OrderService: java.lang.String processOrder(int)>" \
  --local-var "orderId" \
  < artifact.json
```

Read from file:

```bash
$B ddg-slice \
  --input artifact.json \
  --method "<com.example.app.OrderService: java.lang.String processOrder(int)>" \
  --local-var "orderId" \
  > slice.json
```

Inspect the result:

```bash
jq '.seed' slice.json
jq '.nodes | length' slice.json
jq '[.edges[].edge_info.kind] | unique' slice.json
jq '.nodes[].stmt' slice.json
```

Notes:

- Input: `ddg-inter-cfg` artifact (`--method` and `--local-var` are required)
- `--local-var` accepts bare Java variable names (`exportData`) or exact SSA-renamed Jimple names (`exportData#0`). Bare names match any SSA-renamed definition of that variable. Use `this` for the receiver, `$r0`-style for temporaries.
- Output: `{seed, nodes, edges}` — the slice subgraph reachable backward from the seed
- Edge kinds in output: `LOCAL`, `HEAP`, `PARAM`, `RETURN`

### `ddg-format` — Render backward slice as ASCII / DOT / SVG

ASCII tree with edge-kind labels:

```bash
$UV ddg-format --ascii --input slice.json
```

SVG with method clusters and colored edges:

```bash
$UV ddg-format --svg --input slice.json -o slice.svg
```

Raw DOT:

```bash
$UV ddg-format --dot --input slice.json
```

Pipe from `ddg-slice`:

```bash
$B ddg-slice \
  --input artifact.json \
  --method "<com.example.app.OrderService: java.lang.String processOrder(int)>" \
  --local-var "orderId" \
  | $UV ddg-format --ascii
```

## Python Tools

These Python tools read stdin when `--input` is omitted and write stdout when `--output` is omitted, so pipelines compose naturally. `xtrace` itself is file-based and must run first.

### `rev-calltree` — Backward call graph to a target

Find all callers that reach a target line:

```bash
$UV rev-calltree \
  --call-graph callgraph.json \
  --to-class com.example.app.JdbcOrderRepository \
  --to-line 7 \
  > backward.json
```

Constrain the search to a known entry point:

```bash
$UV rev-calltree \
  --call-graph callgraph.json \
  --from-class com.example.app.OrderController \
  --from-line 15 \
  --to-class com.example.app.JdbcOrderRepository \
  --to-line 7 \
  > backward-from-controller.json
```

Limit depth and number of chains:

```bash
$UV rev-calltree \
  --call-graph callgraph.json \
  --to-class com.example.app.JdbcOrderRepository \
  --to-line 7 \
  --max-depth 8 \
  --max-chains 20 \
  > backward-small.json
```

Inspect metadata:

```bash
jq '.metadata' backward.json
```

### `frames-print` — Pretty-print backward chains

From a saved file:

```bash
$UV frames-print --input backward.json
```

Write to a text file:

```bash
$UV frames-print --input backward.json --output backward.txt
```

Pipe directly from `rev-calltree`:

```bash
$UV rev-calltree \
  --call-graph callgraph.json \
  --to-class com.example.app.JdbcOrderRepository \
  --to-line 7 \
  | $UV frames-print
```

### `fw-calltree` — Forward method-level call graph

Build a method-only reachable graph:

```bash
$UV fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
  > calltree.json
```

Scope to app code while excluding library noise:

```bash
$UV fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderController \
  --method handleGet \
  --pattern '^com\.example\.' \
  > controller-calltree.json
```

Inspect nodes and edges:

```bash
jq '.nodes | keys[:10]' calltree.json
jq '.calls[:10]' calltree.json
```

### `calltree-print` — ASCII rendering of flat graphs

Render `fw-calltree` output:

```bash
$UV calltree-print --input calltree.json
```

Pipe from `fw-calltree`:

```bash
$UV fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
  | $UV calltree-print
```

### `calltree-to-dot` — DOT/SVG/PNG for flat graphs

Write DOT:

```bash
$UV calltree-to-dot --input calltree.json --output calltree.dot
```

Write SVG:

```bash
$UV calltree-to-dot --input calltree.json --svg --output calltree.svg
```

Write PNG:

```bash
$UV calltree-to-dot --input calltree.json --png --output calltree.png
```

Pipe from `fw-calltree`:

```bash
$UV fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
  | $UV calltree-to-dot --svg --output calltree.svg
```

Use the same renderer for backward graphs:

```bash
$UV rev-calltree \
  --call-graph callgraph.json \
  --to-class com.example.app.JdbcOrderRepository \
  --to-line 7 \
  | $UV calltree-to-dot --svg --output backward.svg
```

Use the same renderer for `jspmap` output:

```bash
$UV bean-registry --web-xml path/to/WEB-INF/web.xml \
  | $UV jspmap \
      --jsp-dir path/to/jsps \
      --bean-registry - \
      --call-graph callgraph.json \
  | $UV calltree-to-dot --svg --output jspmap.svg
```

### `xtrace-inter-slice` — Interprocedural tree slicing

Keep only paths reaching a target:

```bash
$UV xtrace-inter-slice \
  --input forward.json \
  --to com.example.app.JdbcOrderRepository \
  --to-line 7 \
  --output sliced-to-dao.json
```

Cut a subtree from a specific class:

```bash
$UV xtrace-inter-slice \
  --input forward.json \
  --from com.example.app.OrderService \
  --from-line 17 \
  --output sliced-from-service.json
```

Slice from one point to another:

```bash
$UV xtrace-inter-slice \
  --input forward.json \
  --from com.example.app.OrderService \
  --from-line 17 \
  --to com.example.app.JdbcOrderRepository \
  --to-line 7 \
  --output sliced-path.json
```

Slice after `xtrace` writes the forward CFG:

```bash
$UV xtrace-inter-slice \
  --input forward.json \
  --to com.example.app.JdbcOrderRepository \
  --to-line 7 \
  --output sliced.json
```

### `xtrace-intra-slice` — Intra-method CFG slicing

Slice one method between two source lines:

```bash
$UV xtrace-intra-slice \
  --input forward.json \
  --class com.example.app.OrderService \
  --from-line 17 \
  --to-line 23 \
  --output intra.json
```

Run after pruning the trace interprocedurally:

```bash
$UV xtrace-inter-slice \
  --input forward.json \
  --from com.example.app.OrderService \
  --from-line 17 \
  --output sliced-service.json

$UV xtrace-intra-slice \
  --input sliced-service.json \
  --class com.example.app.OrderService \
  --from-line 17 \
  --to-line 23 \
  --output intra.json
```

### `xtrace-expand-refs` — Inline `ref` bodies

Expand a sliced trace:

```bash
$UV xtrace-expand-refs --input sliced-path.json --output expanded.json
```

Expand the raw forward trace:

```bash
$UV xtrace-expand-refs --input forward.json --output expanded-full.json
```

Pipe from the slicer:

```bash
$UV xtrace-inter-slice \
  --input forward.json \
  --to com.example.app.JdbcOrderRepository \
  --to-line 7 \
  | $UV xtrace-expand-refs \
  > expanded.json
```

### `xtrace-src-flat-paths` — Enumerate execution paths with source enrichment

Enumerate all source-to-sink paths through a sliced CFG. Each step includes source text and branch outcomes.

From auto-discovered source root:

```bash
$UV xtrace-src-flat-paths \
  --source-root /path/to/project \
  --input sliced.json \
  --output paths.json
```

With explicit source directories:

```bash
$UV xtrace-src-flat-paths \
  --source-dir src/main/java \
  --source-dir module-b/src/main/java \
  --input sliced.json \
  --output paths.json
```

Pipe from inter-slice:

```bash
$B xtrace \
  --call-graph callgraph.json \
  --from com.example.app.OrderService \
  --from-line 17 \
  --cfg-output forward.json \
  --stmt-ast-output forward-stmts.json

$UV xtrace-inter-slice \
  --input forward.json \
  --from com.example.app.OrderService --from-line 17 \
  --to com.example.app.JdbcOrderRepository --to-line 7 \
  | $UV xtrace-src-flat-paths \
      --source-root /path/to/project \
      --output paths.json
```

Inspect the output:

```bash
jq '.paths | length' paths.json
jq '.paths[0].steps[:5]' paths.json
jq '[.paths[].steps[] | select(.branchOutcome)] | length' paths.json
```

Notes:

- Input: `xtrace-inter-slice` or `xtrace-intra-slice` output (must have `sliceParams`)
- `--source-root` and `--source-dir` are mutually exclusive; one is required
- Output: `{sliceParams, paths}` — each path is a list of `{line, class, source, branchOutcome?}` steps
- `branchOutcome` is `"True"` or `"False"` on branch steps; absent on non-branch steps
- Inter-procedural: child method steps are inlined at call sites

### `xtrace-semantic` — Semantic CFG normalization

Build semantic JSON from an expanded trace:

```bash
$UV xtrace-semantic --input expanded.json --output semantic.json
```

Pipe directly from expansion:

```bash
$UV xtrace-expand-refs --input sliced-path.json \
  | $UV xtrace-semantic \
  > semantic.json
```

Inspect top-level structure:

```bash
jq 'keys' semantic.json
```

### `xtrace-validate` — Validate semantic graph output

Validate and print the result:

```bash
$UV xtrace-validate --input semantic.json
```

Validate a piped build:

```bash
$UV xtrace-expand-refs --input sliced-path.json \
  | $UV xtrace-semantic \
  | $UV xtrace-validate
```

### `xtrace-semantic-to-dot` — DOT/SVG/PNG for semantic graphs

Write DOT:

```bash
$UV xtrace-semantic-to-dot --input semantic.json --output trace.dot
```

Write SVG:

```bash
$UV xtrace-semantic-to-dot --input semantic.json --output trace.svg
```

Write PNG:

```bash
$UV xtrace-semantic-to-dot --input semantic.json --output trace.png
```

Use orthogonal edges:

```bash
$UV xtrace-semantic-to-dot \
  --input semantic.json \
  --output trace.svg \
  --splines ortho
```

Pipe directly from semantic generation:

```bash
$UV xtrace-expand-refs --input sliced-path.json \
  | $UV xtrace-semantic \
  | $UV xtrace-semantic-to-dot --output trace.svg
```

### `bean-registry` — unified bean registry

```bash
# Auto-discover from web.xml
$UV bean-registry --web-xml path/to/WEB-INF/web.xml

# Explicit Spring configs (no web.xml needed)
$UV bean-registry --spring-configs ctx1.xml,ctx2.xml

# Both — unions auto-discovered + explicit, deduplicates
$UV bean-registry --web-xml path/to/WEB-INF/web.xml \
  --spring-configs extra-batch.xml,extra-jms.xml

# Save to file
$UV bean-registry --web-xml path/to/WEB-INF/web.xml --output beans.json
```

### `jspmap` — JSP EL to Java call graph mapping

Basic (piped from bean-registry):

```bash
$UV bean-registry --web-xml path/to/WEB-INF/web.xml \
  | $UV jspmap \
      --jsp-dir path/to/jsps \
      --bean-registry - \
      --call-graph callgraph.json \
      --output jspmap.json
```

From a saved registry file:

```bash
$UV jspmap \
  --jsp-dir path/to/jsps \
  --bean-registry beans.json \
  --call-graph callgraph.json \
  --output jspmap.json
```

Restrict the Java side of the graph:

```bash
$UV bean-registry --web-xml path/to/WEB-INF/web.xml \
  | $UV jspmap \
      --jsp-dir path/to/jsps \
      --bean-registry - \
      --call-graph callgraph.json \
      --pattern '^com\.example\.' \
      --output jspmap.json
```

Analyze one JSP only:

```bash
$UV bean-registry --web-xml path/to/WEB-INF/web.xml \
  | $UV jspmap \
      --jsp-dir path/to/jsps \
      --bean-registry - \
      --call-graph callgraph.json \
      --jsp-filter admin/orders.jsp \
      --output admin-orders.json
```

Analyze one JSP plus its transitive includes:

```bash
$UV bean-registry --web-xml path/to/WEB-INF/web.xml \
  | $UV jspmap \
      --jsp-dir path/to/jsps \
      --bean-registry - \
      --call-graph callgraph.json \
      --jsp-filter admin/orders.jsp \
      --recurse \
      --output admin-orders-recursive.json
```

Allow `.jspx` too:

```bash
$UV bean-registry --web-xml path/to/WEB-INF/web.xml \
  | $UV jspmap \
      --jsp-dir path/to/jsps \
      --bean-registry - \
      --call-graph callgraph.json \
      --extensions jsp,jspf,xhtml,jspx \
      --output jspmap.json
```

Render the result:

```bash
$UV calltree-to-dot --input jspmap.json --svg --output jspmap.svg
```

### `ast-emit` — Extract AST facts from Java source

Basic (auto-discover source dirs from a root):

```bash
$UV ast-emit \
  --source-root /path/to/project \
  --calltree expanded.json \
  --output ast.json
```

Explicit source directories:

```bash
$UV ast-emit \
  --source-dir src/main/java \
  --source-dir module-b/src/main/java \
  --calltree expanded.json \
  --output ast.json
```

Pipe to stdout:

```bash
$UV ast-emit \
  --source-root /path/to/project \
  --calltree expanded.json
```

Notes:

- `--calltree` accepts fw-calltree JSON (flat graph with nodes + calls)
- `--source-root` auto-discovers `src/main/java` directories recursively
- `--source-dir` can be repeated for multi-module projects
- Output is a `{classes}` envelope with tree-sitter AST nodes and declarations

### `prolog-emit` — Emit Prolog/Datalog facts from CFG + DDG + AST

Basic:

```bash
$UV prolog-emit \
  --cfg expanded.json \
  --ddg ddg-artifact.json \
  --ast ast.json \
  --output facts.pl
```

Progress is logged to stderr at each stage (file loading, extraction, rendering). Stdout and the output file contain only Prolog facts.

Query the emitted facts:

```bash
swipl -g "consult('facts.pl'), method_id(M, Sig), writeln(M-Sig), fail ; true" -t halt
```

Structured dataflow trace:

```bash
swipl -g "consult('facts.pl')" \
      -g "consult('trace_field.pl')" \
      -g "run('OrderService', 'processOrder', 'orderDao')" \
      -t halt
```

Notes:

- All three inputs (`--cfg`, `--ddg`, `--ast`) are required
- Uses short IDs (`m1`, `c1`, `f1`) from a decomposed identity registry
- Full vocabulary documented in `docs/prolog-emit.md`

### `jacoco-coverage` — Report uncovered lines from JaCoCo XML

Report all uncovered lines in a JaCoCo XML report:

```bash
$UV jacoco-coverage --report target/site/jacoco/jacoco.xml
```

Filter to a specific class:

```bash
$UV jacoco-coverage \
  --report target/site/jacoco/jacoco.xml \
  --class com/example/app/OrderService
```

Filter to a line range:

```bash
$UV jacoco-coverage \
  --report target/site/jacoco/jacoco.xml \
  --class com/example/app/OrderService \
  --from-line 10 \
  --to-line 50
```

Inspect the output:

```bash
jq '.uncovered_lines | length' coverage.json
jq '.summary' coverage.json
```

Notes:

- Output is JSON: `{summary, uncovered_lines}` — each entry has `class`, `line`, `covered_instructions`, `total_instructions`
- `--class` uses JaCoCo's internal slash-separated path (`com/example/app/Foo`)
- Combine with `xtrace-intra-slice` to cross-reference uncovered lines with CFG paths

### `prolog-runner` — Run Prolog micro-pass pipeline

Run all passes:

```bash
$UV prolog-runner --input facts.pl --output transformed.pl
```

Run specific passes:

```bash
$UV prolog-runner --input facts.pl --output transformed.pl \
  --passes type-simplify,boxing-eliminate
```

Keep intermediate files for debugging:

```bash
$UV prolog-runner --input facts.pl --output transformed.pl --keep-intermediates
```

Notes:

- Each pass is a `.pl` module in `prolog/passes/` exporting `run_pass/0`
- `--passes` validates that all transitive dependencies are included
- Available passes: type-simplify, boxing-eliminate, string-builder-collapse, null-check-extract, iterator-canonicalize, accessor-detect, accessor-inline, guard-group, entity-shape-extract, data-flow-direction, delegation-detect

## Dynamic Instrumentation

### `logging-agent` — ASM bytecode instrumentation agent

Build:

```bash
cd logging-agent && mvn package
# produces: logging-agent/target/logging-agent-1.0.jar
```

Attach to any JVM process (prefix filters which packages are instrumented):

```bash
java -javaagent:logging-agent/target/logging-agent-1.0.jar=prefix=com/example \
     -jar your-app.jar
```

Multiple prefixes:

```bash
java -javaagent:logging-agent.jar=prefix=com/example,com/other \
     -jar your-app.jar
```

Feature flags (all default off):

| Flag | Effect |
|------|--------|
| `-Dlogging.agent.enabled=true` | SQL call-site logging |
| `-Dlogging.agent.trace=true` | Log every source line executed |
| `-Dlogging.agent.branch=true` | Log every conditional branch with operand values and TAKEN/NOT TAKEN |
| `-Dlogging.agent.json=true` | JSON output (newline-delimited, prefixed `[J]`) |
| `-Dlogging.agent.stack=true` | Include call stack (up to 12 frames) in every JSON event |

Full example — branch trace with JSON output:

```bash
java -javaagent:logging-agent/target/logging-agent-1.0.jar=prefix=com/example \
     -Dlogging.agent.branch=true \
     -Dlogging.agent.json=true \
     -jar your-app.jar \
  | grep '^\[J\]' | sed 's/^\[J\]//' | jq .
```

## End-to-End Recipes

### Build everything from scratch

```bash
$B buildcg --output callgraph.json
$B dump com.example.app.OrderService --output order-service.json
$B xtrace --call-graph callgraph.json --from com.example.app.OrderService --from-line 17 \
  --cfg-output forward.json --stmt-ast-output forward-stmts.json
```

### Forward trace to SVG

```bash
$B xtrace \
  --call-graph callgraph.json \
  --from com.example.app.OrderService \
  --from-line 17 \
  --cfg-output forward.json \
  --stmt-ast-output forward-stmts.json
$UV xtrace-inter-slice --input forward.json --to com.example.app.JdbcOrderRepository --to-line 7 \
  | $UV xtrace-expand-refs \
  | $UV xtrace-semantic \
  | $UV xtrace-semantic-to-dot --output trace.svg
```

### Forward trace to semantic JSON and validation

```bash
$B xtrace \
  --call-graph callgraph.json \
  --from com.example.app.OrderService \
  --from-line 17 \
  --cfg-output forward.json \
  --stmt-ast-output forward-stmts.json
$UV xtrace-inter-slice --input forward.json --to com.example.app.JdbcOrderRepository --to-line 7 \
  | $UV xtrace-expand-refs \
  | $UV xtrace-semantic \
  > semantic.json

$UV xtrace-validate --input semantic.json
```

### Backward trace to pretty text and SVG

```bash
$UV rev-calltree \
  --call-graph callgraph.json \
  --to-class com.example.app.JdbcOrderRepository \
  --to-line 7 \
  > backward.json

$UV frames-print --input backward.json --output backward.txt
$UV calltree-to-dot --input backward.json --svg --output backward.svg
```

### Method-level call tree to text and SVG

```bash
$UV fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern '^com\.example\.' \
  > calltree.json

$UV calltree-print --input calltree.json
$UV calltree-to-dot --input calltree.json --svg --output calltree.svg
```

### Forward trace to flat execution paths

```bash
$B xtrace \
  --call-graph callgraph.json \
  --from com.example.app.OrderService \
  --from-line 17 \
  --cfg-output forward.json \
  --stmt-ast-output forward-stmts.json

$UV xtrace-inter-slice \
  --input forward.json \
  --from com.example.app.OrderService --from-line 17 \
  --to com.example.app.JdbcOrderRepository --to-line 7 \
  | $UV xtrace-src-flat-paths \
      --source-root /path/to/project \
      --output paths.json

jq '.paths | length' paths.json
jq '.paths[0].steps' paths.json
```

### Backward data dependency slice (interprocedural)

Find all statements that `orderId` in `processOrder` depends on, across method boundaries:

```bash
$UV fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg --unbounded \
  | $B ddg-slice \
      --method "<com.example.app.OrderService: java.lang.String processOrder(int)>" \
      --local-var "orderId" \
  > slice.json

jq '[.edges[].edge_info.kind] | unique' slice.json   # see which edge types appear
jq '.nodes[].stmt' slice.json                        # statements in the slice
```

### Bytecode to Prolog facts

```bash
$B buildcg --output callgraph.json

$B xtrace --call-graph callgraph.json \
  --from com.example.app.OrderController --from-method handleGet \
  --cfg-output trace.json --stmt-ast-output trace-stmts.json

$UV xtrace-expand-refs --input trace.json > expanded.json

$UV fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderController --method handleGet \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg > ddg-artifact.json

$UV ast-emit \
  --source-root /path/to/source \
  --calltree expanded.json \
  --output ast.json

$UV prolog-emit \
  --cfg expanded.json --ddg ddg-artifact.json --ast ast.json --output facts.pl

swipl -g "consult('facts.pl')" \
      -g "consult('trace_field.pl')" \
      -g "run('OrderController', 'handleGet', 'orderDao')" \
      -t halt
```

Without heap edges (LOCAL/PARAM/RETURN only):

```bash
$UV fw-calltree \
  --callgraph callgraph.json \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg \
  | $B ddg-slice \
      --method "<com.example.app.OrderService: java.lang.String processOrder(int)>" \
      --local-var "orderId" \
  > slice.json
```
