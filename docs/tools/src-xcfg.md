# src-xcfg — Source-level interprocedural CFG

Want a control-flow graph that reads like the code? `src-xcfg` builds one from javac-attributed
`.java` source, rooted at one method: nodes are source statements, branches are whole conditions,
calls are resolved by javac and dispatched by CHA over source classes. Code without source (JDK,
libraries) appears as `opaque` nodes named by exact signature.

## Quick use

```bash
scripts/src-xcfg.sh --src test-fixtures/src \
  --root com.example.app.OrderController#handleGet --output xcfg.json
uv run --project python src-xcfg-to-dot --input xcfg.json --output xcfg.dot
dot -Tsvg xcfg.dot -o xcfg.svg

# Every polymorphic call
jq -r '.nodes[] | select(.calls) | .calls[] | select(.targets | length > 1) | .static' xcfg.json
```

## Options

| Option | Meaning |
|---|---|
| `--root <method>` | Required. `<pkg.C: R m(A)>` or `pkg.Class#method` (nested classes use `$`; `#<init>` and `#<clinit>` work). An overloaded name is refused, listing every candidate. |
| `--src <dir>` | Walk this directory for `.java` files. Repeatable. |
| `--src-root <dir>` | Use every `src/main/java` under this directory. Repeatable. |
| `--cp <path>` | Classpath string (`:`-separated). Repeatable. |
| `--cp-dir <dir>` | Add every `*.jar` under this directory, recursively. Repeatable. |
| `--encoding <enc>` | Source encoding. Default `UTF-8`; legacy code is often `ISO-8859-1` or `Cp1252`. |
| `--output <file>` | Write JSON here instead of stdout. |
| `--allow-errors` | Build even if the sources do not compile. |

JVM options come from `SRC_XCFG_JAVA_OPTS` (default `-Xmx8g -Xss64m`). javac holds every attributed
tree in memory, so raise `-Xmx` for a large codebase; the deep stack is for generated code with
thousands of else-if arms. Build the Java modules first (`./build.sh`).

The sources must compile: pass every module's main and generated sources, and a complete classpath.
See [What to pass as source](#what-to-pass-as-source) and
[What to pass as classpath](#what-to-pass-as-classpath).

## Output

- `root` — the resolved root signature.
- `nodes[]` — `id` (`m{i}:n{j}`; `n0` entry, `n1` exit; `o{k}` opaque), `kind`, `method`,
  `fileName`, `startLine`/`endLine`, `text` (one-line label) and `source` (exact span), `calls`
  (each with `static` and resolved `targets`), `raises`.
- `edges[]` — `kind` `flow`/`call`/`return`, with a `category` such as `true`/`false`, `case`,
  `exception`.
- Exit 0: written; 2: usage error, including a `--root` matching nothing; 3: compile errors
  without `--allow-errors`.

Signatures are JVM-exact SootUp format, so they join with `buildcg`, `cfg-root` and the rest of
the pipeline.

## Known limitations

- Lambda bodies are not followed; the enclosing call is marked `deferredArg`.
- Implicit runtime exceptions (NPE, divide-by-zero, array bounds, class cast) are not modelled.
- Subclasses that exist only in JARs are not dispatch targets.
- String concatenation and boxing calls are not listed.
- Switch expressions inside `if`/loop conditions and `for` headers stay inline in that node.
- Record accessors and enum `values()` / `valueOf` have no source trees, so they are opaque.
- A record's implicit canonical constructor shows only `super();` — the field assignments javac
  generates have no source.
- An exhaustive enum `switch` *statement* that uses `case null` (with no `default` and no patterns)
  gets a spurious `default` edge to the join.
- The entry node of an anonymous class's javac-generated constructor has empty `text`.
- A `--root` that matches nothing is refused without suggesting candidates (an overloaded one does
  list them).
- On a large codebase, calls on an `Object` receiver scan every concrete source class; results are
  not cached per (type, method).
- Under `--allow-errors`, a `catch` of an unresolved type is treated as catching every exception,
  and `raises` may show `<any>`. One crash in one method still aborts the whole run.
- **Callees are shared, not inlined per call site**, so call and return are not matched per site:
  a path walker must pair each `return` edge with the `call` it came through.
- **Only code passed as source gets a CFG.** A module present only as a JAR is opaque.

## Related tools

- [`src-xcfg-to-dot`](src-xcfg-to-dot.md), [`src-xcfg-webgl`](src-xcfg-webgl.md) — render it.
- [`cfg-root`](cfg-root.md) — the bytecode equivalent.
- Recipe: [control flow](../recipes.md#show-me-the-control-flow-from-x-to-y).

## Details

### Why not the Jimple CFG?

Jimple is correct but reads badly: it splits `a && b` into two
conditionals, lowers a string `switch` to `hashCode`/`equals` chains, turns an enhanced `for` into
iterator calls, duplicates `finally` blocks, and introduces temporaries. None of that maps back to
the source a person reads. `src-xcfg` builds from javac's attributed syntax trees instead, so every
node is a line of code you can point at.

### What to pass as source

javac is handed an explicit list of files, and takes each file's package from its `package`
declaration, not its path — so `--src` may be any ancestor directory. What matters is **which files
are included**:

- **Include** every module's main sources, plus generated sources the code references (JAXB, WSDL
  stubs, annotation-processor output under `target/generated-sources`) — otherwise those references
  are compile errors.
- **Exclude** test sources (they need test-only JARs and do not belong in the graph) and duplicate
  copies of the same class ("duplicate class" errors).

  With `--allow-errors`, javac enters only the **first** copy of a duplicated class (files are taken
  in sorted path order); every later copy gets no symbols and is left out of the graph. Each one is
  named on stderr — `WARNING: N classes were not entered by javac … left out of the graph` — with
  its file, so a missing class never looks like dead code. Frameworks that generate the same class
  into every web module produce exactly this; if the copies differ, pass only the module you want.

`--src-root /path/to/repo` does exactly that for standard layouts: one `src/main/java` per module,
main code only. `module-info.java` files are always skipped: compilation is classpath-mode, and
several module declarations cannot share one javac run. Add non-standard roots (`src/`, `JavaSource/`, generated sources) with `--src`.

Only code passed as source gets a CFG. A module present only as a JAR comes out as opaque nodes.

### What to pass as classpath

The sources must **compile**: with missing JARs, calls javac cannot resolve drop out of the graph.

- **Deployed layout** (WAR/EAR, `WEB-INF/lib`) — `--cp-dir` on the directories holding the JARs.
- **Maven** (multi-module) — collect and merge each module's classpath, from the project root:

<!-- corpus-only -->
```bash
mvn -q dependency:build-classpath -Dmdep.outputFile=cp.txt
cat $(find . -name cp.txt) | tr ':' '\n' | grep -v '^$' | sort -u | paste -sd: - > all-cp.txt
find . -name cp.txt -delete
```

Do **not** add `-Dmdep.includeScope=compile`: it drops `provided` JARs (servlet, EJB, AOP APIs)
that a Java EE codebase needs to compile.

Classpath JARs are read as class-file **symbols** only — nothing is recompiled and no bytecode is
generated. Calls *into* them are still resolved exactly (overloads included); their bodies are
opaque, and subclasses that exist only in JARs are not dispatch targets.

### stderr and exit codes

```
[src-xcfg] 69 source files, 0 classpath entries
[src-xcfg] javac: 1.2s, 0 compile errors
[src-xcfg] 5 methods with source, 2 opaque
```

The first 20 compile errors are printed. `package x does not exist` / `cannot find symbol` means a
JAR is missing from the classpath.

| Exit | Meaning |
|---|---|
| 0 | Graph written |
| 2 | Usage error — including a `--root` that matches no method with source, or an ambiguous one |
| 3 | The sources do not compile (and `--allow-errors` was not given) |

With `--allow-errors`, a call javac could not resolve is kept with `kind: "unresolved"` and its
source text as `static`.

### Output schema

```json
{
  "root": "<com.example.app.OrderController: java.lang.String handleGet(int)>",
  "nodes": [
    {"id": "m0:n0", "kind": "entry", "method": "<...handleGet(int)>",
     "sourcePath": "/abs/.../com/example/app/OrderController.java", "fileName": "OrderController.java",
     "startLine": 14, "endLine": 14, "text": "public String handleGet(int id)",
     "source": "public String handleGet(int id)", "calls": [], "raises": [],
     "approximateSignature": false},
    {"id": "m0:n2", "kind": "return", "method": "<...handleGet(int)>",
     "sourcePath": "...", "fileName": "OrderController.java", "startLine": 15, "endLine": 15,
     "text": "return service.processOrder(id);", "source": "return service.processOrder(id);",
     "calls": [{"kind": "invoke",
                "static": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
                "targets": ["<com.example.app.OrderService: java.lang.String processOrder(int)>"],
                "deferredArg": false}],
     "raises": ["java.lang.RuntimeException", "java.lang.Error"]},
    {"id": "o0", "kind": "opaque", "method": "<java.lang.String: java.lang.String toUpperCase()>"}
  ],
  "edges": [
    {"from": "m0:n0", "to": "m0:n2", "kind": "flow", "category": "sequential", "detail": ""},
    {"from": "m0:n2", "to": "m1:n0", "kind": "call", "category": "call", "detail": ""},
    {"from": "m1:n1", "to": "m0:n2", "kind": "return", "category": "return", "detail": ""}
  ]
}
```

- **Ids**: `m{i}:n{j}` — method `i` in breadth-first discovery order (each method's new callees in
  sorted signature order), local node `j`; `n0` is always the entry, `n1` the exit. Opaque nodes are
  `o{k}`, one per signature, shared by every caller. Output is byte-identical across runs.
- **Node kinds**: `entry`, `exit`, `stmt`, `cond`, `return`, `throw`, `break`, `continue`, `yield`,
  `catch`, `finally`, `opaque`.
- **Source fields** (every non-opaque node): `sourcePath` (absolute), `fileName`, `startLine` /
  `endLine` (1-based; a statement split across lines reports both ends), `source` (the exact span,
  untruncated, original whitespace), `text` (display label: collapsed to one line, 120 characters
  max), `calls` (in evaluation order), `raises` (exception types the node may raise).
- **Which span a node covers**: the statement for `stmt`/`return`/`throw`/`break`/`continue`/`yield`;
  the parenthesised condition for `if`/`while`/`do`; the condition for `assert`; the whole
  `for (...)` header for loops; the selector for `switch`; the guard for a `when` guard; the
  `catch (...)` header; the `finally` keyword; the method header for `entry`; the closing brace for
  `exit`; the resource declaration for an implicit `close()`.
- **Optional fields**: `approximateSignature` (entry nodes), `continuation` (finally nodes: `normal`,
  `return`, `break`, `continue`, `yield`, `exception`), `synthetic: true` (nodes javac inserted with
  no source position — e.g. an implicit `super();`; their span is the enclosing constructor's
  header, or the class header when the constructor itself is synthetic).
- **Call kinds**: `invoke`, `new`, `implicit` (enhanced-`for` iterator calls, try-with-resources
  `close()`), `reference` (a method reference — named, but not linked: it runs elsewhere),
  `unresolved`. `deferredArg` marks a call with a lambda or method-reference argument.
- **Edge kinds**: `flow` (within a method), `call` (call site → callee entry or opaque node, one per
  target), `return` (callee exit → call site).
- **Edge categories** (`category`, always present; `detail` is `""` unless noted):

  | `category` | `kind` | Meaning | `detail` |
  |---|---|---|---|
  | `sequential` | flow | Ordinary fall-through to the next node | |
  | `true` / `false` | flow | Condition outcome (`if`, loop header, `when` guard, `assert`) | |
  | `next` | flow | Enhanced `for` enters its body | |
  | `case` | flow | `switch` selector to a case | the case labels, e.g. `2, 3` or `"a"` |
  | `default` | flow | `switch` default, or the implicit no-match edge | |
  | `exception` | flow | Exception path into a `catch`, or into a `finally`/`close()` copy | the exception type, e.g. `java.io.IOException` |
  | `throw` | flow | Uncaught exception leaving the method (to `exit`) | |
  | `call` | call | Call site to callee entry or opaque node | |
  | `return` | return | Callee exit back to the call site | |

Callees are **shared, not inlined** per call site, so the graph stays linear in the number of
reachable methods. Call/return is therefore not matched per site: anything that walks paths must
pair each `return` edge with the `call` it came through.

### Signatures

Signatures are SootUp format and **JVM-exact**, so they join with `buildcg`, `cfg-root` and the rest
of the pipeline: erased types, binary names (`Outer$Inner`), arrays as `T[]`, the synthetic enclosing
instance parameter of inner-class constructors, and `java.lang.String, int` on enum constructors.
Anonymous and local class constructors also receive captured variables, whose order javac chooses
internally; their entry nodes carry `approximateSignature: true`.

### Constructs

| Construct | Shape |
|---|---|
| Statement / local variable | `stmt` node |
| `if` | `cond` with the whole condition (`a && b` is one diamond); `T` / `F` |
| `while`, `for`, `do-while` | `cond` header; `T` into the body, `F` out; back edge to the header (to the update node for `for`); `do-while` loops back to the body's first node |
| Enhanced `for` | `cond` header `for (T x : expr)`, `next` into the body, `F` out; implicit `iterator()` / `hasNext()` / `next()` calls on the header |
| Labels | `break lbl` / `continue lbl` reach the labelled construct, including labelled non-loop blocks |
| `switch` statement | `cond` on the selector; one `case …` edge per case; `default` (or an implicit `default` to the join for a non-pattern switch without one); colon-style fall-through |
| Pattern / guarded cases | the guard is its own `cond`; `T` to the arm, `F` to the next case |
| Switch expression | expanded ahead of the statement that uses it: selector, arms, `yield`, joining at that statement |
| `try` / `catch` | `catch` nodes; typed exception edges (below) |
| `finally` | one copy per continuation (normal, return, break, continue, yield, exception) — every path in the graph is a real path |
| try-with-resources | resource declarations inside the try; `close()` in reverse order on every exit, before the catches |
| `synchronized` | a `stmt` for the lock, then the body |
| `assert c : m` | `cond`; `F` to `throw new AssertionError(m)` |
| Constructors | `super(...)` (explicit or javac's implicit one), then instance field initialisers and `{}` blocks in source order, then the body; skipped for `this(...)` constructors |
| `<clinit>` | static field initialisers (compile-time constants excluded) and static blocks, in source order; usable as `--root`, never a call target |
| Local classes, lambda bodies, anonymous class bodies | not descended into (their methods are separate declarations) |

**Exception edges.** A node raises the static type of a `throw`, the declared `throws` of each
call, `AssertionError` for a failed `assert`, and — for every executed call — `RuntimeException`
and `Error`. For each raised type `E`, catch clauses are tried in order: `E <: C` definitely catches
(edge, stop); `C <: E` may catch (edge, continue); otherwise skip. Uncaught, `E` runs the enclosing
`finally` / resource closes and continues outward, reaching `exit` with label `throw`. The
`RuntimeException`/`Error` every call may raise reaches handlers and cleanups but never adds an edge
straight from the raising node to `exit` — otherwise every call in every method would carry one.

### Dispatch

- Constructors, `static`, `private`, `final` methods, methods of `final` classes and `super.m()`
  calls bind to exactly the method javac chose.
- Otherwise: every concrete source class that is a subtype of the receiver's static type, and the
  method it would run (including inherited default methods, and following JVMS resolution: a
  superclass method beats an interface default).
- When the receiver's static type is a library type, the static target is kept (opaque) alongside
  any source implementors, so library implementations are not lost.

### Verification

`test-fixtures/tests/test_src_xcfg.sh` runs `src-xcfg` from every caller in the fixtures' `buildcg`
call graph and requires identical source-backed callee sets (`<clinit>` targets excluded). It pins
one documented divergence: for a class that extends a class *and* implements an interface whose
default method the superclass shadows, SootUp's CHA also offers the default method; JVMS resolution
— and `src-xcfg` — do not.
