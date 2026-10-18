# Java Bytecode Tools

[![CI](https://github.com/avishek-sen-gupta/java-bytecode-tools/actions/workflows/ci.yml/badge.svg)](https://github.com/avishek-sen-gupta/java-bytecode-tools/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-green)](LICENSE.md)

Call graphs, control-flow graphs, data-flow slices and runtime traces for Java codebases. Two
analysis paths:

- **Bytecode (SootUp)** — from compiled `.class` files. Follows virtual dispatch across methods and
  tracks data through fields. Use it to reason across methods; it needs a compiled classpath.
- **Source (javac / JavaParser)** — from `.java` files. `src-xcfg` gives a CFG whose nodes are
  source statements and whole conditions; `symbol-types` resolves declared types and call-site
  signatures.

<p align="center">
  <img src="docs/forward-trace-example.svg" alt="Forward trace of OrderService.processOrder" width="700">
</p>

## Setup

Requirements: Java 21+, Maven, Python 3.13+, `uv`, `jq`. Graphviz and SWI-Prolog for rendering and
Prolog queries. `python/.python-version` pins the dev environment to 3.13, because `mutmut`'s
`libcst` dependency has no wheels for newer interpreters; `uv` fetches 3.13 if it is missing.

<!-- not-run -->
```bash
./build.sh
```

`build.sh` builds the Java modules and the logging agent, creates `python/.venv`, and compiles the
fixture app into `test-fixtures/classes`. Nothing is installed to `~/.m2`.

## What do you want to do?

| Question | Recipe |
|---|---|
| Who calls X, or what does X reach? | [Call graphs](docs/recipes.md#who-calls-x--what-does-x-reach) |
| What is the control flow from X to Y? | [Control flow](docs/recipes.md#show-me-the-control-flow-from-x-to-y) |
| Where does this value come from? | [Data flow](docs/recipes.md#where-does-this-value-come-from) |
| Under what conditions is line N reached? | [Reaching conditions](docs/recipes.md#under-what-conditions-is-line-n-reached) |
| Which Java code does this JSP/JSF page call? | [J2EE](docs/recipes.md#which-java-code-does-this-jspjsf-page-call) |
| What actually ran at runtime? | [Runtime traces](docs/recipes.md#what-actually-ran-at-runtime) |
| Can I query the program with Prolog? | [Prolog](docs/recipes.md#query-the-program-with-prolog) |
| How do I run this on a large, real codebase? | [Real codebases](docs/recipes.md#running-on-a-real-codebase) |
| Line ranges, symbol types, dispatch diagnostics | [Diagnostics](docs/recipes.md#diagnostics) |
| Every tool, in pipeline order | [Tool index](docs/tool-order.md) |

## Command shape

```text
scripts/bytecode.sh [--prefix <package-prefix>]... <classpath> <subcommand> [options]
uv run --project python <tool> [options]
```

- `--prefix` limits analysis to classes whose name starts with it; repeat it to include more.
- Java subcommands write JSON to stdout, or to `--output <file>`.
- Python tools read stdin when `--input` is omitted and write stdout when `--output` is omitted,
  so they pipe together.
- Run from the repo root with `uv run --project python` — not `--directory`, which changes
  directory and breaks relative paths.
- The classpath is compiled code: directories, jars, or a `.war`.

## First run

Trace `OrderService.processOrder` in the fixture app down to the repository and render it:

```bash
CP=test-fixtures/classes

scripts/bytecode.sh --prefix com.example. "$CP" buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. "$CP" cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService#processOrder --cfg-output forward.json
uv run --project python xtrace-slice --expand-refs \
  --to com.example.app.JdbcOrderRepository --input forward.json \
  | uv run --project python xtrace-semantic \
  | uv run --project python xtrace-semantic-to-dot --output trace.svg
```

## Repo layout

```text
java/
  bytecode-model/       shared data model
  bytecode-analysis/    call graph, DDG, forward tracing, slicer (SootUp)
  bytecode-el/          JSF/JSP EL expression analysis
  bytecode-cli/         picocli CLI entry point
  source-cfg/           source-level interprocedural CFG (src-xcfg)
  per-test-jacoco/      per-test JaCoCo .exec dumps
  catch-recorder/       AspectJ aspect that logs the throw site of caught exceptions
  bytecode-cprover/     optional CBMC/JBMC integration
logging-agent/          ASM bytecode instrumentation agent
python/                 post-processing, visualization, and analysis pipeline
prolog/                 Prolog micro-passes run by prolog-runner
test-fixtures/          fixture application + end-to-end test suite
scripts/                bytecode.sh (Java CLI launcher), src-xcfg.sh
```

## Testing

<!-- not-run -->
```bash
bash run-all-tests.sh
```

It runs, in order:

<!-- not-run -->
```bash
javac --release 21 -g -d test-fixtures/classes test-fixtures/src/com/example/app/*.java
(cd java && mvn test -q)
(cd logging-agent && mvn package -q)   # tests, then the jar the e2e scripts load
(cd python && uv run pytest tests/ j2ee/tests/ j2ee/jspmap/tests/ -q)
bash test-fixtures/run-e2e.sh
```

CBMC/JBMC integration: [docs/cprover-setup.md](docs/cprover-setup.md).

Contributors also install both hook types (the commit-message guard is a separate type):

<!-- not-run -->
```bash
pre-commit install
pre-commit install --hook-type commit-msg
```

The terminology guard reads `~/.config/git/terminology.toml`. Regenerate it after editing
`~/.config/git/blocklist.txt` (lines starting with `!` are allow patterns):

<!-- not-run -->
```bash
precommit-scripts/blocklist-to-toml > ~/.config/git/terminology.toml
```

