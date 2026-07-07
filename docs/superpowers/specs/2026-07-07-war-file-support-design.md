# WAR File Support

## Problem

The bytecode CLI (`bytecode <classpath> <subcommand>`) accepts a colon-separated classpath of `.class` directories and `.jar` files. A deployed WAR file (`WEB-INF/classes` + `WEB-INF/lib/*.jar` inside a zip) can't be pointed at directly — a user first has to manually unzip it and hand-assemble the equivalent classpath string. This feature lets `--war <path>` do that automatically.

## Design

### CLI surface

Add two options to `CLI.java`:

- `--war <path>` — path to a `.war` file to analyze.
- `--extract-to <path>` — optional; where to unzip the WAR. Defaults to a fresh system temp directory (path is logged so it's discoverable). Never cleaned up — the extracted tree is left on disk for inspection or reuse across runs.

`--war` is additive to the existing `classpath` positional argument, not a replacement — both can be used together (e.g., an extra library jar alongside the WAR).

### Discovery: SootUp already does wildcard expansion

`JavaClassPathAnalysisInputLocation` (SootUp) has a private `explode`/`explodeClassPath` mechanism that expands a `<dir>/*` classpath segment into one location per jar in that directory — the same convention `javac -cp` uses. This means WAR support does **not** need custom jar-enumeration/directory-listing code. Pointing SootUp at `<extractedRoot>/WEB-INF/lib/*` is sufficient; SootUp enumerates the jars itself.

### Components

**`ClasspathExpander`** (mostly pure, in `bytecode-analysis`)
Given an already-extracted root `Path`, returns the two location strings:
```
<extractedRoot>/WEB-INF/classes
<extractedRoot>/WEB-INF/lib/*
```
No file-listing, no existence checks — SootUp's own wildcard `explode` tolerates an empty/missing `WEB-INF/lib`.

**`WarUnpacker`** (interface) / **`ZipWarUnpacker`** (impl, imperative shell)
`Path unpack(Path warFile, Path targetDir)` — unzips the WAR's full contents into `targetDir`. Pure I/O; no cleanup logic (matches the "no cleanup" extraction decision above). If `warFile` doesn't exist or isn't a valid zip, the underlying `ZipFile`/`IOException` propagates as-is — no defensive pre-checks.

**`CLI.effectiveClasspath()`**
- If `--war` wasn't given, returns `classpath` unchanged.
- Otherwise: resolves the extract directory (`--extract-to` or a new temp dir), unpacks via `WarUnpacker`, builds the two war-derived entries via `ClasspathExpander`, and joins them with any explicit `classpath` value into one colon-separated string. Result is cached (unzip happens once per process).

### Wiring

Three existing call sites read `parent.classpath` directly and switch to `parent.effectiveClasspath()`:
- `BaseCommand.createTracer()`
- `CfgIndexCommand.run()`
- `DdgInterCfgCommand.buildTypeResolver()`

`BytecodeTracer.buildView()` is untouched — it still just splits on `:` and wraps each segment in a `JavaClassPathAnalysisInputLocation`. All WAR-specific logic lives upstream in `CLI`.

### What Stays the Same

- `BytecodeTracer` public constructor and `buildView` internals.
- SootUp's own jar-wildcard expansion — reused, not reimplemented.
- Existing plain directory/jar classpath behavior — regression-tested to confirm the refactor doesn't change it.

### Out of Scope (follow-up)

Wiring the extracted `WEB-INF/web.xml` / Spring config paths into the existing Python J2EE layer (`cross_war_bridge.py`, `bean_registry.py`) so it can consume a raw `.war` end-to-end. Deferred — those tools already take pre-extracted file paths as arguments and need no changes for this feature to land; auto-wiring them is a separate, smaller follow-up task.

### Known Gap

Some apps rely on JARs provided by the servlet container's shared/common lib directory (e.g. Tomcat's `$CATALINA_HOME/lib`) rather than bundling everything under `WEB-INF/lib`. Those classes are outside the WAR's own contents and won't be visible to the expanded classpath — this is a pre-existing limitation of analyzing a WAR in isolation, not something this feature attempts to solve.

## Testing (TDD order)

1. **`ClasspathExpanderTest`** — pure, fake `Path` input, no I/O. Covers: correct two-entry output, path joining correctness.
2. **`ZipWarUnpackerTest`** — builds a tiny in-memory `.war` fixture via `ZipOutputStream` in a `@TempDir` (containing `WEB-INF/classes/...` and `WEB-INF/lib/dep.jar`), asserts extraction lands both correctly with matching content.
3. **CLI-level test** — `--war` against a real extracted class produces a working `BytecodeTracer` (e.g., class is resolvable via `getProjectClasses()`), plus a regression test that plain classpath usage is unchanged.
4. **README update** — document `--war`/`--extract-to` under the classpath usage section.

## Commit Sequence

1. `ClasspathExpander` + tests (pure, no filesystem).
2. `WarUnpacker` interface + `ZipWarUnpacker` + tests (real unzip against an in-memory fixture WAR).
3. `CLI` wiring — `--war`/`--extract-to` options, `effectiveClasspath()`, update the three call sites + tests.
4. README/docs update.
