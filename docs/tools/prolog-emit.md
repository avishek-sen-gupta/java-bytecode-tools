# prolog-emit — Emit Prolog/Datalog Fact Base

Converts CFG, DDG, and AST analysis into a self-contained Prolog/Datalog fact base queryable with SWI-Prolog. Full fact vocabulary and design rationale: [docs/prolog-emit.md](../prolog-emit.md).

**Invocation:** `uv --directory python run prolog-emit [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--cfg <file>` | yes | Expanded CFG trace JSON from [`xtrace-slice`](xtrace-slice.md) |
| `--ddg <file>` | yes | DDG artifact JSON from [`ddg-inter-cfg`](ddg-inter-cfg.md) |
| `--ast <file>` | yes | AST facts JSON from [`ast-emit`](ast-emit.md) |
| `--output <file>` | yes | Write Prolog facts to this `.pl` file |

All three inputs are required.

## Input

- `xtrace-slice` expanded CFG envelope
- `ddg-inter-cfg` artifact
- `ast-emit` output

## Output

A `.pl` file of Prolog facts using short IDs (`m1`, `c1`, `f1`) from a decomposed identity registry. See [docs/prolog-emit.md](../prolog-emit.md) for the full vocabulary.

## Examples

```bash
uv --directory python run prolog-emit \
  --cfg expanded.json \
  --ddg ddg-artifact.json \
  --ast ast.json \
  --output facts.pl

# Query with SWI-Prolog
swipl -g "consult('facts.pl'), method_id(M, Sig), writeln(M-Sig), fail ; true" -t halt

# Local dataflow edges within a method
swipl -g "consult('facts.pl'), data_flows(EP, M, FS, M, TS, Kind), \
          writeln(FS-TS-Kind), fail ; true" -t halt
```

> There is no `trace_field.pl` helper for structured, named (class/method/field) dataflow
> traces — a prior version of this doc referenced one, but no such file exists anywhere in
> this repository. Query `data_flows/6` and `heap_flow/5` directly (see
> [docs/prolog-emit.md](../prolog-emit.md#fact-vocabulary)) until a replacement helper exists.

## Notes

- Progress is logged to stderr at each stage (file loading, extraction, rendering). Stdout/output file contains only Prolog facts.
- Required by: [`prolog-runner`](prolog-runner.md)
