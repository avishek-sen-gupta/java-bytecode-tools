# prolog-runner — Execute Prolog Micro-Pass Pipeline

Executes a sequence of Prolog micro-passes that transform and lift the Prolog fact base produced by [`prolog-emit`](prolog-emit.md). Each pass is a `.pl` module in `prolog/passes/` exporting `run_pass/0`.

**Invocation:** `uv --directory python run prolog-runner [options]`

## Status: only `type-simplify` is implemented today

Of the eleven passes listed in [Available Passes](#available-passes) below, only `type-simplify`
(`prolog/passes/pass01_type_simplify.pl`) exists on disk. The other ten are declared in the
pipeline's `PASSES` tuple with accurate dependency metadata — this is the intended design/roadmap
for the pipeline, kept here as a reference — but none of them has a `.pl` implementation yet.

Concretely, today:

- `--passes type-simplify` works and is the only pass you can run.
- Omitting `--passes` (which is documented below as "run all passes in dependency order") or
  naming any pass other than `type-simplify` will fail as soon as the pipeline tries to consult
  the missing pass file, e.g.:
  ```
  pass 'boxing-eliminate' failed (exit 2): ERROR: -g main: source_sink
  `'/path/to/repo/prolog/passes/pass02_boxing_eliminate.pl'' does not exist
  ```

## Prerequisites

`swipl` (SWI-Prolog) must be installed and on `PATH` — `prolog-runner` shells out to `swipl` to
execute each pass.

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | yes | Prolog fact base (`.pl`) from [`prolog-emit`](prolog-emit.md) |
| `--output <file>` | yes | Write transformed facts to this `.pl` file |
| `--passes <list>` | no | Comma-separated list of passes to run (validates transitive dependencies). Default: all passes in dependency order — **currently fails**, see above; pass `--passes type-simplify` explicitly. |
| `--keep-intermediates` | no | Retain intermediate `.pl` files after each pass (useful for debugging) |

## Available Passes

Passes and their dependencies (design/roadmap reference — see the status note above for what's
actually implemented):

| Pass | Requires | Implemented |
|------|----------|:---:|
| `type-simplify` | — | yes |
| `boxing-eliminate` | — | no |
| `string-builder-collapse` | — | no |
| `null-check-extract` | — | no |
| `iterator-canonicalize` | — | no |
| `accessor-detect` | — | no |
| `accessor-inline` | `accessor-detect` | no |
| `guard-group` | `null-check-extract` | no |
| `entity-shape-extract` | `type-simplify` | no |
| `data-flow-direction` | `accessor-inline`, `entity-shape-extract` | no |
| `delegation-detect` | `type-simplify`, `accessor-inline` | no |

## Examples

```bash
# Run the only implemented pass
uv --directory python run prolog-runner \
  --input prolog/test-fixtures/type_simplify_input.pl \
  --output transformed.pl \
  --passes type-simplify

# Keep intermediates for debugging
uv --directory python run prolog-runner \
  --input prolog/test-fixtures/type_simplify_input.pl \
  --output transformed.pl \
  --passes type-simplify \
  --keep-intermediates

# Query result
swipl -g "consult('transformed.pl'), method_id(M, Sig), writeln(M-Sig), fail ; true" -t halt
```
