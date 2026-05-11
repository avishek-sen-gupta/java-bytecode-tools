# prolog-emit — Prolog/Datalog Fact Emitter

Emits a self-contained Prolog/Datalog fact base from interprocedural CFG and dataflow analysis JSON. One `.pl` file per entry point, capturing all code semantics at Layer 0.

## End-to-End Pipeline

The full chain from compiled bytecode to queryable Prolog facts has five stages. All commands assume a compiled classpath and a package prefix.

```
bytecode (.class)
  │
  ├─ buildcg ──────────────────► callgraph.json
  │                                │
  ├─ xtrace ───────────────────► trace.json  (CFG envelope)
  │   └─ ftrace-expand-refs ───► expanded.json
  │                                │
  ├─ fw-calltree ──────────────► calltree.json
  │   └─ ddg-inter-cfg ───────► ddg-artifact.json  (DDG envelope)
  │                                │
  └─ prolog_emit.py ───────────► facts.pl
                                   │
                    swipl + trace_field.pl ──► dataflow traces
```

### Prerequisites

- Java 21+, Maven (for the Java CLI)
- Python 3.13+, `uv` (for the Python tools)
- SWI-Prolog (`swipl`) for querying the emitted facts

```bash
# Build the Java CLI and Python environment
./build.sh
```

### Step 0: Set up variables

```bash
CP=/path/to/compiled/classes
PREFIX=com.example.

# Entry point for the trace
ENTRY_CLASS=com.example.web.OrderController
ENTRY_METHOD=handleGet
```

### Step 1: Build the call graph

```bash
scripts/bytecode.sh --prefix "$PREFIX" "$CP" \
  buildcg --output callgraph.json
```

### Step 2: Forward trace from the entry point

`xtrace` produces a CFG-rich trace envelope. `ftrace-expand-refs` inlines `ref` leaves with full method bodies.

```bash
scripts/bytecode.sh --prefix "$PREFIX" "$CP" \
  xtrace --call-graph callgraph.json \
  --from "$ENTRY_CLASS" --from-method "$ENTRY_METHOD" \
  --cfg-output trace.json \
  --stmt-ast-output trace-stmts.json

uv --directory python run ftrace-expand-refs \
  --input trace.json --output expanded.json
```

### Step 3: Build the DDG artifact

`fw-calltree` extracts a method-level call tree. `ddg-inter-cfg` enriches it with per-method data dependency graphs and CFG edges.

```bash
uv --directory python run fw-calltree \
  --callgraph callgraph.json \
  --class "$ENTRY_CLASS" \
  --method "$ENTRY_METHOD" \
  --pattern "${PREFIX%.}" \
  --output calltree.json

scripts/bytecode.sh --prefix "$PREFIX" "$CP" \
  ddg-inter-cfg --input calltree.json --output ddg-artifact.json
```

Or piped:

```bash
uv --directory python run fw-calltree \
  --callgraph callgraph.json \
  --class "$ENTRY_CLASS" --method "$ENTRY_METHOD" \
  --pattern "${PREFIX%.}" \
  | scripts/bytecode.sh --prefix "$PREFIX" "$CP" ddg-inter-cfg \
  --output ddg-artifact.json
```

### Step 3b: Extract AST JSON

`ast-emit` extracts source-level AST facts from Java source files, using the class names discovered in the CFG/DDG inputs.

```bash
uv --directory python run ast-emit \
  --source-root /path/to/source \
  --calltree expanded.json \
  --output ast.json
```

### Step 4: Emit Prolog facts

```bash
python python/prolog_emit.py \
  --cfg expanded.json \
  --ddg ddg-artifact.json \
  --ast ast.json \
  --output facts.pl
```

Progress is logged to stderr at each pipeline stage (file loading, CFG/DDG/AST extraction, registry merge, rendering). Stdout and the output file contain only Prolog facts.

### Step 5: Query with SWI-Prolog

Ad-hoc queries:

```bash
# List all methods in the fact base
swipl -g "consult('facts.pl'), method_id(M, Sig), writeln(M-Sig), fail ; true" -t halt

# List all entry points
swipl -g "consult('facts.pl'), entry_point(EP), writeln(EP), fail ; true" -t halt

# Find dataflow edges for a method
swipl -g "consult('facts.pl'), data_flows(EP, m1, FS, m1, TS, Kind), \
          writeln(FS-TS-Kind), fail ; true" -t halt
```

Structured dataflow trace using `trace_field.pl`:

```bash
swipl -g "consult('facts.pl')" \
      -g "consult('trace_field.pl')" \
      -g "run('ServiceImpl', 'processOrder', 'orderDao')" \
      -t halt
```

`trace_field.pl` accepts three arguments — class short name, method name, and field name — and traces the complete dataflow chain: field read, assignment, invoke, return, cross-method parameter/return flows, and callee internals.

### Full piped example

```bash
# One-shot: bytecode → Prolog facts
scripts/bytecode.sh --prefix com.example. "$CP" \
  buildcg --output callgraph.json

scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json \
  --from com.example.web.OrderController --from-method handleGet \
  --cfg-output trace.json \
  --stmt-ast-output trace-stmts.json

uv --directory python run ftrace-expand-refs \
  --input trace.json > expanded.json

uv --directory python run fw-calltree \
  --callgraph callgraph.json \
  --class com.example.web.OrderController --method handleGet \
  --pattern 'com\.example' \
  | scripts/bytecode.sh --prefix com.example. "$CP" ddg-inter-cfg \
  > ddg-artifact.json

python python/prolog_emit.py \
  --cfg expanded.json --ddg ddg-artifact.json --ast ast.json --output facts.pl

swipl -g "consult('facts.pl')" \
      -g "consult('trace_field.pl')" \
      -g "run('OrderController', 'handleGet', 'orderDao')" \
      -t halt
```

## Inputs

- `--cfg` — CFG JSON from `xtrace` + `ftrace-expand-refs` (the `{trace, refIndex}` envelope)
- `--ddg` — DDG JSON from `ddg-inter-cfg` (the `{metadata, calltree, ddg}` envelope)
- `--ast` — AST JSON from `ast-emit` (the `{classes}` envelope with tree-sitter nodes and declarations)
- `--output` — Path for the emitted `.pl` file

## Progress Output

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
