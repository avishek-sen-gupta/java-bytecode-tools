# Recipes

Find your question, run the commands, follow the links for every option. Every block runs as-is
from the repository root against the fixture app (run `./build.sh` once first), and builds every
file it reads. Swap in your own classpath (`CP`), `--prefix` and method names for a real codebase.

Method arguments take `pkg.Class#method`, `pkg.Class:line`, or a full signature
`'<pkg.Class: ReturnType method(ArgTypes)>'`.

## Who calls X / what does X reach?

Build the call graph once, then ask it questions with `calltree`. Forward (`--from`) lists what an
entry point reaches; backward (`--to`) lists every chain that reaches a target.

```bash
CP=test-fixtures/classes
scripts/bytecode.sh --prefix com.example. "$CP" buildcg --output callgraph.json

uv run --project python calltree --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder --pattern 'com\.example' \
  | uv run --project python calltree-print

uv run --project python calltree --callgraph callgraph.json \
  --to com.example.app.JdbcOrderRepository#findById \
  | uv run --project python frames-print

uv run --project python calltree --callgraph callgraph.json \
  --to com.example.app.JdbcOrderRepository#findById \
  | uv run --project python calltree-to-dot --svg --output callers.svg
```

Read the output: `calltree-print` shows the forward tree, one method per line; `frames-print`
shows one backward chain per block, entry point first.

Only care about what reaches a few targets? `buildcg-to` builds just that slice of the graph,
much faster than whole-program `buildcg`, and still answers `--to` queries:

```bash
CP=test-fixtures/classes
scripts/bytecode.sh --prefix com.example. "$CP" buildcg-to \
  --to '<com.example.app.JdbcOrderRepository: java.lang.String findById(int)>' \
  --output backward-cg.json
uv run --project python calltree --callgraph backward-cg.json \
  --to com.example.app.JdbcOrderRepository#findById | uv run --project python frames-print
```

See: [buildcg](tools/buildcg.md), [buildcg-to](tools/buildcg-to.md), [calltree](tools/calltree.md),
[calltree-print](tools/calltree-print.md), [frames-print](tools/frames-print.md),
[calltree-to-dot](tools/calltree-to-dot.md).

## Show me the control flow from X to Y

`cfg-root` dumps the statement-level CFG of everything an entry point reaches; `xtrace-slice`
keeps only the paths to your target; `xtrace-semantic` turns it into readable blocks for
rendering.

```bash
CP=test-fixtures/classes
scripts/bytecode.sh --prefix com.example. "$CP" buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. "$CP" cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder --cfg-output forward.json

uv run --project python xtrace-slice --expand-refs --input forward.json \
  --to com.example.app.JdbcOrderRepository \
  | uv run --project python xtrace-semantic \
  | uv run --project python xtrace-semantic-to-dot --output trace.svg
```

Every path between two lines of one method as a flat list of source lines, with the branch
outcome at each `if`:

```bash
CP=test-fixtures/classes
scripts/bytecode.sh --prefix com.example. "$CP" buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. "$CP" cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder --cfg-output forward.json
uv run --project python xtrace-slice --input forward.json \
  --from com.example.app.OrderService:17 --to com.example.app.OrderService:23 \
  | uv run --project python xtrace-src-flat-paths --source-dir test-fixtures/src --output paths.json
jq '.paths | length' paths.json
jq '.paths[0].steps[:5]' paths.json
```

Working from source rather than bytecode — statements and whole conditions as written, calls
resolved by javac:

```bash
scripts/src-xcfg.sh --src test-fixtures/src \
  --root 'com.example.app.OrderController#handleGet' --output xcfg.json
uv run --project python src-xcfg-to-dot --input xcfg.json --output xcfg.dot
```

See: [cfg-root](tools/cfg-root.md), [xtrace-slice](tools/xtrace-slice.md),
[xtrace-semantic](tools/xtrace-semantic.md), [xtrace-semantic-to-dot](tools/xtrace-semantic-to-dot.md),
[xtrace-src-flat-paths](tools/xtrace-src-flat-paths.md), [xtrace-to-dot](tools/xtrace-to-dot.md),
[src-xcfg](tools/src-xcfg.md).

## Where does this value come from?

Build a data dependency graph over the methods an entry point reaches, then slice backward from
one variable. `--unbounded` adds field write → read edges across methods.

```bash
CP=test-fixtures/classes
scripts/bytecode.sh --prefix com.example. "$CP" buildcg --output callgraph.json

uv run --project python calltree --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder --pattern 'com\.example' \
  | scripts/bytecode.sh --prefix com.example. "$CP" ddg-inter-cfg --unbounded \
  | scripts/bytecode.sh --prefix com.example. "$CP" ddg-slice \
      --method '<com.example.app.OrderService: java.lang.String processOrder(int)>' \
      --local-var result \
  > slice.json

uv run --project python ddg-format --ascii --input slice.json
```

Read the output: one tree per origin, running down to the seed. Each line is a statement the seed
depends on; the arrow label says how (`LOCAL`, `PARAM`, `CONST_PARAM`, `RETURN`, `HEAP`).
`--local-var` takes the Java variable name; use `this` for the receiver.

See: [ddg-inter-cfg](tools/ddg-inter-cfg.md), [ddg-slice](tools/ddg-slice.md),
[ddg-format](tools/ddg-format.md).

## Under what conditions is line N reached?

Slice a CFG between two lines, then ask which branch conditions guard the end line. Use `dump`
to find the line numbers.

```bash
CP=test-fixtures/classes
scripts/bytecode.sh --prefix com.example. "$CP" dump com.example.app.ReachingConditionsFixture \
  --output fixture-lines.json
START=$(jq -r '.methods[] | select(.method == "branchThenSink") | .lineStart' fixture-lines.json)
SINK=$(jq -r '.methods[] | select(.method == "branchThenSink") | .lineEnd' fixture-lines.json)

scripts/bytecode.sh --prefix com.example. "$CP" buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. "$CP" cfg-root --call-graph callgraph.json \
  --from com.example.app.ReachingConditionsFixture#branchThenSink \
  --cfg-output rc-cfg.json --ir-output rc-ir.json
uv run --project python xtrace-slice --expand-refs --input rc-cfg.json \
  --from "com.example.app.ReachingConditionsFixture:$START" \
  --to "com.example.app.ReachingConditionsFixture:$SINK" --output rc-sliced.json
uv run --project python reaching-conditions --cfg rc-sliced.json --ir rc-ir.json \
  --output conditions.json
jq '.[0].conditions' conditions.json
```

See: [reaching-conditions](tools/reaching-conditions.md), [dump](tools/dump.md).

## Which Java code does this JSP/JSF page call?

Build a bean registry (which name maps to which class), then map every EL expression in the
pages onto the call graph. `JBT_HOME` points `jspmap` at this repository's Java tools.

```bash
CP=test-fixtures/classes
scripts/bytecode.sh --prefix com.example. "$CP" buildcg --output callgraph.json
JBT_HOME="$PWD" uv run --project python jspmap \
  --jsp-dir test-fixtures/jsp --beans test-fixtures/jsp/beans.json \
  --call-graph callgraph.json --classpath "$CP" \
  --on-unresolved skip --output jspmap.json
jq '.metadata.unresolved_counts' jspmap.json
uv run --project python calltree-to-dot --input jspmap.json --svg --output jspmap.svg
```

Read the output: `unresolved_counts` breaks down the EL bindings that did not resolve, by cause.
`no_such_member` is the one worth acting on — a stale registry or a typo in the page.

On a real application, build the registry from its config and source with `bean-registry`:

<!-- corpus-only -->
```bash
uv run --project python bean-registry --web-xml WEB-INF/web.xml \
  --source-roots src --output unified-beans.json
```

Which portlet views sit on which portal page:

```bash
uv run --project python page-map --app-dir test-fixtures/portal/wars \
  --portal-xml-dir test-fixtures/portal/export --output page-map.json
jq '.pages | length' page-map.json
```

See: [jspmap](tools/jspmap.md), [page-map](tools/page-map.md), [extra-cp](tools/extra-cp.md),
[J2EE pipeline and bean-registry](j2ee-pipeline.md).

## What actually ran at runtime?

Attach the logging agent to the JVM, then fold its event stream into readable pseudocode. The
patterns file names the classes to instrument.

```bash
mkdir -p agent-run
javac --release 21 -g -d agent-run test-fixtures/src/com/example/app/TraceDemo.java
cat > agent-run/patterns.json <<'JSON'
{
  "class_patterns": ["com\\.example\\.app\\.TraceDemo"],
  "opaque_call_patterns": ["java\\..*"],
  "method_patterns": ["prepareStatement"]
}
JSON
AGENT=logging-agent/target/logging-agent-1.0.jar
java -javaagent:"$AGENT"=class_patterns=agent-run/patterns.json -Xbootclasspath/a:"$AGENT" \
  -Dlogging.agent.json=true -Dlogging.agent.trace=true -Dlogging.agent.branch=true \
  -Dlogging.agent.output=agent-run/trace.ndjson \
  -cp agent-run com.example.app.TraceDemo

uv run --project python trace-walk --input agent-run/trace.ndjson \
  | uv run --project python trace-project --source-dir test-fixtures/src \
  | uv run --project python trace-fold \
  | uv run --project python trace-narrate --output narrative.txt
cat narrative.txt
```

Read the output: indented pseudocode — which `if` arm ran, how many times each loop ran, with
loop passes collapsed into ranges like `1-37`. For the raw event tree as a browsable page instead,
use [`trace-md`](tools/trace-md.md).

See: [logging-agent](tools/logging-agent.md), [trace-walk](tools/trace-walk.md),
[trace-project](tools/trace-project.md), [trace-fold](tools/trace-fold.md),
[trace-narrate](tools/trace-narrate.md).

## Query the program with Prolog

Emit the CFG, data dependencies and AST of the methods an entry point reaches as Prolog facts,
then query them with SWI-Prolog.

```bash
CP=test-fixtures/classes
scripts/bytecode.sh --prefix com.example. "$CP" buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. "$CP" cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderController#handleGet --cfg-output forward.json
uv run --project python xtrace-slice --expand-refs --input forward.json --output expanded.json
uv run --project python calltree --callgraph callgraph.json \
  --from com.example.app.OrderController#handleGet --pattern 'com\.example' --output calltree.json
scripts/bytecode.sh --prefix com.example. "$CP" ddg-inter-cfg --input calltree.json \
  --output ddg-artifact.json
uv run --project python ast-emit --source-dir test-fixtures/src --calltree calltree.json \
  --output ast.json
uv run --project python prolog-emit --cfg expanded.json --ddg ddg-artifact.json --ast ast.json \
  --output facts.pl

swipl -g "consult('facts.pl'), method_id(M, Sig), writeln(M-Sig), fail ; true" -t halt
```

See: [ast-emit](tools/ast-emit.md), [prolog-emit](tools/prolog-emit.md),
[prolog-runner](tools/prolog-runner.md).

## Running on a real codebase

**WAR files.** Pass a `.war` as a classpath entry; `WEB-INF/classes` and every `WEB-INF/lib`
jar are extracted for you. Container-provided jars (e.g. Tomcat's `lib/`) are outside the WAR —
add them to the classpath yourself.

<!-- corpus-only -->
```bash
scripts/bytecode.sh --prefix com.mycompany. myapp.war:container-lib.jar buildcg --output callgraph.json
```

**Rooted mode.** `buildcg` seeds from every project method by default. Seeding from your entry
points instead is roughly 10x cheaper (19.4s → 1.93s on one open-source corpus) and gives the
same forward call tree for what those roots reach. `--from` names a method, `--class` every
method of a class; both repeat:

```bash
CP=test-fixtures/classes
scripts/bytecode.sh --prefix com.example. "$CP" buildcg \
  --from com.example.app.OrderService#processOrder \
  --class com.example.app.OrderController --output rooted-callgraph.json
```

A rooted graph only answers forward queries from its own roots; anything else is refused rather
than silently truncated. `calltree --to` on it answers only within the roots' reach (flagged in
`metadata.seededFrom`) — use whole-program `buildcg`, or `buildcg-to`, for complete backward
answers. Stay whole-program when you need many unrelated roots: the cost amortises. Details:
[buildcg](tools/buildcg.md#seededfrom--and-what-a-rooted-graph-cannot-do).

**Large classpaths.** `buildcg` loads every class on the classpath, not just `--prefix` matches.
The launchers default to `-Xss4m -Xmx8g`; for hundreds of thousands of classes, raise the heap
with `BYTECODE_JAVA_OPTS` and narrow dispatch:

<!-- corpus-only -->
```bash
CP=/path/to/your/classes
BYTECODE_JAVA_OPTS="-Xss4m -Xmx32g -XX:+UseG1GC" \
  scripts/bytecode.sh --prefix com.mycompany. "$CP" buildcg --dispatch-scope project \
  --output callgraph.json
```

- Start at `-Xmx32g`; heap need scales with the whole classpath, JDK and dependency jars included.
- `--dispatch-scope project` skips subtype expansion for receiver types outside `--prefix` — the
  largest and least useful sets on an app-server classpath. Try it first.
- Progress (call counts, cache hit rate, types resolved — which plateaus well below 100%) is
  logged during CHA, so a long run is visible, not hung.

See: [buildcg](tools/buildcg.md), [extra-cp](tools/extra-cp.md),
[buildcg-corpus](tools/buildcg-corpus.md).

## Diagnostics

Methods and their source line ranges — use it to pick `Class:line` arguments:

```bash
CP=test-fixtures/classes
scripts/bytecode.sh --prefix com.example. "$CP" dump com.example.app.OrderService \
  --output order-service.json
jq '.methods[] | {method, lineStart, lineEnd}' order-service.json
```

Declared types, scopes and call-site signatures from source:

```bash
scripts/bytecode.sh symbol-types --source-root test-fixtures/src \
  --class com.example.app.OrderService --output types.json
```

How much virtual call sites collapse onto one target signature:

```bash
CP=test-fixtures/classes
scripts/bytecode.sh --prefix com.example. "$CP" call-target-repetition
```

See: [dump](tools/dump.md), [symbol-types](tools/symbol-types.md),
[call-target-repetition](tools/call-target-repetition.md).
