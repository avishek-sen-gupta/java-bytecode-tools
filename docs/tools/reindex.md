# reindex — Regenerate a SCIP index

Compiles one or more Java source trees with `javac`, then indexes them with `scip-java` into a
single `index.scip`. Run whenever source files change.

**Invocation:** `uv run --project python reindex [options]`

Requires `javac` and [`scip-java`](https://github.com/sourcegraph/scip-java) on `PATH`.

## Options

Either `--config` or `--src` — never both.

| Option | Required | Description |
|--------|----------|-------------|
| `--config <file>` | no* | Config file (see below). Exclusive with `--src`/`--classes`/`--output`. |
| `--src <dir>` | no* | Source root; repeatable. Requires `--classes` and `--output`. |
| `--classes <dir>` | with `--src` | Classes dir; repeatable. The **first** is `javac -d`; all are joined into `-cp`. |
| `--output <file>` | with `--src` | Output `index.scip` path |
| `--encoding <charset>` | no | `javac -encoding` value, e.g. `windows-874` |
| `--lib-dir <dir>` | no | Directory whose `*.jar` files are added to `-cp`; repeatable |
| `--add-exports <MODULE/PKG=TARGET>` | no | `javac --add-exports` value; repeatable, e.g. `java.base/sun.net.www.protocol.https=ALL-UNNAMED` |

## Config file

`key=value`, one per line; `#` comments and blank lines ignored. Keys may repeat to build arrays.
The same keys as the flags: `src`, `classes`, `output`, `encoding`, `lib_dir`, `add_exports`.

```
src=module-a/src/main/java
src=module-b/src/main/java
classes=module-a/target/classes
classes=module-b/target/classes
output=target/index.scip
```

CLI flags override the config file per key.

## Examples

```bash
uv run --project python reindex --config reindex.conf

uv run --project python reindex \
  --src src/main/java \
  --classes target/classes \
  --lib-dir lib \
  --output target/index.scip
```

## Notes

- Source files are collected recursively and **de-duplicated by FQCN** (path relative to its source
  root), keeping the first occurrence — so overlapping source roots that ship the same class twice
  do not break the compile.
- Sources are compiled *and then* indexed, with the same flags both times; `scip-java` re-runs
  `javac` under its own wrapper.
- Nothing else in this repo reads `index.scip`. It exists for external SCIP consumers; use
  [`symbol-types`](symbol-types.md) for source-level symbol resolution inside the pipeline.
