# Rescue at depth: applying the class-file fallback past the bean

Date: 2026-09-27

Follows `2026-09-27-classfile-fallback-design.md`, which recovers the members of a *bean*
whose supertype is absent. This one applies the same recovery to the types reached
through that bean. Raised as finding I7 in that work's review and deferred there as a
structural change rather than a fix.

## Problem

`RescuingType` — reflection first, class file when reflection cannot answer — is applied
in exactly one place: `ElPrecompute.java:96`, where a registered bean is built. The walk
then steps into the chain, and `ReflectedType.java:45` builds the next type as a plain
`ReflectedType.of(returnType)`, with nothing behind it.

For `#{orderBean.customer.name}`, where `OrderBean` links but `Customer` has a missing
dependency:

| Step | Type used | Fallback behind it |
|---|---|---|
| `orderBean` | `RescuingType(ReflectedType, ClassFileType)` | yes |
| `.customer` → `Customer` | `ReflectedType` alone | **no** |
| `.name` on `Customer` | throws `LinkageError`, caught by the walk's outer guard | — |

The whole expression becomes `unresolvable_class`, although `Customer.class` is on disk
and its method table would answer `getName` immediately. A missing DTO jar usually lands
exactly here — in the domain objects beans return, not in the beans themselves — so the
rescue currently stops one step before the commonest case.

This is silently lossy rather than wrong: the reported cause is accurate, because the tool
genuinely did not look. Nobody is misled; there are simply fewer edges than there could be.

## The trap the obvious fix walks into

`ClassFileType`'s constructor parses eagerly — `this.readable = read()` at line 40 reads
the bytes and runs a `ClassReader` over them. Each `member()` call constructs two or three
nested types (a return type, an element type).

So the obvious fix — have `ReflectedType` build `RescuingType(reflected, classFile)` for
every nested type — would **parse a class file on every property step of every
expression**, on a classpath where reflection works perfectly and the fallback is never
consulted. On a corpus with thousands of expressions that is thousands of avoidable reads.

The fallback must therefore be *lazy*: constructed only when reflection has actually
thrown. That single constraint shapes the design.

## Design

### The fallback becomes a supplier

`RescuingType` stops taking a built fallback and takes a way to build one:

```java
public static TypeModel of(TypeModel primary, Supplier<TypeModel> fallback)
```

Nothing is read until `primary.member(...)` throws. `complete()` keeps its current
meaning: the primary's answer until the fallback has been needed, the fallback's
afterwards — and it must not force the supplier merely to answer `complete()`, or the
laziness is lost at the first completeness check.

### `TypeModels` — the one place a type is built

A small factory holds the `ClassFileIndex` and is the only thing that knows both ways of
building a type exist:

```java
public interface TypeModels {
  TypeModel of(Class<?> type);      // reflection, with a lazy class-file fallback
  TypeModel of(String binaryName);  // class file only: there is no Class to reflect on
}
```

`ReflectedType` and `ClassFileType` each hold a `TypeModels` and use it for every nested
type they construct, in place of today's direct `ReflectedType.of` / `ClassFileType.of`
calls. `ElPrecompute` builds the factory once per run and uses it for the bean registry
too, so bean-level and depth-level rescue stop being two different code paths.

### Memoisation, because the walk revisits types constantly

Every expression over the same bean rebuilds the same chain of types, and a rescued type
re-reads and re-parses its class file each time it is constructed. The factory memoises by
binary name for the run's duration. This also answers the previous review's M14, which
observed the reconstruction cost without a measurement.

The cache is per-run and unbounded: a run resolves a fixed, already-enumerated set of bean
classes, so it cannot grow without limit.

### What does not change

- Reflection stays authoritative. A complete classpath produces identical output, reads no
  class files beyond what the bean registry already reads, and the fast path stays
  reflection-only.
- No reason code changes. A chain that still cannot be resolved reports
  `unresolvable_class` exactly as now; there are simply fewer such chains.
- `no_such_member` keeps its meaning and its `complete()` guard.

## Files touched

| File | Change |
|---|---|
| `TypeModels.java` | New — the factory interface |
| `CachingTypeModels.java` | New — holds the index, memoises by binary name, builds lazy rescued types |
| `RescuingType.java` | Fallback becomes `Supplier<TypeModel>`; `complete()` must not force it |
| `ReflectedType.java` | Holds a `TypeModels`; nested types come from it |
| `ClassFileType.java` | Holds a `TypeModels`; nested types come from it |
| `ElPrecompute.java` | Builds the factory once; the bean registry uses it |

## Testing

- **Depth**: a chain `#{bean.middle.leaf}` where `Middle` links but its member lookup
  throws, and `Middle`'s class file is readable — `leaf` resolves. This is the finding,
  and it fails today.
- **Laziness, as a gate that can fail**: a `TypeModels` whose class-file half throws
  `AssertionError` if built. Walking a chain that reflection answers completely must not
  trip it. Without the supplier this test fails, which is what makes it a gate rather than
  a claim.
- **`complete()` does not force the fallback**: same probe, asserting that asking
  `complete()` on a healthy type never constructs the class-file half.
- **Memoisation**: a counting index wrapper asserts one read per distinct binary name
  across a walk that visits the same type repeatedly.
- **Unchanged output**: the existing module suite is the proof that a complete classpath
  behaves identically — no test should need editing, and one that does is a finding.
- **E2E**: the detached-superclass fixture gains a bean that *returns* the detached type,
  so the depth case is exercised against a genuinely withheld jar rather than a stub.

## Units

1. `RescuingType` takes a `Supplier`, with the laziness and `complete()` tests. Call sites
   updated; no behaviour change.
2. `TypeModels` + `CachingTypeModels`, with the memoisation test. Not yet wired in.
3. `ReflectedType` and `ClassFileType` build nested types through the factory;
   `ElPrecompute` constructs it. This is where the finding is actually fixed.
4. E2E and docs.

## Risks

- **Laziness is easy to lose.** Any future code that asks the fallback a question before
  the primary has failed silently reintroduces the parse-per-step cost, and nothing would
  fail. The gate-that-can-fail test above is the only thing that would catch it, so it
  belongs in unit 1 rather than at the end.
- **A cache makes `complete()` order-dependent** if a memoised `RescuingType` is shared
  between chains: once one chain has forced its fallback, another chain's `complete()`
  sees the degraded answer. That is arguably correct — the hierarchy really was not fully
  visible — but it must be decided deliberately and tested, not discovered.
- **Two construction sites become three.** `ReflectedType`, `ClassFileType` and the
  factory all build types. The factory must be the only one that decides *which kind*, or
  this grows a second copy of that decision, which is the defect the previous two specs
  both tripped over.

## Not in scope

- Changing what any reason code means.
- The deferred minors from the previous review (`isX` on a non-boolean, `Optional<Foo>`
  element types, bridge-method ordering, closing the index, the banned null check).
- Reading members from a class file when reflection succeeds.
