# prolog-runner — Run Prolog micro-passes over a fact base

Want to simplify or lift a [`prolog-emit`](prolog-emit.md) fact base? `prolog-runner` runs a
sequence of Prolog passes over it, each a module in `prolog/passes/` exporting `run_pass/0`.
**Only `type-simplify` is implemented today.**

## Quick use

Needs SWI-Prolog (`swipl`) on the `PATH`.

```bash
uv run --project python prolog-runner --input prolog/test-fixtures/type_simplify_input.pl \
  --output transformed.pl --passes type-simplify
swipl -g "consult('transformed.pl'), method_id(M, Sig), writeln(M-Sig), fail ; true" -t halt
```

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | Required. The `.pl` fact base. |
| `--output <file>` | Required. Where to write the transformed facts. |
| `--passes <list>` | Comma-separated passes; their dependencies must be included. Default: every pass in dependency order — which currently fails (see below). |
| `--keep-intermediates` | Keep each pass's intermediate `.pl` file, for debugging. |

## Output

A `.pl` fact base in the same vocabulary, transformed by the passes.

## Known limitations

- **Only `type-simplify` exists.** Omitting `--passes`, or naming any other pass, fails when the
  runner reaches the missing file:

  ```text
  pass 'boxing-eliminate' failed (exit 2): ERROR: -g main: source_sink
  `'/path/to/repo/prolog/passes/pass02_boxing_eliminate.pl'' does not exist
  ```

## Related tools

- [`prolog-emit`](prolog-emit.md) — produces the input.
- Recipe: [query the program with Prolog](../recipes.md#query-the-program-with-prolog).

## Details

### Planned passes

The pipeline's `PASSES` tuple declares eleven passes with their dependencies — the intended design;
only the first has a `.pl` file (`prolog/passes/pass01_type_simplify.pl`).

| Pass | Requires | Implemented |
|---|---|:---:|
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
