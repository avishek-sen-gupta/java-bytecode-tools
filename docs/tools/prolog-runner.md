# prolog-runner — Execute Prolog Micro-Pass Pipeline

Executes a sequence of Prolog micro-passes that transform and lift the Prolog fact base produced by [`prolog-emit`](prolog-emit.md). Each pass is a `.pl` module in `prolog/passes/` exporting `run_pass/0`.

**Invocation:** `uv --directory python run prolog-runner [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | yes | Prolog fact base (`.pl`) from [`prolog-emit`](prolog-emit.md) |
| `--output <file>` | yes | Write transformed facts to this `.pl` file |
| `--passes <list>` | no | Comma-separated list of passes to run (validates transitive dependencies). Default: all passes in dependency order. |
| `--keep-intermediates` | no | Retain intermediate `.pl` files after each pass (useful for debugging) |

## Available Passes

Passes and their dependencies:

| Pass | Requires |
|------|----------|
| `type-simplify` | — |
| `boxing-eliminate` | — |
| `string-builder-collapse` | — |
| `null-check-extract` | — |
| `iterator-canonicalize` | — |
| `accessor-detect` | — |
| `accessor-inline` | `accessor-detect` |
| `guard-group` | `null-check-extract` |
| `entity-shape-extract` | `type-simplify` |
| `data-flow-direction` | `accessor-inline`, `entity-shape-extract` |
| `delegation-detect` | `type-simplify`, `accessor-inline` |

## Examples

```bash
# Run all passes
uv --directory python run prolog-runner --input facts.pl --output transformed.pl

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

# Query result
swipl -g "consult('transformed.pl'), method_id(M, Sig), writeln(M-Sig), fail ; true" -t halt
```
