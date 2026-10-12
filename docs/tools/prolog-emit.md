# prolog-emit — Emit Prolog/Datalog Fact Base

Converts CFG, DDG, and AST analysis into a self-contained Prolog/Datalog fact base queryable with SWI-Prolog. Full fact vocabulary and design rationale: [Details](#details).

**Invocation:** `uv run --project python prolog-emit [options]`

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

A `.pl` file of Prolog facts using short IDs (`m1`, `c1`, `f1`) from a decomposed identity registry. See [Fact Vocabulary](#fact-vocabulary) for the full vocabulary.

## Examples

```bash
uv run --project python prolog-emit \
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
> [Fact Vocabulary](#fact-vocabulary)) until a replacement helper exists.

## Notes

- Progress is logged to stderr at each stage (file loading, extraction, rendering). Stdout/output file contains only Prolog facts.
- Required by: [`prolog-runner`](prolog-runner.md)

## Details


Emits a self-contained Prolog/Datalog fact base from interprocedural CFG and dataflow analysis JSON. One `.pl` file per entry point, capturing all code semantics at Layer 0.

### End-to-End Pipeline

> **This section was rewritten after a documentation audit found it stale**: it previously
> referenced commands that do not exist in this codebase (`xtrace`, `ftrace-expand-refs`,
> `fw-calltree`, a bare `python python/prolog_emit.py` invocation, and a nonexistent
> `trace_field.pl`). The walkthrough below uses the actual current tool names and flags, and every
> step has been run live against `test-fixtures/`. The flag-by-flag reference is [Options](#options)
> above.

The full chain from compiled bytecode to queryable Prolog facts has six stages. All commands
assume a compiled classpath and a package prefix.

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

#### Prerequisites

- Java 21+, Maven (for the Java CLI)
- Python 3.13+, `uv` (for the Python tools)
- SWI-Prolog (`swipl`) for querying the emitted facts

```bash
# Build the Java CLI and Python environment
./build.sh
```

#### Step 0: Set up variables

Pick an output directory for every artifact in the walkthrough:

```bash
CP=/path/to/compiled/classes
PREFIX=com.example.
OUT=/path/to/output/dir
mkdir -p "$OUT"

# Entry point for the trace
ENTRY_CLASS=com.example.app.OrderService
ENTRY_METHOD=processOrder
```

#### Step 1: Build the call graph

```bash
scripts/bytecode.sh --prefix "$PREFIX" "$CP" \
  buildcg --output "$OUT/callgraph.json"
```

#### Step 2: Root a CFG at the entry point

`cfg-root` discovers every method reachable from `--from`, builds a full `MethodCFG` for each,
and produces the `{trace, refIndex}` envelope that downstream tools expect directly — there is no
separate whole-program indexing step. `xtrace-slice --expand-refs` inlines the `ref: true` leaves
in that envelope with their full method bodies.

```bash
scripts/bytecode.sh --prefix "$PREFIX" "$CP" \
  cfg-root --call-graph "$OUT/callgraph.json" \
  --from "$ENTRY_CLASS#$ENTRY_METHOD" \
  --cfg-output "$OUT/forward.json"

uv run --project python xtrace-slice --expand-refs \
  --input "$OUT/forward.json" --output "$OUT/expanded.json"
```

`expanded.json` is the `--cfg` input to `prolog-emit`.

#### Step 3: Build the DDG artifact

`calltree` (forward mode) extracts a method-level call tree from the entry point. `ddg-inter-cfg`
enriches it with per-method data dependency graphs and CFG edges.

```bash
uv run --project python calltree \
  --callgraph "$OUT/callgraph.json" \
  --from "$ENTRY_CLASS#$ENTRY_METHOD" \
  --pattern "${PREFIX%.}" \
  --output "$OUT/calltree.json"

scripts/bytecode.sh --prefix "$PREFIX" "$CP" \
  ddg-inter-cfg --input "$OUT/calltree.json" --output "$OUT/ddg-artifact.json"
```

Or piped:

```bash
uv run --project python calltree \
  --callgraph "$OUT/callgraph.json" \
  --from "$ENTRY_CLASS#$ENTRY_METHOD" \
  --pattern "${PREFIX%.}" \
  | scripts/bytecode.sh --prefix "$PREFIX" "$CP" ddg-inter-cfg \
  --output "$OUT/ddg-artifact.json"
```

#### Step 3b: Extract AST JSON

`ast-emit` extracts source-level AST facts from Java source files, for the methods named in a
`calltree` flat graph — it takes the `calltree.json` from Step 3, **not** the CFG envelope from
Step 2.

```bash
uv run --project python ast-emit \
  --calltree "$OUT/calltree.json" \
  --source-dir /path/to/source \
  --output "$OUT/ast.json"
```

#### Step 4: Emit Prolog facts

```bash
uv run --project python prolog-emit \
  --cfg "$OUT/expanded.json" \
  --ddg "$OUT/ddg-artifact.json" \
  --ast "$OUT/ast.json" \
  --output "$OUT/facts.pl"
```

Progress is logged to stderr at each pipeline stage (file loading, CFG/DDG/AST extraction, registry merge, rendering). Stdout and the output file contain only Prolog facts.

#### Step 5: Query with SWI-Prolog

```bash
# List all methods in the fact base
swipl -g "consult('$OUT/facts.pl'), method_id(M, Sig), writeln(M-Sig), fail ; true" -t halt

# List all entry points
swipl -g "consult('$OUT/facts.pl'), entry_point(EP), writeln(EP), fail ; true" -t halt

# Find local dataflow edges within a method
swipl -g "consult('$OUT/facts.pl'), data_flows(EP, M, FS, M, TS, Kind), \
          writeln(FS-TS-Kind), fail ; true" -t halt
```

> A prior version of this doc also documented a `trace_field.pl` helper for structured,
> named (class/method/field) dataflow traces. No such file exists anywhere in this repository —
> it was aspirational/removed and never should have been documented as available. Use the
> `data_flows/6` and `heap_flow/5` facts directly (see [Fact Vocabulary](#fact-vocabulary) below)
> until a replacement helper exists.

#### Step 6 (optional): Run Prolog micro-passes over the fact base

[`prolog-runner`](prolog-runner.md) runs named transformation passes over `facts.pl`. As of
this writing only the `type-simplify` pass is implemented — see that doc for current status.

```bash
uv run --project python prolog-runner \
  --input "$OUT/facts.pl" --output "$OUT/transformed.pl" --passes type-simplify
```

#### Full piped example

```bash
CP=/path/to/compiled/classes
PREFIX=com.example.
OUT=/path/to/output/dir   # absolute
mkdir -p "$OUT"
ENTRY_CLASS=com.example.app.OrderService
ENTRY_METHOD=processOrder

# One-shot: bytecode → Prolog facts
scripts/bytecode.sh --prefix "$PREFIX" "$CP" \
  buildcg --output "$OUT/callgraph.json"

scripts/bytecode.sh --prefix "$PREFIX" "$CP" \
  cfg-root --call-graph "$OUT/callgraph.json" \
  --from "$ENTRY_CLASS#$ENTRY_METHOD" \
  --cfg-output "$OUT/forward.json"

uv run --project python xtrace-slice --expand-refs \
  --input "$OUT/forward.json" --output "$OUT/expanded.json"

uv run --project python calltree \
  --callgraph "$OUT/callgraph.json" \
  --from "$ENTRY_CLASS#$ENTRY_METHOD" \
  --pattern 'com\.example' \
  --output "$OUT/calltree.json"

cat "$OUT/calltree.json" \
  | scripts/bytecode.sh --prefix "$PREFIX" "$CP" ddg-inter-cfg \
  > "$OUT/ddg-artifact.json"

uv run --project python ast-emit \
  --calltree "$OUT/calltree.json" \
  --source-dir /path/to/source \
  --output "$OUT/ast.json"

uv run --project python prolog-emit \
  --cfg "$OUT/expanded.json" --ddg "$OUT/ddg-artifact.json" --ast "$OUT/ast.json" \
  --output "$OUT/facts.pl"

swipl -g "consult('$OUT/facts.pl'), entry_point(EP), writeln(EP), fail ; true" -t halt
```

### Inputs

- `--cfg` — CFG JSON from `xtrace` + `ftrace-expand-refs` (the `{trace, refIndex}` envelope)
- `--ddg` — DDG JSON from `ddg-inter-cfg` (the `{metadata, calltree, ddg}` envelope)
- `--ast` — AST JSON from `ast-emit` (the `{classes}` envelope with tree-sitter nodes and declarations)
- `--output` — Path for the emitted `.pl` file

### Progress Output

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

### Fact Vocabulary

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

### Example Queries (SWI-Prolog)

```prolog
% Find all methods called from the entry point
?- entry_point(EP), calls(EP, EP, Callee, Line),
   method_name(Callee, Name).

% Trace local dataflow for a variable
?- data_flows(EP, M, From, M, To, local).

% Find all identity bindings (parameter/this)
?- identity_stmt(EP, M, S, _, Var, Index).
```

### Design Spec

Full vocabulary and design rationale: `docs/superpowers/specs/2026-05-06-prolog-emit-design.md`
