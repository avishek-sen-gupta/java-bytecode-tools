# Micro-Pass Infrastructure Design

**Date:** 2026-05-09
**Status:** Draft
**Scope:** Infrastructure for running Prolog micro-passes over the factbase emitted by `prolog-emit`

## Context

The `prolog-emit` tool emits a flat Prolog/Datalog factbase (60+ predicates) from CFG, DDG, and AST analysis. This factbase is low-level — raw JVM types, compiler-generated variables, verbose signatures. We need an incremental transformation pipeline that lifts this factbase toward higher abstractions through a sequence of small, composable passes.

Architecture decision (prior): Prolog does all pattern matching and rewriting. Python is pure orchestration. Each pass is a `.pl` file. Communication is via the filesystem — no Janus, no in-process embedding.

## Architecture

### Execution model

One SWI-Prolog subprocess per pass. Each invocation:

1. Consults the input factbase (read-only on disk)
2. Consults the pass module
3. Calls `run_pass/0` (mutates in-memory database via retract/assertz)
4. Dumps all facts to a new output file
5. Exits

The original input `.pl` is never modified. Each pass produces a fresh output file. Passes chain: output of pass N is input to pass N+1.

```
facts.pl → [pass01] → facts_01.pl → [pass02] → facts_02.pl → ... → transformed.pl
```

### Components

#### 1. Pass contract (`prolog/passes/passNN_name.pl`)

Each pass is a SWI-Prolog module exporting exactly `run_pass/0`:

```prolog
:- module(pass01_type_simplify, [run_pass/0]).

run_pass :-
    forall(
        (type(TId, Kind, Raw), simplify_type(Raw, Simple), Raw \= Simple),
        (retract(type(TId, Kind, Raw)), assertz(type(TId, Kind, Simple)))
    ).

simplify_type("java.lang.String", "String") :- !.
```

Rules:
- Exports exactly `run_pass/0`
- Mutates in-memory database via retract/assertz
- Must be idempotent — running twice produces the same result
- No side effects (no file I/O, no printing except debug)

#### 2. Dump utility (`prolog/lib/dump_facts.pl`)

Shared module that serializes all in-memory facts to a file in referential order.

```prolog
:- module(dump_facts, [dump_to_file/1]).

fact_group(identity, [method_id/2, method_class/2, method_name/2, ...]).
fact_group(cfg,      [cfg_block/3, cfg_edge/4, cfg_stmt/4, ...]).
fact_group(stmt,     [identity_stmt/4, invokes/5, ...]).
fact_group(expr,     [expr_var/3, expr_const_int/3, ...]).
fact_group(dataflow, [data_flows/6, heap_flow_edge/5]).
fact_group(ast,      [ast_node/3, ast_child/4, ...]).

dump_to_file(Path) :-
    open(Path, write, S),
    forall(
        fact_group(_, Preds),
        forall(
            member(Name/Arity, Preds),
            dump_predicate(S, Name, Arity)
        )
    ),
    close(S).

dump_predicate(S, Name, Arity) :-
    functor(Template, Name, Arity),
    forall(
        Template,
        (writeq(S, Template), write(S, '.\n'))
    ).
```

Key properties:
- Emission order mirrors `prolog_render.py`: identity → cfg → stmt → expr → dataflow → ast
- Emits section comment headers (`% === Identity ===`) between groups for readability
- Predicate registry (`fact_group/2`) is the single source of truth for the dump vocabulary
- Must be kept in sync with `prolog_model.py` (cross-reference comments in both files)

#### 3. Driver script (`prolog/lib/driver.pl`)

Per-pass entry point invoked by the Python runner:

```prolog
:- module(driver, [main/0]).
:- use_module(dump_facts).

main :-
    current_prolog_flag(argv, [InputFacts, PassFile, OutputFacts]),
    declare_dynamic,
    consult(InputFacts),
    consult(PassFile),
    run_pass,
    dump_to_file(OutputFacts),
    halt(0).

main :-
    halt(1).

declare_dynamic :-
    forall(
        (fact_group(_, Preds), member(Name/Arity, Preds)),
        dynamic(Name/Arity)
    ).
```

Invocation:

```bash
swipl -g "main" prolog/lib/driver.pl -- input.pl prolog/passes/pass01.pl output.pl
```

Key properties:
- Exit code 0 on success, 1 on failure
- Fresh process per pass — no stale state between passes
- `declare_dynamic` derived from `dump_facts` predicate registry — no duplication
- Debuggable: user can run the same swipl command manually

#### 4. Python runner (`python/prolog_runner.py`)

CLI orchestrator following existing project patterns (argparse, stderr logging).

```bash
uv --directory python run prolog-runner \
  --input facts.pl \
  --output transformed.pl \
  --passes type-simplify,boxing-eliminate \
  --keep-intermediates
```

Behavior:
1. Resolve pass order from a hardcoded registry of `Pass(name, filename, deps)` frozen dataclasses
2. If `--passes` given, filter to subset but preserve dependency order; error if a dependency is missing
3. Create temp directory; name intermediates `pass_00_input.pl`, `pass_01_type_simplify.pl`, etc.
4. For each pass: log to stderr, invoke `swipl` via subprocess, check exit code, abort on failure
5. Copy final intermediate to `--output`
6. Delete temp dir unless `--keep-intermediates`

Pass registry:

```python
PASSES = (
    Pass("type-simplify",           "pass01_type_simplify.pl",           deps=()),
    Pass("boxing-eliminate",         "pass02_boxing_eliminate.pl",         deps=()),
    Pass("string-builder-collapse",  "pass03_string_builder_collapse.pl",  deps=()),
    Pass("null-check-extract",       "pass04_null_check_extract.pl",       deps=()),
    Pass("iterator-canonicalize",    "pass05_iterator_canonicalize.pl",    deps=()),
    Pass("accessor-detect",          "pass06_accessor_detect.pl",          deps=()),
    Pass("accessor-inline",          "pass07_accessor_inline.pl",          deps=("accessor-detect",)),
    Pass("guard-group",              "pass08_guard_group.pl",              deps=("null-check-extract",)),
    Pass("entity-shape-extract",     "pass09_entity_shape_extract.pl",     deps=("type-simplify",)),
    Pass("data-flow-direction",      "pass10_data_flow_direction.pl",      deps=("accessor-inline", "entity-shape-extract")),
    Pass("delegation-detect",        "pass11_delegation_detect.pl",        deps=("type-simplify", "accessor-inline")),
)
```

## Directory layout

```
prolog/
  lib/
    dump_facts.pl
    driver.pl
  passes/
    pass01_type_simplify.pl
    pass02_boxing_eliminate.pl
    pass03_string_builder_collapse.pl
    pass04_null_check_extract.pl
    pass05_iterator_canonicalize.pl
    pass06_accessor_detect.pl
    pass07_accessor_inline.pl
    pass08_guard_group.pl
    pass09_entity_shape_extract.pl
    pass10_data_flow_direction.pl
    pass11_delegation_detect.pl
  test-fixtures/
    roundtrip_input.pl
    type_simplify_input.pl
    boxing_eliminate_input.pl
    ...

python/
  prolog_runner.py

test-fixtures/
  tests/
    test_prolog_roundtrip.sh
    test_pass_type_simplify.sh
    test_pass_boxing_eliminate.sh
    ...
```

## Testing strategy (TDD)

All tests written before implementation. Three levels:

### Level 0 — Infrastructure roundtrip (first thing built)

A bash test that validates the dump/driver roundtrip with a no-op pass:

1. Handcraft a small `.pl` factbase (~20 facts spanning all groups)
2. Create a no-op pass: `run_pass :- true.`
3. Run through `driver.pl`
4. Assert output contains exactly the same set of facts as input (compare sorted `grep -v '^%'` output to strip comments and normalize order)

This test must pass before any real pass is implemented.

### Level 1 — Pass-level tests (bash, per pass)

Each pass gets a handcrafted input `.pl` fixture (~10-20 facts) exercising its specific pattern. Run through `driver.pl`, assert expected transformations in output.

```bash
# Example: test_pass_type_simplify.sh
# Input fixture has: type(t1, class, "java.lang.String").
# Assert output has:  type(t1, class, "String").
# Assert referential integrity: method_return_type(m1, t1) still valid.
```

### Level 2 — Runner tests (pytest)

Test Python orchestration logic with mocked subprocess:
- Pass ordering preserves dependency order
- Missing dependency raises clear error
- Non-zero exit code from swipl aborts with pass name in message
- `--keep-intermediates` preserves temp directory
- `--passes` subset filtering works correctly

### Level 3 — End-to-end integration

Run full pipeline from `prolog-emit` output through all passes. Assert final factbase has expected high-level transformations. Uses OrderService fixture. Added to existing E2E suite.

## Vocabulary sync

`dump_facts.pl` predicate registry must stay in sync with `prolog_model.py`. Since the vocabulary changes rarely (last change: AST predicates added with `ast-emit`), manual sync is acceptable. Both files carry cross-reference comments pointing at each other.

## Passes overview (for reference)

All 11 passes are generic Java structural transforms — no framework or domain knowledge.

| # | Pass | Purpose | Dependencies |
|---|------|---------|-------------|
| 1 | type-simplify | `java.lang.String` → `String` | none |
| 2 | boxing-eliminate | `java.lang.Integer` → `int` | none |
| 3 | string-builder-collapse | StringBuilder append chains → single concat | none |
| 4 | null-check-extract | Identify null-check guard patterns | none |
| 5 | iterator-canonicalize | Iterator/enhanced-for patterns → canonical form | none |
| 6 | accessor-detect | Identify getter/setter methods | none |
| 7 | accessor-inline | Replace accessor calls with field access | 6 |
| 8 | guard-group | Group related null-check guards | 4 |
| 9 | entity-shape-extract | Identify entity/value-object shapes | 1 |
| 10 | data-flow-direction | Classify data flow as inbound/outbound/internal | 7, 9 |
| 11 | delegation-detect | Identify delegation patterns | 1, 7 |

## Out of scope

- Janus/in-process SWI-Prolog embedding (can migrate later if subprocess overhead matters)
- Framework-specific passes (Spring, Hibernate, etc.)
- Pass auto-discovery (hardcoded registry is sufficient for 11 passes)
- Parallel pass execution (sequential is fine; independent passes could parallelize later)
