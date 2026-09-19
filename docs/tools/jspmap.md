# J2EE Static Analysis Tools

A suite of composable CLI tools that derive a full static stack map of a JSF + Spring HttpInvoker application — from JSP button click to DAO — without running the app. Each tool reads and writes JSON so they can be piped together.

See [docs/j2ee-pipeline.md](../j2ee-pipeline.md) for the full dependency diagram and composition example.

---

## parse-faces-config

Parses `faces-config.xml` → JSF managed beans in UnifiedBeans format (fqcn, scope, entry-point metadata).

```bash
uv run --project python parse-faces-config \
  --faces-config /path/to/faces-config.xml \
  --ctags ctags.json \    # optional
  > jsf-beans.json
```

---

## parse-jsf-navigation

Parses `faces-config.xml` → navigation rules `{from, outcome, to_view}`.

```bash
uv run --project python parse-jsf-navigation \
  --faces-config /path/to/faces-config.xml \
  > nav-rules.json
```

---

## parse-spring-beans

Parses `applicationContext_*.xml` (following `<import>`) → UnifiedBeans with explicit wiring from `<property ref>`.

```bash
uv run --project python parse-spring-beans \
  --spring-config /path/to/applicationContext.xml \
  > spring-beans.json
```

---

## extract-http-invokers

Filters spring-beans to `HttpInvokerProxyFactoryBean` entries → URL tails + service interfaces.

```bash
uv run --project python extract-http-invokers \
  --beans spring-beans.json \
  > proxies.json
```

---

## parse-remoting-config

Parses `remoting-servlet.xml` → URL tail → service interface + implementation ref.

```bash
uv run --project python parse-remoting-config \
  --remoting-config /path/to/remoting-servlet.xml \
  > endpoints.json
```

---

## bridge-cross-war

Joins client-side HttpInvoker proxies with server-side remoting endpoints on URL tail.

```bash
uv run --project python bridge-cross-war \
  --proxies proxies.json \
  --endpoints endpoints.json \
  > bridges.json
```

---

## scan-getbean

Scans Spring bean source files for `getBean("literal")` calls (tree-sitter AST, no regex) → UnifiedBeans with implicit wiring.

```bash
uv run --project python scan-getbean \
  --beans spring-beans.json \
  --source-root /path/to/src \
  > spring-beans-wired.json
```

---

## bean-registry

Builds the whole registry in one command: discovers `faces-config.xml` and the Spring configs from
`web.xml`, reads `@ManagedBean` annotations from Java source, and merges all three by priority.
Prefer it over composing `parse-faces-config` + `parse-spring-beans` + `merge-beans` by hand; the
individual tools remain for pipelines that need to interpose a step (`scan-getbean`, say).

```bash
uv run --project python bean-registry \
  --web-xml ClientWar/WEB-INF/web.xml \
  --source-roots ClientWar/src,ClientWar/src-gen \
  --spring-configs extra-context.xml \
  --output unified-beans.json
```

| Option | Required | Description |
|--------|----------|-------------|
| `--web-xml <file>` | no | `web.xml` to discover `faces-config.xml` and Spring contexts from |
| `--spring-configs <list>` | no | Comma-separated Spring XML configs, *in addition to* what `web.xml` names |
| `--source-roots <list>` | no | Comma-separated Java source roots to scan for `@ManagedBean` |
| `--output <file>` | no | Write JSON to file (default: stdout) |

At least one of the three inputs is required.

**Priority — lower wins.** `jsf` (XML `<managed-bean>`) → `jsf-annotation` (`@ManagedBean`) →
`spring`. XML beats the annotation because JSF 2 says an XML entry overrides the annotation on the
same name; Spring is last because `DelegatingVariableResolver` consults the JSF context first.
Sources are merged in priority order rather than argument order, so a caller cannot change the
winner by accident.

Each bean carries its winning `source`. `metadata` holds per-source `counts` (what each source
declared *before* the merge, so they do not sum to `len(beans)` when a name was declared twice —
that is the point) and `collisions`, each naming the colliding sources and the winner.

**Exit status 3 means "nothing to register"** — no faces-config, no Spring context, no source
roots — which is a fact about the application, not a failure. Every other failure exits 1. A sweep
over many applications should treat 3 as "write an empty registry and carry on".

An `@ManagedBean` with no explicit name defaults to the class's simple name decapitalized the way
`java.beans.Introspector` does: `OrderBean` → `orderBean`, but `URLBean` → `URLBean`, since two
leading capitals are left alone.

---

## merge-beans

Merges multiple UnifiedBeans inputs (JSF + Spring) with JSF-first conflict resolution.

```bash
uv run --project python merge-beans \
  --jsf jsf-beans.json \
  --spring spring-beans-wired.json \
  --output unified-beans.json
```

Multiple `--spring` flags are accepted.

---

## parse-web-xml

Extracts `faces-config.xml` or Spring config paths declared in `web.xml`.

```bash
uv run --project python parse-web-xml \
  --web-xml /path/to/web.xml \
  --spring    # extract Spring config paths
```

---

## jspmap

Maps JSP EL actions through the call graph using a UnifiedBeans registry. Emits the same flat `{nodes, calls, metadata}` schema as [`calltree`](calltree.md).

**Invocation:** `uv run --project python jspmap [options]`

### Options

| Option | Required | Description |
|--------|----------|-------------|
| `--beans <file>` | yes | UnifiedBeans JSON from `bean-registry` or `merge-beans` (or `-` for stdin) |
| `--call-graph <file>` | yes | Call graph JSON from [`buildcg`](buildcg.md) |
| `--jsp-dir <dir>` | yes | Directory containing JSP files |
| `--pattern <regex>` | no | Restrict Java call graph traversal to this pattern (default: `.` = all) |
| `--jsp-filter <path>` | no | Analyze only this JSP (relative to `--jsp-dir`) |
| `--recurse` | no | Follow transitive `<jsp:include>` from `--jsp-filter` |
| `--extensions <list>` | no | Comma-separated file extensions (default: `jsp,jspf,xhtml`) |
| `--on-unresolved <error\|skip>` | no | What to do with an EL binding the call graph cannot account for. Default `error`. See [Unresolved EL](#unresolved-el). |
| `--unresolved-output <file>` | no | Write EL bindings whose *bean* is absent from the registry here. See [Unresolved EL](#unresolved-el). |
| `--output <file>` | no | Write flat graph JSON to file (writes stdout if omitted) |

### Examples

```bash
# Basic (piped from merge-beans)
uv run --project python merge-beans \
  --jsf jsf-beans.json \
  --spring spring-beans.json \
  | uv run --project python jspmap \
      --jsp-dir /path/to/jsps \
      --beans - \
      --call-graph callgraph.json \
      | uv run --project python calltree-print

# With pattern and rendering
uv run --project python jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --jsp-dir /path/to/jsps \
  --pattern '^com\.example\.' \
  | uv run --project python calltree-to-dot --svg --output jspmap.svg

# Single JSP with includes
uv run --project python jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --jsp-dir /path/to/jsps \
  --jsp-filter admin/orders.jsp \
  --recurse \
  --output admin-orders.json
```

### Unresolved EL

Two different things can go wrong with an EL expression, and they are separate buckets because
they mean different things.

**The bean is not in the registry** (`#{fooBean.bar}` with no `fooBean`). Nothing can be grafted —
no node, no edge, no diagnostic — so these vanish silently unless you ask for them.
`--unresolved-output <file>` writes them:

```json
{
  "unresolved": [{"jsp": "admin/orders.jsp", "el": "fooBean.bar", "bean_name": "fooBean"}],
  "metadata": {"total_el_actions": 34676, "unresolved_count": 22562}
}
```

A great many of these are `dataTable` `var` aliases, which are not beans and never will be; the
rest are beans the registry genuinely lacks. Telling the two apart is the consumer's job. The
graph is byte-identical whether or not the flag is given.

**The bean resolves but the call graph has no method for it.** `--on-unresolved error` (the
default) aborts the run, which is right for a single application: it usually means the wrong graph
was passed, and a graph silently missing a view's entry points is worse than no graph.
`--on-unresolved skip` drops that one binding and records it under `metadata.unresolved_actions`
as `{jsp, el, bean, member, reason}`. Use `skip` when sweeping many applications, where stopping
on the first miss means never seeing any of the other views.

Under `skip`, the JSP and EL nodes the action already added stay: an EL node with no outgoing
method edge is the truthful record that the view binds something the graph cannot explain.
Everything that did resolve is unaffected, and a whole-program graph normally reports nothing here.

**EL bindings resolve against the whole method universe**, not just the callers. `callees` is
keyed by caller, so a method that calls nothing is absent from its keys — and property getters are
overwhelmingly leaves, since `return this.field` has no invoke in it. jspmap unions `callees` keys,
the callee lists, `methodLines` and `seededFrom`, so `#{bean.name}` resolves to a getter like any
other method.

### Root-seeded call graphs

See [`buildcg`](buildcg.md#rooted-mode-root-seeded-cha) for what `--from`/`seededFrom` mean.
jspmap's entry points come from JSP EL expressions (`bean.method`), each resolved to a Java
signature at grafting time. `jspmap` refuses to graft an EL action whose resolved entry point is
not in `seededFrom`, naming the offending entry point, rather than silently walking a call graph
that cannot answer for it. In practice this means `--call-graph` almost always needs to be a
whole-program graph (no `--from`) for `jspmap` — a rooted graph would have to have been seeded
from every one of the JSPs' resolved entry points to be usable, which is rarely the case.

`jspmap` also refuses a [`seededTo`](buildcg.md#seededto--backward-slices-and-the-three-graph-states)
backward-sliced graph outright. jspmap walks forward from EL-derived entry points it discovers on
its own, and a `seededTo` graph has no full callee sets to walk — it holds path edges to targets
jspmap never asked for.

---

## Full J2EE Pipeline Example

The cross-WAR path — client HttpInvoker proxies joined to server remoting endpoints — still needs
the individual tools; the bean registry does not.

```bash
WEB=ClientWar/WEB-INF
APP=ServerWar/WEB-INF

# Bean registry: faces-config + Spring contexts + @ManagedBean, in one command
uv run --project python bean-registry \
  --web-xml $WEB/web.xml --source-roots ClientWar/src --output unified-beans.json

# Cross-WAR bridge
uv run --project python parse-spring-beans --spring-config $WEB/applicationContext.xml > spring-web.json
uv run --project python extract-http-invokers --beans spring-web.json > proxies.json
uv run --project python parse-remoting-config --remoting-config $APP/remoting-servlet.xml > endpoints.json
uv run --project python bridge-cross-war --proxies proxies.json --endpoints endpoints.json > bridges.json

# Map JSP actions through the call graph
uv run --project python jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --jsp-dir ClientWar/WebContent \
  | uv run --project python calltree-to-dot --svg --output jspmap.svg
```

To layer implicit `getBean()` wiring in, compose by hand instead — see
[docs/j2ee-pipeline.md](../j2ee-pipeline.md).
