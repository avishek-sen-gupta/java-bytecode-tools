# extra-cp — Resolve cross-module classpath dependencies for Java EE JARs

For every JAR in `--reactor-dir`, emits a JSONL record listing the additional
JARs needed on the `buildcg` classpath so that cross-module calls — EJB delegates,
CICS links, and similar boundaries — are visible to CHA.

**Invocation:** `uv run --project python extra-cp --reactor-dir <dir> [options]`

## How it works

One fixpoint per reactor JAR, starting from that JAR. Every JAR added in one
round contributes, in the next:

- **Reference providers** — the search-path JARs defining the project-prefix
  classes its constant pool references that no JAR added so far defines.
- **@Remote implementors** — every JAR holding a class that implements a remote
  interface it defines. This bridges the EJB client/implementation split that
  references alone cannot cross, because the client JAR deliberately never
  references the implementation class.

It stops when a round adds nothing, so an implementor JAR's own references are
followed too.

Which interfaces are remote is read from the whole search path, since the
annotation may sit on either side:

- an interface annotated `@Remote`;
- the interfaces a bean class names in `@Remote(X.class, …)`;
- a bean class's business interfaces, when it carries a bare `@Remote`.

A class implements an interface if any of its superclasses or superinterfaces,
transitively, is that interface. Both `javax.ejb.Remote` and
`jakarta.ejb.Remote` are recognised.

Implementors are also matched by **simple name**, deliberately: a bean may
implement a same-named copy of the remote interface in another package, as
client stubs do. The price is that an unrelated class with the same simple name
also matches, which adds a JAR but never loses one.

## Classpath order

SootUp resolves a class to the first JAR on the classpath that defines it, so the
order of `extra_jars` decides which copy of a duplicated class is analysed.

1. **Referenced JARs first** — those found as reference providers. The own JAR was
   compiled against these.
2. **Implementor-only JARs after** — found solely because they implement a remote
   interface. They are there for CHA to see, and must never shadow a referenced copy.

Within each tier, a JAR whose copy of a shared class implements a strict superset of
another's interfaces sorts first; otherwise alphabetical.

When two extras define the same class differently, `extra-cp` prints a
`warning: <jar>: <class> is defined differently in a.jar > b.jar; the first wins` line
to stderr. Stale copies of one JAR scattered across a corpus are not resolved, only
reported: which copy is right cannot be known without a module-to-WAR mapping.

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
- Implementor resolution handles EJB 3.x `@Remote` interfaces only. EJB 2.x home interfaces and
  Spring/CDI injection require different resolution strategies not covered here.
