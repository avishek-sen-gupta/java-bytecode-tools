# WAR File Support

## Problem

The bytecode CLI (`bytecode <classpath> <subcommand>`) accepts a colon-separated classpath of `.class` directories and `.jar` files. Can it analyze a deployed WAR file (`WEB-INF/classes` + `WEB-INF/lib/*.jar` inside a zip) directly?

## Design

**It already can, with zero code changes.** Verified directly against the unmodified `BytecodeTracer`/`CLI` on `main`: passing a `.war` path as a plain classpath segment (e.g. `bytecode myapp.war com.example dump`) works today.

### Why

`BytecodeTracer.buildView()` wraps each colon-separated classpath segment in a `JavaClassPathAnalysisInputLocation` (SootUp). For a non-wildcard segment, that class's `inputLocationForPath` delegates to SootUp's own `PathBasedAnalysisInputLocation.create(path, sourceType, bodyInterceptors)` — a factory that inspects the file and returns the matching implementation: a directory location, an `ArchiveBasedAnalysisInputLocation` for `.jar`, or (the relevant case here) a `WarArchiveAnalysisInputLocation` for `.war`. That class:

- Extracts `WEB-INF/classes` and every `WEB-INF/lib/*.jar` to a temp directory internally (no action needed from this codebase).
- Has zip-slip protection and an archive-bomb size cap (500MB) built in.
- Even exposes `retrieveServletClasses()` (parses `web.xml`) — useful groundwork for a future J2EE-layer integration, out of scope here.

This was confirmed with a real fixture `.war` (a compiled test-fixture class in `WEB-INF/classes`, a dependency jar in `WEB-INF/lib`) built via `ZipOutputStream` with proper directory entries (real WAR-building tools like the Maven WAR plugin always include these; a zip missing them fails extraction — noted as a fixture-construction detail, not a code gap).

### An earlier, abandoned approach

An initial design attempted to hand-roll `ClasspathExpander` (turn an extracted WAR root into `WEB-INF/lib/*` wildcard classpath entries) and `ZipWarUnpacker` (manual unzip). That approach hit a real bug in SootUp 2.0.0's own wildcard-glob expansion (`JavaClassPathAnalysisInputLocation.handleWildCards` closes its `DirectoryStream` via try-with-resources before the lazy `Stream` wrapping it is consumed, silently yielding zero entries for any `dir/*` segment — reproduced independently of Maven/JUnit). Chasing that bug led to discovering `WarArchiveAnalysisInputLocation`, and from there, that the dispatch to it was already wired in for any `.war` classpath segment — making the custom code entirely unnecessary. That code was reverted.

### What's actually needed

1. A regression test proving `.war` classpath support and locking it in against future SootUp upgrades or refactors.
2. A README note documenting that `.war` files can be passed directly as classpath entries.

No CLI flag, no new Java classes — this is deliberately not a dedicated `--war` option; the plain classpath argument already routes `.war` files correctly.

### Known Gap

Some apps rely on JARs provided by the servlet container's shared/common lib directory (e.g. Tomcat's `$CATALINA_HOME/lib`) rather than bundling everything under `WEB-INF/lib`. Those classes are outside the WAR's own contents and won't be visible to the classpath — a pre-existing limitation of analyzing a WAR in isolation, not something this feature attempts to solve.

### Out of Scope (follow-up)

Wiring `WarArchiveAnalysisInputLocation.retrieveServletClasses()` / extracted `web.xml` / Spring config paths into the existing Python J2EE layer (`cross_war_bridge.py`, `bean_registry.py`) so it can consume a raw `.war` end-to-end. Those tools already take pre-extracted file paths as arguments and need no changes for this feature to land; auto-wiring them is a separate, smaller follow-up task.

## Testing

One regression test in `bytecode-analysis`: build a realistic fixture `.war` (with proper zip directory entries) containing a known test-fixture class plus a dependency jar, construct `BytecodeTracer` with the `.war` path as its classpath string (no other changes), and assert the class resolves via the existing public API (e.g. `dumpLineMap`).

## Commit Sequence

1. Regression test proving `.war` classpath support (`bytecode-analysis`).
2. README update documenting `.war` as a valid classpath entry.
