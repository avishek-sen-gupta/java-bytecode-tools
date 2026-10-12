# prolog-emit — Turn CFG, data flow and AST into Prolog facts

Want to query a program with Prolog or Datalog? `prolog-emit` combines an expanded CFG, a data
dependency graph and AST facts for one entry point into a self-contained `.pl` fact base you can
load into SWI-Prolog.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. test-fixtures/classes cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderController#handleGet --cfg-output forward.json
uv run --project python xtrace-slice --expand-refs --input forward.json --output expanded.json
uv run --project python calltree --callgraph callgraph.json \
  --from com.example.app.OrderController#handleGet --pattern 'com\.example' --output calltree.json
scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-inter-cfg \
  --input calltree.json --output ddg-artifact.json
uv run --project python ast-emit --source-dir test-fixtures/src --calltree calltree.json --output ast.json
uv run --project python prolog-emit --cfg expanded.json --ddg ddg-artifact.json --ast ast.json \
  --output facts.pl

swipl -g "consult('facts.pl'), method_id(M, Sig), writeln(M-Sig), fail ; true" -t halt
swipl -g "consult('facts.pl'), data_flows(EP, M, FS, M, TS, Kind), writeln(FS-TS-Kind), fail ; true" -t halt
```

## Options

| Option | Meaning |
|---|---|
| `--cfg <file>` | Required. An [`xtrace-slice`](xtrace-slice.md) envelope with refs expanded (as in Quick use). |
| `--ddg <file>` | Required. The artifact from [`ddg-inter-cfg`](ddg-inter-cfg.md). |
| `--ast <file>` | Required. The output of [`ast-emit`](ast-emit.md). |
| `--output <file>` | Required. Where to write the `.pl` fact base. |

## Output

A `.pl` file of facts keyed by short ids (`m1` method, `c1` class, `f1` field, `e1`, `s1`) from an
identity registry, every fact scoped to its entry point `EP`. The families most queries start from:

- `method_id/2`, `class_id/2`, `field_id/2`, `entry_point/1` — what the ids mean.
- `calls/4`, `cfg_edge/5` — control flow; `data_flows/6`, `heap_flow/5` — data flow.

Every fact is listed under [Fact vocabulary](#fact-vocabulary). Progress goes to stderr; the file
holds only facts.

## Known limitations

- **One entry point per fact base.**
- **No named dataflow-trace helper.** There is no `trace_field.pl`; query `data_flows/6` and
  `heap_flow/5` directly.

## Related tools

- [`xtrace-slice`](xtrace-slice.md), [`ddg-inter-cfg`](ddg-inter-cfg.md),
  [`ast-emit`](ast-emit.md) — produce the inputs.
- [`prolog-runner`](prolog-runner.md) — run transformation passes over the facts.
- Recipe: [query the program with Prolog](../recipes.md#query-the-program-with-prolog).

## Details

### Pipeline

```
bytecode (.class)
  │
  ├─ buildcg ──────────────────► callgraph.json
  │     │
  │     ├─ cfg-root ───────────► forward.json  ({trace, refIndex} envelope)
  │     │     └─ xtrace-slice --expand-refs ─► expanded.json
  │     │                                        │
  │     └─ calltree (forward) ─► calltree.json ────────┤
  │           ├─ ddg-inter-cfg ─► ddg-artifact.json ────┤
  │           └─ ast-emit ──────► ast.json ─────────────┤
  │                                                      │
  └──────────────────────────────────────────► prolog-emit ──► facts.pl
                                                              │
                                                swipl ad-hoc queries
```

### Fact vocabulary

All facts use short IDs (`m1`, `c1`, `f1`, `e1`, `s1`) from a decomposed identity registry. Every fact is scoped to its entry point (`EP`).

#### Identity Registry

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

#### CFG Facts

```prolog
cfg_block(EP, MId, BlockId).
cfg_edge(EP, MId, FromBlock, ToBlock, EdgeType).
cfg_trap(EP, MId, HandlerBlock, ExceptionType).
cfg_trap_covers(EP, MId, HandlerBlock, CoveredBlock).
calls(EP, CallerMId, CalleeMId, CallSiteLine).
```

#### Statement Facts

```prolog
identity_stmt(EP, MId, StmtId, Line, Var, ParamIndex).
assigns_expr(EP, MId, StmtId, Line, LhsVar, ExprId).
invokes(EP, MId, StmtId, Line, TargetMId, ReceiverVar).
assign_invokes(EP, MId, StmtId, Line, LhsVar, TargetMId, ReceiverVar).
returns_expr(EP, MId, StmtId, Line, ExprId).
return_void(EP, MId, StmtId, Line).
```

#### Expression Facts

```prolog
expr_var(EP, MId, ExprId, Var).
expr_const_int(EP, MId, ExprId, Value).
expr_const_string(EP, MId, ExprId, Value).
expr_binop(EP, MId, ExprId, Left, Op, Right).
expr_cmp_const(EP, MId, ExprId, LhsVar, Op, Value).
expr_field_read(EP, MId, ExprId, Object, FieldId).
```

#### Dataflow Facts

```prolog
data_flows(EP, FromMId, FromStmt, ToMId, ToStmt, Kind).
heap_flow(EP, FromMId, FromStmt, ToMId, ToStmt, FieldId).
```

#### Auxiliary Facts

```prolog
stmt_in_block(EP, MId, StmtId, BlockId, StmtIndex).
branch_expr(EP, MId, BlockId, ExprId).
invoke_type(EP, MId, StmtId, InvokeKind).
```

### Example queries

```prolog
% Find all methods called from the entry point
?- entry_point(EP), calls(EP, EP, Callee, Line),
   method_name(Callee, Name).

% Trace local dataflow for a variable
?- data_flows(EP, M, From, M, To, local).

% Find all identity bindings (parameter/this)
?- identity_stmt(EP, M, S, _, Var, Index).
```

### Progress output

`prolog-emit` logs progress to **stderr** at each pipeline stage, preserving Unix stdout/pipe semantics. Example output:

```
Loading input files...
Loaded CFG (284710 bytes), DDG (159332 bytes), AST (41208 bytes)
Extracting facts...
  CFG root: <com.example.web.OrderController: void handleGet()>
  CFG extracted: 42 blocks, 58 edges, 3 traps, 127 stmts, 12 calls
  DDG root: <com.example.web.OrderController: void handleGet()>
  DDG extracted: 89 stmts, 214 exprs, 156 dataflow edges, 8 heap edges
  Merged registry: 15 methods, 9 classes, 6 fields, 23 types
  AST extracted: 9 classes, 1847 nodes, 42 methods, 18 fields, 31 imports
Extraction complete: 15 methods, 9 classes, 6 fields, 23 types in registry
Rendering Prolog facts...
  Rendered registry: 127 lines
  Rendered CFG: 230 lines
  Rendered DDG statements: 89 lines
  Rendered DDG expressions: 214 lines
  Rendered auxiliaries: 156 lines
  Rendered calls: 12 lines
  Rendered dataflow/heap edges: 164 lines
  Rendered AST facts: 1952 lines
  Total: 2945 lines
Wrote 2945 lines to facts.pl
```

### Architecture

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

Design rationale: `docs/superpowers/specs/2026-05-06-prolog-emit-design.md`.
