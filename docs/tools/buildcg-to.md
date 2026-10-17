# buildcg-to — Build a backward-sliced call graph

What can reach this method? `buildcg-to` builds only the part of the call graph that lies on a path
to the targets you name, without running whole-program CHA.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg-to \
  --to '<com.example.app.BwSink: java.lang.String record(java.lang.String)>' \
  --output backward-cg.json
uv run --project python calltree --callgraph backward-cg.json \
  --to com.example.app.BwSink#record | uv run --project python frames-print
```

## Options

| Option | Meaning |
|---|---|
| `--to <signature>` | Required. A target method as a full signature `<C: R m(A)>`. Repeatable; the result is the union of the targets' slices. |
| `--output <file>` | Write JSON here instead of stdout. |

Targets are methods, not classes — a bare class name is rejected with a message showing the
signature form. A target that matches no project method with a body is a warning; only an entirely
empty resolution is an error.

## Output

The same fields as [`buildcg`](buildcg.md#output-schema) — `callees`, `callsites`,
`methodLines` — plus `seededTo` naming the resolved targets. Edges still run caller → callee: the
*search* is backward, the graph is not reversed.

- **Path edges only.** A caller's call sites that do not lead to a target are absent, and
  `callsites` holds project methods only.
- **Backward queries work from any method in the graph**, not just the targets: if `M` is present,
  `M` reaches a target, so do all its callers. Forward queries are refused by every consumer.

## Known limitations

- **The search is unbounded.** A target most of the program reaches costs about as much as a
  whole-program `buildcg`. Per-level frontier sizes are logged
  (`[buildcg-to] Backward level N: M method(s) on the frontier`) so the cost is visible.
- **Forward queries are refused** — `calltree --from`, `cfg-root` and `jspmap` need `buildcg`.
- **Gains are modest on small codebases.** On this repo's 135 project classes over a ~13,500-class
  classpath, median wall time fell 23–25% (2.68s → 2.00–2.07s); the call-site index alone was a
  third of that. The win grows with project size.
- **Lambdas and method references are invisible.** `invokedynamic` call sites are dropped, so
  a slice to a lambda body or a method-reference target finds no callers through it. See
  [`buildcg` Known limitations](buildcg.md#known-limitations).
- **A `<clinit>` that writes its own static field shows a self-edge** `C.<clinit> -> C.<clinit>`.
  Not a bug: writing the field touches the class. Whole-program `buildcg` shows it too.

## Related tools

- [`buildcg`](buildcg.md) — the whole-program graph, needed for forward questions.
- [`calltree`](calltree.md), [`frames-print`](frames-print.md) — query and print the slice.
- Recipe: [who calls X](../recipes.md#who-calls-x--what-does-x-reach).

## Details

### How the search works

CHA is never run. One parallel pass indexes every call site; the search then walks backward from
the targets, resolving each step with the exact inverse of CHA's resolution rule. Every hierarchy
query is rooted at the target's own class, never at a call site's declared type — whole-program
CHA spends most of its time on `subtypesOf(declaredType)` over large library-rooted sets.

### Static initialisers

A `<clinit>` is never called; the JVM runs it when a class is first touched (static field access,
static call, `new`). SootUp draws those edges outside invoke resolution, fanning out to the class
and every superclass, and `buildcg-to` inverts that path too:

- A caller that reaches your target only through a static initialiser — a static config holder or
  registry in between — is found.
- Naming a `<clinit>` as a target finds whatever initialises the class.

### Graph state

`seededFrom` and `seededTo` are mutually exclusive; a result carrying both is rejected at write
time. [`frames-print`](frames-print.md) prints `backward slice — non-path calls omitted` in its
header for these graphs. See
[`seededTo` — backward slices, and the three graph states](buildcg.md#seededto--backward-slices-and-the-three-graph-states)
and [backward-sliced call graphs](calltree.md#backward-sliced-call-graphs).

Methodology and measurements:
[the design spec](../superpowers/specs/2026-09-19-buildcg-to-backward-slice-design.md#performance).
