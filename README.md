# Java Bytecode Tools

[![CI](https://github.com/avishek-sen-gupta/java-bytecode-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/avishek-sen-gupta/java-bytecode-tools/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE.md)

Interprocedural call tracing, control-flow graph construction, and source-level symbol resolution for Java codebases.

There are two parallel CFG paths, each suited to different questions:

**SootUp — bytecode analysis** (`buildcg` → `cfg-root` → `xtrace-slice` → …)

Operates on compiled `.class` files. Resolves polymorphic dispatch, crosses method boundaries, and produces interprocedural CFGs, call graphs, and data dependency graphs. Use this when you need to reason across methods, follow virtual dispatch, or trace data flow through the heap. Requires a compiled classpath.

**JavaParser / tree-sitter — source analysis** (`java-src-cfg`, `symbol-types`)

`java-src-cfg` builds intraprocedural CFGs directly from `.java` source text using tree-sitter. `symbol-types` resolves declared types, scopes, use sites, and call-site signatures using JavaParser + JavaSymbolSolver, optionally enriched with JARs. The CFG structure is source-derived; the call graph from `buildcg` can be layered on for dispatch resolution.

**Source CFG sample (`java-src-cfg`):**

<p align="center">
  <img src="docs/src-cfg-sample.png" alt="Source CFG sample" width="700">
</p>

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
pre-commit install   # optional: run Black, google-java-format, Talisman, Pyright on commit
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
  --from com.example.app.OrderService --from-method processOrder \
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

### Rooted mode (single entry point)

`buildcg` was always seeded from every non-abstract project method (whole-program CHA). It can
also be seeded from a single root:

```bash
scripts/bytecode.sh --prefix com.example. "$CP" buildcg \
  --from com.example.app.OrderService --from-method processOrder \
  --output rooted-callgraph.json
```

CHA's cost tracks the size of the *reachable set*, not the number of seeds, so restricting the
seed to one root is dramatically cheaper — measured on the jdtcore corpus, rooted at
`Main.configure`: 19.4s whole-program vs. 1.93s rooted (~10x), with the reachable call graph
itself shrinking from 10,798 callers / 15,165 methods to 35 callers / 52 methods. The forward call
tree from that root is identical to what whole-program `buildcg` would produce, restricted to
what the root reaches. The classpath is still fully loaded in both modes (~0.5s) — CHA resolves a
virtual call by enumerating subtypes of the *declared* receiver type, so the type hierarchy must
be complete regardless of how many entry points are seeded; only the seeding is cheaper.

Use rooted mode when you have one entry point of interest in a large codebase. Stay with
whole-program mode when you need many roots (its cost amortizes across all of them) or any
backward query (rooted graphs cannot answer "who calls X").

A rooted `callgraph.json` carries `"seededFrom": ["<sig>"]`; this key is absent for whole-program
output, so every pre-existing call graph stays valid. Because a rooted graph has the same schema
as a whole-program one but answers fewer questions, downstream tools (`cfg-root`, `calltree`,
`jspmap`, `cfg-ui`) refuse queries a rooted graph cannot answer soundly, rather than silently
returning a truncated result. See [docs/tools/buildcg.md](docs/tools/buildcg.md#seededfrom--and-what-a-rooted-graph-cannot-do)
for the full rule and which tool refuses what.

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
- See [docs/tools/buildcg.md](docs/tools/buildcg.md#notes) for more detail.

## Documentation

**[docs/tool-order.md](docs/tool-order.md)** — full pipeline diagram showing how all tools connect, with a complete tool index.

### Individual tool docs

#### Java CLI

| Tool | Docs |
|---|---|
| `buildcg` | [docs/tools/buildcg.md](docs/tools/buildcg.md) |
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
| `java-src-cfg` | [docs/tools/java-src-cfg.md](docs/tools/java-src-cfg.md) |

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
| `parse-faces-config`, `parse-spring-beans`, `jspmap`, and more | [docs/tools/jspmap.md](docs/tools/jspmap.md) |

Full pipeline guide: [docs/j2ee-pipeline.md](docs/j2ee-pipeline.md)

#### Infrastructure

| Tool | Docs |
|---|---|
| `cfg-ui` (interactive CFG web UI) | [docs/tools/cfg-ui.md](docs/tools/cfg-ui.md) |
| `logging-agent` (JVM instrumentation agent) | [docs/tools/logging-agent.md](docs/tools/logging-agent.md) |
| `trace-walk` (agent trace to invocation tree) | [docs/tools/trace-walk.md](docs/tools/trace-walk.md) |
| `trace-project` (project a walk onto source CFG blocks) | [docs/tools/trace-project.md](docs/tools/trace-project.md) |
| `trace-fold` (sign invocations, fold loop passes into runs) | [docs/tools/trace-fold.md](docs/tools/trace-fold.md) |
| `trace-narrate` (render the folded trace as pseudocode) | [docs/tools/trace-narrate.md](docs/tools/trace-narrate.md) |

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
