# buildcg — Build Call Graph

Scans all project classes matching the prefix, extracts invoke statements, and records caller-to-callee edges. Resolves polymorphic dispatch by mapping interfaces to concrete implementations.

**Invocation:** `scripts/bytecode.sh [--prefix <pkg>]... <classpath> buildcg [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--output <file>` | no | Write JSON to file instead of stdout |

## Input

Compiled `.class` files on the classpath. No prior tool output required.

## Output Schema

```json
{
  "callees": {
    "<com.example.app.OrderController: void handleGet()>": [
      "<com.example.app.OrderService: void processOrder()>"
    ]
  },
  "callsites": {
    "<com.example.app.OrderController: void handleGet()>": {
      "<com.example.app.OrderService: void processOrder()>": 42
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

- `callees` — map from caller signature to list of callee signatures
- `callsites` — map from caller signature → callee signature → source line number of the call
- `methodLines` — map from method signature → `{lineStart, lineEnd}` source line range

## Examples

```bash
# Write to file
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json

# Stream to stdout
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg > callgraph.json

# Inspect a few callers
jq '.callees | to_entries[:5]' callgraph.json

# Inspect callsite lines for one method
jq '.callsites["<com.example.app.OrderController: void handleGet()>"]' callgraph.json
```

## Notes

- Rebuild whenever compiled classes change
- Required by: [cfg-index](cfg-index.md), [calltree](calltree.md), [jspmap](jspmap.md)
- Runs SootUp's whole-program CHA (Class Hierarchy Analysis), seeded from every non-abstract
  project method — CHA precision over RTA is intentional for DI-heavy codebases; see
  `docs/superpowers/specs/2026-05-26-rta-callgraph-design.md`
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
