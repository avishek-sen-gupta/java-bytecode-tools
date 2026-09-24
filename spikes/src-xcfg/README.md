# SPIKE: source-level interprocedural CFG (javac Trees API)

**Status: throwaway spike, not production.** Not wired into the build, the CLI, or the test suite.

## What it is

A single-file Java program that builds a cross-method CFG whose nodes are *Java source
statements*, not Jimple. It exists because the Jimple-level interprocedural CFG is full of
synthetic conditionals and temporaries (`&&` split into two ifs, string switch lowered to
`hashCode`/`equals`, enhanced-for lowered to iterator calls, `finally` duplicated) that do not map
back to source for a human reader.

- **Symbol resolution:** javac itself. `JavacTask.parse()` + `analyze()` runs full attribution;
  every call's `ExecutableElement` is exactly the method javac chose (overloads, generics, varargs,
  inherited/static-imported members). Signatures are emitted in SootUp format
  (`<pkg.Outer$Inner: ret name(p1,p2)>`), using binary names and erased types.
- **Dispatch:** CHA over javac's own type model — for a virtual/interface call, every concrete
  *source* class that is a subtype of the receiver's static type, and the override it would run
  (`Elements.overrides`). Static, private, final, constructor and `super.` calls are
  monomorphic.
- **CFG:** one node per source statement; one diamond per *whole* condition; loop, switch, try,
  labelled break/continue follow source structure.
- **Stitching:** from a root method, callee CFGs are pulled in on demand. Callees are referenced,
  not inlined. Anything without source (JDK, library JARs) is listed as `opaque`.

On the repo's `test-fixtures/src`, the callee sets and signatures matched `buildcg`'s CHA call
graph exactly (10/10 callers, 18/18 signatures).

## Does it recompile anything?

No bytecode is generated — `analyze()` stops before code generation. Only the `.java` files you pass
(`--src` / `--src-root`) are parsed and attributed. Everything on the classpath (`--cp` /
`--cp-dir`) is read as class-file *symbols* (signatures, hierarchy), not recompiled.

**Calls into JAR code are still resolved.** javac resolves every call against those symbols, so a
call into a JAR gets its exact signature, overload choice included (e.g. `xs.forEach(...)` resolves
to `<java.lang.Iterable: void forEach(java.util.function.Consumer)>`). What JAR-only code does
*not* get:

1. **A CFG for the callee's body** — there is no source; it is an `opaque` node, correctly named.
2. **Dispatch to JAR-only subclasses** — CHA enumerates source classes only, so an override that
   exists only in a JAR is not listed as a target. (Fixable: enumerate each JAR's class entries and
   load them via `elements.getTypeElement`; they would appear as opaque targets.)

Consequence: you can pass source only for the modules you care about and put the rest on the
classpath as JARs. It is faster, and calls into those JARs still resolve, but their bodies are
opaque and their subclasses invisible to dispatch.

## Prerequisites

- **A JDK 21+** (not a JRE — it needs `javax.tools.ToolProvider.getSystemJavaCompiler()`).
  Check: `java -version` and `javac -version` both work.
- Nothing else. No Maven build of this repo, no dependencies: it runs with the JDK's single-file
  source launcher.
- The target codebase must **compile**, and you need its **full compile classpath**. With missing
  JARs javac reports errors and the calls it cannot resolve **silently drop out of the graph** —
  treat a non-zero error count as an incomplete result.

## Running it

### 1. Smoke test on this repo (30 seconds)

From the repo root:

```bash
cd spikes/src-xcfg

# Synthetic file exercising the constructs Jimple lowers (&&/||, string switch, enhanced for,
# labelled continue, try/catch/finally, overloads, anonymous class, interface dispatch).
java SrcXcfgSpike.java --src demo-src --root 'demo.Stress#go' --out /tmp/stress

# The repo's fixtures: OrderController -> OrderService -> OrderRepository (interface) -> Jdbc impl.
java SrcXcfgSpike.java --src ../../test-fixtures/src \
  --root com.example.app.OrderController#handleGet --out /tmp/order
```

Expected stderr for the first one:

```
[spike] 1 source dirs, 1 files, classpath entries: 0
[spike] javac parse+attribute: ...s, 0 compile errors
[spike] indexed 15 method bodies, 7 classes
[spike] stitch: ...s, 12 methods with source, 4 opaque. Wrote /tmp/stress.json and /tmp/stress.dot
```

### 2. Build the target codebase's classpath

Pick whichever matches the target build.

**Maven** (multi-module): write each module's classpath, then merge and dedupe:

```bash
cd /path/to/target
mvn -q dependency:build-classpath -Dmdep.outputFile=cp.txt
cat $(find . -name cp.txt) | tr ':' '\n' | grep -v '^$' | sort -u | paste -sd: - > /tmp/target-cp.txt
find . -name cp.txt -delete          # do not leave these in the target tree
```

Do **not** add `-Dmdep.includeScope=compile`: it drops `provided`-scope JARs (servlet, EJB, AOP
APIs), which a Java EE codebase needs to compile — trying it on this repo left 13 errors, all in
modules with `provided` dependencies.

The reactor modules reference each other; they resolve from source as long as every module's
`src/main/java` is passed (step 3). You do not need the reactor's own JARs on the classpath.

**Gradle:** add a task printing `sourceSets.main.compileClasspath.asPath` and save its output.

**Deployed layout (WARs / EARs, `WEB-INF/lib`), no build available:** point `--cp-dir` at the
directories holding the JARs; it collects every `*.jar` recursively. `--cp-dir` repeats.

### 3. Run against the target

```bash
cd /path/to/java-bytecode-tools/spikes/src-xcfg

java -Xmx8g SrcXcfgSpike.java \
  --src-root /path/to/target \
  --cp "$(cat /tmp/target-cp.txt)" \
  --root 'com.acme.web.SomeController#handle' \
  --out ~/scratch/xcfg-handle
```

Options (all value-taking; repeatable ones may be given several times):

| Option | Repeatable | Meaning |
|---|---|---|
| `--src DIR` | yes | A source root (the directory containing the package tree). |
| `--src-root DIR` | yes | Walk `DIR` and use every `src/main/java` beneath it as a source root. Test sources are deliberately not picked up. |
| `--cp PATH` | yes | Classpath string (`:`-separated). |
| `--cp-dir DIR` | yes | Add every `*.jar` under `DIR` (recursive). |
| `--root SPEC` | no | `pkg.Class#method`, or a full SootUp signature `<pkg.Class: ret m(args)>`. If the method is overloaded, the `Class#method` form refuses and prints each candidate's full signature — re-run with one of them. Nested classes use `$`: `pkg.Outer$Inner#m`. |
| `--out PREFIX` | no | Writes `PREFIX.json` and `PREFIX.dot`. |
| `--encoding ENC` | no | Source encoding (default `UTF-8`). Legacy codebases are often `ISO-8859-1` / `Cp1252`; a wrong encoding shows up as `unmappable character` errors. |

`-Xmx`: javac holds every attributed tree in memory. Start at 8g for a large codebase; if it
OOMs, raise it or narrow the source roots.

**What counts as a source root.** Conventionally, the directory at the top of the package tree
(the one containing `com/`, `org/`, …) — in Maven, `<module>/src/main/java`, one per module. For
this spike the exact directory matters less than that: each `--src` directory is walked
recursively and javac is handed an explicit list of `.java` files, taking each file's package from
its `package` declaration, not its path. So `--src` may be any ancestor. What actually matters is
**which files end up included**:

- **Include** every module's main sources, plus any generated sources the code references (JAXB,
  WSDL stubs, annotation-processor output under `target/generated-sources`) — otherwise those
  references become compile errors.
- **Exclude** test sources (they need test-only JARs and do not belong in the graph) and duplicate
  copies of the same class (these produce "duplicate class" errors).

That is why `--src-root /path/to/repo` looks only for `src/main/java` directories: exactly one root
per module, main code only.

**Source-root layouts that `--src-root` misses** (e.g. `src/` directly, `JavaSource/`,
generated sources under `target/generated-sources`): pass those with `--src` explicitly. Generated
sources that the code references *must* be included, either as source or as a JAR on the
classpath, or those references become compile errors.

### 4. Check the run before looking at the graph

Read the stderr lines, in order:

1. `N source dirs, M files, classpath entries: K` — `M` should be about the number of `.java`
   files you expect. `0 files` means the source-root layout was missed (see above).
2. `javac parse+attribute: Ts, E compile errors` — **`E` must be 0** for a trustworthy graph. The
   first 10 errors are printed. `package x does not exist` / `cannot find symbol` = a JAR is missing
   from the classpath. Duplicate-class errors = the same class is under two source roots (e.g. a
   copied module); drop one root.
3. `indexed B method bodies, C classes`.
4. `stitch: ..., X methods with source, Y opaque` — `X` is the reachable source-backed methods.

### 5. Inspect the output

JSON shape:

```json
{
  "methods": {
    "<sig>": {
      "nodes": [ {"id": 0, "kind": "entry|exit|stmt|cond|return|throw|break|continue|catch|finally",
                  "line": 17, "text": "String order = repo.findById(id);",
                  "calls": [ {"static": "<declared sig>", "targets": ["<concrete sig>", ...],
                              "lambdaArg": true} ] } ],
      "edges": [ {"from": 3, "to": 4, "label": "T"} ]
    }
  },
  "opaque": ["<sig>", ...]
}
```

Edge labels: `T`/`F` (if, loop conditions), `next` (enhanced-for body), `case ...` / `default`
(switch), `exc` (statement in a try → catch), `throw` (uncaught throw → exit). Node `0` is always
entry, node `1` always exit.

```bash
# How many methods, and which
jq '.methods | keys | length' ~/scratch/xcfg-handle.json
jq -r '.methods | keys[]' ~/scratch/xcfg-handle.json

# Every polymorphic call (more than one target)
jq -r '.methods | to_entries[] | .key as $m | .value.nodes[] | .calls[]
       | select(.targets | length > 1) | "\($m)\n   \(.static) -> \(.targets | length) targets"' \
   ~/scratch/xcfg-handle.json

# One method's CFG, readable
jq -r --arg m '<com.acme.web.SomeController: void handle()>' \
   '.methods[$m].nodes[] | "\(.id)\t\(.kind)\t\(.line)\t\(.text)"' ~/scratch/xcfg-handle.json
```

Render (Graphviz). The DOT has one cluster per method and red dashed call edges. Fine for up to a
few dozen methods; beyond that, use the JSON:

```bash
dot -Tsvg ~/scratch/xcfg-handle.dot -o ~/scratch/xcfg-handle.svg && open ~/scratch/xcfg-handle.svg
```

## What to measure on the real codebase

1. Wall time of `javac parse+attribute` and `stitch`, and the peak `-Xmx` that worked.
2. Compile-error count after the classpath is complete (target: 0).
3. `methods with source` / `opaque` for a few real entry points.
4. Eyeball 3–4 method CFGs against their source: does every node correspond to a source line, and
   is anything missing?
5. Polymorphic call fan-out (query above): are the target counts plausible?
6. Optional cross-check: build `buildcg` for the same root on the bytecode and compare its
   `callees` for each caller against the source-backed targets here. On the fixtures this matched
   exactly.

## Known gaps (spike simplifications)

- `finally` is only on the normal-completion path; a `return`/exception inside the `try` does not
  route through it.
- `catch` edges come from every statement in the `try` that calls or throws, to every catch —
  no exception-type matching.
- `assert`, switch *expressions*, ternaries and `&&`/`||` stay inside one node (no internal
  branching). This is the intended reading shape, except switch expressions may deserve expansion.
- Lambdas and method references are not followed: the enclosing call is marked `lambdaArg`, and
  the body is opaque.
- Implicit calls (`iterator()`/`hasNext()`/`next()` of an enhanced for, `close()` of
  try-with-resources, string concatenation, boxing) are not listed. javac-inserted `super()` calls
  *are*, because they are in the attributed tree.
- CHA covers source classes only. A subclass that exists only in a JAR is not a dispatch target —
  it would be opaque anyway.
- Field initialisers and instance-initialiser blocks (which javac copies into every constructor)
  are not in constructor CFGs.
- `do-while` back-edge wiring is heuristic and untested.

## Confidentiality

Output generated from a client codebase **stays out of this repository**: write `--out` to a
scratch directory, and do not commit JSON/DOT/SVG or snippets from it. Report findings
generically.
