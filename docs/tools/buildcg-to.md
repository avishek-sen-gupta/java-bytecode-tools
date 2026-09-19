# buildcg-to — Build a Backward-Sliced Call Graph

Answers "what reaches this target?" — the opposite question from `buildcg`'s `--from`/`--seeds`,
which answer "what does this root reach?". CHA is never run. An index of every call site is built
in one parallel pass, then the search walks **backward** from the given targets, resolving each
step with the exact inverse of CHA's resolution rule (`ClassHierarchyAnalysisAlgorithm.resolveCall`
run in reverse). Every hierarchy query is rooted at the **target's own class**, never at a call
site's declared type — that is the whole cost argument, since a whole-program CHA build spends most
of its time on `subtypesOf(declaredType)` over library-rooted subtype sets.

**Invocation:** `scripts/bytecode.sh [--prefix <pkg>]... <classpath> buildcg-to [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--output <file>` | no | Write JSON to file instead of stdout |
| `--to <signature>` | yes | A backward-search target: a full method signature `<C: R m(A)>`. Repeatable; the result is the union of the targets' slices. |

**Targets are methods, not classes.** A bare class FQCN is rejected with a message naming the
signature form. "Who reaches this class" is a different question — it would have to include the
class's static initialiser, which this search cannot answer for (see Limitations) — so the command
asks you to name the method you actually mean.

Several `--to` options union their slices. That is well-defined here for the same reason it is not
on `buildcg`: `--to` names one self-contained target, so more of them is simply more to search for.

A spec matching no project method with a body is a **warning**, not a failure — target lists are
normally generated, and one interface-only or fully abstract entry must not sink the run. Only an
entirely empty resolution (every spec unmatched) is an error.

## Input

Compiled `.class` files on the classpath. No prior tool output required.

## Output Schema

Same fields as [`buildcg`](buildcg.md#output-schema) — `callees`, `callsites`, `methodLines` — plus
`seededTo` in place of `seededFrom`. Unlike `buildcg`'s `callsites`, which is not project-filtered,
here `callsites` is both path-filtered (call sites off the path to a target are absent) and
project-only (no library-target call sites), since the whole graph is the backward slice:

```json
{
  "seededTo": ["<com.example.app.BwSink: java.lang.String record(java.lang.String)>"],
  "callees": { "...": ["..."] },
  "callsites": { "...": {} },
  "methodLines": { "...": {} }
}
```

`seededTo` names the resolved targets the backward slice was built for. `seededFrom` and
`seededTo` are mutually exclusive; a result carrying both is rejected at write time by
`CallGraphJsonWriter`.

## Path Edges Only

The graph carries **path edges only**: a caller's call sites that do not lie on a path to a target
are absent, even if that caller has many other callees in the full program. This is not a smaller
whole-program graph — it is a graph shaped entirely around reaching the targets. A consumer
rendering a method's children from this output must say so rather than present it as fully
expanded; `seededTo`'s presence is how it knows to say that.
[`frames-print`](frames-print.md) prints `backward slice — non-path calls omitted` once in its
output header whenever any node in the graph carries this restriction.

## The output is not a reverse call graph

Edges in the output still run **caller → callee**, exactly as in a whole-program `buildcg` graph.
What is reversed is the *search*, not the *artifact*. `buildcg-to` produces a forward-edged call
graph restricted to a backward slice — the set of methods that can reach the targets — not an
inverted graph of callee → caller edges.

## Completeness — backward queries work from any method in the slice

If method M is present in the output, M reaches one of the targets. Therefore every caller of M
also reaches that target, and is also in the output. This means a backward query
(`calltree --to-class`/`--to-method`) is answerable **from any method the graph contains**, not
only from the exact targets it was built for — the guard downstream tools use is presence in
`callees`, not presence in `seededTo` itself. Forward queries, by contrast, are refused by every
consumer against a `seededTo` graph, because the graph has no full callee sets to walk forward
over — use `buildcg` for those. See
[`docs/tools/calltree.md#backward-sliced-call-graphs`](calltree.md#backward-sliced-call-graphs).

## The search is unbounded

There is no depth cap and no cost cap. A target that most of the program reaches costs roughly what
a whole-program `buildcg` build costs, since the backward walk then has to explore most of the
call-site index. Per-level frontier sizes are logged (`[buildcg-to] Backward level N: M method(s)
on the frontier`) so that cost is visible while the search is running, not only after it finishes.

## Limitation: `<clinit>` targets

SootUp draws call-graph edges into a static initialiser (`<clinit>`) from a field read or a `new`
expression — never from an invoke expression. The backward walk here only inverts CHA's *invoke*
resolution rule, so it has no rule to invert for those edges, and the call-site index doesn't
record them at all (they're not invoke statements). Consequently:

- **Any target** returns fewer callers than whole-program `buildcg` would show, whenever a static
  initialiser lies on a path to it. That is the case worth watching: a caller that reaches your
  target only by way of some class's `static` block or `static final` field is invisible here,
  with no error to tell you so.
- Naming a `<clinit>` **explicitly** as a target is accepted, with a warning that its callers will
  be incomplete — in practice, empty.
- A `<clinit>` **caller** is unaffected — its own body is indexed and searched like any other
  method's, so a static initialiser that itself calls through to a target appears correctly in the
  slice.

## Examples

```bash
# Backward slice to one method
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg-to \
  --to '<com.example.app.BwSink: java.lang.String record(java.lang.String)>' \
  --output backward-cg.json

# Several targets at once -- the result is the union of their slices
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg-to \
  --to '<com.example.app.BwSink: java.lang.String record(java.lang.String)>' \
  --to '<com.example.app.BwSink: java.lang.String stat()>' \
  --output backward-cg.json

# Backward query against the result
uv run --project python calltree --callgraph backward-cg.json \
  --to-class com.example.app.BwSink --to-method record
```

## Measured cost

On this repo's own compiled classes (135 project classes) plus its full dependency classpath
(~13,500 classes total across 54 jars), `buildcg-to` reduced median **wall time** — the number a
user experiences, and the harder one to oversell, rather than the larger internal-build-time gap —
by roughly **23–25%** relative to whole-program `buildcg` on the same classpath (2.68s → 2.07s and
2.68s → 2.00s), holding across both a 1-caller and a 24-ancestor target. That is a real but modest
win at this scale, not a dramatic one: the call-site index (Phase A) alone accounted for about a
third of `buildcg-to`'s own runtime here,
because it re-scans every project class regardless of the target. This project's own project-class
count (135) is too small to make whole-program CHA expensive, so it cannot show the larger
separation the design argues for on an application with many more project classes. A client-scale
measurement remains open. Full methodology and numbers:
[`docs/superpowers/specs/2026-09-19-buildcg-to-backward-slice-design.md#performance`](../superpowers/specs/2026-09-19-buildcg-to-backward-slice-design.md#performance).

## Notes

- Output feeds the same downstream consumers as `buildcg` — `calltree`, `frames-print` — with
  forward queries refused and backward queries answered, as described above.
- Rebuild when compiled classes change, same as `buildcg`.
