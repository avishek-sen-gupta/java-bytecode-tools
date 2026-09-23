# extra-cp — Resolve cross-module classpath dependencies for Java EE JARs

For every JAR in `--reactor-dir`, emits a JSONL record listing the additional
JARs needed on the `buildcg` classpath so that cross-module calls — EJB delegates,
CICS links, and similar boundaries — are visible to CHA.

**Invocation:** `uv run --project python extra-cp --reactor-dir <dir> [options]`

## How it works

Three-pass closure per reactor JAR:

1. **Fixpoint reference scan** — reads each class file's constant pool for
   class names not defined in the own JAR; locates their provider JARs in the
   search paths; repeats on each newly-found JAR until no new providers appear.

2. **@Remote implementor resolution** — scans the resulting classpath for
   `@Remote`-annotated EJB interfaces; adds the JAR containing each interface's
   concrete implementor. This bridges the EJB client/implementation split that
   pass 1 cannot reach, because the client JAR deliberately never references the
   implementation class.

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--reactor-dir <dir>` | yes | Directory containing the own compiled JARs to analyse (non-recursive). |
| `--search-dir <dir>` | repeatable | Directory to search recursively for dependency JARs. |
| `--webinf-lib <dir>` | repeatable | Corpus root whose `WEB-INF/lib` directories are searched for JARs. Equivalent to passing every `WEB-INF/lib` subdirectory as `--search-dir`; use this when your JARs are deployed in standard Java EE WAR layout. |
| `--output <file>` | no | Write JSONL here instead of stdout. |

## Output

One JSON line per reactor JAR that has at least one dependency:

```json
{"jar": "myapp-1.0.jar", "extra_jars": ["/abs/path/dep1.jar", "/abs/path/dep2.jar"]}
```

JARs with no cross-module dependencies produce no output line.

## Examples

```bash
# Java EE WAR layout: use --webinf-lib to search WEB-INF/lib dirs automatically
uv run --project python extra-cp \
  --reactor-dir build/jars \
  --webinf-lib  /path/to/corpus \
  --output      extra-cp.jsonl

# Explicit search directories
uv run --project python extra-cp \
  --reactor-dir build/jars \
  --search-dir  src/APP/WebContent/WEB-INF/lib \
  --search-dir  build/jars \
  --output      extra-cp.jsonl

# Pipe to stdout
uv run --project python extra-cp \
  --reactor-dir build/jars \
  --webinf-lib  /path/to/corpus \
  | jq .
```

## Notes

- `--webinf-lib DIR` rglobs `DIR/**/WEB-INF/lib/*.jar`. `--search-dir DIR` rglobs
  `DIR/**/*.jar`. Use `--webinf-lib` for Java EE corpus roots; use `--search-dir`
  for arbitrary library directories.
- The project prefix set is derived automatically from the classes defined in
  `--reactor-dir`. Only classes whose package roots appear in that set are
  considered cross-module references; JDK and third-party classes are ignored.
- The output is consumed by `buildcg` via a colon-separated classpath argument.
  Concatenate `own_jar + ":" + ":".join(extra_jars)` before passing to
  `scripts/bytecode.sh`.
- Pass 2 handles EJB 3.x `@Remote` interfaces only. EJB 2.x home interfaces and
  Spring/CDI injection require different resolution strategies not covered here.
