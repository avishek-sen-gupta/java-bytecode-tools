# Java Bytecode Tools

[![CI](https://github.com/avishek-sen-gupta/java-bytecode-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/avishek-sen-gupta/java-bytecode-tools/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE.md)

Interprocedural call tracing, control-flow graph construction, and source-level symbol resolution for Java codebases.

There are two parallel CFG paths, each suited to different questions:

**SootUp — bytecode analysis** (`buildcg` → `cfg-index` → `cfg-root` → `xtrace-slice` → …)

Operates on compiled `.class` files. Resolves polymorphic dispatch, crosses method boundaries, and produces interprocedural CFGs, call graphs, and data dependency graphs. Use this when you need to reason across methods, follow virtual dispatch, or trace data flow through the heap. Requires a compiled classpath.

**JavaParser / tree-sitter — source analysis** (`java-src-cfg` → `cfg-ui`)

Builds intraprocedural CFGs from `.java` source text using tree-sitter. Type resolution (via `symbol-types`) and call-site link resolution (via `cfg-ui --call-graph`) can use JARs and the `buildcg` call graph respectively, but the CFG structure itself is derived from source. Use this for interactive browsing — `cfg-ui` renders each method's CFG in a browser with clickable call-site links.

**Forward trace of `OrderService.processOrder`:**

<p align="center">
  <img src="docs/forward-trace-example.svg" alt="Forward trace visualization" width="700">
</p>

## Setup

```bash
./build.sh
```

Requirements: Java 21+, Maven, Python 3.13+, `uv`, `jq`

`build.sh` compiles the Java project and creates the Python virtual environment in `python/.venv`.

```bash
pre-commit install   # optional: run Black, google-java-format, Talisman, Pyright on commit
```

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
scripts/bytecode.sh [--prefix <package-prefix>] <classpath> <subcommand> [options]
```

- `--prefix` limits analysis to classes whose name starts with the given prefix
- Java commands write JSON to stdout; use `--output <file>` to write a file
- Python tools: `uv --directory python run <tool>`; read stdin when `--input` is omitted, write stdout when `--output` is omitted

## Quick Start

```bash
mkdir -p test-fixtures/classes
javac --release 21 -g -d test-fixtures/classes test-fixtures/src/com/example/app/*.java
CP=test-fixtures/classes

# Build call graph
scripts/bytecode.sh --prefix com.example. "$CP" buildcg --output callgraph.json

# Build whole-program CFG index, root at entry point, slice and render
scripts/bytecode.sh --prefix com.example. "$CP" \
  cfg-index --call-graph callgraph.json --cfg-output cfg-index.json
uv --directory python run cfg-root \
  --input cfg-index.json \
  --from com.example.app.OrderService --from-method processOrder \
  --output forward.json
uv --directory python run xtrace-slice --expand-refs \
  --to com.example.app.JdbcOrderRepository \
  --input forward.json \
  | uv --directory python run ftrace-semantic \
  | uv --directory python run ftrace-semantic-to-dot --output trace.svg
```

## Documentation

**[docs/tool-order.md](docs/tool-order.md)** — full pipeline diagram showing how all tools connect, with a complete tool index.

### Individual tool docs

#### Java CLI

| Tool | Docs |
|---|---|
| `buildcg` | [docs/tools/buildcg.md](docs/tools/buildcg.md) |
| `dump` | [docs/tools/dump.md](docs/tools/dump.md) |
| `cfg-index` | [docs/tools/cfg-index.md](docs/tools/cfg-index.md) |
| `reaching-conditions` | [docs/tools/reaching-conditions.md](docs/tools/reaching-conditions.md) |
| `ddg-inter-cfg` | [docs/tools/ddg-inter-cfg.md](docs/tools/ddg-inter-cfg.md) |
| `ddg-slice` | [docs/tools/ddg-slice.md](docs/tools/ddg-slice.md) |
| `build-index` | [docs/tools/build-index.md](docs/tools/build-index.md) |
| `symbol-types` | [docs/tools/symbol-types.md](docs/tools/symbol-types.md) |

#### Python — CFG pipeline

| Tool | Docs |
|---|---|
| `cfg-root` | [docs/tools/cfg-root.md](docs/tools/cfg-root.md) |
| `xtrace-slice` | [docs/tools/xtrace-slice.md](docs/tools/xtrace-slice.md) |
| `ftrace-semantic` | [docs/tools/ftrace-semantic.md](docs/tools/ftrace-semantic.md) |
| `ftrace-source-enrich` | [docs/tools/ftrace-source-enrich.md](docs/tools/ftrace-source-enrich.md) |
| `ftrace-src-flat-paths` | [docs/tools/ftrace-src-flat-paths.md](docs/tools/ftrace-src-flat-paths.md) |
| `ftrace-validate` | [docs/tools/ftrace-validate.md](docs/tools/ftrace-validate.md) |
| `ftrace-semantic-to-dot` | [docs/tools/ftrace-semantic-to-dot.md](docs/tools/ftrace-semantic-to-dot.md) |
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

#### Python — DuckDB index

| Tool | Docs |
|---|---|
| `build-index-db`, `db-fw-calltree`, and more | [docs/tools/build-index-db.md](docs/tools/build-index-db.md) |

Full schema and query API: [docs/db-index.md](docs/db-index.md)

#### Utilities

| Tool | Docs |
|---|---|
| `jacoco-coverage` | [docs/tools/jacoco-coverage.md](docs/tools/jacoco-coverage.md) |

#### Infrastructure

| Tool | Docs |
|---|---|
| `cfg-ui` (interactive CFG web UI) | [docs/tools/cfg-ui.md](docs/tools/cfg-ui.md) |
| `logging-agent` (JVM instrumentation agent) | [docs/tools/logging-agent.md](docs/tools/logging-agent.md) |
| `trace-agent` (JVM line-trace agent) | [docs/tools/trace-agent.md](docs/tools/trace-agent.md) |

## Testing

```bash
bash run-all-tests.sh
```

Or individually:

```bash
cd java && mvn test -q
uv --directory python run pytest tests/ -q
bash test-fixtures/run-e2e.sh
```

## Notes

- Java launchers set `-Xss4m -Xmx8g`
- The CLI expects compiled bytecode (`.class` files), not source files
- Most JSON-writing commands create parent directories for `--output` automatically
