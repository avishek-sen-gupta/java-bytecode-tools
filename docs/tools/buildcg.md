# buildcg — Build the call graph

Which methods call which? `buildcg` builds the CHA call graph that `cfg-root`, `calltree` and
`jspmap` all start from — whole-program by default, or seeded from chosen roots.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
jq '.callees["<com.example.app.OrderService: java.lang.String processOrder(int)>"]' callgraph.json

# Seed from entry points instead of every method — much cheaper on a large codebase
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg \
  --from com.example.app.OrderService#processOrder --class com.example.app.OrderController \
  --output rooted-callgraph.json
```

## Options

| Option | Meaning |
|---|---|
| `--output <file>` | Write JSON here instead of stdout. |
| `--from <method>` | Seed from this method: `<C: R m(A)>`, `C#method`, or `C:line`. Repeatable. |
| `--class <FQCN>` | Seed from every non-abstract method this class declares. Repeatable; adds to `--from`. |
| `--dispatch-scope <all\|project>` | `project` skips subtype expansion for receiver types outside `--prefix` (needs a `--prefix`). Default `all`. |

With neither `--from` nor `--class`, every non-abstract project method is a seed (whole-program).
A seed that matches nothing is a warning; only an entirely empty set of seeds is an error.

## Output

- `callees` — caller signature → callee signatures (project methods only).
- `callsites` — caller → callee → one `{stmtId, line}` per invoke statement, library callees
  included. Either field may be absent (never a sentinel).
- `methodLines` — signature → `{lineStart, lineEnd}`.
- `seededFrom` — present only for a seeded graph: the resolved roots. Absent means whole-program.

Find calls into code that nothing on the classpath implements (e.g. runtime-generated mappers):

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
jq '[.callsites | to_entries[] | .value | to_entries[]
     | select(all(.value[]; .declaredOnly)) | .key] | unique' callgraph.json
```

## Known limitations

- **A seeded graph answers fewer questions.** Forward queries must start at a root listed in
  `seededFrom`; consumers refuse anything else rather than return a truncated answer. See
  [`seededFrom` — and what a rooted graph CANNOT do](#seededfrom--and-what-a-rooted-graph-cannot-do).
- **`--dispatch-scope project` drops classes reached only as a library interface's
  implementation** (framework callbacks). Seed those classes with `--class` instead.
- **`--prefix` does not shrink the classpath load.** Every class on the classpath is resolved into
  the type hierarchy before filtering; drop irrelevant jars from the classpath argument instead.
- **Lambdas and method references have no incoming edges.** `invokedynamic` call sites are
  dropped, so nothing points to a lambda body (`lambda$make$0`) or a method-reference target: not
  the method that creates it, nor the call that eventually runs it. In whole-program mode such a
  body is still a node, because every project method is an entry point; in a rooted graph it is
  absent unless something else calls it. SootUp 2.0.0's pointer analysis skips `invokedynamic`
  too, so it offers no workaround.
- **Rebuild whenever compiled classes change** — the graph is a snapshot.

## Related tools

- [`buildcg-to`](buildcg-to.md) — only the methods that can reach given targets, built faster.
- [`calltree`](calltree.md), [`cfg-root`](cfg-root.md), [`jspmap`](jspmap.md) — consume the graph.
- Recipes: [who calls X](../recipes.md#who-calls-x--what-does-x-reach),
  [running on a real codebase](../recipes.md#running-on-a-real-codebase).

## Details

### Output schema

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
    "<com.example.app.OrderController: void handleGet()>": {"lineStart": 10, "lineEnd": 25}
  }
}
```

- **A call site is an invoke statement, not a `(callee, line)` pair.** Two calls to the same
  callee on one line are two entries with distinct `stmtId`s. `stmtId` is the same
  `<signature>#sN` id `cfg-root` assigns.
- **No `stmtId`** — the invoke sits in code the block graph never reaches (e.g. an unreached
  catch handler); it may still carry a `line`. **No `line`** — a synthetic or bridge statement;
  it still has a `stmtId`. One convention across the pipeline: absent key, never `""` or `0`.
- **`declaredOnly: true`** — the target is the signature the invoke *names*, recorded alongside
  whatever CHA resolved. It means "as written", not "unimplemented"; a target whose *every* call
  site carries it is one nothing on the classpath implements. Container-implemented library
  interfaces (`HttpSession`, …) also match, so filter by your prefix.
- **List order is for readability only** (`line`, then `stmtId`, nulls last). Do not read meaning
  into position.
- Output is byte-identical across repeated runs on the same input.

### Rooted mode (root-seeded CHA)

CHA's cost tracks the reachable set, not the number of seeds. Seeding from your entry points
gives the same forward call tree as whole-program restricted to what the roots reach (verified on
jdtcore: 0 missing, 0 extra, 0 differing call sites), much faster:

| jdtcore, rooted at `Main.configure` | whole-program | rooted |
|---|---|---|
| `buildcg` wall time | 19.4s | 1.93s |
| CHA construction | 17.3s | 1.1s |
| callers in `callees` | 10,798 | 35 |
| methods in `methodLines` | 15,165 | 52 |

The classpath still loads fully (~0.5s): resolving a virtual call needs the complete type
hierarchy. `--class` suits framework entry points: you know your classes, not which methods the
container calls. Seeds are de-duplicated in order. There is no file form — generate the repeated
options in the shell.

### `seededFrom` — and what a rooted graph CANNOT do

A seeded graph has the whole-program schema but holds only what its seeds reach, so a wrong
question would get a plausible, silently truncated answer. Consumers refuse instead:

- `cfg-root --from Y` against a graph seeded from X → error naming both.
- `calltree --from` with a root not in `seededFrom` → error naming both.
- `calltree --to` → answered, but scoped to callers among what the seeds reach; the output's
  `metadata.seededFrom` and a stderr note say so. With `--from` a seed as well, it is complete.
- `jspmap` → error naming the first EL entry point not in `seededFrom`.

Your root must appear **verbatim in `seededFrom`**, not merely be reachable: a method CHA explored
with no callees and a method it never explored are both absent from `callees`, so a reachability
check would wrongly pass the second. A rooted rebuild costs ~1s.

### `seededTo` — backward slices, and the three graph states

[`buildcg-to`](buildcg-to.md) inverts CHA to answer "what reaches this target?". Its output
carries `seededTo` and holds only edges on some path to a target. A graph never carries both
keys.

| `seededFrom` | `seededTo` | Graph | Forward queries (`calltree --from`, `cfg-root`, `jspmap`) | Backward queries (`calltree --to`) |
|---|---|---|---|---|
| absent | absent | whole-program | any root | any target |
| present | absent | forward slice | only a root in `seededFrom` | any target, callers within the seeds' reach |
| absent | present | backward slice | refused | any method present in `callees` |

A backward slice is complete for any method in it: if `M` reaches a target, so does every caller
of `M`. [`frames-print`](frames-print.md) prints `backward slice — non-path calls omitted` in its
header for such graphs. Static-initialiser edges (from a field read, static call or `new`) are
inverted too.

### Restricting dispatch

CHA's cost is the sum of subtype-set sizes over call sites, and the big sets are library-rooted
(`java.io.Serializable` can resolve to tens of thousands of types). Those edges are also the least
useful. `--dispatch-scope project` answers empty for receiver types outside `--prefix` without
walking the hierarchy; project types expand as before, so a project-only classpath gives the same
graph. Out-of-scope answers are logged as `N out of dispatch scope`.

### Heap, progress and performance

The default heap is `-Xmx8g`; 100,000+ class classpaths need more:

<!-- corpus-only -->
```bash
BYTECODE_JAVA_OPTS="-Xss4m -Xmx32g -XX:+UseG1GC" \
  scripts/bytecode.sh --prefix com.mycompany. big-classpath.jar buildcg --output callgraph.json
```

Progress is logged every 10,000 type-hierarchy lookups:

```text
[buildcg] subtypesOf: 60000 calls total, 57109 cache hits (~8% of types resolved) | window: 10000 calls, 476 misses, 95% hit rate, 118234ms | 712045ms total elapsed
```

- Read the **window** figures to see whether the run is speeding up. A final line is logged when
  CHA's worklist drains.
- `~N% of types resolved` counts every class on the classpath, so it plateaus well below 100%.
- `slow subtypesOf miss: <type> -> N subtypes in Xms` (over 200ms) and
  `large subtypesOf result: <type> -> N subtypes` (500+) name the expensive types.
- `subtypesOf` is memoised and walks diamond hierarchies once (SootUp's own walk revisits a
  subtree per incoming path). A run that had not finished in 2 days without it took ~67 minutes.
- Classpath composition can dominate: on one large transpiled codebase, runtime-emulation jars on
  the classpath cost 78 minutes for the first 2% of types; dropping them let the whole run finish
  in ~77 minutes.
- CHA, not RTA, is deliberate for DI-heavy code — see
  `docs/superpowers/specs/2026-05-26-rta-callgraph-design.md`.
