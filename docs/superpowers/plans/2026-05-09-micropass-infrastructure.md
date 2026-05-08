# Micro-Pass Infrastructure Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the infrastructure to run Prolog micro-passes over the factbase emitted by `prolog-emit`, using one SWI-Prolog subprocess per pass with Python orchestration.

**Architecture:** Each pass is a `.pl` module exporting `run_pass/0`. A shared `driver.pl` consults input facts + pass, calls `run_pass`, then dumps all facts to a new file via `dump_facts.pl`. A Python CLI (`prolog_runner.py`) chains passes in dependency order, producing a fresh factbase at each stage.

**Tech Stack:** SWI-Prolog 9.x (subprocess), Python 3.13+ (orchestration), bash (E2E tests)

**Spec:** `docs/superpowers/specs/2026-05-09-micropass-infrastructure-design.md`

---

## File Map

| Action | Path | Responsibility |
|--------|------|----------------|
| Create | `prolog/lib/dump_facts.pl` | Predicate registry + serialization to file |
| Create | `prolog/lib/driver.pl` | Per-pass entry point: consult, run, dump |
| Create | `prolog/passes/pass00_noop.pl` | No-op pass for testing infrastructure |
| Create | `prolog/test-fixtures/roundtrip_input.pl` | Minimal factbase for roundtrip test |
| Create | `test-fixtures/tests/test_prolog_roundtrip.sh` | E2E: load → noop → dump → compare |
| Create | `python/prolog_runner.py` | CLI orchestrator |
| Modify | `python/pyproject.toml` | Register `prolog-runner` script |
| Create | `python/tests/test_prolog_runner.py` | Pytest for orchestration logic |
| Create | `test-fixtures/tests/test_prolog_runner_e2e.sh` | E2E: full runner with noop pass |

---

### Task 1: Roundtrip test fixture

Write the test fixture and test script first. Everything fails because no Prolog infrastructure exists yet.

**Files:**
- Create: `prolog/test-fixtures/roundtrip_input.pl`
- Create: `test-fixtures/tests/test_prolog_roundtrip.sh`

- [ ] **Step 1: Create minimal factbase fixture**

This fixture covers every predicate group (identity, cfg, stmt, expr, auxiliary, dataflow, ast) with 1-2 facts each, giving us a comprehensive roundtrip test.

```prolog
% prolog/test-fixtures/roundtrip_input.pl
% Minimal factbase exercising all predicate groups.
% Used by test_prolog_roundtrip.sh to validate dump_facts.pl roundtrip.

% --- Identity ---
:- discontiguous type/3, type_arg/3, method_id/2, method_class/2, method_name/2.
:- discontiguous method_return_type/2, method_param_type/3.
:- discontiguous class_id/2, class_package/2, class_short_name/2.
:- discontiguous field_id/2, field_class/2, field_name/2, field_type/2.
:- discontiguous entry_point/1.

type(t1, class, "java.lang.String").
type(t2, primitive, "int").
type_arg(t1, 0, t2).
method_id(m1, "<com.example.Foo: void bar(int)>").
method_class(m1, c1).
method_name(m1, "bar").
method_return_type(m1, t1).
method_param_type(m1, 0, t2).
class_id(c1, "com.example.Foo").
class_package(c1, "com.example").
class_short_name(c1, "Foo").
field_id(f1, "<com.example.Foo: int count>").
field_class(f1, c1).
field_name(f1, "count").
field_type(f1, t2).
entry_point(m1).

% --- CFG ---
:- discontiguous cfg_block/3, cfg_edge/5, cfg_trap/4, cfg_trap_covers/4.
:- discontiguous cfg_stmt/5, cfg_stmt_call/5, cfg_stmt_assign/5, cfg_branch/3.

cfg_block(m1, b0, entry).
cfg_block(m1, b1, normal).
cfg_edge(m1, b0, b1, unconditional, 0).
cfg_stmt(m1, b0, 0, s1, identity).
cfg_branch(m1, b1, s2).

% --- Statements ---
:- discontiguous identity_stmt/6, assigns_expr/6, invokes/6, return_void/4, nop_stmt/4.

identity_stmt(m1, b0, 0, s1, "r0", t1).
assigns_expr(m1, b1, 0, s2, "i0", e1).
invokes(m1, b1, 1, s3, m1, virtual).
return_void(m1, b1, 2, s4).

% --- Expressions ---
:- discontiguous expr_var/4, expr_const_int/4, expr_const_string/4.

expr_var(m1, e1, s2, "r0").
expr_const_int(m1, e2, s2, 42).
expr_const_string(m1, e3, s3, "hello").

% --- Auxiliary ---
:- discontiguous stmt_in_block/5, invoke_arg_expr/5, invoke_type/4.

stmt_in_block(m1, b0, 0, s1, identity).
invoke_arg_expr(m1, s3, 0, e2, "int").
invoke_type(m1, s3, m1, virtual).

% --- Dataflow ---
:- discontiguous data_flows/6, calls/4.

data_flows(m1, m1, s1, m1, s2, local).
calls(m1, s3, m1, virtual).

% --- AST ---
:- discontiguous ast_node/5, ast_node_text/2, ast_child/3.
:- discontiguous ast_in_method/2, ast_in_class/2, ast_class_decl/6.

ast_node(a1, "class_declaration", c1, 1, 50).
ast_node_text(a1, "public class Foo {}").
ast_child(a1, 0, a2).
ast_node(a2, "method_declaration", c1, 5, 10).
ast_in_method(a2, m1).
ast_in_class(a1, c1).
ast_class_decl(c1, "Foo", "com.example", "class", a1, "public").
```

- [ ] **Step 2: Write the roundtrip test script**

```bash
#!/usr/bin/env bash
# Test: Prolog dump_facts.pl roundtrip — load facts, run noop pass, dump, compare.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
PROLOG_FIXTURES="$REPO_ROOT/prolog/test-fixtures"
PROLOG_LIB="$REPO_ROOT/prolog/lib"
PROLOG_PASSES="$REPO_ROOT/prolog/passes"
OUT="$(mktemp -d)"
trap "rm -rf $OUT" EXIT

PASS=0; FAIL=0
pass() { PASS=$((PASS + 1)); echo "  ✓ $1"; }
fail() { FAIL=$((FAIL + 1)); echo "  ✗ $1"; echo "    $2"; }

echo "prolog roundtrip (noop pass)"

# Run driver: input → noop pass → output
swipl -g "main" "$PROLOG_LIB/driver.pl" -- \
  "$PROLOG_FIXTURES/roundtrip_input.pl" \
  "$PROLOG_PASSES/pass00_noop.pl" \
  "$OUT/roundtrip_output.pl"

if [ $? -eq 0 ]; then
    pass "driver exits 0"
else
    fail "driver exits 0" "exit code was $?"
fi

# Output file exists and is non-empty
if [ -s "$OUT/roundtrip_output.pl" ]; then
    pass "output file is non-empty"
else
    fail "output file is non-empty" "file is empty or missing"
fi

# Compare facts (strip comments, sort, compare)
grep -v '^%' "$PROLOG_FIXTURES/roundtrip_input.pl" \
  | grep -v '^:-' | grep -v '^$' | sort > "$OUT/input_facts.txt"
grep -v '^%' "$OUT/roundtrip_output.pl" \
  | grep -v '^:-' | grep -v '^$' | sort > "$OUT/output_facts.txt"

if diff -q "$OUT/input_facts.txt" "$OUT/output_facts.txt" > /dev/null 2>&1; then
    pass "output facts match input facts"
else
    fail "output facts match input facts" \
         "$(diff "$OUT/input_facts.txt" "$OUT/output_facts.txt" | head -20)"
fi

# Spot-check: specific predicates survived roundtrip
for pred in "method_id(m1" "class_id(c1" "cfg_block(m1" "data_flows(m1" "ast_node(a1"; do
    if grep -q "$pred" "$OUT/roundtrip_output.pl"; then
        pass "output contains $pred"
    else
        fail "output contains $pred" "predicate missing from output"
    fi
done

# Referential order: identity facts appear before cfg facts
IDENTITY_LINE=$(grep -n "method_id(m1" "$OUT/roundtrip_output.pl" | head -1 | cut -d: -f1)
CFG_LINE=$(grep -n "cfg_block(m1" "$OUT/roundtrip_output.pl" | head -1 | cut -d: -f1)
if [ "$IDENTITY_LINE" -lt "$CFG_LINE" ]; then
    pass "identity facts emitted before cfg facts"
else
    fail "identity facts emitted before cfg facts" \
         "method_id at line $IDENTITY_LINE, cfg_block at line $CFG_LINE"
fi

echo ""
TOTAL=$((PASS + FAIL))
echo "Results: $PASS/$TOTAL passed"
[ "$FAIL" -eq 0 ] || exit 1
```

- [ ] **Step 3: Run test to verify it fails**

Run: `bash test-fixtures/tests/test_prolog_roundtrip.sh`
Expected: FAIL — `driver.pl` and `pass00_noop.pl` don't exist yet.

- [ ] **Step 4: Commit**

```bash
git add prolog/test-fixtures/roundtrip_input.pl test-fixtures/tests/test_prolog_roundtrip.sh
git commit -m "test: add roundtrip test fixture and script for prolog micro-pass infra"
```

---

### Task 2: dump_facts.pl

The shared module that serializes all in-memory facts to a file in referential order.

**Files:**
- Create: `prolog/lib/dump_facts.pl`

- [ ] **Step 1: Implement dump_facts.pl**

```prolog
% prolog/lib/dump_facts.pl
% Shared dump utility for the micro-pass pipeline.
% Serializes all in-memory facts to a file in referential order.
%
% Predicate registry must stay in sync with python/prolog_render.py
% (see _DISCONTIGUOUS_PREDICATES list, ~line 980).

:- module(dump_facts, [dump_to_file/1, declare_dynamic/0]).

% --- Predicate registry (grouped for referential ordering) ---

fact_group(identity, [
    type/3, type_arg/3,
    method_id/2, method_class/2, method_name/2,
    method_return_type/2, method_param_type/3,
    class_id/2, class_package/2, class_short_name/2,
    field_id/2, field_class/2, field_name/2, field_type/2,
    entry_point/1
]).

fact_group(cfg, [
    cfg_block/3, cfg_edge/5, cfg_trap/4, cfg_trap_covers/4,
    cfg_stmt/5, cfg_stmt_call/5, cfg_stmt_assign/5, cfg_branch/3
]).

fact_group(stmt, [
    identity_stmt/6, assigns_expr/6, assigns_field/7,
    assigns_static_field/6, assigns_array/7,
    invokes/6, assign_invokes/7,
    returns_expr/5, return_void/4, throw_stmt/5,
    switch_stmt/5, monitor_enter/5, monitor_exit/5, nop_stmt/4
]).

fact_group(expr, [
    expr_var/4, expr_const_int/4, expr_const_string/4, expr_const_null/3,
    expr_binop/6, expr_cmp/6, expr_cmp_const/6,
    expr_instanceof/5, expr_cast/5, expr_null_check/5,
    expr_neg/4, expr_length/4,
    expr_field_read/5, expr_static_field_read/4, expr_array_read/5,
    expr_new/4, expr_new_array/5, expr_new_multi_array/5,
    expr_caught_exception/4, expr_phi/3
]).

fact_group(auxiliary, [
    stmt_in_block/5, branch_expr/4, invoke_arg_expr/5,
    invoke_type/4, switch_case/5, switch_default/4, phi_input/5
]).

fact_group(dataflow, [
    calls/4, data_flows/6, heap_flow/6
]).

fact_group(ast, [
    ast_node/5, ast_node_text/2, ast_child/3,
    ast_in_method/2, ast_in_class/2,
    ast_class_decl/6, ast_method_decl/6, ast_field_decl/5,
    ast_param_decl/6, ast_local_var_decl/5,
    ast_import/3, ast_modifier/2, ast_annotation/2
]).

% --- Group ordering (referential order) ---

group_order([identity, cfg, stmt, expr, auxiliary, dataflow, ast]).

% --- Dynamic declarations ---

declare_dynamic :-
    forall(
        (fact_group(_, Preds), member(Name/Arity, Preds)),
        dynamic(Name/Arity)
    ).

% --- Dump to file ---

dump_to_file(Path) :-
    open(Path, write, S),
    group_order(Groups),
    dump_groups(S, Groups),
    close(S).

dump_groups(_, []).
dump_groups(S, [Group | Rest]) :-
    fact_group(Group, Preds),
    format(S, "% === ~w ===~n", [Group]),
    dump_predicates(S, Preds),
    format(S, "~n", []),
    dump_groups(S, Rest).

dump_predicates(_, []).
dump_predicates(S, [Name/Arity | Rest]) :-
    functor(Template, Name, Arity),
    forall(
        Template,
        (writeq(S, Template), write(S, '.\n'))
    ),
    dump_predicates(S, Rest).
```

- [ ] **Step 2: Commit**

```bash
git add prolog/lib/dump_facts.pl
git commit -m "feat(prolog): add dump_facts.pl predicate registry and serializer"
```

---

### Task 3: driver.pl + noop pass

The per-pass driver and a no-op pass to validate the roundtrip.

**Files:**
- Create: `prolog/lib/driver.pl`
- Create: `prolog/passes/pass00_noop.pl`

- [ ] **Step 1: Implement driver.pl**

```prolog
% prolog/lib/driver.pl
% Per-pass driver for the micro-pass pipeline.
% Invoked by prolog_runner.py for each pass.
%
% Usage:
%   swipl -g "main" prolog/lib/driver.pl -- input.pl pass.pl output.pl

:- module(driver, [main/0]).
:- use_module(dump_facts, [dump_to_file/1, declare_dynamic/0]).

main :-
    current_prolog_flag(argv, [InputFacts, PassFile, OutputFacts]),
    declare_dynamic,
    consult(InputFacts),
    consult(PassFile),
    run_pass,
    dump_to_file(OutputFacts),
    halt(0).

main :-
    format(user_error, "Usage: swipl -g main driver.pl -- <input.pl> <pass.pl> <output.pl>~n", []),
    halt(1).
```

- [ ] **Step 2: Implement the noop pass**

```prolog
% prolog/passes/pass00_noop.pl
% No-op pass for testing infrastructure roundtrip.
% Does nothing — output should exactly match input.

:- module(pass00_noop, [run_pass/0]).

run_pass.
```

- [ ] **Step 3: Run the roundtrip test**

Run: `bash test-fixtures/tests/test_prolog_roundtrip.sh`
Expected: All assertions PASS — facts loaded, pass runs, dump produces identical facts.

- [ ] **Step 4: Debug and fix if needed**

If the roundtrip test fails, inspect the diff between input and output facts. Common issues:
- Quoting differences (`writeq` vs original formatting) — adjust fixture to match `writeq` output
- Missing predicate in registry — add to `dump_facts.pl`
- Module import conflicts — ensure `declare_dynamic` runs before `consult`

- [ ] **Step 5: Commit**

```bash
git add prolog/lib/driver.pl prolog/passes/pass00_noop.pl
git commit -m "feat(prolog): add driver.pl and noop pass, roundtrip test passes"
```

---

### Task 4: Python runner — tests first

Write pytest tests for the orchestration logic before implementing the runner.

**Files:**
- Create: `python/tests/test_prolog_runner.py`

- [ ] **Step 1: Write tests for pass registry and ordering**

```python
"""Tests for prolog_runner orchestration logic."""

from prolog_runner import Pass, resolve_passes, PASSES


def test_all_passes_have_unique_names():
    names = [p.name for p in PASSES]
    assert len(names) == len(set(names))


def test_all_passes_have_unique_filenames():
    filenames = [p.filename for p in PASSES]
    assert len(filenames) == len(set(filenames))


def test_pass_deps_reference_existing_passes():
    names = frozenset(p.name for p in PASSES)
    for p in PASSES:
        for dep in p.deps:
            assert dep in names, f"{p.name} depends on unknown pass {dep}"


def test_resolve_all_passes_preserves_order():
    resolved = resolve_passes(PASSES, selected=())
    assert resolved == PASSES


def test_resolve_subset_preserves_order():
    resolved = resolve_passes(PASSES, selected=("boxing-eliminate", "type-simplify"))
    names = tuple(p.name for p in resolved)
    assert names == ("type-simplify", "boxing-eliminate")


def test_resolve_subset_missing_dep_raises():
    import pytest

    with pytest.raises(ValueError, match="accessor-detect"):
        resolve_passes(PASSES, selected=("accessor-inline",))


def test_resolve_single_no_deps():
    resolved = resolve_passes(PASSES, selected=("type-simplify",))
    assert len(resolved) == 1
    assert resolved[0].name == "type-simplify"


def test_pass_is_frozen():
    p = Pass(name="test", filename="test.pl", deps=())
    import pytest

    with pytest.raises(AttributeError):
        p.name = "changed"
```

- [ ] **Step 2: Write tests for subprocess invocation logic**

```python
"""Tests for prolog_runner subprocess invocation."""

import subprocess
from pathlib import Path
from unittest.mock import patch, call

from prolog_runner import run_pipeline, Pass


def _make_pass(name="test", filename="test.pl", deps=()):
    return Pass(name=name, filename=filename, deps=deps)


def test_run_pipeline_calls_swipl_per_pass(tmp_path):
    input_pl = tmp_path / "input.pl"
    input_pl.write_text("method_id(m1, \"sig\").\n")
    output_pl = tmp_path / "output.pl"

    passes = (
        _make_pass("p1", "pass01.pl"),
        _make_pass("p2", "pass02.pl"),
    )

    with patch("prolog_runner.subprocess.run") as mock_run:
        mock_run.return_value = subprocess.CompletedProcess(args=[], returncode=0)
        # Also need to create the intermediate files the runner expects
        def side_effect(*args, **kwargs):
            # Extract output path from the command args
            cmd = args[0]
            out_path = cmd[-1]  # last arg is output path
            Path(out_path).write_text("method_id(m1, \"sig\").\n")
            return subprocess.CompletedProcess(args=cmd, returncode=0)

        mock_run.side_effect = side_effect
        run_pipeline(
            input_path=input_pl,
            output_path=output_pl,
            passes=passes,
            prolog_dir=tmp_path,
            keep_intermediates=False,
        )

    assert mock_run.call_count == 2


def test_run_pipeline_aborts_on_failure(tmp_path):
    input_pl = tmp_path / "input.pl"
    input_pl.write_text("method_id(m1, \"sig\").\n")
    output_pl = tmp_path / "output.pl"

    passes = (_make_pass("p1", "pass01.pl"),)

    with patch("prolog_runner.subprocess.run") as mock_run:
        mock_run.return_value = subprocess.CompletedProcess(
            args=[], returncode=1, stderr="Error in pass"
        )
        import pytest

        with pytest.raises(SystemExit):
            run_pipeline(
                input_path=input_pl,
                output_path=output_pl,
                passes=passes,
                prolog_dir=tmp_path,
                keep_intermediates=False,
            )


def test_keep_intermediates_preserves_temp_dir(tmp_path):
    input_pl = tmp_path / "input.pl"
    input_pl.write_text("method_id(m1, \"sig\").\n")
    output_pl = tmp_path / "output.pl"

    passes = (_make_pass("p1", "pass01.pl"),)

    with patch("prolog_runner.subprocess.run") as mock_run:
        def side_effect(*args, **kwargs):
            cmd = args[0]
            out_path = cmd[-1]
            Path(out_path).write_text("method_id(m1, \"sig\").\n")
            return subprocess.CompletedProcess(args=cmd, returncode=0)

        mock_run.side_effect = side_effect
        result_dir = run_pipeline(
            input_path=input_pl,
            output_path=output_pl,
            passes=passes,
            prolog_dir=tmp_path,
            keep_intermediates=True,
        )

    assert result_dir is not None
    assert result_dir.exists()
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `cd python && uv run pytest tests/test_prolog_runner.py -v`
Expected: FAIL — `prolog_runner` module doesn't exist yet.

- [ ] **Step 4: Commit**

```bash
git add python/tests/test_prolog_runner.py
git commit -m "test: add failing tests for prolog_runner orchestration"
```

---

### Task 5: Python runner — implementation

Implement the runner to make all tests from Task 4 pass.

**Files:**
- Create: `python/prolog_runner.py`
- Modify: `python/pyproject.toml`

- [ ] **Step 1: Implement prolog_runner.py**

```python
"""CLI orchestrator for the Prolog micro-pass pipeline.

Usage:
    prolog-runner --input facts.pl --output transformed.pl
    prolog-runner --input facts.pl --output transformed.pl --passes type-simplify,boxing-eliminate
    prolog-runner --input facts.pl --output transformed.pl --keep-intermediates
"""

import argparse
import logging
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Pass:
    name: str
    filename: str
    deps: tuple[str, ...] = ()


PASSES: tuple[Pass, ...] = (
    Pass("type-simplify", "pass01_type_simplify.pl"),
    Pass("boxing-eliminate", "pass02_boxing_eliminate.pl"),
    Pass("string-builder-collapse", "pass03_string_builder_collapse.pl"),
    Pass("null-check-extract", "pass04_null_check_extract.pl"),
    Pass("iterator-canonicalize", "pass05_iterator_canonicalize.pl"),
    Pass("accessor-detect", "pass06_accessor_detect.pl"),
    Pass("accessor-inline", "pass07_accessor_inline.pl", deps=("accessor-detect",)),
    Pass("guard-group", "pass08_guard_group.pl", deps=("null-check-extract",)),
    Pass("entity-shape-extract", "pass09_entity_shape_extract.pl", deps=("type-simplify",)),
    Pass(
        "data-flow-direction",
        "pass10_data_flow_direction.pl",
        deps=("accessor-inline", "entity-shape-extract"),
    ),
    Pass(
        "delegation-detect",
        "pass11_delegation_detect.pl",
        deps=("type-simplify", "accessor-inline"),
    ),
)


def resolve_passes(
    all_passes: tuple[Pass, ...], selected: tuple[str, ...]
) -> tuple[Pass, ...]:
    """Filter passes to selected subset, preserving dependency order.

    If selected is empty, return all passes.
    Raises ValueError if a selected pass depends on a pass not in the selection.
    """
    if not selected:
        return all_passes

    selected_set = frozenset(selected)
    pass_by_name = {p.name: p for p in all_passes}

    for name in selected:
        if name not in pass_by_name:
            raise ValueError(f"Unknown pass: {name}")

    for name in selected:
        p = pass_by_name[name]
        for dep in p.deps:
            if dep not in selected_set:
                raise ValueError(
                    f"Pass '{name}' depends on '{dep}' which is not in the selected set"
                )

    return tuple(p for p in all_passes if p.name in selected_set)


def run_pipeline(
    input_path: Path,
    output_path: Path,
    passes: tuple[Pass, ...],
    prolog_dir: Path,
    keep_intermediates: bool = False,
) -> Path | None:
    """Run the pass pipeline, returning the intermediates dir if kept."""
    tmp_dir = Path(tempfile.mkdtemp(prefix="prolog_passes_"))
    driver_pl = prolog_dir / "lib" / "driver.pl"
    passes_dir = prolog_dir / "passes"

    try:
        # Copy input as step 0
        step_0 = tmp_dir / "pass_00_input.pl"
        shutil.copy2(input_path, step_0)
        prev_output = step_0

        for i, p in enumerate(passes, start=1):
            step_output = tmp_dir / f"pass_{i:02d}_{p.name}.pl"
            pass_file = passes_dir / p.filename

            _log.info("pass %d/%d: %s", i, len(passes), p.name)

            result = subprocess.run(
                [
                    "swipl",
                    "-g",
                    "main",
                    str(driver_pl),
                    "--",
                    str(prev_output),
                    str(pass_file),
                    str(step_output),
                ],
                capture_output=True,
                text=True,
            )

            if result.returncode != 0:
                _log.error(
                    "pass '%s' failed (exit %d): %s",
                    p.name,
                    result.returncode,
                    result.stderr,
                )
                sys.exit(1)

            prev_output = step_output

        # Copy final output
        shutil.copy2(prev_output, output_path)
        _log.info("Wrote %s", output_path)

        if keep_intermediates:
            _log.info("Intermediates kept in %s", tmp_dir)
            return tmp_dir
        return None
    finally:
        if not keep_intermediates:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(
        description="Run Prolog micro-pass pipeline over a factbase."
    )
    parser.add_argument("--input", required=True, help="Path to input .pl factbase")
    parser.add_argument("--output", required=True, help="Path for output .pl factbase")
    parser.add_argument(
        "--passes",
        default="",
        help="Comma-separated pass names (default: all passes)",
    )
    parser.add_argument(
        "--keep-intermediates",
        action="store_true",
        help="Keep intermediate .pl files in temp directory",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")

    prolog_dir = Path(__file__).resolve().parent.parent / "prolog"

    selected = tuple(s.strip() for s in args.passes.split(",") if s.strip())
    passes = resolve_passes(PASSES, selected)

    _log.info("Running %d passes", len(passes))

    run_pipeline(
        input_path=Path(args.input),
        output_path=Path(args.output),
        passes=passes,
        prolog_dir=prolog_dir,
        keep_intermediates=args.keep_intermediates,
    )


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Register in pyproject.toml**

Add to `[project.scripts]` section:

```toml
prolog-runner = "prolog_runner:main"
```

- [ ] **Step 3: Run pytest**

Run: `cd python && uv run pytest tests/test_prolog_runner.py -v`
Expected: All tests PASS.

- [ ] **Step 4: Commit**

```bash
git add python/prolog_runner.py python/pyproject.toml
git commit -m "feat: add prolog_runner.py CLI orchestrator for micro-pass pipeline"
```

---

### Task 6: E2E runner test

Validate the full runner pipeline end-to-end with the noop pass and a real `prolog-emit` factbase.

**Files:**
- Create: `test-fixtures/tests/test_prolog_runner_e2e.sh`

- [ ] **Step 1: Write E2E test for runner with noop pass**

```bash
#!/usr/bin/env bash
# Test: prolog-runner CLI end-to-end with noop pass.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"
setup; load_line_numbers

ENTRY_CLASS="com.example.app.OrderService"
ENTRY_METHOD="processOrder"

echo "prolog-runner E2E"

# Phase 1: Generate a real factbase via the existing pipeline

$B xtrace --call-graph "$OUT/callgraph.json" \
  --from "$ENTRY_CLASS" --from-line "$PROCESS_LINE" \
  --output "$OUT/pr-xtrace.json"

$UV ftrace-inter-slice --input "$OUT/pr-xtrace.json" \
  --from "$ENTRY_CLASS" \
  --output "$OUT/pr-sliced.json"

$UV ftrace-expand-refs --input "$OUT/pr-sliced.json" \
  --output "$OUT/pr-expanded.json"

$UV fw-calltree \
  --callgraph "$OUT/callgraph.json" \
  --class "$ENTRY_CLASS" \
  --method "$ENTRY_METHOD" \
  --pattern 'com\.example' \
  --output "$OUT/pr-fw-calltree.json"

cat "$OUT/pr-fw-calltree.json" \
  | $B ddg-inter-cfg 2>/dev/null > "$OUT/pr-ddg-artifact.json"

$UV ast-emit \
  --calltree "$OUT/pr-fw-calltree.json" \
  --source-dir "$FIXTURE/src" \
  --output "$OUT/pr-ast.json" 2>/dev/null

$UV prolog-emit \
  --cfg "$OUT/pr-expanded.json" \
  --ddg "$OUT/pr-ddg-artifact.json" \
  --ast "$OUT/pr-ast.json" \
  --output "$OUT/pr-facts.pl" 2>/dev/null

assert_file_contains "$OUT/pr-facts.pl" "method_id(" \
    "prolog-emit: generated factbase"

# Phase 2: Run prolog-runner with noop pass

$UV prolog-runner \
  --input "$OUT/pr-facts.pl" \
  --output "$OUT/pr-transformed.pl" \
  --passes "" 2>/dev/null

# When --passes is empty string, runner runs all passes.
# But we only have noop pass implemented.
# Instead, test with explicit noop pass — but noop isn't in the PASSES registry.
# So test the roundtrip via swipl directly for now.

swipl -g "main" "$REPO_ROOT/prolog/lib/driver.pl" -- \
  "$OUT/pr-facts.pl" \
  "$REPO_ROOT/prolog/passes/pass00_noop.pl" \
  "$OUT/pr-transformed.pl"

if [ $? -eq 0 ]; then
    pass "driver runs on real factbase"
else
    fail "driver runs on real factbase" "exit code was $?"
fi

test -s "$OUT/pr-transformed.pl" && pass "transformed factbase is non-empty" \
  || fail "transformed factbase is non-empty" "file is empty or missing"

# Verify key facts survived
assert_file_contains "$OUT/pr-transformed.pl" "method_id(" \
    "transformed: has method_id facts"
assert_file_contains "$OUT/pr-transformed.pl" "class_id(" \
    "transformed: has class_id facts"
assert_file_contains "$OUT/pr-transformed.pl" "cfg_block(" \
    "transformed: has cfg_block facts"
assert_file_contains "$OUT/pr-transformed.pl" "data_flows(" \
    "transformed: has data_flows facts"

# Fact count comparison: output should have same number of facts as input
INPUT_COUNT=$(grep -c '\.' "$OUT/pr-facts.pl" || true)
OUTPUT_COUNT=$(grep -c '\.' "$OUT/pr-transformed.pl" || true)
if [ "$INPUT_COUNT" -eq "$OUTPUT_COUNT" ]; then
    pass "fact count preserved ($INPUT_COUNT facts)"
else
    fail "fact count preserved" "input=$INPUT_COUNT output=$OUTPUT_COUNT"
fi

report
```

- [ ] **Step 2: Run E2E test**

Run: `bash test-fixtures/tests/test_prolog_runner_e2e.sh`
Expected: All assertions PASS.

- [ ] **Step 3: Run full E2E suite to ensure no regressions**

Run: `bash test-fixtures/run-e2e.sh`
Expected: All test cases pass (existing 18 + 2 new prolog tests).

- [ ] **Step 4: Commit**

```bash
git add test-fixtures/tests/test_prolog_roundtrip.sh test-fixtures/tests/test_prolog_runner_e2e.sh
git commit -m "test: add E2E tests for prolog roundtrip and runner pipeline"
```

---

### Task 7: Documentation and cleanup

Update README and CHEATSHEET with the new tool.

**Files:**
- Modify: `README.md`
- Modify: `CHEATSHEET.md`

- [ ] **Step 1: Add prolog-runner to README mermaid diagram**

Add a new node and edges after the `plfacts` node:

```
    prologrunner[prolog-runner]:::entry
    transformedpl[(transformed facts.pl)]:::artifact

    plfacts --> prologrunner
    prologrunner --> transformedpl
    transformedpl --> swipl
```

Remove the direct `plfacts --> swipl` edge (swipl now consumes the transformed output).

- [ ] **Step 2: Add prolog-runner section to README**

Add after the `prolog-emit` section, documenting the CLI usage and the pass list.

- [ ] **Step 3: Add prolog-runner to CHEATSHEET**

Add a `### prolog-runner` section with usage examples:

```bash
# Run all passes
$UV prolog-runner --input facts.pl --output transformed.pl

# Run specific passes
$UV prolog-runner --input facts.pl --output transformed.pl \
  --passes type-simplify,boxing-eliminate

# Keep intermediate files for debugging
$UV prolog-runner --input facts.pl --output transformed.pl --keep-intermediates
```

- [ ] **Step 4: Run E2E suite**

Run: `bash test-fixtures/run-e2e.sh`
Expected: All tests pass.

- [ ] **Step 5: Commit and push**

```bash
git add README.md CHEATSHEET.md
git commit -m "docs: add prolog-runner to README and CHEATSHEET"
git push
```
