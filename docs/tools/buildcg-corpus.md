# buildcg-corpus — Build a call graph for every JAR in a reactor

Runs [`buildcg`](buildcg.md) once per JAR in `--reactor-dir`, in parallel, each on that JAR's own
classpath plus the extra JARs [`extra-cp`](extra-cp.md) resolved for it.

**Invocation:** `uv run --project python buildcg-corpus --reactor-dir <dir> --out-dir <dir> [options]`

`JBT_HOME` must point at this repo's root; the tool runs `$JBT_HOME/scripts/bytecode.sh`.

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--reactor-dir <dir>` | yes | Directory of compiled JARs (non-recursive). One `buildcg` run per JAR. |
| `--out-dir <dir>` | yes | Where `cg/` and `logs/` are written. There is no default. |
| `--extra-cp <file>` | no | JSONL from `extra-cp`. Each JAR's classpath is the JAR followed by its `extra_jars`, in order. |
| `--force` | no | Delete every existing call graph and rebuild it. A failed JAR is left with no output. |
| `--workers <n>` | no | Parallel runs. Default 2, or `$WORKERS`. |
| `--heap <size>` | no | `-Xmx` for each run. Default `6g`, or `$HEAP`. |

## Output

- `<out-dir>/cg/<jar-stem>.json` — the call graph.
- `<out-dir>/logs/<jar-stem>.buildcg.log` — that run's stdout and stderr.

Progress is logged as each JAR finishes: `[ 3/12] OK   name (1m15s)`, `SKIP`, or
`FAIL name (4s) — see <log>`. The exit code is 1 if any JAR failed.

## Skipping, and when to use `--force`

A JAR whose `cg/<stem>.json` exists is skipped. The file is written under a `.partial` name and
renamed only when `buildcg` exits 0 *and* produced output, so an existing file always means a
complete graph. A failed run leaves no output and is retried next time. `--force` overwrites
unconditionally: each existing graph is deleted before its JAR is rebuilt.

**A skip does not notice that its inputs changed.** A graph built before the classpath changed is
reused as it is. Rerun with `--force` after:

- changing `extra-cp` (its resolution or its ordering — see [Classpath
  order](extra-cp.md#classpath-order)), or
- changing `buildcg` itself.
