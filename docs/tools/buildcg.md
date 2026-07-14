# buildcg — Build Call Graph

Scans all project classes matching the prefix, extracts invoke statements, and records caller-to-callee edges. Resolves polymorphic dispatch by mapping interfaces to concrete implementations.

**Invocation:** `scripts/bytecode.sh [--prefix <pkg>]... <classpath> buildcg [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--output <file>` | no | Write JSON to file instead of stdout |
| `--from <FQCN>` | no | Entry-point class. When omitted, CHA is seeded from every non-abstract project method (whole-program). Requires exactly one of `--from-method` or `--from-line`. |
| `--from-method <name>` | no | Entry-point method name. Requires `--from`. Exclusive with `--from-line`. |
| `--from-line <n>` | no | Any source line within the entry-point method. Requires `--from`. Exclusive with `--from-method`. |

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

- `seededFrom` — **present only when `--from` was used**; the list of root signature(s) CHA was
  seeded from (currently always exactly one root). **Absent means whole-program** — omitted rather
  than an empty array, so that whole-program output stays byte-identical to before this field
  existed. A rooted graph is only valid for queries rooted at an entry in `seededFrom` --
  verbatim membership, not reachability; see "and what a rooted graph CANNOT do" below.
  `cfg-index --from` refuses any other root against it rather than silently returning an empty
  index.
- `callees` — map from caller signature to list of callee signatures
- `callsites` — map from caller signature → callee signature → a sorted list of `{stmtId, line}`
  objects, **one per invoke statement**. Keyed by the same CHA-resolved target signature space as
  `callees`, but unlike `callees`, `callsites` is **not** project-filtered — it also carries call
  sites whose target is a library method outside `--prefix`. buildcg's output (including
  `callsites`) is byte-identical across repeated runs on the same input.
- **A call site is an invoke statement, not a `(callee, line)` pair.** `stmtId` is the same
  `<method-signature>#sN` id `cfg-index` assigns to every statement (see cfg-index.md), and the
  same id the DuckDB `invocation` table already keys on. Two invokes of the *same* callee on the
  *same* source line (e.g. `foo(a); foo(b);` written on one line) are recorded as **two** entries
  sharing one `line` but with distinct `stmtId`s — not collapsed into one. Two invokes of the same
  callee on two *different* lines also yield two entries, each with its own `stmtId` and `line`.
- `stmtId` and `line` are **independent**, and **either may be ABSENT — as an omitted key, never
  as a sentinel**. There is no `"stmtId": ""` and no `"line": 0`; a value that reads as valid is
  not a way of saying "missing". This matches `cfg-index`'s `children[]`, which omits
  `callSiteStmtId` / `callSiteLine` the same way — one convention across the pipeline.
  - **no `stmtId`** — the invoke statement is in code the reachable block graph never reaches
    (e.g. an unreached catch handler). SootUp's linearised statement list is a superset of its
    block graph, so such a statement has no block and therefore no id. It may still carry a real
    `line`. `cfg-index` still records a child for it; it just cannot hang a drilldown edge off a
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
    --from com.example.OrderService --from-method processOrder \
    --output rooted-cg.json

bytecode --prefix com.example. build/classes cfg-index \
    --call-graph rooted-cg.json \
    --from com.example.OrderService --from-method processOrder \
    --cfg-output rooted.json
```

Loading the classpath is still required (~0.5 s): virtual dispatch resolution is only sound with a
complete type hierarchy. Seeding CHA from *all methods* is what is unnecessary.

### `seededFrom` — and what a rooted graph CANNOT do

A rooted `callgraph.json` carries `"seededFrom": ["<sig>"]`. **An absent key means whole-program**,
so every existing call graph stays valid.

A root-seeded graph holds only what its seed root reaches. It has the same schema as a whole-program
graph, so a consumer given the wrong question would return well-formed, plausible, **silently
truncated** output. Consumers therefore **refuse**:

- **`cfg-index --from Y`** against a graph seeded from X → error naming both roots.
- **`cfg-index`** with no `--from` (whole-program mode) against any root-seeded graph → error.
  There is no single root that would make "every method" a sound question.
- **`calltree --from`** against a root not in `seededFrom` → error naming both roots.
- **`calltree --to`** (backward queries) → error. They need a whole-program graph, and no
  approximation is offered.
- **`jspmap`** → error naming the first EL-derived entry point not in `seededFrom`. jspmap's roots
  come from JSP EL expressions, so a rooted graph almost never covers all of them.
- **`cfg-ui`** (`cfg_lookup.load_callgraph_index`) → error at startup. cfg-ui is inherently a
  whole-program browser: any class, any method.

The rule is that your root must appear **verbatim in `seededFrom`** — not merely be *reachable* in
the graph. A method CHA explored but which has no callees is absent from `callees`, and so is a
method CHA never explored: the two are indistinguishable in the output, so a reachability check
would silently pass the second case. This is cheap to obey, because a rooted rebuild costs ~1 s.

## Notes

- Rebuild whenever compiled classes change
- Required by: [cfg-index](cfg-index.md), [calltree](calltree.md), [jspmap](jspmap.md)
- Runs SootUp's CHA (Class Hierarchy Analysis) — CHA precision over RTA is intentional for
  DI-heavy codebases; see `docs/superpowers/specs/2026-05-26-rta-callgraph-design.md`. Without
  `--from`, it's seeded from every non-abstract project method (whole-program); with `--from`,
  it's seeded from that one root instead, which produces a forward call tree identical to
  whole-program restricted to what's reachable from the root (verified on jdtcore: 0 missing, 0
  extra across several roots). The classpath is still fully loaded either way — CHA resolves a
  virtual call by enumerating subtypes of the declared receiver type, so the type hierarchy has to
  be complete regardless of how many entry points are seeded.
  - **CHA itself is dramatically cheaper when rooted** (on jdtcore, 17.3s → 1.1s), and once the
    per-method body scan (source line ranges, bridge detection) was also restricted to the
    reachable set — rooted `methodLines` holds 52 entries against 15,165 whole-program — the
    savings carry through to total `buildcg` wall time too: **19.4s whole-program → 1.93s
    rooted** (~10x) on jdtcore, not the ~2x this section previously (incorrectly) claimed, from
    before the body-scan restriction landed. `--from` is now a straightforward win whenever only a
    rooted answer is needed.
- For very large classpaths (100,000+ classes), the default `-Xmx8g` heap may not be enough.
  Override it with `BYTECODE_JAVA_OPTS`, e.g.:
  ```bash
  BYTECODE_JAVA_OPTS="-Xss4m -Xmx32g -XX:+UseG1GC" scripts/bytecode.sh --prefix com.example. <classpath> buildcg --output callgraph.json
  ```
  Progress is logged periodically (every 10,000 type-hierarchy lookups) during the CHA phase, so a
  long-running build can be observed instead of appearing to hang. Each line reports both
  cumulative and since-last-log ("window") stats — the window figures are what show whether the
  run is speeding up or slowing down, without having to diff consecutive cumulative numbers by
  hand:
  ```
  [buildcg] subtypesOf: 60000 calls total, 57109 cache hits (~8% of types resolved) | window: 10000 calls, 476 misses, 95% hit rate, 118234ms | 712045ms total elapsed
  ```
  A final line is also logged immediately once CHA's worklist drains, covering any calls made
  since the last periodic line — otherwise a partial tail window (fewer than 10,000 calls since
  the last log) would go unreported, and the run would appear to jump straight from some
  intermediate percentage to `CHA complete`. Note the `~N% of types resolved` figure is measured
  against every class on the classpath, not just types actually dispatched through virtual/
  interface calls, so it's expected to plateau well below 100% — CHA finishes when its worklist
  drains, not when that percentage reaches any particular value.
- **Measured impact**: a run against a ~hundreds-of-thousands-of-classes codebase that previously
  hadn't finished after 2 days (SootUp's per-call-site `subtypesOf` resolution with no caching,
  once the classpath had a small number of interfaces called from very many sites) completed in
  ~4,000s (~67 minutes) after the `subtypesOf` memoization landed — at least a ~43x speedup, likely
  more since the old run was killed rather than allowed to finish.
- **Considered but not implemented**: pruning classpath entries before resolution, since
  `BytecodeTracer.getProjectClasses()` currently resolves every class on the *entire* classpath
  (JDK + all dependency jars, not just `--prefix`-matched classes) before filtering — see
  `view.getClasses()` in `BytecodeTracer.java`. The idea was a cheap filename-only pre-scan of each
  classpath jar/directory to drop entries provably irrelevant to the project's type hierarchy
  (stale/duplicate jars, source/javadoc jars, unrelated tool jars), without touching entries that
  might supply a superclass or interface to project code. Deferred as too risky to do
  speculatively — no SootUp hook exists for it, and getting the "provably irrelevant" heuristic
  wrong could silently corrupt CHA's precision. Given the measured impact above, this is not
  currently needed; revisit only if a future run is still unacceptably slow after the
  `subtypesOf` caching fix.
- **Diamond-shaped hierarchy fix**: SootUp's own `ViewTypeHierarchy.subtypesOf` re-walks a type's
  entire subtree once per incoming path when a type is reachable via more than one path (e.g. an
  interface extended by two other interfaces that are both implemented by the same class), with no
  deduplication — this compounds with hierarchy depth/branching and, combined with recursive
  `Stream.concat` nesting, made specific (uncached) misses pathologically slow even after the
  memoization above. `CachingTypeHierarchy.subtypesOf` now computes results via its own
  breadth-first traversal of `directSubtypesOf`, with a `HashSet` visited-set, instead of calling
  the delegate's `subtypesOf` at all — same node-set, same edge-following rules per vertex type
  (interface vs. class), just deduplicated and non-recursive.
- **Per-type diagnostics**: two log lines, independent of the periodic progress summary, exist to
  identify *which* specific types are expensive, since a high aggregate cache-hit rate can still
  hide minutes of wall-clock time buried in one or two types:
  - `[buildcg] slow subtypesOf miss: <type> -> N subtypes in Xms` — any individual (uncached)
    `subtypesOf` resolution slower than 200ms.
  - `[buildcg] large subtypesOf result: <type> -> N subtypes` — any resolved type with 500+
    subtypes, regardless of how fast it resolved. This one matters even when no slow-miss line
    appears: `subtypesOf` is cached per type, but SootUp CHA's `resolveAllCallTargets` (the code
    that consumes its result) is not cached at all — it re-does a `getMethod` lookup per candidate
    on *every* call site targeting that type, even when the candidate list itself came from cache.
    A type with a large subtype set can dominate wall-clock time through that uncached downstream
    cost alone.
- **Classpath composition can dominate everything above**: on a ~53,000-project-class codebase
  transpiled from COBOL (depending on Maven modules that reproduce COBOL runtime behavior in
  Java), a run with those infrastructure modules included in the classpath argument took 78
  minutes to resolve just the first 2% of estimated types (with no individual slow-miss or
  large-result line ever firing — the cost was spread across many call sites via the uncached
  `resolveAllCallTargets` path above, not concentrated in one type). Removing those infrastructure
  modules' jars/directories from the classpath argument entirely — not merely excluding them via
  `--prefix`, which only filters the entry-point/output scope *after* the full classpath has
  already been resolved into the type hierarchy — let the same analysis complete in full in
  ~4,613s (~77 minutes), roughly the same wall-clock time the old classpath needed for 2% alone.
  If a generated/transpiled codebase depends on shared infrastructure modules that define
  interfaces implemented by a very large fraction of the codebase, excluding those modules from
  the classpath (when the analysis doesn't need call edges into them) is worth trying before
  reaching for any of the fixes above.
