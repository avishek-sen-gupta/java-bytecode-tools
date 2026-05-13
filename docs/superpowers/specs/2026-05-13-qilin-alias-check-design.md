# Qilin AliasCheck Integration Design

**Date:** 2026-05-13
**Status:** Approved

## Problem

`DdgInterCfgCommand` has a `--unbounded` flag intended to run Qilin pointer analysis for heap alias-aware field dependency edges. The flag is wired but the `FieldDepEnricher` always uses a conservative always-true stub. The reason: `AliasCheck` passes local variable names as strings, but Qilin's may-alias query requires SootUp `Local` objects. The resolution from string → `Local` was deferred.

Additionally, the original plan referenced `AliasAssertion.isMayAlias` and `PTAFactory.createPTA(String, ...)` — neither exists in the actual `sootup.qilin:2.0.0` jar. The real API is:
- `PTAFactory.createPTA(PTAPattern, View, String)`
- `pta.reachingObjects(SootMethod, Local).hasNonEmptyIntersection(PointsToSet)`

## Goal

Wire real Qilin pointer analysis into `FieldDepEnricher` so that `--unbounded` emits only alias-confirmed `HEAP` edges instead of all field-matching pairs.

## Design

### 1. Change `AliasCheck` interface (in `FieldDepEnricher`)

```java
@FunctionalInterface
public interface AliasCheck {
    boolean test(SootMethod methodA, Local localA, SootMethod methodB, Local localB);
}
```

`Local` may be `null` when the local name cannot be found in the method body (unresolved). Callers treat null as conservative `true`.

### 2. Add method resolver to `FieldDepEnricher`

New constructor:
```java
public FieldDepEnricher(AliasCheck aliasCheck, Function<String, SootMethod> methodLookup)
```

`matchFieldRead` resolves receiver names to SootUp types before invoking the check:
```java
SootMethod writeMethod = methodLookup.apply(writeNode.method());
Local writeLocal = resolveLocal(writeMethod, writeMatcher.group(1));
SootMethod readMethod = methodLookup.apply(readNode.method());
Local readLocal = resolveLocal(readMethod, readReceiver);
if (!aliasCheck.test(writeMethod, writeLocal, readMethod, readLocal)) return Stream.empty();
```

Private helper:
```java
private static Local resolveLocal(SootMethod method, String name) {
    if (method == null || !method.hasBody()) return null;
    return method.getBody().getLocals().stream()
        .filter(l -> l.getName().equals(name))
        .findFirst().orElse(null);
}
```

### 3. Qilin wiring in `DdgInterCfgCommand.buildEnricher`

```java
private FieldDepEnricher buildEnricher(BytecodeTracer tracer, Map<String, Object> input) {
    if (!unbounded) return null;

    Map<String, Object> meta = (Map<String, Object>) input.getOrDefault("metadata", Map.of());
    String root = (String) meta.getOrDefault("root", "");
    if (root.isEmpty()) return null;

    try {
        qilin.core.PTA pta =
            qilin.driver.PTAFactory.createPTA(
                new qilin.driver.PTAPattern("insens"), tracer.getView(), root);
        pta.run();

        FieldDepEnricher.AliasCheck check = (mA, lA, mB, lB) -> {
            if (lA == null || lB == null) return true; // conservative on unresolved locals
            return pta.reachingObjects(mA, lA)
                      .hasNonEmptyIntersection(pta.reachingObjects(mB, lB));
        };

        return new FieldDepEnricher(check, tracer::resolveMethod);
    } catch (Exception e) {
        System.err.println("[ddg-inter-cfg] Qilin PTA failed: " + e.getMessage());
        return null;
    }
}
```

`tracer::resolveMethod` is the existing `resolveMethod(String sig)` overload on `BytecodeTracer`.

### 4. Test changes

All existing `FieldDepEnricher` tests pass `sig -> null` as the method resolver stub. Lambda bodies (`-> true` / `-> false`) are unchanged — they ignore parameters, so null locals are never examined.

```java
// before
new FieldDepEnricher((sigA, localA, sigB, localB) -> true)

// after
new FieldDepEnricher((mA, lA, mB, lB) -> true, sig -> null)
```

No new test fixtures required. E2E coverage of the Qilin path comes from running `--unbounded` against a compiled fixture in the existing E2E suite.

## Files Changed

| File | Change |
|------|--------|
| `java/bytecode-analysis/src/main/java/tools/bytecode/FieldDepEnricher.java` | Change `AliasCheck` signature; add `methodLookup` constructor param; add `resolveLocal` helper; update `matchFieldRead` |
| `java/bytecode-analysis/src/test/java/tools/bytecode/FieldDepEnricherTest.java` | Update all 7 constructor calls to pass `sig -> null` resolver; update lambda param types |
| `java/bytecode-cli/src/main/java/tools/bytecode/cli/DdgInterCfgCommand.java` | Replace stub always-true `buildEnricher` with real Qilin PTA construction |

## Soundness

- Null `Local` → conservative `true`: sound (no missed aliases, possible false positives)
- Qilin PTA failure → `null` enricher → no heap edges emitted (conservative skip, logged to stderr)
- `--unbounded` absent → enricher is `null` → heap enrichment skipped entirely (existing behaviour)

## Verification

1. `cd java && mvn test` — all existing tests pass
2. Manual: run `ftrace-ddg-inter-cfg --unbounded` against a fixture with aliasing field accesses; confirm `HEAP` edges appear only for aliasing pairs
3. Run existing E2E suite: `test-fixtures/run-e2e.sh`
