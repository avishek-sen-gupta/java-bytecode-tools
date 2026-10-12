# extra-cp — The cross-module classpath each Java EE JAR needs

Why is a call into another module missing from the call graph? Usually because that module's JAR
was not on the classpath. `extra-cp` works out, for every JAR in a reactor, which other JARs
`buildcg` needs so that cross-module calls — EJB delegates, CICS links and the like — are visible.

## Quick use

<!-- corpus-only -->
```bash
uv run --project python extra-cp --reactor-dir build/jars --webinf-lib corpus/ \
  --output extra-cp.jsonl
jq -r 'select(.jar == "orders-web.jar") | ([.jar] + .extra_jars) | join(":")' extra-cp.jsonl
```

Prefix the own JAR's path to its `extra_jars` and pass the result as the `buildcg` classpath, or
hand the file to [`buildcg-corpus`](buildcg-corpus.md) to do that for every JAR.

## Options

| Option | Meaning |
|---|---|
| `--reactor-dir <dir>` | Required. The project's own compiled JARs (not recursive). |
| `--webinf-lib <dir>` | Search every `**/WEB-INF/lib/*.jar` under this corpus root. Repeatable. Use for Java EE WAR layouts. |
| `--search-dir <dir>` | Search every `**/*.jar` under this directory. Repeatable. |
| `--output <file>` | Write JSONL here instead of stdout. |

## Output

One line per reactor JAR that needs anything; JARs with no cross-module dependencies get no line.
`extra_jars` is in [classpath order](#classpath-order):

```json
{"jar": "myapp-1.0.jar", "extra_jars": ["/abs/path/dep1.jar", "/abs/path/dep2.jar"]}
```

## Known limitations

- **A class defined differently by two extras is resolved by order, not by knowing which is
  right.** The first wins, and stderr says so:
  `warning: <jar>: <class> is defined differently in a.jar > b.jar; the first wins`. Stale copies of
  one JAR scattered across a corpus are reported, not fixed — choosing needs a module-to-WAR
  mapping ([background](../archive/extra-cp-jar-level-ordering-can-prefer-stale-copy.md)).
- **Implementors match by simple name**, so an unrelated class with the same simple name adds a JAR
  (never loses one).
- **EJB 3.x `@Remote` only.** EJB 2.x home interfaces and Spring/CDI injection are not resolved.
- **Only project classes count** — the prefix set comes from the classes in `--reactor-dir`; JDK
  and third-party references are ignored.

## Related tools

- [`buildcg-corpus`](buildcg-corpus.md) — builds every JAR's call graph from this file.
- [`buildcg`](buildcg.md) — consumes the classpath.
- Recipe: [running on a real codebase](../recipes.md#running-on-a-real-codebase).

## Details

### How it works

One fixpoint per reactor JAR, starting from that JAR. Each JAR added contributes, next round:

- **Reference providers** — search-path JARs defining project classes its constant pool references
  that no added JAR defines yet.
- **`@Remote` implementors** — every JAR holding a class that implements a remote interface it
  defines. This crosses the EJB client/implementation split, which references cannot: the client
  never references the implementation.

It stops when a round adds nothing. An interface is remote if it is annotated `@Remote`, named in
a bean's `@Remote(X.class, …)`, or is a business interface of a bean with a bare `@Remote`; both
`javax.ejb.Remote` and `jakarta.ejb.Remote` count. Implementation is transitive through
superclasses and superinterfaces. Matching by simple name is deliberate: client stubs implement a
same-named copy of the interface in another package.

### Classpath order

SootUp loads a class from the first JAR that defines it, so `extra_jars` order decides which copy
of a duplicated class is analysed:

1. **Referenced JARs first** — the own JAR was compiled against these.
2. **Implementor-only JARs after** — there for CHA to see; they must never shadow a referenced
   copy.

Within a tier, a JAR whose copy of a shared class implements a strict superset of another's
interfaces sorts first; otherwise alphabetical.
