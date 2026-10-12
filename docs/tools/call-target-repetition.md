# call-target-repetition — Do call sites collapse onto few targets?

How many virtual and interface call sites share each target signature? `call-target-repetition`
is a diagnostic, not part of any pipeline. It tells you whether a cache keyed by target method
signature would pay off in `buildcg`'s CHA.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes call-target-repetition
```

## Options

None besides the CLI's global `--prefix` and classpath. The report always goes to stdout.

## Output

On the fixture app:

```text
Total virtual/interface call sites: 109
Distinct target method signatures:  67
Repetition ratio (call sites / distinct targets): 1.63x

Top 20 most-repeated call targets:
      13  <java.io.PrintStream: void println(java.lang.String)>
       9  <com.example.app.BwSink: java.lang.String record(java.lang.String)>
       8  <com.example.app.ConstTerminalFixture: java.lang.String sink(java.lang.String)>
       ...
```

A high ratio — many call sites, few distinct targets — is the evidence that would justify a
target-keyed cache.

## Related tools

- [`buildcg`](buildcg.md) — the CHA run this diagnostic is about.

## Details

It scans each method body for `invokevirtual` and `invokeinterface` sites and tallies their
targets. It builds no call graph and runs no CHA, so it is far faster than `buildcg`.

`buildcg` caches `subtypesOf` per type, but SootUp's `resolveAllCallTargets` still redoes its
per-candidate lookup at every call site, even when the candidates came from the cache. This tool
measures whether a second cache keyed by target `MethodSignature` would help. No such cache exists
yet.
