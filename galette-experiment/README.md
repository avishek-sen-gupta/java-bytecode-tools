# galette-experiment — dynamic provenance via taint tracking

Answers, at runtime and exactly: **given a sink variable, which source variables determined it?**

The source value is routed through arithmetic, an array cell, a field, a method call, and a
`int → String → int` round-trip through the JDK. Each intermediate is labelled, and the sink's
final label set names every variable that contributed — no static analysis, no data-dependency
graph, no statement-to-event mapping.

```
sink label set = {seed, scaled, fromArray, viaField}
```

Built on [Galette](https://github.com/neu-se/galette) (Northeastern PRL), which solves the problem
that makes this hard on the JVM: an `int` is 32 bits with no room for metadata. Galette rewrites
the whole JDK so every value carries a shadow tag through real locals and stack slots.

## Prerequisites

Galette is **not on Maven Central** — it is `1.0.0-SNAPSHOT` and must be built from source.

- **JDK 17** to build Galette itself.
- **JDK 8–21** to run against. Galette does not support JDK 22+; if your default `java` is newer,
  set `JAVA_HOME` explicitly as shown below.
- Oracle JDK installations break under instrumentation if the program uses cryptography
  (instrumentation invalidates the required JAR signatures). Use Temurin or another OpenJDK build.

## Reproducing

```bash
# 1. Build and install Galette (once per machine). Requires JDK 17.
git clone https://github.com/neu-se/galette.git
cd galette
JAVA_HOME=/path/to/jdk-17 mvn -DskipTests install

# 2. Run this experiment. Requires a JDK in the 8-21 range.
cd /path/to/java-bytecode-tools/galette-experiment
JAVA_HOME=/path/to/jdk-21 mvn verify
```

Expected: `Tests run: 5, Failures: 0, Errors: 0`.

The first run is slow — the `galette-maven-plugin` builds an instrumented copy of the entire JDK
into `target/galette/java`. Subsequent runs reuse it via the cache in `target/galette/cache`. Add
`-Dgalette.forceCreation` to rebuild it.

Tests are named `*IT` and run under **failsafe**, not surefire, because they must execute on the
instrumented JVM (`<jvm>${galette.java}/bin/java</jvm>`). Surefire is disabled in the POM
deliberately — a test run by surefire would run on an uninstrumented JVM and silently report no
tags at all.

## Two traps, both hit while building this

**`Tainter.setTag` replaces a value's tag; it does not accumulate.** Labelling each intermediate
directly leaves only the last label standing — the first run of this experiment produced a sink
carrying `[viaField]` alone. Accumulating provenance requires an explicit union:

```java
private static int addLabel(int value, String label) {
    return Tainter.setTag(value, Tag.union(Tainter.getTag(value), Tag.of(label)));
}
```

Nothing in the API signals this. It is the difference between "what tagged this last" and "what
contributed to this".

**Taint propagation is value-insensitive.** `noise - noise` is always `0`, but the result still
carries `noise`'s label. That is correct taint semantics, not a bug — so a negative control must
be a value that is *genuinely unused*, not one that is arithmetically cancelled.

## Negative controls

`DECOY` (written to `buf[0]`, never read), `UNTOUCHED` (a field never read into the sink), and
`noise` (reaches only a side-channel field) must all be absent from the sink's label set.

`negativeControlsAreThemselvesTaggedSoTheirAbsenceIsMeaningful` asserts each control genuinely
carries its label. Without it, a total failure of tag propagation would satisfy every negative
assertion perfectly, and an empty label set would read as a pass.

The controls have been validated by observation, not assumption: routing the source through the
decoy cell (`addLabel(buf[0], ...)` instead of `buf[2]`) makes them fail with
`got: [DECOY, viaField, fromArray]`. A gate never seen failing is not a gate.

## What this does and does not give you

**Does:** the exact *set* of variables that contributed to a sink, through arbitrary
transformations including the JDK, with no approximation and no alias analysis — at runtime there
is one concrete array with one identity, so aliasing never arises.

**Does not:** the *path*. Labels carry no ordering or structure, so this cannot tell you the value
reached the sink via `buf[2]` at line 21 *because of* the store at line 19. For the route rather
than the endpoints, see
[the trace-refined DDG design](../docs/superpowers/specs/2026-08-04-trace-refined-ddg-design.md).

**Also does not:** implicit flows. `if (secret) x = 1; else x = 2;` makes `x` depend on `secret`
with no data flow to carry a label. Every taint system either misses this or over-taints badly.

## Applying this to a real repository

The subject class here calls `Tainter` directly. On a real codebase you would instead tag at the
boundary you care about — a request parameter, a file read, a JDBC result — and read tags at the
sink, without editing the code in between. `Tainter` must be on the classpath at both points; the
agent handles everything else.

Note that this module is standalone and is **not** part of the `java/` Maven reactor, for the same
reason `logging-agent/` is not: it targets a different toolchain.
