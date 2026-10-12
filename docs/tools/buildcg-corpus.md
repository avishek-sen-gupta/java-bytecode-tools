# buildcg-corpus — Build a call graph for every JAR in a reactor

Need call graphs for a whole multi-module build? `buildcg-corpus` runs [`buildcg`](buildcg.md)
once per JAR in a directory, in parallel, each on that JAR plus the extra JARs
[`extra-cp`](extra-cp.md) resolved for it.

## Quick use

<!-- corpus-only -->
```bash
uv run --project python extra-cp --reactor-dir reactor/ --output extra-cp.jsonl
JBT_HOME="$PWD" uv run --project python buildcg-corpus \
  --reactor-dir reactor/ --extra-cp extra-cp.jsonl --out-dir corpus-out/
```

`JBT_HOME` must point at this repository; the tool runs `$JBT_HOME/scripts/bytecode.sh`.

## Options

| Option | Meaning |
|---|---|
| `--reactor-dir <dir>` | Required. Directory of compiled JARs (not recursive). One `buildcg` run per JAR. |
| `--out-dir <dir>` | Required. Where `cg/` and `logs/` are written. |
| `--extra-cp <file>` | JSONL from `extra-cp`. Each JAR's classpath is the JAR followed by its `extra_jars`, in order. |
| `--force` | Delete and rebuild every existing call graph. |
| `--workers <n>` | Parallel runs. Default 2, or `$WORKERS`. |
| `--heap <size>` | `-Xmx` per run. Default `6g`, or `$HEAP`. |

## Output

- `<out-dir>/cg/<jar-stem>.json` — the call graph.
- `<out-dir>/logs/<jar-stem>.buildcg.log` — that run's stdout and stderr.
- Progress per JAR: `[ 3/12] OK   name (1m15s)`, `SKIP`, or `FAIL name (4s) — see <log>`. Exit 1
  if any JAR failed.

## Known limitations

- **A skipped JAR is not rebuilt when its inputs change.** See
  [Skipping, and when to use `--force`](#skipping-and-when-to-use---force).

## Related tools

- [`extra-cp`](extra-cp.md) — produces the per-JAR classpath this tool consumes.
- [`buildcg`](buildcg.md) — what runs for each JAR.
- Recipe: [running on a real codebase](../recipes.md#running-on-a-real-codebase).

## Details

### Skipping, and when to use `--force`

A JAR whose `cg/<stem>.json` exists is skipped. Graphs are written under a `.partial` name and
renamed only when `buildcg` exits 0 and produced output, so an existing file is always complete; a
failed run leaves nothing and is retried next time. `--force` deletes each existing graph before
rebuilding its JAR (a JAR that then fails is left with no output).

A skip does not notice that its inputs changed. Rerun with `--force` after changing `extra-cp`'s
resolution or ordering (see [Classpath order](extra-cp.md#classpath-order)), or after changing
`buildcg` itself.
