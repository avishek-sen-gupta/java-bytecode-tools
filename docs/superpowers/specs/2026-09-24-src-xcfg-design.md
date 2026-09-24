# src-xcfg — Source-Level Interprocedural CFG (design)

## Problem

The Jimple-level interprocedural CFG is correct but reads badly: Jimple splits `&&`/`||` into
separate ifs, lowers a string `switch` to `hashCode` + `equals` chains, turns an enhanced `for` into
iterator calls, duplicates `finally`, and introduces temporaries. Grouping into basic blocks does
not recover the source shape, because the extra conditionals are themselves finer-grained than the
source. For a human reader, nodes and branches must correspond to source constructs.

Correlating Jimple back to source (by line, callee name, ordinal on a line) was rejected as
heuristic. The spike in `spikes/src-xcfg/` (commit f76f4ba) showed a non-heuristic route works:
javac's own attribution resolves every call exactly, and CHA over javac's type model gives
dispatch. On `test-fixtures/src` its callee sets and signatures matched `buildcg` exactly (10/10
callers, 18/18 signatures), and it ran unmodified on a large production codebase.

## Goals

- A whole-program graph, rooted at one method, whose nodes are **source statements** and whose
  branches are **source conditions**, for every method whose source is supplied.
- Calls **resolved by the compiler** (javac attribution) and dispatched by **CHA over source
  types**. Everything without source is an `opaque` node, still named by its exact signature.
- **JVM-exact signatures** in SootUp format, so output joins with `buildcg`, `cfg-root` and the
  rest of the pipeline.
- JSON output only from Java; DOT rendering as a separate Python uv target.

## Non-goals

- Following lambda bodies (the enclosing call is marked; the body is not linked).
- Dispatch to subclasses that exist only in JARs (their calls stay opaque under the static
  signature — nothing is lost; see "Dispatch").
- Implicit runtime exceptions (NPE, divide-by-zero, array bounds, class cast).
- Branching *inside* an expression: ternaries and `&&`/`||` stay within their statement or
  condition node (intended — it is the source reading shape). Switch expressions are the exception;
  they are expanded.
- Per-call-site (points-to) dispatch.
- Slicing. The output is a complete graph from the root; slicing is later work.

## Decisions (from brainstorming)

| Decision | Choice |
|---|---|
| Placement | New Maven module `java/source-cfg`, own picocli entry point and wrapper script, no SootUp dependency |
| Resolution | javac `com.sun.source` Trees API with full attribution (`JavacTask.parse()` + `analyze()`); no bytecode generated |
| Dispatch | CHA over source `TypeElement`s via `Types.isSubtype` + `Elements.overrides` |
| Signatures | JVM-exact; anonymous/local-class constructors flagged `approximate` |
| Output | Flat `{root, nodes, edges}` JSON; shared callees (not inlined) |
| Rendering | Python uv target `src-xcfg-to-dot` |
| Conditions | One diamond per *whole* source condition (`a && b` is one node) |
| Removed | `java-src-cfg`, `java-src-cfg-to-dot`, `ui/` (cfg-ui), `spikes/src-xcfg/` |

## Architecture

Functional core, imperative shell. Only `SourceModel` and the CLI do I/O; every other unit takes
immutable inputs and returns immutable values (records, unmodifiable collections). Instance methods
with constructor-injected collaborators; no static methods.

```
CLI (picocli) ──► SourceModel ──► DeclarationIndex ──┐
                  (javac)        SignatureNamer ◄────┤
                                 CallResolver ◄──────┤ (HierarchyIndex)
                                 MethodCfgBuilder ◄──┘
                                        │
                                 ProgramGraphBuilder ──► GraphJsonWriter ──► JSON
                                                                      │
                                           python: src-xcfg-to-dot ◄──┘──► DOT
```

### Units

**`SourceModel`** — the only javac I/O. Input: source files, classpath entries, encoding. Runs one
`JavacTask` with `-proc:none`, `parse()` then `analyze()`. Output: `AttributedSources` record
(compilation units, `Trees`, `Elements`, `Types`, the list of error diagnostics). Source discovery
(`--src`, `--src-root` finding `src/main/java`) and classpath assembly (`--cp`, `--cp-dir`
collecting `*.jar`) are separate small units feeding it.

**`SignatureNamer`** — `ExecutableElement` → `MethodSignature` record `(String value, boolean
approximate)` in SootUp format `<pkg.Outer$Inner: ret name(p1,p2)>`. Types are erased; declared
types use `Elements.getBinaryName`; arrays render as `T[]`; constructors are `void <init>(...)`;
static initialisers are `void <clinit>()`. JVM-exact synthetic parameters:

| Constructor of | Synthetic parameters prepended | `approximate` |
|---|---|---|
| Top-level / static nested class | none | false |
| Inner (non-static member) class | enclosing instance type | false |
| Enum | `java.lang.String, int` | false |
| Anonymous class | enclosing instance (if in a non-static context), then super-constructor argument types | **true** (captured variables are appended by javac internals) |
| Local class | enclosing instance (if in a non-static context) | **true** (captured variables) |

**`DeclarationIndex`** — scans all compilation units once. Maps `MethodSignature.value` →
`Declaration` (the `TreePath` of the `MethodTree`, its compilation unit, its element, and — for
constructors and `<clinit>` — the ordered initialiser members of the class). Includes methods of
anonymous and local classes (javac attaches synthetic constructor trees to anonymous classes
during attribution). Synthesises a `<clinit>` declaration for any class with static blocks or
static field initialisers. Also resolves `--root` specs: a full signature, or `pkg.Class#method`,
which fails on overloads by listing every candidate's full signature.

**`HierarchyIndex`** — built once from the source `TypeElement`s: for every type, the set of
concrete (non-abstract, non-interface) source classes that are subtypes of it. Replaces the spike's
per-call linear scan.

**`CallResolver`** — for one call tree, returns a `ResolvedCall` record `(CallKind kind,
MethodSignature staticTarget, List<MethodSignature> targets)`.

- Static binding is `Trees.getElement` on the invocation — javac's own overload resolution.
- **Monomorphic** (targets = static target): constructors, `static`, `private`, `final` methods,
  methods of `final` classes, `super.m(...)`, `this(...)`/`super(...)`.
- **Virtual/interface**: for every concrete source subtype of the receiver's *static* type, the
  member from `Elements.getAllMembers` that is (or overrides) the static target and is not
  abstract. Memoised on (static target, receiver type).
- **No source implementor** (receiver is a library type, or only JAR subclasses exist): targets =
  the static target, which becomes opaque. The call is still present and named.
- `CallKind` enum: `INVOKE`, `NEW`, `IMPLICIT`, `REFERENCE`. `REFERENCE` (method references
  `Foo::bar`) resolves its target but produces no call edge — like lambdas, it runs elsewhere.
  Calls with a lambda or method-reference argument carry `deferredArg: true`.
- **Implicit calls** (`IMPLICIT`): enhanced `for` over an `Iterable` → `iterator()`, `hasNext()`,
  `next()` on the expression's static type; try-with-resources → `close()` on each resource's
  static type. Resolved through the same dispatch, so a codebase `Iterable`/`AutoCloseable`
  implementation gets a real call edge. String concatenation and boxing are not modelled.
- Calls are listed in **evaluation order** (post-order: receiver, arguments, then the call).
  Lambda bodies and nested class bodies are not descended into.

**`MethodCfgBuilder`** — one `Declaration` → `MethodCfg` (immutable nodes and flow edges). Node
kinds (`NodeKind` enum): `ENTRY`, `EXIT`, `STMT`, `COND`, `RETURN`, `THROW`, `BREAK`, `CONTINUE`,
`YIELD`, `CATCH`, `FINALLY`, `OPAQUE` (the last is only used by `ProgramGraphBuilder`). Constructs:

| Construct | Shape |
|---|---|
| Expression / local variable / empty statement | `STMT` node (empty statements produce nothing) |
| `if` | `COND` with the whole condition text; `T` to then, `F` to else or join |
| `while`, `for`, `do-while` | `COND` header; `T` into body, `F` out; back edge to the header (to the update node for `for`); `do-while` enters its body first and branches back to the body's entry node |
| Enhanced `for` | `COND` header `for (T x : expr)`, `next` into body, `F` out; implicit iterator calls on the header |
| Labelled statement | `break lbl` / `continue lbl` target the labelled construct — **including labelled non-loop blocks** (`lbl: { ... break lbl; }`) |
| `switch` statement (colon or arrow) | `COND` on the selector; one `case …` edge per case label group, `default` edge (or `default` to the join when absent); colon-style fall-through into the next group |
| Pattern / guarded cases | `case T t when g`: a `COND` node for the guard; `T` to the arm, `F` falls to the next case |
| Switch **expression** | Expanded: selector `COND`, one arm per case, `yield`/arrow-expression arms join at the statement that consumes the value (the node holding the enclosing statement's text) |
| `yield` | `YIELD` node; jumps to the switch expression's join |
| `return`, `throw`, `break`, `continue` | Their node; control leaves through every enclosing `finally` first |
| `try`/`catch` | `CATCH` node per clause; exception edges typed (below) |
| `finally` | Executed on **every** exit from the try and catches: normal completion, `return`, `break`, `continue`, `yield`, and propagating exceptions. **One copy per distinct continuation** (as javac does), each copy's `FINALLY` node carrying `continuation` (`normal`, `return`, `break`, `continue`, `yield`, `exception`), so every path in the graph is a real source path |
| try-with-resources | Resource declarations are `STMT` nodes inside the try; implicit `close()` on each resource in reverse order on every exit path, before any `finally` |
| `synchronized` | `STMT` for the lock expression, then the body |
| `assert c : m` | `COND` `assert c`; `T` continues; `F` → a `THROW` node `throw AssertionError` that propagates like any throw |
| Local class declaration | No node (its methods are separate declarations) |
| Lambda / anonymous class body inside a statement | Not descended into; part of the statement's text |

**Typed exception edges.** Each node records the exception types it may raise: the static type of
a `throw` expression; each resolved call's declared `throws` (from the static target) plus
`java.lang.RuntimeException` and `java.lang.Error` for every call; `java.lang.AssertionError` for a
failed `assert`. For each raised type `E`, the enclosing `catch` clauses are visited in order:

- a clause whose type `C` satisfies `E <: C` **definitely** catches `E`: add an `exc:C` edge and
  stop;
- a clause where `C <: E` **may** catch it (a subtype of what is thrown): add an `exc:C` edge and
  continue;
- otherwise skip.

If `E` is not definitely caught, it propagates outward: through the enclosing `finally` (its
`exception` copy), to the next enclosing `try`, and finally to `EXIT` with label `throw`.
Multi-catch clauses test each alternative.

**Constructor preludes.** For a constructor that does not start with `this(...)`: its
`super(...)` statement (explicit or javac's implicit one), then the class's instance field
initialisers and instance-initialiser blocks **in source order**, then the constructor body.
Prelude nodes carry their own source lines. **`<clinit>`**: static field initialisers and static
blocks in source order. `<clinit>` is usable as `--root`; it is never the target of a call edge
(class initialisation is implicit).

**`ProgramGraphBuilder`** — from the root, a breadth-first worklist over resolved call targets,
visiting targets in sorted signature order so output is byte-identical across runs. Source-backed
targets get a `MethodCfg`; others become a single shared `OPAQUE` node per signature. Emits
`ProgramGraph(root, nodes, edges)`:

- node ids: `m{i}:n{j}` — `i` is the method's discovery index, `j` the local index (`n0` entry,
  `n1` exit); opaque nodes `o{k}`;
- `flow` edges within a method; `call` edges from the call-site node to the callee's entry (or
  opaque node) — one per target, for `INVOKE`, `NEW` and `IMPLICIT` calls; `return` edges from the
  callee's exit back to the call-site node (none for opaque).

Callees are shared, not inlined per call site. Consequence (documented, deliberate): call/return
is not matched per site, so a naive path walk can return to a different caller. Consumers that
enumerate paths must pair each `return` with the `call` they came through.

**`GraphJsonWriter`** — `ProgramGraph` → JSON via Jackson (already used by `bytecode-cli`).

### JSON schema (the cross-language contract)

```json
{
  "root": "<com.example.app.OrderController: java.lang.String handleGet(int)>",
  "nodes": [
    {"id": "m0:n0", "kind": "entry", "method": "<...handleGet(int)>",
     "sourcePath": "/abs/.../com/example/app/OrderController.java",
     "fileName": "OrderController.java", "startLine": 14, "endLine": 16,
     "text": "public String handleGet(int id)",
     "source": "public String handleGet(int id)", "approximateSignature": false},
    {"id": "m0:n2", "kind": "return", "method": "<...handleGet(int)>",
     "sourcePath": "/abs/.../com/example/app/OrderController.java",
     "fileName": "OrderController.java", "startLine": 15, "endLine": 15,
     "text": "return service.processOrder(id);",
     "source": "return service.processOrder(id);",
     "calls": [{"kind": "invoke",
                "static": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
                "targets": ["<com.example.app.OrderService: java.lang.String processOrder(int)>"],
                "deferredArg": false}],
     "raises": ["java.lang.RuntimeException", "java.lang.Error"]},
    {"id": "o0", "kind": "opaque", "method": "<java.lang.String: java.lang.String toUpperCase()>"}
  ],
  "edges": [
    {"from": "m0:n0", "to": "m0:n2", "kind": "flow", "label": ""},
    {"from": "m0:n2", "to": "m1:n0", "kind": "call", "label": ""},
    {"from": "m1:n1", "to": "m0:n2", "kind": "return", "label": ""}
  ]
}
```

- Every node: `id`, `kind`, `method`. Source nodes add `sourcePath`, `fileName`, `startLine`,
  `endLine`, `text`, `source`, `calls` (possibly empty), `raises` (possibly empty). `ENTRY` adds `approximateSignature`. `FINALLY` adds
  `continuation`.
- Enum values are serialised in lower case (`kind`, `calls[].kind`, `continuation`); the Java enums
  convert explicitly at the writer.
- Flow labels: `""`, `T`, `F`, `next`, `case <labels>`, `default`, `exc:<type>`, `throw`.
- **Line numbers** are 1-based and come from javac's `SourcePositions` + `LineMap` for the node's
  tree: `startLine`/`endLine` span the whole tree, so a statement split over several lines reports
  both ends. Which tree a node covers: the statement for `STMT`/`RETURN`/`THROW`/`BREAK`/
  `CONTINUE`/`YIELD`; the condition expression for `if`/`while`/`do`/`assert` `COND`s; the
  `for (...)` header (from `for` to the closing parenthesis) for loop headers; the selector for a
  switch `COND`; the guard for a guard `COND`; the `catch (...)` clause header for `CATCH`; the
  `finally` keyword for `FINALLY`; the method declaration header (modifiers through the closing
  parenthesis of the parameters, or `throws` clause) for `ENTRY`; the closing brace for `EXIT`;
  the resource for an implicit `close()` node. Nodes javac synthesises with no source position
  (the implicit `super()`, a default constructor) take the position of the class declaration
  header and carry `synthetic: true`.
- `sourcePath` is the absolute, normalised path of the `.java` file the node comes from (javac's
  `CompilationUnitTree.getSourceFile()`); `fileName` is its last path segment. Prelude and
  `<clinit>` nodes carry the path of the file that declares them.
- `source` is the **exact** source text of that span, untruncated, original whitespace and line
  breaks preserved.
- `text` is the display label: the keyword plus `source` collapsed to one line (e.g.
  `if (x != null && x.isEmpty())`), truncated to 120 characters with `...`.

### CLI

`scripts/src-xcfg.sh` (modelled on `scripts/bytecode.sh`, `SRC_XCFG_JAVA_OPTS` default
`-Xmx8g`) → `org.mojo.tools.sourcecfg.cli.SrcXcfgCommand`.

| Option | Repeatable | Meaning |
|---|---|---|
| `--src DIR` | yes | Walk `DIR` for `.java` files |
| `--src-root DIR` | yes | Use every `src/main/java` under `DIR` |
| `--cp PATH` | yes | Classpath string |
| `--cp-dir DIR` | yes | Every `*.jar` under `DIR` |
| `--encoding ENC` | no | Source encoding (default `UTF-8`) |
| `--root SPEC` | no (required) | Full signature, or `pkg.Class#method` |
| `--output FILE` | no | JSON output (stdout when omitted) |
| `--allow-errors` | no | Proceed despite compile errors |

stderr reports: source dirs / files / classpath entries; javac time and error count; indexed
methods and classes; reachable methods with source, opaque count. **Compile errors abort** (exit
non-zero, first 20 printed) unless `--allow-errors`, in which case a call whose element failed to
resolve is recorded with `kind: "unresolved"` and its text, and a warning states the error count.
Bad `--root` (missing, ambiguous) is a picocli `ParameterException` listing candidates.

### Python: `src-xcfg-to-dot`

`python/org/mojo/tools/src_xcfg_to_dot.py`, entry `src-xcfg-to-dot` in `pyproject.toml`.
`--input` (stdin default), `--output` (stdout default). TypedDicts for the schema, `Enum` for kinds
(no `StrEnum`), converted explicitly at the JSON boundary. One `cluster` per `method` (label: the
signature); shapes: `COND` diamond, `ENTRY`/`EXIT` oval, `OPAQUE` grey box outside clusters, others
box; labels `startLine: text`; `call` edges red dashed, `return` edges grey dotted, `exc:*`/`throw`
edges orange. Pure functions from the parsed graph to DOT text.

## Removals

In the same change as the replacement is complete (unit 5):

- `python/org/mojo/tools/java_src_cfg.py`, `java_src_cfg_to_dot.py`, their tests, and the two
  `pyproject.toml` entries.
- `ui/` (cfg-ui) entirely.
- `docs/tools/java-src-cfg.md`, `java-src-cfg-to-dot.md`, `cfg-ui.md`.
- References in `README.md`, `CHEATSHEET.md`, `docs/tool-order.md`, `docs/tools/buildcg.md`, the
  `BuildCgCommand` help text, and `test-fixtures/tests/test_buildcg_rooted.sh`.
- `spikes/src-xcfg/` (superseded).

## Testing

TDD throughout: failing test first, per unit.

- **JUnit** in `java/source-cfg`. Fixtures are synthetic `demo.*` sources under
  `src/test/resources/`, compiled in-test through `SourceModel`. One fixture per construct, with
  concrete assertions on node kinds/texts and the exact edge list (`from`, `to`, `label`) — sibling
  facts bundled into one test per behaviour.
  - `SignatureNamer`: every row of the synthetic-parameter table, checked against the signatures
    `javap -s` reports for the same fixture compiled with javac — an independent source of truth.
  - `CallResolver`: overloads, varargs, generics (erasure), inherited members, static imports,
    interface dispatch with multiple implementors, `super.` calls, library receivers → opaque,
    implicit iterator / `close()` calls.
  - `MethodCfgBuilder`: every row of the constructs table, the typed-exception rules (definite /
    may / propagate / multi-catch), each `finally` continuation, preludes, `<clinit>`.
  - `ProgramGraphBuilder`: id scheme, shared callees, opaque sharing, call/return edges,
    recursion, deterministic (byte-identical) output across two runs.
- **pytest** for `src-xcfg-to-dot`: node shapes, clusters, edge styles, and a round trip on a JSON
  document produced by the Java tool on a fixture (real upstream output, not only hand-written).
- **E2E** (`test-fixtures/run-e2e.sh`): run `src-xcfg` over `test-fixtures/src` from each root in
  the fixtures' call graph; for every source-backed method, its `call`-edge targets must equal
  `buildcg`'s `callees` for that caller. This also catches signature drift. Before trusting it,
  confirm it fails when one call edge is removed; report `0 mismatched / N callers`.

## Delivery units (one commit each, each with its tests)

1. Module skeleton, `SourceModel`, source/classpath discovery, `SignatureNamer`,
   `DeclarationIndex`, CLI that indexes and resolves `--root`.
2. `HierarchyIndex` + `CallResolver`.
3. `MethodCfgBuilder` — split into sub-commits by construct group: straight-line/if/loops/labels;
   switch statements, patterns, switch expressions, `yield`; try/catch with typed exceptions,
   `finally` continuations, try-with-resources; `assert`, preludes, `<clinit>`.
4. `ProgramGraphBuilder` + `GraphJsonWriter` + wrapper script + E2E check + `docs/tools/src-xcfg.md`.
5. Python `src-xcfg-to-dot` + docs; removals; README / CHEATSHEET / `tool-order.md` updates.

Units 4 and 5 touch the JSON contract from both sides; any later schema change must land in one
commit.
