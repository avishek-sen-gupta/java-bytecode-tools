# reindex — Regenerate a SCIP index

Need a SCIP index for an external code-intelligence tool? `reindex` compiles Java source trees with
`javac`, then indexes them with [`scip-java`](https://github.com/sourcegraph/scip-java) into one
`index.scip`. Nothing else in this repository reads it.

## Quick use

Needs `javac` and `scip-java` on the `PATH`.

<!-- corpus-only -->
```bash
uv run --project python reindex --src src/main/java --classes target/classes \
  --lib-dir lib --output target/index.scip
uv run --project python reindex --config reindex.conf
```

## Options

| Option | Meaning |
|---|---|
| `--config <file>` | A [config file](#config-file). Exclusive with `--src`/`--classes`/`--output`; flags override it per key. |
| `--src <dir>` | A source root. Repeatable. Needs `--classes` and `--output`. |
| `--classes <dir>` | A classes directory. Repeatable; the first is `javac -d`, all join the classpath. |
| `--output <file>` | Where to write `index.scip`. |
| `--encoding <charset>` | `javac -encoding`, e.g. `windows-874`. |
| `--lib-dir <dir>` | Add every `*.jar` here to the classpath. Repeatable. |
| `--add-exports <MODULE/PKG=TARGET>` | `javac --add-exports`, e.g. `java.base/sun.net.www.protocol.https=ALL-UNNAMED`. Repeatable. |

Use either `--config` or `--src`, never both.

## Output

One `index.scip` at `--output`, covering every source root.

## Known limitations

- **Duplicate classes keep the first copy.** Sources are de-duplicated by fully qualified name
  (path relative to their root), so overlapping roots compile, but a later, different copy is
  ignored.
- **Rerun after source changes** — the index is a snapshot.

## Related tools

- [`symbol-types`](symbol-types.md) — source-level symbol resolution inside this pipeline.

## Details

### Config file

`key=value`, one per line; `#` comments and blank lines are ignored; repeat a key for several
values. Keys: `src`, `classes`, `output`, `encoding`, `lib_dir`, `add_exports`.

```text
src=module-a/src/main/java
src=module-b/src/main/java
classes=module-a/target/classes
classes=module-b/target/classes
output=target/index.scip
```

Sources are compiled and then indexed with the same flags; `scip-java` reruns `javac` under its own
wrapper.
