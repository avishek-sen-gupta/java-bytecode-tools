# Bytecode Tools — Cheatsheet

Copy-paste oriented quick reference for the bytecode CLI plus the Python post-processing tools.

All Java commands go through `scripts/bytecode.sh`. Python tools run via `uv run --project python <tool>` — **not** `uv --directory python run`, which `cd`s into `python/` first and would resolve relative `--input`/`--output` paths there.

## Shell Setup

```bash
CP=test-fixtures/classes

B() { scripts/bytecode.sh --prefix com.example. "$CP" "$@"; }
UV() { uv run --project python "$@"; }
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

Seed from one entry point instead of the whole program (much cheaper — see
[docs/tools/buildcg.md](docs/tools/buildcg.md#rooted-mode-root-seeded-cha)):

```bash
$B buildcg --from com.example.app.OrderService#processOrder --output rooted-cg.json
```

Seed from many roots — `--from` and `--class` both repeat and add up:

```bash
$B buildcg --class com.example.app.ReportAction \
  --from '<com.example.app.Batch: void run()>' --output cg.json
```

Skip subtype expansion for library receiver types (big win when an app server is on the classpath):

```bash
$B buildcg --dispatch-scope project --output cg.json
```

Notes:

- Output contains `callees`, `callsites`, and `methodLines`; `seededFrom` too when rooted
- `--from` names one method (`<sig>`, `C#method` or `C:line`); `--class` names every method of a class; `--dispatch-scope project` needs a `--prefix`
- Rebuild when compiled classes change

### `buildcg-to` — Build a backward-sliced call graph

Answers "what reaches this target?" without building the whole-program graph (see
[docs/tools/buildcg-to.md](docs/tools/buildcg-to.md)):

```bash
$B buildcg-to --to '<com.example.app.BwSink: java.lang.String record(java.lang.String)>' \
  --output backward-cg.json
```

Targets are methods, not classes — a bare class name is rejected. `--to` repeats, and the result is
the union of the targets' slices:

```bash
$B buildcg-to --to '<com.example.app.BwSink: java.lang.String record(java.lang.String)>' \
  --to '<com.example.app.BwSink: java.lang.String stat()>' --output backward-cg.json
```

Notes:

- Output has the same schema as `buildcg`, plus `seededTo` naming the resolved targets; carries
  **path edges only** (a caller's non-path call sites are absent)
- Backward queries (`calltree --to`) work from any method present in the
  output, not just the targets it was built for; forward queries are refused
- Static initialisers are covered: a caller that reaches the target only by triggering some
  class's `<clinit>` is found, and `<clinit>` itself is a valid target
- The search is unbounded; per-level frontier sizes are logged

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

### `cfg-root` — Rooted CFG dump

Basic (`--call-graph` and `--from` are both required — no whole-program mode):

```bash
$B cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --cfg-output forward.json
```

Also emit the `reaching-conditions` IR sidecar:

```bash
$B cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --cfg-output forward.json --ir-output ir.json
```

Inspect:

```bash
jq '.trace | {class, method, lineStart, lineEnd}' forward.json
jq '.refIndex | keys | length' forward.json
```

Notes:

- Emits the `{trace, refIndex}` envelope directly — feeds [`xtrace-slice`](docs/tools/xtrace-slice.md)
- Whole-program forward tracing has moved from a single Java `xtrace` command to this single
  Java `cfg-root` step — see below

### `ddg-inter-cfg` — Build interprocedural data dependency graph

Read a `calltree` artifact and emit a typed `{metadata, calltree, ddg}` artifact:

```bash
$UV calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg > ddg-artifact.json
```

With heap edge analysis (field read/write dependencies across methods):

```bash
$UV calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg --unbounded > ddg-artifact.json
```

Read from file:

```bash
$B ddg-inter-cfg --input calltree.json --output ddg-artifact.json
$B ddg-inter-cfg --input calltree.json --unbounded --output ddg-artifact.json
```

Inspect the output:

```bash
jq '.metadata' ddg-artifact.json
jq '.ddg.nodes | length' ddg-artifact.json
jq '.ddg.edges | map(.edge_info.kind) | unique' ddg-artifact.json
```

Notes:

- Input: `calltree` JSON (with `metadata.root` and `nodes`/`calls` fields)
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
  < ddg-artifact.json
```

Read from file:

```bash
$B ddg-slice \
  --input ddg-artifact.json \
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
- Edge kinds in output: `ddg`, `param`, `return`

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
  --input ddg-artifact.json \
  --method "<com.example.app.OrderService: java.lang.String processOrder(int)>" \
  --local-var "orderId" \
  | $UV ddg-format --ascii
```

### `symbol-types` — Source-level symbol and type resolution

```bash
$B symbol-types --source-root src/main/java --class com.example.app.OrderService --output types.json
```

Enrich with dependency JARs so third-party types resolve:

```bash
$B symbol-types \
  --source-root src/main/java \
  --class com.example.app.OrderService \
  --jar lib/spring-core.jar --jar lib/commons-lang.jar \
  --tab-size 4 \
  --output types.json
```

- `--jar` and `--source-root` are repeatable
- `--tab-size` must match the source's tabs, or column offsets drift

### `call-target-repetition` — Dispatch-collapse diagnostic

Measures how much virtual/interface call sites collapse onto the same target signature. A
diagnostic, not part of any pipeline — no options beyond the global ones:

```bash
$B call-target-repetition
```

## Python Tools

These Python tools read stdin when `--input` is omitted and write stdout when `--output` is omitted, so pipelines compose naturally.

### `xtrace-slice` — Slice and expand CFG traces

Expand refs only:

```bash
$UV xtrace-slice --expand-refs --input forward.json --output expanded.json
```

Interprocedural slice (paths reaching a class):

```bash
$UV xtrace-slice \
  --input forward.json \
  --to com.example.app.JdbcOrderRepository \
  --output sliced.json
```

Expand refs + interprocedural slice in one step:

```bash
$UV xtrace-slice --expand-refs \
  --input forward.json \
  --to com.example.app.JdbcOrderRepository \
  --output sliced.json
```

Intraprocedural slice (same class, between two lines):

```bash
$UV xtrace-slice \
  --input forward.json \
  --from com.example.app.OrderService:17 \
  --to com.example.app.OrderService:23 \
  --output intra.json
```

Notes:

- Operations execute in this order: `--expand-refs` → navigate to `--from` subtree → prune/slice to `--to`
- Pass `--expand-refs` before using `--to C:line` — raw `ref` nodes have `lineStart: null`
- Input: `cfg-root` envelope JSON — `{ trace, refIndex }`

### `calltree` — Forward and backward method-level call tree

Forward (all transitively reachable methods from an entry point):

```bash
$UV calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  > calltree.json
```

Backward (all call chains reaching a target):

```bash
$UV calltree \
  --callgraph callgraph.json \
  --to com.example.app.JdbcOrderRepository#findById \
  --max-depth 8 \
  --max-chains 20 \
  > backward.json
```

Bidirectional (from entry to target):

```bash
$UV calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderController#handleGet \
  --to com.example.app.JdbcOrderRepository#findById
```

Inspect nodes and edges:

```bash
jq '.nodes | keys[:10]' calltree.json
jq '.calls[:10]' calltree.json
jq '.metadata' backward.json
```

### `calltree-print` — Pretty-print call trees

From a saved file:

```bash
$UV calltree-print --input calltree.json
```

Pipe from `calltree`:

```bash
$UV calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  | $UV calltree-print
```

### `frames-print` — Pretty-print backward call chains

```bash
$UV calltree \
  --callgraph callgraph.json \
  --to com.example.app.JdbcOrderRepository#findById \
  | $UV frames-print --output backward.txt
```

### `calltree-to-dot` — DOT/SVG/PNG for flat graphs

Write SVG/PNG/DOT:

```bash
$UV calltree-to-dot --input calltree.json --svg --output calltree.svg
$UV calltree-to-dot --input calltree.json --png --output calltree.png
$UV calltree-to-dot --input calltree.json --output calltree.dot
```

Pipe from `calltree` (forward or backward):

```bash
$UV calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  | $UV calltree-to-dot --svg --output calltree.svg
```

Use the same renderer for `jspmap` output:

```bash
$UV jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --classpath "$CP" \
  --jsp-dir /path/to/jsps \
  | $UV calltree-to-dot --svg --output jspmap.svg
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

Full pipeline:

```bash
$B cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService:17 \
  --cfg-output forward.json

$UV xtrace-slice \
  --input forward.json \
  --from com.example.app.OrderService:17 \
  --to com.example.app.JdbcOrderRepository:7 \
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

- Input: `xtrace-slice` output (must have `sliceParams`)
- `--source-root` and `--source-dir` are mutually exclusive; one is required
- Output: `{sliceParams, paths}` — each path is a list of `{line, class, source, branchOutcome?}` steps
- `branchOutcome` is `"True"` or `"False"` on branch steps; absent on non-branch steps
- Inter-procedural: child method steps are inlined at call sites

### `xtrace-semantic` — Semantic CFG normalization

Build semantic JSON from an expanded, sliced trace:

```bash
$UV xtrace-semantic --input sliced-expanded.json --output semantic.json
```

Pipe directly from slicing:

```bash
$UV xtrace-slice --expand-refs --input forward.json --to com.example.app.JdbcOrderRepository \
  | $UV xtrace-semantic \
  > semantic.json
```

Inspect top-level structure:

```bash
jq 'keys' semantic.json
```

### `xtrace-validate` — Validate semantic graph output

```bash
$UV xtrace-slice --expand-refs --input forward.json --to com.example.app.JdbcOrderRepository \
  | $UV xtrace-semantic \
  | $UV xtrace-validate
```

### `xtrace-semantic-to-dot` — DOT/SVG/PNG for semantic graphs

Write DOT/SVG/PNG:

```bash
$UV xtrace-semantic-to-dot --input semantic.json --output trace.dot
$UV xtrace-semantic-to-dot --input semantic.json --output trace.svg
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
$UV xtrace-slice --expand-refs --input forward.json --to com.example.app.JdbcOrderRepository \
  | $UV xtrace-semantic \
  | $UV xtrace-semantic-to-dot --output trace.svg
```

### `xtrace-to-dot` — DOT/SVG/PNG for a raw CFG envelope

Renders `cfg-root` output directly, with no slicing or semantic pass — for seeing what `cfg-root`
actually produced:

```bash
$UV xtrace-to-dot --input forward.json --output forward.svg
$UV xtrace-to-dot --input forward.json > forward.dot
```

`ref` children render as leaf stubs; pipe through `xtrace-slice --expand-refs` first to inline
callee bodies.

### `src-xcfg` — Source-level interprocedural CFG

```bash
scripts/src-xcfg.sh --src-root /path/to/repo --cp "$(cat cp.txt)" \
  --root 'com.example.app.OrderController#handleGet' --output g.json

$UV src-xcfg-to-dot --input g.json --output g.dot && dot -Tsvg g.dot -o g.svg
$UV src-xcfg-webgl --input g.json --output g.html   # WebGL, for large graphs; needs sfdp
```

- `--root` takes `pkg.Class#method` (`#<init>`, `#<clinit>` too) or a full `<C: R m(A)>` signature
- the sources must compile: exit 3 on compile errors unless `--allow-errors`
- `--cp-dir DIR` adds every JAR under a deployed `WEB-INF/lib`-style tree

### `flow-explain` — Business-readable explainer page for one flow

```bash
$UV flow-narrate --input g.json --output narration.jsonl          # Bedrock via LiteLLM; --dry-run to count
$UV flow-explain --input g.json --output explainer.html --narration narration.jsonl
$UV flow-explain --manifest flows.json --output explainer.html   # several flows, one tab each
```

- flow-narrate caches every text in JSONL and only calls the model for new or changed items; structure and decision tables are always computed

### `bean-registry` — Unified bean registry in one command

Discovers `faces-config.xml` and the Spring contexts from `web.xml`, reads `@ManagedBean`
annotations from source, merges all three by priority (`jsf` > `jsf-annotation` > `spring`, lower
wins):

```bash
$UV bean-registry \
  --web-xml WEB-INF/web.xml \
  --source-roots src,src-gen \
  --spring-configs extra-context.xml \
  --output unified-beans.json
```

Notes:

- At least one of `--web-xml`, `--spring-configs`, `--source-roots` is required
- Exit 3 = "nothing to register" (no configs, no source roots) — a fact, not a failure. Every
  other failure exits 1
- `metadata.collisions` names each contested bean, its sources and the winner

### J2EE bean pipeline — `parse-faces-config`, `parse-spring-beans`, `scan-getbean`, `merge-beans`, `bridge-cross-war`

Compose by hand when you need `scan-getbean`'s implicit `getBean()` wiring, which `bean-registry`
does not do. See [docs/j2ee-pipeline.md](docs/j2ee-pipeline.md) for the full dependency diagram:

```bash
$UV parse-faces-config --faces-config WEB-INF/faces-config.xml > jsf-beans.json
$UV parse-spring-beans --spring-config WEB-INF/applicationContext.xml > spring-beans.json

# Layer in implicit getBean() wiring
$UV scan-getbean --beans spring-beans.json --source-root src > spring-beans-scanned.json

# Merge JSF + Spring (JSF-first conflict resolution)
$UV merge-beans \
  --jsf jsf-beans.json \
  --spring spring-beans.json \
  --spring spring-beans-scanned.json \
  --output unified-beans.json
```

### `jspmap` — JSP EL to Java call graph mapping

Basic (piped from `merge-beans`):

```bash
$UV merge-beans --jsf jsf-beans.json --spring spring-beans.json \
  | $UV jspmap \
      --jsp-dir /path/to/jsps \
      --beans - \
      --call-graph callgraph.json \
      --classpath "$CP" \
      --output jspmap.json
```

From a saved registry file:

```bash
$UV jspmap \
  --jsp-dir /path/to/jsps \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --classpath "$CP" \
  --output jspmap.json
```

Restrict the Java side of the graph:

```bash
$UV jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --classpath "$CP" \
  --jsp-dir /path/to/jsps \
  --pattern '^com\.example\.' \
  --output jspmap.json
```

Analyze one JSP only, optionally following includes:

```bash
$UV jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --classpath "$CP" \
  --jsp-dir /path/to/jsps \
  --jsp-filter admin/orders.jsp \
  --recurse \
  --output admin-orders.json
```

Allow `.jspx` too — each value is a regex over the extension, so one pattern covers both:

```bash
$UV jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --classpath "$CP" \
  --jsp-dir /path/to/jsps \
  --extensions 'jspx?,jspf,xhtml' \
  --output jspmap.json
```

Sweep many applications — do not abort on an EL binding the graph cannot account for, and
inventory the causes by `reason_code`:

```bash
$UV jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --classpath "$CP" \
  --jsp-dir /path/to/jsps \
  --on-unresolved skip \
  --unresolved-output unknown-beans.json \
  --output jspmap.json

# The breakdown by cause, with the population it was drawn from
jq '.metadata.unresolved_counts' jspmap.json
# A wrong --classpath shows up here and nowhere else
jq '{bean_count, beans_reflected, beans_read_from_class_file, beans_unreadable}' jspmap.json
# The bindings worth acting on: a stale registry or a typo in the JSP
jq '.metadata.unresolved_expressions[] | select(.reason_code == "no_such_member")' jspmap.json
# dataTable var aliases, which are not beans and never will be
jq '[.metadata.unresolved_expressions[] | select(.reason_code == "unknown_bean")] | length' \
  jspmap.json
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
  --calltree calltree.json \
  --output ast.json
```

Explicit source directories:

```bash
$UV ast-emit \
  --source-dir src/main/java \
  --source-dir module-b/src/main/java \
  --calltree calltree.json \
  --output ast.json
```

Notes:

- `--calltree` accepts `calltree` flat graph JSON (`{nodes, calls}`)
- `--source-root` auto-discovers `src/main/java` directories recursively
- `--source-dir` can be repeated for multi-module projects
- Output is a `{classes}` envelope with tree-sitter AST nodes and declarations

### `prolog-emit` — Emit Prolog/Datalog facts from CFG + DDG + AST

Basic:

```bash
$UV prolog-emit \
  --cfg sliced-expanded.json \
  --ddg ddg-artifact.json \
  --ast ast.json \
  --output facts.pl
```

Progress is logged to stderr at each stage (file loading, extraction, rendering). Stdout and the output file contain only Prolog facts.

Query the emitted facts:

```bash
swipl -g "consult('facts.pl'), method_id(M, Sig), writeln(M-Sig), fail ; true" -t halt
```

Local dataflow edges within a method:

```bash
swipl -g "consult('facts.pl'), data_flows(EP, M, FS, M, TS, Kind), \
          writeln(FS-TS-Kind), fail ; true" -t halt
```

Notes:

- All three inputs are required: `--cfg` (expanded, sliced `xtrace-slice` trace), `--ddg` (`ddg-inter-cfg` artifact), `--ast` (`ast-emit` output)
- Uses short IDs (`m1`, `c1`, `f1`) from a decomposed identity registry
- Full vocabulary documented in `docs/prolog-emit.md`
- There is no `trace_field.pl` helper for structured, named (class/method/field) dataflow
  traces — no such file exists in this repository. Query `data_flows/6`/`heap_flow/5` directly.

### Per-test JaCoCo coverage

There is no `jacoco-coverage` command — per-test coverage is produced by the
`per-test-jacoco` JUnit library (one `.exec` file per test method) and read back
with the JaCoCo CLI. See [docs/per-test-jacoco.md](docs/per-test-jacoco.md) for the
full setup and query recipes, e.g.:

```bash
java -jar "$JACOCO_CLI" report \
  /tmp/jacoco-per-test/com.example.OrderServiceTest/submitOrder_happyPath.exec \
  --classfiles path/to/target/classes \
  --sourcefiles path/to/src/main/java \
  --xml /tmp/reports/submitOrder_happyPath.xml

xmllint --xpath \
  "//sourcefile[@name='OrderService.java']/line[@ci>0]/@nr" \
  /tmp/reports/submitOrder_happyPath.xml
```

### `reaching-conditions` — Branch conditions to a sink line

```bash
$B cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --cfg-output forward.json --ir-output ir.json

$UV reaching-conditions \
  --cfg intra.json \
  --ir ir.json \
  --output conditions.json

jq '. | length' conditions.json
jq '.[0].conditions' conditions.json
```

See [docs/tools/reaching-conditions.md](docs/tools/reaching-conditions.md) for the full pipeline (`cfg-root` → `xtrace-slice` → `reaching-conditions`).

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

Attach to any JVM process. The config file is required and names which classes are instrumented —
copy `logging-agent/example-patterns.json` and edit the patterns:

```bash
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=patterns.json \
     -Xbootclasspath/a:logging-agent/target/logging-agent-1.0.jar \
     -jar your-app.jar
```

`-Xbootclasspath/a:` is required when `class_patterns` matches a JDK class and harmless otherwise;
see [docs/tools/logging-agent.md](docs/tools/logging-agent.md).

Feature flags (all default off):

| Flag | Effect |
|------|--------|
| `-Dlogging.agent.enabled=true` | SQL call-site logging |
| `-Dlogging.agent.trace=true` | Log every source line executed |
| `-Dlogging.agent.branch=true` | Log every conditional branch with operand values and TAKEN/NOT TAKEN, and every `switch` with its key and selected arm (`arm: -1` = default) |
| `-Dlogging.agent.json=true` | JSON output (newline-delimited, prefixed `[J]`) |
| `-Dlogging.agent.stack=true` | Include call stack (up to 12 frames) in every JSON event |
| `-Dlogging.agent.output=<path>` | Write events to a file instead of stderr — bare NDJSON (no `[J]`) when combined with `json` |

Full example — branch trace as NDJSON in a file:

```bash
# patterns.json: copy logging-agent/example-patterns.json and edit the patterns
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=patterns.json \
     -Xbootclasspath/a:logging-agent/target/logging-agent-1.0.jar \
     -Dlogging.agent.branch=true \
     -Dlogging.agent.json=true \
     -Dlogging.agent.output=trace.ndjson \
     -jar your-app.jar

jq -c 'select(.t=="branch")' trace.ndjson
```

Same trace on stderr instead — events are `[J]`-framed there, so they need unwrapping:

```bash
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=patterns.json \
     -Xbootclasspath/a:logging-agent/target/logging-agent-1.0.jar \
     -Dlogging.agent.branch=true \
     -Dlogging.agent.json=true \
     -jar your-app.jar \
  | grep '^\[J\]' | sed 's/^\[J\]//' | jq .
```

### Runtime trace pipeline — `trace-walk` → `trace-project` → `trace-fold` → `trace-narrate`

Turns the agent's NDJSON into readable pseudocode. Each stage consumes the one above it; all four
read stdin and write stdout when `--input`/`--output` are omitted:

```bash
$UV trace-walk --input trace.ndjson \
  | $UV trace-project --source-dir src/main/java \
  | $UV trace-fold \
  | $UV trace-narrate --output narrative.txt
```

- `trace-walk` — flat events → one node per method invocation, with its line steps and call sites
- `trace-project` — attaches what each source construct decided: which `if`-arm ran, which
  `switch`-case, how many times each loop body ran, whether a `catch` was entered
- `trace-fold` — signs each invocation and collapses loop passes into `runs`, so a hundred
  iterations with one anomaly reads as `1-37`, `38`, `39-100`
- `trace-narrate` — renders the fold as indented pseudocode. Pure rendering: every number on the
  page comes from the fold

### `trace-md` — Raw agent trace as a collapsible outline

Reads the agent's NDJSON **directly** — no walk, project or fold — and writes a Markdown outline
and/or a self-contained HTML page where every frame is a nested `<details>`:

```bash
$UV trace-md trace.ndjson \
  --output-html report.html \
  --output-md report.md \
  --source-root src/main/java \
  --exclude-class '^com\.example\.generated\.' \
  --program-entry 'main'
```

Each frame advertises how many events lie below it, which is how the expensive branch of a run is
found without reading the cheap ones. `--output-md` or `--output-html` (or both) is required.

### `reindex` — Regenerate a SCIP index

Compiles source trees with `javac`, then indexes them with `scip-java`. Standalone — nothing else
in this repo reads `index.scip`:

```bash
$UV reindex --src src/main/java --classes target/classes --output target/index.scip
$UV reindex --config reindex.conf
```

`--src`/`--classes`/`--lib-dir`/`--add-exports` are repeatable; the first `--classes` is `javac -d`
and all of them are joined into `-cp`.

## End-to-End Recipes

### Build everything from scratch

```bash
$B buildcg --output callgraph.json
$B dump com.example.app.OrderService --output order-service.json
$B cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --cfg-output forward.json
```

### Forward trace to SVG

```bash
$B buildcg --output callgraph.json
$B cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService:17 \
  --cfg-output forward.json

$UV xtrace-slice --expand-refs --input forward.json \
  --to com.example.app.JdbcOrderRepository:7 \
  | $UV xtrace-semantic \
  | $UV xtrace-semantic-to-dot --output trace.svg
```

### Forward trace to semantic JSON and validation

```bash
$B buildcg --output callgraph.json
$B cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService:17 \
  --cfg-output forward.json

$UV xtrace-slice --expand-refs --input forward.json \
  --to com.example.app.JdbcOrderRepository:7 \
  | $UV xtrace-semantic \
  > semantic.json

$UV xtrace-validate --input semantic.json
```

### Backward trace to pretty text and SVG

```bash
$UV calltree \
  --callgraph callgraph.json \
  --to com.example.app.JdbcOrderRepository#findById \
  > backward.json

$UV frames-print --input backward.json --output backward.txt
$UV calltree-to-dot --input backward.json --svg --output backward.svg
```

### Method-level call tree to text and SVG

```bash
$UV calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --pattern '^com\.example\.' \
  > calltree.json

$UV calltree-print --input calltree.json
$UV calltree-to-dot --input calltree.json --svg --output calltree.svg
```

### Forward trace to flat execution paths

```bash
$B buildcg --output callgraph.json
$B cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService:17 \
  --cfg-output forward.json

$UV xtrace-slice \
  --input forward.json \
  --from com.example.app.OrderService:17 \
  --to com.example.app.JdbcOrderRepository:7 \
  | $UV xtrace-src-flat-paths \
      --source-root /path/to/project \
      --output paths.json

jq '.paths | length' paths.json
jq '.paths[0].steps' paths.json
```

### Backward data dependency slice (interprocedural)

Find all statements that `orderId` in `processOrder` depends on, across method boundaries:

```bash
$UV calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder \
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
$B cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderController#handleGet \
  --cfg-output forward.json

$UV xtrace-slice --expand-refs --input forward.json --output expanded.json

$UV calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderController#handleGet \
  --pattern 'com\.example' \
  --output calltree.json

$B ddg-inter-cfg --input calltree.json --output ddg-artifact.json

$UV ast-emit \
  --source-root /path/to/source \
  --calltree calltree.json \
  --output ast.json

$UV prolog-emit \
  --cfg expanded.json --ddg ddg-artifact.json --ast ast.json --output facts.pl

swipl -g "consult('facts.pl'), data_flows(EP, M, FS, M, TS, Kind), \
          writeln(FS-TS-Kind), fail ; true" -t halt
```

Without heap edges (LOCAL/PARAM/RETURN only):

```bash
$UV calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg \
  | $B ddg-slice \
      --method "<com.example.app.OrderService: java.lang.String processOrder(int)>" \
      --local-var "orderId" \
  > slice.json
```
