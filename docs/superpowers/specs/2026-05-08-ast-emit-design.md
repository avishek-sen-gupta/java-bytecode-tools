# AST Fact Emitter — Source Structure Layer Design Spec

## Context

The existing prolog-emit pipeline emits Layer 0 Prolog facts from bytecode analysis (CFG + DDG JSONs via SootUp). These facts capture control flow, data flow, and resolved types — but lose **source structure**: loops become goto back-edges, if/else becomes conditional branches, variable names get mangled, nesting is flattened.

We want to augment Layer 0 with **AST facts** parsed from Java source files using Tree-sitter. The combined factbase gives downstream abstraction passes both:
- **Structural nesting** (what's inside what) — from the AST
- **Semantic resolution** (types, call targets, data flow) — from SootUp

**Cross-reference join key:** method signature + source line number. Both sides carry this information.

## Scope

Two deliverables:

1. **`ast-emit`** — new Python CLI tool. Reads a call tree JSON (from `fw-calltree`) and a Java source directory. Parses relevant source files with Tree-sitter. Emits AST facts as JSON.

2. **`prolog-emit` enhancement** — new `--ast` flag. Reads AST JSON alongside existing `--cfg` and `--ddg`. Merges AST facts into the unified Prolog factbase.

**Out of scope:** The Prolog micro-pass transformation pipeline (Janus/SWI-Prolog). That is a separate spec once we have real AST facts to transform.

## Architecture

### ast-emit: Source Scoping and Parsing

#### Input

- `--calltree` — fw-calltree JSON output (provides method signatures → seed classes)
- `--source-dir` — root of Java source tree
- `--output` / stdout — AST JSON

#### Class Scoping Algorithm

1. **Seed set**: extract class names from method signatures in the call tree
2. **Parse seed classes**: locate `.java` files under `--source-dir` by matching package path + class name, parse with Tree-sitter
3. **Transitive type closure**: for each parsed class, collect type references from:
   - Field declarations
   - Method parameter types
   - Method return types
   - Local variable declarations
4. **Expand**: any referenced type that resolves to a `.java` file in `--source-dir` is added to the parse set. Import statements disambiguate when multiple classes share a name.
5. **Repeat** until no new classes are added. Stop at types not found in `--source-dir` (JDK, library classes).
6. **Emit** AST JSON for all parsed classes.

#### Module Layout

```
python/
  ast_emit.py             # CLI entry point (imperative shell)
  ast_extract.py          # Tree-sitter parsing → intermediate model (pure)
  ast_model.py            # Frozen dataclasses for AST intermediate model
  ast_render.py           # Intermediate model → JSON output (pure)
```

### prolog-emit Enhancement

The existing `prolog_emit.py` gains a `--ast` flag:

```bash
prolog-emit --cfg trace.json --ddg ddg.json --ast ast.json --output facts.pl
```

The `--ast` argument is optional. When provided, AST facts are merged into the unified factbase. When omitted, the factbase contains only CFG + DDG facts (backward compatible).

New modules:

```
python/
  prolog_extract.py       # extended: ast_json → AST intermediate model
  prolog_model.py         # extended: AST fact dataclasses
  prolog_render.py        # extended: AST fact renderers
```

AST extraction and rendering follow the same patterns as CFG/DDG: frozen dataclasses in, Prolog text out.

## AST Fact Schema

### Design Principles

- **Uniform node representation**: every AST construct is an `ast_node` with a `Kind`. This prevents schema explosion as Java evolves.
- **Typed declaration facts**: fields, params, locals, and classes get dedicated predicates for direct querying by the abstraction passes.
- **Flat Datalog-compatible facts**: no compound terms, no lists.
- **Same ID scheme**: AST nodes get short IDs (`a1`, `a2`, ...) scoped to entry point.

### Core AST Structure

```prolog
% Every AST node
ast_node(NodeId, Kind, ParentNodeId, StartLine, EndLine).

% Source text of the node (conditions, expressions, labels)
ast_node_text(NodeId, Text).

% Ordered children
ast_child(ParentNodeId, ChildNodeId, Index).
```

### Scoping and Containment

```prolog
% Which method contains this node
ast_in_method(NodeId, MethodId).

% Which class contains this node
ast_in_class(NodeId, ClassId).
```

### Declaration Facts

```prolog
% Class/interface/enum/record/annotation declarations
% Kind: class, interface, enum, record, annotation_type
ast_class_decl(NodeId, ClassId, Kind, Name, StartLine, EndLine).

% Method and constructor declarations
ast_method_decl(NodeId, MethodId, Name, ReturnType, StartLine, EndLine).

% Field declarations
ast_field_decl(NodeId, ClassId, FieldName, TypeName, Line).

% Method parameters
ast_param_decl(NodeId, MethodId, Index, ParamName, TypeName, Line).

% Local variable declarations
ast_local_var_decl(NodeId, MethodId, VarName, TypeName, Line).

% Import statements (for type disambiguation in transitive closure)
ast_import(ClassId, ImportedName, IsStatic).
```

### Control Flow Construct Kinds

These are the `Kind` values used in `ast_node/5` for control flow:

| Kind | Java construct |
|---|---|
| `for_loop` | `for (init; cond; update)` |
| `enhanced_for` | `for (T x : collection)` |
| `while_loop` | `while (cond)` |
| `do_while_loop` | `do { } while (cond)` |
| `if` | `if (cond)` |
| `else` | `else` / `else if` |
| `switch_stmt` | `switch (expr) { }` (statement) |
| `switch_expr` | `switch (expr) { }` (expression, Java 14+) |
| `switch_case` | `case X:` or `case X ->` |
| `switch_default` | `default:` or `default ->` |
| `try` | `try { }` |
| `try_with_resources` | `try (R r = ...) { }` |
| `catch` | `catch (E e) { }` |
| `finally` | `finally { }` |
| `synchronized` | `synchronized (lock) { }` |
| `labeled` | `label: statement` |
| `block` | `{ }` (scoping block) |

### Jump Statement Kinds

| Kind | Java construct |
|---|---|
| `return` | `return expr;` / `return;` |
| `throw` | `throw expr;` |
| `break` | `break;` / `break label;` |
| `continue` | `continue;` / `continue label;` |
| `yield` | `yield expr;` (switch expression) |
| `assert` | `assert cond;` / `assert cond : msg;` |

### Expression Kinds

| Kind | Java construct |
|---|---|
| `method_invocation` | `obj.method(args)` |
| `object_creation` | `new Type(args)` |
| `array_creation` | `new Type[size]` |
| `assignment` | `x = expr` |
| `compound_assignment` | `x += expr` |
| `lambda` | `(params) -> body` |
| `method_reference` | `Class::method` |
| `ternary` | `cond ? a : b` |
| `instanceof` | `obj instanceof Type` |
| `instanceof_pattern` | `obj instanceof Type var` (Java 16+) |
| `cast` | `(Type) expr` |
| `field_access` | `obj.field` |
| `array_access` | `arr[idx]` |
| `binary_op` | `a + b`, `a && b`, etc. |
| `unary_op` | `!x`, `-x`, `++x`, `x++` |

### Class Body Construct Kinds

| Kind | Java construct |
|---|---|
| `static_initializer` | `static { }` |
| `instance_initializer` | `{ }` (in class body) |
| `anonymous_class` | `new Type() { }` |
| `local_class` | `class X { }` (in method) |
| `enum_constant` | `RED`, `GREEN(1)` |
| `constructor_invocation` | `super()`, `this()` |

### Modifier and Annotation Facts

```prolog
% Modifiers on declarations
ast_modifier(NodeId, Modifier).
  % Modifier: public, private, protected, static, final, abstract,
  %           synchronized, volatile, transient, native, default,
  %           sealed, non_sealed, strictfp

% Annotations on declarations
ast_annotation(NodeId, AnnotationName).
```

### Fallback for Unlisted Node Types

Any Tree-sitter node type not explicitly mapped above is emitted as `ast_node/5` using the raw Tree-sitter node type as `Kind` (e.g., `parenthesized_expression`, `type_arguments`). No information is lost. Downstream passes that don't recognize a Kind simply skip it.

## AST JSON Schema

The intermediate JSON emitted by `ast-emit` and consumed by `prolog-emit --ast`:

```json
{
  "classes": [
    {
      "class_name": "com.example.OrderService",
      "source_file": "src/main/java/com/example/OrderService.java",
      "scoped_by_calltree": true,
      "nodes": [
        {
          "id": "a1",
          "kind": "class",
          "parent": null,
          "start_line": 5,
          "end_line": 120,
          "text": null,
          "children": ["a2", "a3", "a10"]
        },
        {
          "id": "a2",
          "kind": "method_declaration",
          "parent": "a1",
          "start_line": 10,
          "end_line": 45,
          "text": null,
          "children": ["a4", "a5"]
        },
        {
          "id": "a5",
          "kind": "for_loop",
          "parent": "a2",
          "start_line": 15,
          "end_line": 30,
          "text": "int i = 0; i < items.size(); i++",
          "children": ["a6", "a7"]
        }
      ],
      "declarations": {
        "fields": [
          {"name": "orders", "type": "List<Order>", "line": 7}
        ],
        "methods": [
          {
            "name": "processOrder",
            "return_type": "String",
            "start_line": 10,
            "end_line": 45,
            "params": [
              {"index": 0, "name": "orderId", "type": "int", "line": 10}
            ]
          }
        ],
        "local_vars": [
          {"method": "processOrder", "name": "item", "type": "OrderLine", "line": 16}
        ]
      },
      "imports": [
        {"name": "java.util.List", "static": false},
        {"name": "com.example.Order", "static": false}
      ]
    }
  ],
  "metadata": {
    "source_dir": "/path/to/src",
    "calltree_classes": 12,
    "transitive_classes": 5,
    "total_classes": 17,
    "tool": "ast-emit",
    "version": "0.1.0"
  }
}
```

## Cross-Reference to CFG/DDG

AST facts join with existing CFG/DDG facts via:

1. **Method identity**: `ast_method_decl` uses the same `MethodId` as `method_id/2` in the registry. The prolog-emit merger matches method declarations by class name + method name + parameter types to the existing method registry.

2. **Line number**: `ast_node(NodeId, Kind, _, Line, _)` joins with `cfg_stmt(EP, MId, BlockId, StmtIdx, Line)`. For a statement at line 42, both the AST and CFG will reference line 42.

**Known limitation**: one source line can contain multiple statements. Line-level granularity is sufficient for the target abstraction passes. Column-level precision can be added later if needed.

## CLI Interface

### ast-emit

```bash
# Emit AST JSON to file
ast-emit --calltree calltree.json --source-dir ./src --output ast.json

# Emit to stdout (Unix pipe)
ast-emit --calltree calltree.json --source-dir ./src
```

### prolog-emit (enhanced)

```bash
# Full pipeline: CFG + DDG + AST → unified Prolog factbase
prolog-emit --cfg trace.json --ddg ddg.json --ast ast.json --output facts.pl

# Without AST (backward compatible)
prolog-emit --cfg trace.json --ddg ddg.json --output facts.pl
```

## ID Generation Scheme

AST node IDs: `a1`, `a2`, `a3`, ... — scoped to the factbase (same scope as existing `m`, `c`, `f`, `e`, `s` IDs).

AST IDs are assigned during prolog-emit's extraction phase (not during ast-emit). This ensures consistent ID assignment with the rest of the registry.

## Pipeline Integration

```
fw-calltree ──→ calltree.json ──┐
                                ├──→ ast-emit ──→ ast.json ──┐
Java source ────────────────────┘                             │
                                                              │
xtrace + expand-refs ──→ trace.json ──┐                       │
                                      ├──→ prolog-emit ──→ facts.pl
ddg-inter-cfg ──→ ddg.json ───────────┘        ↑             │
                                                │             │
                                                └─── --ast ───┘
```

The `ast-emit` tool runs independently of the Java bytecode pipeline. It can execute in parallel with `ddg-inter-cfg`. Both outputs converge at `prolog-emit`.

## Testing Strategy

### ast_extract.py
- Unit tests with small hand-crafted Java source files (not real project code).
- Test class scoping: seed from calltree, transitive closure follows field/param/local types.
- Test each structural construct: for, while, do-while, enhanced-for, if/else, switch, try/catch/finally, try-with-resources, synchronized, labeled, lambdas, anonymous classes.
- Test import-based type disambiguation.
- Assert on intermediate model structures (not JSON text).

### ast_model.py
- Immutability tests on all frozen dataclasses.

### ast_render.py
- Unit tests with hand-built intermediate models.
- Assert on emitted JSON structure.

### prolog_extract.py (AST integration)
- Test AST JSON parsing produces correct `ast_node`, `ast_child`, declaration facts.
- Test method ID matching between AST and existing registry.

### prolog_render.py (AST integration)
- Test each AST fact type renders with correct arity and quoting.

### Integration
- End-to-end: calltree JSON + source directory → ast-emit → prolog-emit → load in SWI-Prolog → query.
- Verify cross-reference: AST line numbers match CFG statement line numbers for the same method.
- Verify transitive closure: data classes referenced by fields/params/locals are included.

## Dependencies

- `tree-sitter` and `tree-sitter-java` — new Python dependencies
- SWI-Prolog 9.2.9 — for integration test queries (already installed)
- No new Java dependencies

## Future Work (out of scope, noted for context)

- **Prolog micro-pass pipeline**: Janus-SWI bridge with Python orchestration and Prolog pattern-matching/rewriting passes. Separate spec.
- **Column-level cross-reference**: if line-level join proves insufficient.
- **Comment extraction**: for LLM-driven abstraction passes.
- **Annotation semantics**: mapping annotations to behavioral facts (e.g., `@Transactional` → transaction boundary).
