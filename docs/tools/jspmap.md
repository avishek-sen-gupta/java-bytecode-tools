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
| `--classpath <paths>` | yes | Colon-separated JARs and class directories — the same classpath passed to [`buildcg`](buildcg.md). It serves two purposes at once: SootUp's view of the application, and the classloader reflection resolves bean classes against. No glob expansion, so `WEB-INF/lib/*` must be expanded into colon-separated entries. |
| `--pattern <regex>` | no | Restrict Java call graph traversal to this pattern (default: `.` = all) |
| `--jsp-filter <path>` | no | Analyze only this JSP (relative to `--jsp-dir`) |
| `--recurse` | no | Follow transitive `<jsp:include>` from `--jsp-filter` |
| `--extensions <list>` | no | Comma-separated extension patterns (default: `jsp,jspf,xhtml`). Each is a **regex** matched against the whole text after a filename's last dot, case-insensitively — `jspx?` covers `.jsp` and `.jspx`. A leading dot is stripped, so `.JSP` works; a pattern meant to begin with the any-character `.` is therefore rejected as invalid rather than quietly matching nothing. A pattern cannot contain a comma, which is the separator. An empty or all-blank value is **refused**, since scanning for no extensions is indistinguishable from an empty directory. |
| `--on-unresolved <error\|skip>` | no | Default `error`, which aborts **only** on the causes a person can act on — see the table in [Unresolved EL](#unresolved-el). `skip` records everything and never aborts. |
| `--unresolved-output <file>` | no | Write every unresolved EL binding, with its `reason_code`, to this file as well as to `metadata`. See [Unresolved EL](#unresolved-el). |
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
      --classpath app.jar:WEB-INF/lib/some.jar \
      | uv run --project python calltree-print

# With pattern and rendering
uv run --project python jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --classpath app.jar:WEB-INF/lib/some.jar \
  --jsp-dir /path/to/jsps \
  --pattern '^com\.example\.' \
  | uv run --project python calltree-to-dot --svg --output jspmap.svg

# Single JSP with includes
uv run --project python jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --classpath app.jar:WEB-INF/lib/some.jar \
  --jsp-dir /path/to/jsps \
  --jsp-filter admin/orders.jsp \
  --recurse \
  --output admin-orders.json
```

### Unresolved EL

An EL expression that produces no edge is reported with a **machine-readable
`reason_code`**, because the causes differ in what a person can do about them. Consumers
branch on the code; the free-text `reason` beside it names the class and member that a
code cannot.

| `reason_code` | Meaning | `--on-unresolved error` | `skip` |
|---|---|---|---|
| `no_such_member` | The bean resolved; it has no readable property and no no-arg method of that name. A stale registry, or a typo in the JSP. | **aborts** | records |
| `unknown_bean` | The name is not in the registry. Overwhelmingly `dataTable` `var` aliases, which are not beans and never will be. | records | records |
| `no_member_referenced` | No member is named: a bare `#{bean}`, or the bean subscripted directly as `#{bean['k']}`. Either way there is no Java method to bind. | records | records |
| `implicit_property` | EL's implicit `class` property, whose read method is `java.lang.Object.getClass`. The member exists; it is just never an application method. | records | records |
| `method_with_arguments` | An EL 2.2 invocation, `#{bean.save(item)}`. The member exists and the expression is valid; this resolver binds no-arg members only. | records | records |
| `unresolvable_class` | Neither reflection nor the class file could answer: the bean's own class file is absent or unreadable, or the member lives on a supertype whose file is absent. A bean whose *supertype* is absent is **not** this — its own declared members resolve from its class file. | records | records |
| `parse_error` | The EL parser rejected the text. | records | records |
| `not_a_value_expression` | It parsed, but the root is not a property chain — `#{a.b and c.d}`, a comparison, arithmetic. | records | records |
| `unresolvable_index` | A property is read *past* an `[i]` whose element type cannot be determined — `#{bean.attrs['k'].name}` on a `Map<String,Object>`. A **trailing** index is not an error: nothing follows it, so the collection getter is the method invoked and it resolves normally. | records | records |
| `not_in_call_graph` | It resolved to a class and method the call graph has no signature for. | aborts only on a [root-seeded](buildcg.md#rooted-mode-root-seeded-cha) graph | records |
| `not_seeded_for_traversal` | It resolved, but the signature is not among a root-seeded graph's seed roots, so walking forward from it would return truncated callees. The leaf edge is kept and the walk withheld. | aborts | records |

Only `no_such_member` aborts, because only it means something a person can act on. The others
are all things real JSPs contain and no registry can fix — making any of them fatal would abort
essentially every real run on its first `dataTable`.

Two of them exist precisely because they are *not* missing members: `#{bean.class}` and
`#{bean.save(item)}` both name something that exists, so routing either onto `no_such_member`
would abort a whole run over an expression nobody can fix. If you are adding a cause, the test is
whether a person reading the message could do anything about it.

One more number aborts regardless of code: if **every** registered bean class fails to load,
`--on-unresolved error` refuses outright. That is a `--classpath` which does not contain the
application, and the output is otherwise indistinguishable from an application binding nothing.

Everything is recorded under `metadata`, in one list with a counts breakdown:

```json
"unresolved_expressions": [
  {"file": "list.jsp", "expression": "#{row.name}",
   "reason_code": "unknown_bean", "reason": "unknown bean: row"}
],
"unresolved_counts": {"unknown_bean": 412, "no_such_member": 3, "checked": 1842},
"bean_count": 40,
"beans_reflected": 36,
"beans_read_from_class_file": 3,
"beans_unreadable": 1
```

`checked` is the population the counts were drawn from: a zero next to it is a result,
where a bare zero is only a claim. **`beans_unreadable` is the one to read first.** A
`--classpath` that does not actually contain the application yields no readable bean at all,
and the output is then indistinguishable from an application whose EL genuinely resolves to
nothing, except by that number — `--on-unresolved error` refuses outright when every bean is
unreadable.

`beans_read_from_class_file` counts beans that did **not** load but whose own class file was
read: overwhelmingly a supertype missing from the classpath. Those beans still contribute every
member they declare themselves, so the number is informational rather than a problem. A member
inherited from the absent supertype reports `unresolvable_class`, because the tool genuinely
could not see whether it exists — which is what keeps `no_such_member` claimable only when the
whole hierarchy was visible.

`--unresolved-output <file>` writes the same list to its own file, for sweeping many
applications:

```json
{
  "unresolved": [
    {"file": "admin/orders.jsp", "expression": "#{fooBean.bar}",
     "reason_code": "unknown_bean", "reason": "unknown bean: fooBean"}
  ],
  "metadata": {"total_occurrences": 34676, "unresolved_count": 22562}
}
```

The graph is byte-identical whether or not the flag is given.

Under either mode the JSP and EL nodes stay: an EL node with no outgoing method edge is the
truthful record that the view binds something the graph cannot explain.

**EL bindings resolve against the whole method universe**, not just the callers. `callees` is
keyed by caller, so a method that calls nothing is absent from its keys — and property getters
are overwhelmingly leaves, since `return this.field` has no invoke in it. jspmap unions
`callees` keys, the callee lists, `methodLines` and `seededFrom`, so `#{bean.name}` resolves
to a getter like any other method. The signature is matched on the **declaring** class and the
**no-arg** member, so an inherited getter resolves under the class that declares it, and an
overload taking arguments is never grafted.

### How an expression is classified

`kind` is a property of the terminal method alone:

| Terminal | `kind` | What jspmap does |
|---|---|---|
| returns `void` | `action` | walks the call graph forward from it |
| named `get*` or `is*` | `value` | leaf edge only |
| anything else | `ambiguous` | both, and logs the ambiguity |

How the chain reached the method does not enter into it: `#{bean.rows[0].delete}` is an
action if `delete()` returns void, index or no index. A ternary is `conditional`, and each
branch carries its own `kind`, `terminal` and `reason_code` under
`chain[].true_branch` / `chain[].false_branch`.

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
  --classpath app.jar:WEB-INF/lib/some.jar \
  --jsp-dir ClientWar/WebContent \
  | uv run --project python calltree-to-dot --svg --output jspmap.svg
```

To layer implicit `getBean()` wiring in, compose by hand instead — see
[docs/j2ee-pipeline.md](../j2ee-pipeline.md).
