# Prolog Fact Emitter — Layer 0 Design Spec

## Context

We have interprocedural CFG (from `bytecode.sh` / `xtrace` + `expand-refs`) and dataflow analysis (from `ddg-inter-cfg`) available as JSON per entry point. We want to emit a **self-contained Prolog/Datalog fact base** from these two JSONs — a complete representation of the code's structure, control flow, and dataflow at Layer 0, requiring no reference back to the source JSONs.

**Why Prolog?** The goal is incremental deterministic abstraction. Layer 0 captures raw code semantics as flat facts. Higher layers (1, 2) will define Prolog rules that recognize structural patterns (validation, persistence, guards) and ultimately reconstruct business-level use cases. The LLM is only involved after deterministic abstraction is exhausted.

**Design choice:** Datalog-compatible facts (flat terms, no function symbols, no lists) emitted for maximum portability, queried via SWI-Prolog for full expressiveness.

## Architecture

Two-phase pipeline, functional core / imperative shell.

### Phase 1: Extract (JSON → Intermediate Model)

Parse CFG JSON + DDG JSON into frozen dataclasses. Build an ID registry assigning short IDs (`m1`, `f1`, `c1`, `e1`, `s1`) to methods, fields, classes, expressions, and statements.

### Phase 2: Render (Intermediate Model → Prolog Text)

Walk the intermediate model, emit Prolog facts as strings. One `.pl` file per entry point.

### Module Layout

```
python/
  prolog_emit.py          # CLI entry point (imperative shell)
  prolog_extract.py       # JSON → intermediate model (pure)
  prolog_model.py         # frozen dataclasses for the intermediate model
  prolog_render.py        # intermediate model → Prolog text (pure)
```

### CLI Interface

```bash
python prolog_emit.py --cfg trace.json --ddg ddg.json --output facts.pl
```

## Identity Registry

All entities get short IDs. Lookup tables decompose full signatures into queryable facts.

### Methods

```prolog
method_id(m1, '<com.example.OrderService: java.lang.String processOrder(int)>').
method_class(m1, c1).
method_name(m1, 'processOrder').
method_return_type(m1, 'java.lang.String').
method_param(m1, 0, 'int').
method_param(m1, 1, 'java.lang.String').
```

### Classes

```prolog
class_id(c1, 'com.example.OrderService').
class_package(c1, 'com.example').
class_short_name(c1, 'OrderService').
```

### Fields

```prolog
field_id(f1, '<com.example.Order: int amount>').
field_class(f1, c1).
field_name(f1, 'amount').
field_type(f1, 'int').
```

### Entry Points

```prolog
entry_point(m1).
```

## Layer 0 Fact Vocabulary

All facts use short IDs from the registry. `EP` scopes every fact to its entry point root.

### CFG Facts (from CFG JSON)

```prolog
cfg_block(EP, MId, BlockId).
cfg_edge(EP, MId, FromBlock, ToBlock, EdgeType).
  % EdgeType: unconditional, true, false
cfg_trap(EP, MId, HandlerBlock, ExceptionType).
cfg_trap_covers(EP, MId, HandlerBlock, CoveredBlock).
```

### Call Structure

```prolog
calls(EP, CallerMId, CalleeMId, CallSiteLine).
```

### Statements

```prolog
stmt_in_block(EP, MId, StmtId, BlockId, StmtIndex).

% Parameter/this/exception bindings
identity_stmt(EP, MId, StmtId, Line, Var, ParamIndex).

% Assignments (local var = expression)
assigns_expr(EP, MId, StmtId, Line, LhsVar, ExprId).

% Assignments to fields
assigns_field(EP, MId, StmtId, Line, Object, FieldId, ExprId).
assigns_static_field(EP, MId, StmtId, Line, FieldId, ExprId).

% Assignments to arrays
assigns_array(EP, MId, StmtId, Line, ArrayVar, IndexVar, ExprId).

% Invocations (no return value)
invokes(EP, MId, StmtId, Line, TargetMId, ReceiverVar).
  % ReceiverVar = no_receiver for static calls

% Invocations (with return value)
assign_invokes(EP, MId, StmtId, Line, LhsVar, TargetMId, ReceiverVar).

% Dynamic invoke (lambdas, method references)
invoke_dynamic(EP, MId, StmtId, Line, BootstrapMethod, FunctionalInterface).

% Invocation arguments
invoke_arg_expr(EP, MId, StmtId, ArgIndex, ExprId).

% Invocation type
invoke_type(EP, MId, StmtId, InvokeKind).
  % InvokeKind: virtual, interface, special, static, dynamic

% Returns
returns_expr(EP, MId, StmtId, Line, ExprId).
return_void(EP, MId, StmtId, Line).

% Throw
throw_stmt(EP, MId, StmtId, Line, Var).

% Synchronization
monitor_enter(EP, MId, StmtId, Line, Var).
monitor_exit(EP, MId, StmtId, Line, Var).

% Switch
switch_stmt(EP, MId, StmtId, Line, KeyVar).
switch_case(EP, MId, StmtId, CaseValue, TargetBlock).
switch_default(EP, MId, StmtId, TargetBlock).

% No-ops (rare)
nop_stmt(EP, MId, StmtId, Line).
```

### Expressions

Expressions are their own fact layer, referenced by `ExprId` from statements and other expressions.

```prolog
% Comparisons
expr_cmp(EP, MId, ExprId, LhsVar, Op, RhsVar).
expr_cmp_const(EP, MId, ExprId, LhsVar, Op, Value).
  % Op: eq, neq, lt, le, gt, ge, cmp, cmpg, cmpl

% Type operations
expr_instanceof(EP, MId, ExprId, Var, Type).
expr_cast(EP, MId, ExprId, Var, TargetType).

% Null checks
expr_null_check(EP, MId, ExprId, Var, Op).
  % Op: eq, neq

% Binary operations
expr_binop(EP, MId, ExprId, Left, Op, Right).
  % Op: add, sub, mul, div, rem, shl, shr, ushr, and, or, xor

% Unary operations
expr_neg(EP, MId, ExprId, Var).
expr_length(EP, MId, ExprId, ArrayVar).

% Field/array reads
expr_field_read(EP, MId, ExprId, Object, FieldId).
expr_static_field_read(EP, MId, ExprId, FieldId).
expr_array_read(EP, MId, ExprId, ArrayVar, IndexVar).

% Object/array creation
expr_new(EP, MId, ExprId, Type).
expr_new_array(EP, MId, ExprId, Type, SizeVar).
expr_new_multi_array(EP, MId, ExprId, Type, NumDimensions).

% Variables and constants
expr_var(EP, MId, ExprId, Var).
expr_const_int(EP, MId, ExprId, Value).
expr_const_long(EP, MId, ExprId, Value).
expr_const_float(EP, MId, ExprId, Value).
expr_const_double(EP, MId, ExprId, Value).
expr_const_string(EP, MId, ExprId, Value).
expr_const_null(EP, MId, ExprId).
expr_const_bool(EP, MId, ExprId, Value).
expr_const_class(EP, MId, ExprId, Type).
expr_const_enum(EP, MId, ExprId, Type, Name).

% Caught exception
expr_caught_exception(EP, MId, ExprId, Type).

% SSA phi nodes (Datalog-compatible decomposition)
expr_phi(EP, MId, ExprId).
phi_input(EP, MId, ExprId, Index, Var).
```

### Branches

```prolog
branch_expr(EP, MId, BlockId, ExprId).
```

### Dataflow (from DDG JSON)

```prolog
data_flows(EP, FromMId, FromStmt, ToMId, ToStmt, Kind).
  % Kind: local, param, return, heap
heap_flow(EP, FromMId, FromStmt, ToMId, ToStmt, FieldId).
```

## ID Generation Scheme

- Methods: `m1`, `m2`, `m3`, ...
- Classes: `c1`, `c2`, `c3`, ...
- Fields: `f1`, `f2`, `f3`, ...
- Expressions: `e1`, `e2`, `e3`, ... (per entry point)
- Statements: `s1`, `s2`, `s3`, ... (per entry point, reuses DDG stmtIds where available)

IDs are scoped to a single `.pl` file (one entry point). No cross-file ID collisions.

## Testing Strategy

### prolog_model.py
- Immutability tests on all frozen dataclasses (`test_does_not_mutate_input`).

### prolog_extract.py
- Unit tests with small hand-crafted JSON fixtures.
- Separate tests for CFG extraction and DDG extraction.
- Assert on intermediate model structures (not Prolog text).
- Test ID registry: unique IDs, correct decomposition of signatures.
- Test every statement kind and expression type has a corresponding extraction path.

### prolog_render.py
- Unit tests with hand-built intermediate models.
- Assert on emitted Prolog text strings.
- Test each fact type renders with correct arity and quoting.
- Test atoms with special characters are properly quoted.

### Integration
- End-to-end test with real CFG + DDG JSON fixtures from test-fixtures.
- Emit `.pl` file, load into SWI-Prolog, run queries, assert results.
- Verify round-trip: every node/edge/statement in the input JSONs has corresponding facts in the output.

## Future Layers (out of scope, noted for context)

- **Layer 1 — Structural patterns:** Prolog rules over Layer 0 facts that recognize idioms (validation, persistence, guards, transformations).
- **Layer 2 — Domain semantics:** Business vocabulary, use case reconstruction, tech-stack erasure. LLM enters here, only after deterministic abstraction is exhausted.
