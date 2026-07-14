# buildcg: Root-Seeded CHA — Design

**Date:** 2026-07-14
**Status:** Approved for planning
**Builds on:** `2026-07-13-cfg-index-rooted-mode-design.md` (which made `cfg-index` rooted)

## Problem

`cfg-index --from` already builds CFGs only for the methods reachable from one root. But it needs a
call graph, and the only way to get one is whole-program `buildcg`, which seeds CHA from **every**
non-abstract project method.

For a single root, that whole-program CHA is pure waste.

Measured on jdtcore (15,165 project methods):

| root | reachable edges | CHA seeded from ALL methods | CHA seeded from THE ROOT |
|---|---|---|---|
| `ProblemReporter.computeSeverity` | 4 | 16,188 ms | **1 ms** |
| `Main.configure` | 308 | 16,299 ms | **4 ms** |
| `Main.main` | 70,162 | 16,687 ms | **1,414 ms** |

Even for a root reaching 70,162 edges — most of the program — root-seeding is 11.8× faster, because
CHA's cost tracks **the reachable set**, not the seed count.

## The result that makes this possible

**A root-seeded CHA produces a forward call tree identical to the whole-program one.** Verified on
four jdtcore roots (4 → 70,162 edges): **0 missing, 0 extra, every time.** Not "close enough" —
identical.

This is sound because CHA resolves a virtual call by enumerating subtypes of the declared receiver
type. That requires the **type hierarchy** to be complete — which it is, because we still load the
whole classpath (~450–540 ms, irreducible). It does **not** require every method as a seed.

Two separate things had been conflated:

- **Loading the classpath** — still required. Dispatch resolution is only sound with a complete
  hierarchy. This is the ~0.5 s floor.
- **Seeding CHA from all 15,165 methods** — not required. This is the ~16 s of waste.

## Design

### 1. `buildcg` gains `--from` / `--from-method` / `--from-line`

Mirrors `cfg-index` exactly, including the overloaded-name failure that lists candidates. The three
options and their validation move into a shared picocli `@Mixin` (`RootOptions`) used by **both**
commands — one implementation, not two copies.

Root resolution already exists and is public on `BytecodeTracer`:
`resolveMethodByName(class, method)` and `resolveMethod(class, line)`.

The CHA change is one line:

```java
List<MethodSignature> entryPoints = rooted
    ? List.of(root.getSignature())      // ~1–1,414 ms
    : allNonAbstractProjectMethods();   // ~16,300 ms
```

### 2. Schema: `seededFrom`

```json
{
  "seededFrom": ["<com.example.Svc: void go()>"],
  "callees": {...}, "callsites": {...}, "methodLines": {...}
}
```

**Absent means whole-program**, so every existing `callgraph.json` stays valid. It is a **list** from
day one, so multi-root seeding is a purely additive change later. Single root only for now (YAGNI).

### 3. The guard: a consumer's root must appear verbatim in `seededFrom`

A root-seeded `callgraph.json` has the *same schema* as a whole-program one but answers *fewer
questions*. Fed to a consumer asking something else, it returns well-formed, plausible, **silently
truncated** output — exactly the trap that got the optional `--call-graph` fallback deleted
(`33a95a7`).

The obvious rule — *"the requested root must be reachable in the graph"* — is **unsound**:

> A method CHA explored but which has no callees is **absent from `callees`**. So is a method CHA
> **never explored**. The two are indistinguishable in the output. A "reachable?" check silently
> passes the second case.

So the rule is strict and unambiguous:

- **Forward query:** the requested root must appear **verbatim in `seededFrom`**, or the consumer
  fails loudly.
- **Backward query** (`calltree --to`): refused outright on a seeded graph.

This is cheap to obey precisely *because* rooted `buildcg` costs ~1 s. Want a different root? Re-run
it.

Guards land in both readers:

| reader | guard |
|---|---|
| `ForwardTracer.loadCallGraphMaps` (Java — `cfg-index`) | `--from` root must be in `seededFrom` |
| `calltree.py` | forward root must be in `seededFrom`; `--to-*` refused |

`jspmap` delegates to `calltree.build_graph`, so it inherits the guard. Its EL-derived bean roots
must also be in `seededFrom`.

Error text states the fact and the fix:

```
ERROR: this call graph is root-seeded from
  <com.example.Svc: void go()>
It cannot answer a query rooted at
  <com.example.Other: void run()>
Re-run buildcg with --from com.example.Other --from-method run,
or without --from for a whole-program graph.
```

### 4. Restrict body building, but NOT bridge detection

`scanBodyExtras` walks every project method and does **two unrelated things**:

```java
Body body = method.getBody();                                        // EXPENSIVE (~1.4 s total)
int minL = ...; int maxL = ...;                                      // -> methodLines
boolean isBridge = MethodModifier.isBridge(method.getModifiers());   // CHEAP — a modifier flag
```

**Bridge detection does not need the body.** It reads a modifier flag. So the two concerns split
cleanly:

- **Bridge detection stays WHOLE-PROGRAM.** Free, complete, and `collapseBridgeMethods` behaves
  exactly as today.
- **Body building (line ranges) restricts to the reachable set.** Saves the ~1.4 s and touches
  nothing that affects edges.

`methodLines` in a rooted graph then covers only the methods actually in the graph — which is also
more honest than shipping 15,165 line ranges for methods the root never reaches.

#### Why bridges are the thing to worry about, and why this is safe

With a covariant return, `javac` emits a synthetic forwarding method:

```java
public interface CovBaseDao { Object lookup(String key); }

public class CovConcreteDao implements CovBaseDao {
  public String lookup(String key) { ... }        // the real one
  // javac also emits:  Object lookup(String) { return lookup(key); }   <- BRIDGE
}
```

A call through `CovBaseDao` lands on the **bridge**, which forwards. Raw CHA therefore gives
`CovService.fetchItem -> CovConcreteDao.lookup(Object) [bridge] -> CovConcreteDao.lookup(String)`.
`collapseBridgeMethods` rewrites that to point straight at the real method and deletes the bridge.

The failure mode this design must exclude: **if a reachable bridge were missing from `bridgeSigs`,
the collapse would silently not happen**, and the rooted graph would carry an edge to
`lookup(Object)` where the whole-program graph carries `lookup(String)`. Different output, no error.

It cannot happen here, because `bridgeSigs` remains whole-program. **The tests below exist to
document that this is not a risk, rather than to assert it in prose.**

## Tests

The fixture already contains a purpose-built bridge (`CovBaseDao` / `CovConcreteDao` /
`CovService.fetchItem`), and the whole-program graph today shows the collapse working —
`CovService.fetchItem -> CovConcreteDao.lookup(String)`, the real method, not the bridge.

**Bridge collapsing under a restricted body scan** — the tests that document the non-risk:

- Rooted at `CovService.fetchItem` (a root that **reaches the bridge**), the rooted graph's edge is
  `CovConcreteDao.lookup(String)` — the real method — **identical to whole-program**. If the
  restriction ever broke bridge detection, this edge would become `lookup(Object)`.
- `bridgeSigs` is **identical** in rooted and whole-program mode: bridge detection reads a modifier,
  not a body, so restricting the body scan cannot shrink it. Asserted directly on the set.
- A bridge that is **unreachable from the root** is still detected (it is in `bridgeSigs`), even
  though it correctly does not appear in the rooted graph. This pins the fact that detection is
  independent of the reachable set.
- `methodLines` in a rooted graph is **restricted to methods in the graph** — and every method in
  `callees`/`callsites` has an entry (no method in the graph is missing its line range).

**Soundness:**

- For N roots, the rooted `callees` and `callsites` are **byte-identical** to whole-program's,
  restricted to the reachable set. This is the master gate: it catches a bridge-collapse divergence,
  a missing edge, and a spurious edge, all at once.
- `RootCHA.java` (already written, already passing on 4 jdtcore roots) compares root-seeded CHA
  against whole-program CHA directly: 0 missing, 0 extra.

**The guard:**

- A graph seeded from X, queried by `cfg-index --from Y`, **fails loudly** — and there is an explicit
  test that it does **not** silently return an empty tree. The distinction is the whole point of the
  guard.
- `calltree --to` on a seeded graph fails loudly.
- A whole-program graph (no `seededFrom`) is accepted by every consumer, unchanged.

**Determinism:** rooted `buildcg` is byte-identical across runs, like whole-program.

**Performance:** rooted `buildcg` on jdtcore completes in ≤ 2 s (vs 18.2 s whole-program).

## Non-goals

- **Backward queries on a seeded graph.** Structurally impossible: you only see callers your seed
  reached. Refused, not approximated.
- **Multiple roots.** `seededFrom` is a list so this is additive later. Not now.
- **Incremental classpath addition.** Investigated and rejected: adding a classpath *rewrites*
  existing edges (a call resolves from its declared signature to a concrete target once the target's
  class appears), so the call graph is not monotone under classpath addition and old results cannot
  be reused.
- **Making `--call-graph` optional again on `cfg-index`.** A root-seeded CHA fallback *would* be
  sound, unlike the deleted bytecode-only one — but re-introducing "cfg-index works without a call
  graph" re-opens a wound for a saving already available by running two commands.
