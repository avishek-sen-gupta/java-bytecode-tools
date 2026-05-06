# prolog-emit — Prolog/Datalog Fact Emitter

Emits a self-contained Prolog/Datalog fact base from interprocedural CFG and dataflow analysis JSON. One `.pl` file per entry point, capturing all code semantics at Layer 0.

## Usage

```bash
python python/prolog_emit.py --cfg trace.json --ddg ddg.json --output facts.pl
```

### Inputs

- `--cfg` — CFG JSON from `xtrace` + `expand-refs` (the `{trace, refIndex}` envelope)
- `--ddg` — DDG JSON from `ddg-inter-cfg` (the `{metadata, calltree, ddg}` envelope)
- `--output` — Path for the emitted `.pl` file

## Architecture

Two-phase pipeline, functional core / imperative shell.

```
CFG JSON ──┐
           ├── extract ──► frozen dataclasses ──► render ──► Prolog text
DDG JSON ──┘
```

| Module | Role |
|---|---|
| `prolog_model.py` | Frozen dataclasses for the intermediate model |
| `prolog_extract.py` | JSON → intermediate model (pure) |
| `prolog_render.py` | Intermediate model → Prolog text (pure) |
| `prolog_emit.py` | CLI entry point (imperative shell) |

## Fact Vocabulary

All facts use short IDs (`m1`, `c1`, `f1`, `e1`, `s1`) from a decomposed identity registry. Every fact is scoped to its entry point (`EP`).

### Identity Registry

```prolog
method_id(m1, '<com.example.OrderService: String processOrder(int)>').
method_class(m1, c1).
method_name(m1, 'processOrder').
method_return_type(m1, 'String').
method_param(m1, 0, 'int').

class_id(c1, 'com.example.OrderService').
class_package(c1, 'com.example').
class_short_name(c1, 'OrderService').

field_id(f1, '<com.example.Order: int amount>').
field_class(f1, c1).
field_name(f1, 'amount').
field_type(f1, 'int').

entry_point(m1).
```

### CFG Facts

```prolog
cfg_block(EP, MId, BlockId).
cfg_edge(EP, MId, FromBlock, ToBlock, EdgeType).
cfg_trap(EP, MId, HandlerBlock, ExceptionType).
cfg_trap_covers(EP, MId, HandlerBlock, CoveredBlock).
calls(EP, CallerMId, CalleeMId, CallSiteLine).
```

### Statement Facts

```prolog
identity_stmt(EP, MId, StmtId, Line, Var, ParamIndex).
assigns_expr(EP, MId, StmtId, Line, LhsVar, ExprId).
invokes(EP, MId, StmtId, Line, TargetMId, ReceiverVar).
assign_invokes(EP, MId, StmtId, Line, LhsVar, TargetMId, ReceiverVar).
returns_expr(EP, MId, StmtId, Line, ExprId).
return_void(EP, MId, StmtId, Line).
```

### Expression Facts

```prolog
expr_var(EP, MId, ExprId, Var).
expr_const_int(EP, MId, ExprId, Value).
expr_const_string(EP, MId, ExprId, Value).
expr_binop(EP, MId, ExprId, Left, Op, Right).
expr_cmp_const(EP, MId, ExprId, LhsVar, Op, Value).
expr_field_read(EP, MId, ExprId, Object, FieldId).
```

### Dataflow Facts

```prolog
data_flows(EP, FromMId, FromStmt, ToMId, ToStmt, Kind).
heap_flow(EP, FromMId, FromStmt, ToMId, ToStmt, FieldId).
```

### Auxiliary Facts

```prolog
stmt_in_block(EP, MId, StmtId, BlockId, StmtIndex).
branch_expr(EP, MId, BlockId, ExprId).
invoke_type(EP, MId, StmtId, InvokeKind).
```

## Example Queries (SWI-Prolog)

```prolog
% Find all methods called from the entry point
?- entry_point(EP), calls(EP, EP, Callee, Line),
   method_name(Callee, Name).

% Trace local dataflow for a variable
?- data_flows(EP, M, From, M, To, local).

% Find all identity bindings (parameter/this)
?- identity_stmt(EP, M, S, _, Var, Index).
```

## Design Spec

Full vocabulary and design rationale: `docs/superpowers/specs/2026-05-06-prolog-emit-design.md`
