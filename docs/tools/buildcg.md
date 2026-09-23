# buildcg — Build Call Graph

Scans all project classes matching the prefix, extracts invoke statements, and records caller-to-callee edges. Resolves polymorphic dispatch by mapping interfaces to concrete implementations.

**Invocation:** `scripts/bytecode.sh [--prefix <pkg>]... <classpath> buildcg [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--output <file>` | no | Write JSON to file instead of stdout |
| `--from <spec>` | no | A root method, named a full signature `<C: R m(A)>`, a class and method `C#methodName`, or a class and any line inside it `C:lineNumber`. Repeatable. |
| `--class <FQCN>` | no | A root class, standing for every non-abstract method it declares with a body. Repeatable. |
| `--dispatch-scope <all\|project>` | no | Which receiver types get virtual-call subtype expansion. `project` expands only types matching `--prefix`, and requires at least one `--prefix`. Default `all`. See [Restricting dispatch](#restricting-dispatch). |

## Input

Compiled `.class` files on the classpath. No prior tool output required.

## Output Schema

```json
{
  "seededFrom": ["<com.example.app.OrderController: void handleGet()>"],
  "callees": {
    "<com.example.app.OrderController: void handleGet()>": [
      "<com.example.app.OrderService: void processOrder()>"
    ]
  },
  "callsites": {
    "<com.example.app.OrderController: void handleGet()>": {
      "<com.example.app.OrderService: void processOrder()>": [
        {"stmtId": "<com.example.app.OrderController: void handleGet()>#s3", "line": 42},
        {"stmtId": "<com.example.app.OrderController: void handleGet()>#s7"},
        {"line": 1066}
      ],
      "<com.example.app.OrderRepository: void save()>": [
        {"stmtId": "<com.example.app.OrderController: void handleGet()>#s9", "line": 51,
         "declaredOnly": true}
      ]
    }
  },
  "methodLines": {
    "<com.example.app.OrderController: void handleGet()>": {
      "lineStart": 10,
      "lineEnd": 25
    }
  }
}
```

- `seededFrom` — **present only when `--from` or `--class` was used**; the resolved root
  signatures CHA was seeded from. **Absent means
  whole-program** — omitted rather than an empty array, so that whole-program output stays
  byte-identical to before this field existed. A seeded graph is only valid for queries rooted at
  an entry in `seededFrom` — verbatim membership, not reachability; see "and what a rooted graph
  CANNOT do" below.
  `cfg-root --from` refuses any other root against it rather than silently returning an empty
  index.
- `callees` — map from caller signature to list of callee signatures
- `callsites` — map from caller signature → callee signature → a sorted list of `{stmtId, line}`
  objects, **one per invoke statement**. Keyed by the same CHA-resolved target signature space as
  `callees`, but unlike `callees`, `callsites` is **not** project-filtered — it also carries call
  sites whose target is a library method outside `--prefix`. buildcg's output (including
  `callsites`) is byte-identical across repeated runs on the same input.
- `declaredOnly` — **present only when true.** The target is the signature the invoke instruction
  *names*, not one CHA resolved to. Every virtual and interface dispatch records its declared
  target alongside whatever CHA found, so the flag means "as written", **not** "unimplemented". A
  dispatch whose declared target is also the resolved one — an ordinary virtual call on a concrete
  class — stays a single unflagged entry.

  **A target whose every call site carries the flag is one nothing on the classpath implements.**
  CHA is defined over runtime targets, so an interface with no implementor resolves to the empty
  set; before this field such an invoke left no trace anywhere, and a caller of a mapper whose
  implementation is generated at runtime looked identical to one that made no call. That query —
  every `declaredOnly`, and the target absent from `methodLines` — is how a consumer finds a call
  into something built at runtime:

  ```bash
  jq '[.callsites | to_entries[] | .value | to_entries[]
       | select(all(.value[]; .declaredOnly)) | .key] | unique' callgraph.json
  ```

  Library interfaces the container implements — `HttpSession`, `HttpServletRequest`,
  `org.springframework.ui.Model` — answer this query for the same reason, so filter by `--prefix`
  when only the project's own runtime-generated calls are wanted.

- **A call site is an invoke statement, not a `(callee, line)` pair.** `stmtId` is the same
  `<method-signature>#sN` id `cfg-root` assigns to every statement (see cfg-root.md). Two invokes
  of the *same* callee on the *same* source line (e.g. `foo(a); foo(b);` written on one line) are
  recorded as **two** entries sharing one `line` but with distinct `stmtId`s — not collapsed into
  one. Two invokes of the same callee on two *different* lines also yield two entries, each with
  its own `stmtId` and `line`.
- `stmtId` and `line` are **independent**, and **either may be ABSENT — as an omitted key, never
  as a sentinel**. There is no `"stmtId": ""` and no `"line": 0`; a value that reads as valid is
  not a way of saying "missing". This matches `cfg-root`'s `children[]`, which omits
  `callSiteStmtId` / `callSiteLine` the same way — one convention across the pipeline.
  - **no `stmtId`** — the invoke statement is in code the reachable block graph never reaches
    (e.g. an unreached catch handler). SootUp's linearised statement list is a superset of its
    block graph, so such a statement has no block and therefore no id. It may still carry a real
    `line`. `cfg-root` still records a child for it; it just cannot hang a drilldown edge off a
    block that does not exist. 8 such call sites on jdtcore.
  - **no `line`** — a synthetic, bridge, or compiler-generated statement with no source position.
    It **is** in a block, so it still has a `stmtId` and still gets a drilldown edge; only the
    line is unknown. 1,142 such call sites on jdtcore.
- The call-site list is ordered by `(line, stmtId)`, nulls last. **This order is for readability
  and carries no meaning.** Do not assume the first entry is the lowest line, or anything else
  about position — a consumer that did exactly that produced 14,039 wrong line numbers on jdtcore
  when the sort key changed underneath it.
- `methodLines` — map from method signature → `{lineStart, lineEnd}` source line range

## Examples

```bash
# Write to file
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json

# Stream to stdout
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg > callgraph.json

# Inspect a few callers
jq '.callees | to_entries[:5]' callgraph.json

# Inspect callsite lines for one method (each callee maps to a list of lines)
jq '.callsites["<com.example.app.OrderController: void handleGet()>"]' callgraph.json
```

## Rooted mode (root-seeded CHA)

With `--from`, buildcg seeds CHA from a single root instead of every non-abstract project method.
CHA's cost tracks the **reachable set**, not the seed count, so this is dramatically cheaper — and
the forward call tree is **identical** to whole-program restricted to what the root reaches
(verified independently on jdtcore: 0 missing, 0 extra, 0 differing callee lists, 0 differing call
sites).

Measured on jdtcore, rooted at `Main.configure`:

| | whole-program | rooted | ratio |
|---|---|---|---|
| `buildcg` wall time | 19.4s | 1.93s | ~10x |
| CHA construction alone | 17.3s | 1.1s | — |
| `callees` (callers) | 10,798 | 35 | — |
| `methodLines` (methods) | 15,165 | 52 | — |

The classpath load itself (~0.5s) is unchanged either way — see below.

```bash
bytecode --prefix com.example. build/classes buildcg \
    --from com.example.OrderService#processOrder \
    --output rooted-cg.json

bytecode --prefix com.example. build/classes cfg-root \
    --call-graph rooted-cg.json \
    --from com.example.OrderService#processOrder \
    --cfg-output rooted.json
```

Loading the classpath is still required (~0.5 s): virtual dispatch resolution is only sound with a
complete type hierarchy. Seeding CHA from *all methods* is what is unnecessary.

### Seeding from many roots

An application whose entry points are a framework's business has hundreds of them and no `main()`.
Both root options repeat and **add up**, so you seed from as many as you need in one run:

```bash
scripts/bytecode.sh --prefix com.example. "$CP" buildcg \
  --class com.example.app.ReportAction \
  --class com.example.app.OrderController \
  --from '<com.example.app.Batch: void run()>' \
  --output cg.json
```

`--class` is the useful shorthand when the container is what calls in: you know which classes are
yours, but not which of their methods the framework picks. Roots are de-duplicated in order, and
the resolved signatures land in `seededFrom`, so a consumer can tell what the graph was seeded from
and refuse a query about a method never in scope.

A root matching nothing is a **warning**, not a failure — root lists are normally generated, and one
dead entry must not sink the run. Only an entirely empty resolution is an error.

There is no file form. Both options repeat, so a generated list is a shell expansion at the call
site rather than a format this tool has to parse.

### `seededFrom` — and what a rooted graph CANNOT do

A rooted `callgraph.json` carries `"seededFrom": ["<sig>"]`. **An absent key means whole-program**,
so every existing call graph stays valid.

A root-seeded graph holds only what its seed root reaches. It has the same schema as a whole-program
graph, so a consumer given the wrong question would return well-formed, plausible, **silently
truncated** output. Consumers therefore **refuse**:

- **`cfg-root --from Y`** against a graph seeded from X → error naming both roots.
- **`calltree --from`** against a root not in `seededFrom` → error naming both roots.
- **`calltree --to`** (backward queries) → **answered, scoped**: the callers among what the seed
  roots reach. The output's `metadata.seededFrom` records the roots and stderr says the callers
  are limited to them, so the answer is never mistaken for a whole-program one. With `--from` a
  seed root as well, the answer is complete: every path from that root lies inside the graph.
- **`jspmap`** → error naming the first EL-derived entry point not in `seededFrom`. jspmap's roots
  come from JSP EL expressions, so a rooted graph almost never covers all of them.
- **`cfg-ui`** (`cfg_lookup.load_callgraph_index`) → error at startup. cfg-ui is inherently a
  whole-program browser: any class, any method.

The rule is that your root must appear **verbatim in `seededFrom`** — not merely be *reachable* in
the graph. A method CHA explored but which has no callees is absent from `callees`, and so is a
method CHA never explored: the two are indistinguishable in the output, so a reachability check
would silently pass the second case. This is cheap to obey, because a rooted rebuild costs ~1 s.

### `seededTo` — backward slices, and the three graph states

[`buildcg-to`](buildcg-to.md) answers the opposite question from `--from`/`--class`: instead of
"what does this root reach?" it asks "what reaches this target?", by inverting CHA's resolution
rule instead of running CHA forward. Its output carries `"seededTo": ["<sig>", ...]` — the targets
the slice was built for — and holds **path edges only**: edges that lie on some path to a target,
not a method's full callee set. `seededFrom` and `seededTo` never appear together on the same
graph; a graph claiming both is rejected at write time.

| `seededFrom` | `seededTo` | Meaning | Forward queries (`calltree --from`, `cfg-root`, `jspmap`, `cfg-ui`) | Backward queries (`calltree --to`) |
|---|---|---|---|---|
| absent | absent | whole-program | any root | any target |
| present | absent | forward slice from those roots | only a root in `seededFrom` | any target, callers limited to the seeds' reach |
| absent | present | backward slice to those targets | refused | any method present in `callees` |

The backward-query rule is **presence in `callees`, not presence in `seededTo` itself** — a
`seededTo` graph is complete for any query rooted at a method it knows about: if `M` is in the
slice, `M` reaches a target, so every caller of `M` also reaches that target and is in the slice
too. A rendering of a backward-sliced graph always announces itself, since the callees shown are
not any method's full set: [`frames-print`](frames-print.md) prints
`backward slice — non-path calls omitted` once in the header of its output whenever any node in
the graph carries the annotation.

A backward slice covers static-initialiser edges too: SootUp draws those from a field read, a
static call or a `new` rather than from an invoke, and `buildcg-to` inverts that path as well as
invoke resolution. A caller that reaches its target only by triggering some class's `<clinit>` is
found.

## Restricting dispatch

CHA's cost is the sum of subtype-set sizes over all call sites, and the large sets are
library-rooted: a call on `java.io.Serializable` resolves to five figures' worth of types on a
corpus classpath, and each one is a receiver whose matching method becomes an edge. Those are also
the edges worth least — "reachable" degenerates to "present", and a reachability question can no
longer be answered at all.

`--dispatch-scope project` answers EMPTY for any receiver type outside `--prefix`, without walking
the hierarchy graph at all — the traversal, not the returned list, is where the cost is. Types
inside the project expand and cache exactly as before, so a project-only classpath produces the
same graph either way.

```bash
scripts/bytecode.sh --prefix com.example. "$CP" buildcg \
  --dispatch-scope project --output cg.json
```

**What it loses:** a project class reached *only* as an implementation of a library interface — a
framework callback, typically. Seed such classes as entry points (`--class`) instead; that is the
sound fix, since the framework really does call them from outside the program.

Out-of-scope answers are counted separately from hits and misses in the progress log
(`N out of dispatch scope`), so the hierarchy statistics still distinguish what the cache did from
what scoping did.

## Notes

- Rebuild whenever compiled classes change. Required by [cfg-root](cfg-root.md),
  [calltree](calltree.md), [jspmap](jspmap.md).
- Runs SootUp's CHA. CHA's precision over RTA is intentional for DI-heavy codebases — see
  `docs/superpowers/specs/2026-05-26-rta-callgraph-design.md`.

### Heap and progress

For very large classpaths (100,000+ classes) the default `-Xmx8g` is not enough:

```bash
BYTECODE_JAVA_OPTS="-Xss4m -Xmx32g -XX:+UseG1GC" \
  scripts/bytecode.sh --prefix com.example. <classpath> buildcg --output callgraph.json
```

Progress is logged every 10,000 type-hierarchy lookups, so a long run can be observed rather than
appearing to hang:

```
[buildcg] subtypesOf: 60000 calls total, 57109 cache hits (~8% of types resolved) | window: 10000 calls, 476 misses, 95% hit rate, 118234ms | 712045ms total elapsed
```

- The **window** figures are the useful ones: they show whether the run is speeding up or slowing
  down, without diffing consecutive cumulative numbers by hand.
- A final line is logged as soon as CHA's worklist drains, covering the partial tail window — so
  the run does not appear to jump from some intermediate percentage straight to `CHA complete`.
- `~N% of types resolved` is measured against every class on the classpath, not just types actually
  dispatched through, so it plateaus well below 100%. CHA finishes when its worklist drains, not
  when that number reaches anything in particular.

### Performance

- **`subtypesOf` memoization** is what makes large runs finish at all. A run against a
  hundreds-of-thousands-of-classes codebase had not completed after 2 days without it; with it,
  ~4,000s (~67 min) — at least ~43x, likely more, since the old run was killed rather than allowed
  to finish.
- **Diamond hierarchies.** SootUp's `ViewTypeHierarchy.subtypesOf` re-walks a type's whole subtree
  once per incoming path, with no deduplication — pathological for an interface reachable through
  several others, and compounded by recursive `Stream.concat` nesting.
  `CachingTypeHierarchy.subtypesOf` instead runs its own breadth-first traversal of
  `directSubtypesOf` with a visited set: same node set, same per-vertex edge rules, deduplicated
  and non-recursive.
- **Per-type diagnostics** identify *which* types are expensive, since a high aggregate hit rate
  can still hide minutes buried in one or two of them:
  - `slow subtypesOf miss: <type> -> N subtypes in Xms` — any uncached resolution over 200ms.
  - `large subtypesOf result: <type> -> N subtypes` — any type with 500+ subtypes, however fast it
    resolved. This one matters even with no slow-miss line: `subtypesOf` is cached per type, but
    CHA's `resolveAllCallTargets` is not cached at all, and re-does a `getMethod` lookup per
    candidate at *every* call site targeting that type.
- **Classpath composition can dominate all of the above.** On a ~53,000-project-class transpiled
  codebase depending on runtime-emulation modules, a run with those modules on the classpath spent
  78 minutes resolving the first 2% of types — with no slow-miss or large-result line ever firing,
  because the cost was spread across many call sites via the uncached `resolveAllCallTargets` path.
  Dropping those jars from the classpath argument let the whole analysis finish in ~77 minutes.
  `--prefix` does **not** achieve this: it filters scope *after* the full classpath has been
  resolved into the type hierarchy. `--dispatch-scope project` is the cheaper first thing to try.
- **Considered, not implemented:** pre-pruning classpath entries before resolution
  (`BytecodeTracer.getProjectClasses()` resolves every class on the entire classpath before
  filtering). No SootUp hook exists for it, and a wrong "provably irrelevant" heuristic would
  silently corrupt CHA's precision. Not currently needed; revisit only if a run is still
  unacceptable after the above.
