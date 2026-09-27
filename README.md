# Java Bytecode Tools

[![CI](https://github.com/avishek-sen-gupta/java-bytecode-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/avishek-sen-gupta/java-bytecode-tools/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE.md)

Interprocedural call tracing, control-flow graph construction, and source-level symbol resolution for Java codebases.

There are two parallel CFG paths, each suited to different questions:

**SootUp — bytecode analysis** (`buildcg` → `cfg-root` → `xtrace-slice` → …)

Operates on compiled `.class` files. Resolves polymorphic dispatch, crosses method boundaries, and produces interprocedural CFGs, call graphs, and data dependency graphs. Use this when you need to reason across methods, follow virtual dispatch, or trace data flow through the heap. Requires a compiled classpath.

**javac / JavaParser — source analysis** (`src-xcfg`, `symbol-types`)

`src-xcfg` builds a whole-program, source-shaped interprocedural CFG from javac-attributed `.java` source: nodes are source statements and whole conditions (no Jimple temporaries or split `&&`), calls are resolved by javac and dispatched by CHA over source classes, and library calls are opaque nodes named by their exact signature. Render it with `src-xcfg-to-dot`. `symbol-types` resolves declared types, scopes, use sites, and call-site signatures using JavaParser + JavaSymbolSolver, optionally enriched with JARs.

**Forward trace of `OrderService.processOrder`:**

<p align="center">
  <img src="docs/forward-trace-example.svg" alt="Forward trace visualization" width="700">
</p>

## Setup

```bash
./build.sh
```

Requirements: Java 21+, Maven, Python 3.13+, `uv`, `jq`

`build.sh` checks prerequisites, then builds the Java modules, packages the logging agent jar
(`logging-agent/target/logging-agent-1.0.jar`), creates the Python virtual environment in
`python/.venv`, and compiles the test fixtures into `test-fixtures/classes`.

It uses `mvn package` throughout, so nothing is installed to `~/.m2`. Consuming `per-test-jacoco`
from another project needs a separate install — see [docs/per-test-jacoco.md](docs/per-test-jacoco.md).

```bash
# Optional, but install both — commit-msg is a separate hook type and does nothing without this
pre-commit install                          # Black, google-java-format, Talisman, Pyright, tests
pre-commit install --hook-type commit-msg   # terminology guard on the commit message
```

For CBMC/JBMC integration: [docs/cprover-setup.md](docs/cprover-setup.md)

## Repo Layout

```
java/
  bytecode-model/       shared data model
  bytecode-analysis/    call graph, DDG, forward tracing, slicer (SootUp)
  bytecode-el/          JSF/JSP EL expression analysis
  bytecode-cli/         picocli CLI entry point
  per-test-jacoco/      per-test JaCoCo .exec dumps
logging-agent/          ASM bytecode instrumentation agent
python/                 post-processing, visualization, and analysis pipeline
ui/                     interactive CFG web UI (FastAPI + Graphviz)
test-fixtures/          fixture application + end-to-end test suite
scripts/
  bytecode.sh           thin launcher for the Java CLI
```

## Command Shape

```bash
scripts/bytecode.sh [--prefix <package-prefix>]... <classpath> <subcommand> [options]
```

- `--prefix` limits analysis to classes whose name starts with the given prefix; repeatable — a class is included if it matches any given prefix
- Java commands write JSON to stdout; use `--output <file>` to write a file
- Python tools: `uv run --project python <tool>`; read stdin when `--input` is omitted, write stdout when `--output` is omitted. `--project python` tells `uv` where the project lives **without changing the working directory**, so relative `--input`/`--output` paths resolve against the directory you run from — the same place the Java tools write their output. (Do **not** use `uv --directory python run`: `--directory` *cd*s into `python/` first, so a relative `--input callgraph.json` would be looked up under `python/` and not found.) All examples below assume you run from the repository root.

## Quick Start

```bash
mkdir -p test-fixtures/classes
javac --release 21 -g -d test-fixtures/classes test-fixtures/src/com/example/app/*.java
CP=test-fixtures/classes

# Build call graph
scripts/bytecode.sh --prefix com.example. "$CP" buildcg --output callgraph.json

# Root a CFG at the entry point, slice and render
scripts/bytecode.sh --prefix com.example. "$CP" \
  cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --cfg-output forward.json
uv run --project python xtrace-slice --expand-refs \
  --to com.example.app.JdbcOrderRepository \
  --input forward.json \
  | uv run --project python xtrace-semantic \
  | uv run --project python xtrace-semantic-to-dot --output trace.svg
```

### Analyzing a WAR file

A `.war` file can be passed directly as a classpath entry — no need to unzip it yourself:

```bash
scripts/bytecode.sh --prefix com.example. myapp.war dump com.example.app.OrderService
```

SootUp detects the `.war` extension and extracts `WEB-INF/classes` and every jar under
`WEB-INF/lib/` internally (to a temp directory, with zip-slip and archive-bomb protection
built in). It can be combined with other classpath entries: `scripts/bytecode.sh --prefix com.example. myapp.war:extra-lib.jar dump com.example.app.OrderService`.

Note: JARs provided by the servlet container itself (e.g. Tomcat's shared `lib/`
directory) are outside the WAR and won't be visible to the analysis.

### Rooted mode (seeded entry points)

`buildcg` is seeded from every non-abstract project method by default (whole-program CHA). It can
instead be seeded from specific roots:

```bash
# one root
scripts/bytecode.sh --prefix com.example. "$CP" buildcg \
  --from com.example.app.OrderService#processOrder \
  --output rooted-callgraph.json

# many roots: both options repeat, and add up
scripts/bytecode.sh --prefix com.example. "$CP" buildcg \
  --class com.example.app.ReportAction --class com.example.app.OrderController \
  --from '<com.example.app.Batch: void run()>' --output cg.json
```

CHA's cost tracks the size of the *reachable set*, not the number of seeds, so this is dramatically
cheaper — measured on the jdtcore corpus, rooted at `Main.configure`: 19.4s whole-program vs. 1.93s
rooted (~10x), the call graph shrinking from 10,798 callers / 15,165 methods to 35 / 52. The
forward call tree is identical to what whole-program `buildcg` would produce, restricted to what
the roots reach.

The classpath is still fully loaded either way (~0.5s): CHA resolves a virtual call by enumerating
subtypes of the *declared* receiver type, so the type hierarchy must be complete regardless of how
many entry points are seeded. Only the seeding gets cheaper.

`--class` is the answer when entry points are a framework's business rather than a `main()`: it
stands for every non-abstract method the class declares, so you seed the classes you own without
knowing which of their methods the container picks.

Use rooted mode when you have a bounded set of entry points. Stay whole-program when you need many
unrelated roots (the cost amortizes) or any backward query — rooted graphs cannot answer "who
calls X".

A seeded `callgraph.json` carries `"seededFrom": [...]`; the key is absent for whole-program
output, so every pre-existing call graph stays valid. Because a seeded graph has the same schema as
a whole-program one but answers fewer questions, downstream tools (`cfg-root`, `calltree`,
`jspmap`) refuse queries it cannot answer soundly rather than silently returning a
truncated result. See
[docs/tools/buildcg.md](docs/tools/buildcg.md#seededfrom--and-what-a-rooted-graph-cannot-do) for
the full rule and which tool refuses what.

### Large codebases

`buildcg` resolves every class on the classpath (not just classes matching `--prefix`) before
filtering, and runs SootUp's whole-program CHA (Class Hierarchy Analysis) — for classpaths with
hundreds of thousands of classes, this needs more than the default 8g heap. Override it with
`BYTECODE_JAVA_OPTS`:

```bash
BYTECODE_JAVA_OPTS="-Xss4m -Xmx32g -XX:+UseG1GC" \
  scripts/bytecode.sh --prefix com.example. "$CP" buildcg --output callgraph.json
```

- Start around `-Xmx32g` and increase if the run OOMs or stalls — heap needs scale with total
  classpath size (including JDK/dependency jars pulled onto the classpath), not just your
  project's own classes.
- `-XX:+UseG1GC` generally performs better than the default collector at this heap size.
- Progress is logged periodically during the CHA phase (call counts, cache hit rate, elapsed
  time, and an approximate completion percentage), so a long-running build can be observed
  instead of appearing to hang.
- `--dispatch-scope project` skips subtype expansion for receiver types outside `--prefix`. The
  large subtype sets are library-rooted (`java.io.Serializable` can resolve to five figures' worth
  of types on a corpus classpath) and are also where the least useful edges come from. Try this
  before anything else when an application server is on the classpath.
- See [docs/tools/buildcg.md](docs/tools/buildcg.md#notes) for more detail.

## Documentation

**[docs/tool-order.md](docs/tool-order.md)** — full pipeline diagram showing how all tools connect, with a complete tool index.

### Individual tool docs

#### Java CLI

| Tool | Docs |
|---|---|
| `buildcg` | [docs/tools/buildcg.md](docs/tools/buildcg.md) |
| `buildcg-to` | [docs/tools/buildcg-to.md](docs/tools/buildcg-to.md) |
| `dump` | [docs/tools/dump.md](docs/tools/dump.md) |
| `cfg-root` | [docs/tools/cfg-root.md](docs/tools/cfg-root.md) |
| `ddg-inter-cfg` | [docs/tools/ddg-inter-cfg.md](docs/tools/ddg-inter-cfg.md) |
| `ddg-slice` | [docs/tools/ddg-slice.md](docs/tools/ddg-slice.md) |
| `symbol-types` | [docs/tools/symbol-types.md](docs/tools/symbol-types.md) |
| `call-target-repetition` | [docs/tools/call-target-repetition.md](docs/tools/call-target-repetition.md) |

#### Python — CFG pipeline

`cfg-root` is a Java CLI subcommand (see above) — the tools below consume its output.

| Tool | Docs |
|---|---|
| `xtrace-slice` | [docs/tools/xtrace-slice.md](docs/tools/xtrace-slice.md) |
| `reaching-conditions` | [docs/tools/reaching-conditions.md](docs/tools/reaching-conditions.md) |
| `xtrace-semantic` | [docs/tools/xtrace-semantic.md](docs/tools/xtrace-semantic.md) |
| `xtrace-source-enrich` | [docs/tools/xtrace-source-enrich.md](docs/tools/xtrace-source-enrich.md) |
| `xtrace-src-flat-paths` | [docs/tools/xtrace-src-flat-paths.md](docs/tools/xtrace-src-flat-paths.md) |
| `xtrace-validate` | [docs/tools/xtrace-validate.md](docs/tools/xtrace-validate.md) |
| `xtrace-semantic-to-dot` | [docs/tools/xtrace-semantic-to-dot.md](docs/tools/xtrace-semantic-to-dot.md) |
| `xtrace-to-dot` | [docs/tools/xtrace-to-dot.md](docs/tools/xtrace-to-dot.md) |
| `src-xcfg` (Java) | [docs/tools/src-xcfg.md](docs/tools/src-xcfg.md) |
| `src-xcfg-to-dot` | [docs/tools/src-xcfg-to-dot.md](docs/tools/src-xcfg-to-dot.md) |
| `src-xcfg-webgl` | [docs/tools/src-xcfg-webgl.md](docs/tools/src-xcfg-webgl.md) |
| `flow-explain` | [docs/tools/flow-explain.md](docs/tools/flow-explain.md) |
| `flow-narrate` | [docs/tools/flow-narrate.md](docs/tools/flow-narrate.md) |

The explainer is three steps: `src-xcfg` builds the graph, `flow-narrate` asks the model (AWS
Bedrock via LiteLLM) for the page's text and caches it in JSONL, and `flow-explain --narration`
assembles the HTML page from the graph, the source and that cache without calling the model. See
[docs/tools/flow-narrate.md](docs/tools/flow-narrate.md#who-does-what).

#### Python — Call tree and DDG

| Tool | Docs |
|---|---|
| `calltree` (forward, backward, bidirectional) | [docs/tools/calltree.md](docs/tools/calltree.md) |
| `calltree-print` | [docs/tools/calltree-print.md](docs/tools/calltree-print.md) |
| `calltree-to-dot` | [docs/tools/calltree-to-dot.md](docs/tools/calltree-to-dot.md) |
| `frames-print` | [docs/tools/frames-print.md](docs/tools/frames-print.md) |
| `ddg-format` | [docs/tools/ddg-format.md](docs/tools/ddg-format.md) |

#### Python — Prolog / inference

| Tool | Docs |
|---|---|
| `ast-emit` | [docs/tools/ast-emit.md](docs/tools/ast-emit.md) |
| `prolog-emit` | [docs/tools/prolog-emit.md](docs/tools/prolog-emit.md) |
| `prolog-runner` | [docs/tools/prolog-runner.md](docs/tools/prolog-runner.md) |

#### Python — J2EE / JSP

| Tool | Docs |
|---|---|
| `bean-registry`, `parse-faces-config`, `parse-spring-beans`, `jspmap`, and more | [docs/tools/jspmap.md](docs/tools/jspmap.md) |

Full pipeline guide: [docs/j2ee-pipeline.md](docs/j2ee-pipeline.md)

#### Infrastructure

| Tool | Docs |
|---|---|
| `logging-agent` (JVM instrumentation agent) | [docs/tools/logging-agent.md](docs/tools/logging-agent.md) |
| `trace-walk` (agent trace to invocation graph) | [docs/tools/trace-walk.md](docs/tools/trace-walk.md) |
| `trace-project` (what each source construct decided) | [docs/tools/trace-project.md](docs/tools/trace-project.md) |
| `trace-fold` (sign invocations, fold loop passes into runs) | [docs/tools/trace-fold.md](docs/tools/trace-fold.md) |
| `trace-narrate` (render the folded trace as pseudocode) | [docs/tools/trace-narrate.md](docs/tools/trace-narrate.md) |
| `trace-md` (raw agent trace as a collapsible outline) | [docs/tools/trace-md.md](docs/tools/trace-md.md) |
| `reindex` (SCIP index; standalone) | [docs/tools/reindex.md](docs/tools/reindex.md) |

## Testing

```bash
bash run-all-tests.sh
```

Or individually:

```bash
cd java && mvn test -q
uv run --project python pytest tests/ -q
bash test-fixtures/run-e2e.sh
```

## Notes

- Java launchers set `-Xss4m -Xmx8g` by default; override with `BYTECODE_JAVA_OPTS` (see
  [Large codebases](#large-codebases))
- The CLI expects compiled bytecode (`.class` files), not source files
- Most JSON-writing commands create parent directories for `--output` automatically
