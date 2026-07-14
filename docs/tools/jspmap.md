# J2EE Static Analysis Tools

A suite of composable CLI tools that derive a full static stack map of a JSF + Spring HttpInvoker application — from JSP button click to DAO — without running the app. Each tool reads and writes JSON so they can be piped together.

See [docs/j2ee-pipeline.md](../j2ee-pipeline.md) for the full dependency diagram and composition example.

---

## parse-faces-config

Parses `faces-config.xml` → JSF managed beans in UnifiedBeans format (fqcn, scope, entry-point metadata).

```bash
uv --directory python run parse-faces-config \
  --faces-config /path/to/faces-config.xml \
  --ctags ctags.json \    # optional
  > jsf-beans.json
```

---

## parse-jsf-navigation

Parses `faces-config.xml` → navigation rules `{from, outcome, to_view}`.

```bash
uv --directory python run parse-jsf-navigation \
  --faces-config /path/to/faces-config.xml \
  > nav-rules.json
```

---

## parse-spring-beans

Parses `applicationContext_*.xml` (following `<import>`) → UnifiedBeans with explicit wiring from `<property ref>`.

```bash
uv --directory python run parse-spring-beans \
  --config /path/to/applicationContext.xml \
  > spring-beans.json
```

---

## extract-http-invokers

Filters spring-beans to `HttpInvokerProxyFactoryBean` entries → URL tails + service interfaces.

```bash
uv --directory python run extract-http-invokers \
  --beans spring-beans.json \
  > proxies.json
```

---

## parse-remoting-config

Parses `remoting-servlet.xml` → URL tail → service interface + implementation ref.

```bash
uv --directory python run parse-remoting-config \
  --remoting-config /path/to/remoting-servlet.xml \
  > endpoints.json
```

---

## bridge-cross-war

Joins client-side HttpInvoker proxies with server-side remoting endpoints on URL tail.

```bash
uv --directory python run bridge-cross-war \
  --proxies proxies.json \
  --endpoints endpoints.json \
  > bridges.json
```

---

## scan-getbean

Scans Spring bean source files for `getBean("literal")` calls (tree-sitter AST, no regex) → UnifiedBeans with implicit wiring.

```bash
uv --directory python run scan-getbean \
  --beans spring-beans.json \
  --source-root /path/to/src \
  > spring-beans-wired.json
```

---

## merge-beans

Merges multiple UnifiedBeans inputs (JSF + Spring) with JSF-first conflict resolution.

```bash
uv --directory python run merge-beans \
  --jsf jsf-beans.json \
  --spring spring-beans-wired.json \
  --output unified-beans.json
```

Multiple `--spring` flags are accepted.

---

## parse-web-xml

Extracts `faces-config.xml` or Spring config paths declared in `web.xml`.

```bash
uv --directory python run parse-web-xml \
  --web-xml /path/to/web.xml \
  --spring    # extract Spring config paths
```

---

## jspmap

Maps JSP EL actions through the call graph using a UnifiedBeans registry. Emits the same flat `{nodes, calls, metadata}` schema as [`calltree`](calltree.md).

**Invocation:** `uv --directory python run jspmap [options]`

### Options

| Option | Required | Description |
|--------|----------|-------------|
| `--beans <file>` | yes | UnifiedBeans JSON from `merge-beans` (or `-` for stdin) |
| `--call-graph <file>` | yes | Call graph JSON from [`buildcg`](buildcg.md) |
| `--jsp-dir <dir>` | yes | Directory containing JSP files |
| `--pattern <regex>` | no | Restrict Java call graph traversal to this pattern (default: `.` = all) |
| `--jsp-filter <path>` | no | Analyze only this JSP (relative to `--jsp-dir`) |
| `--recurse` | no | Follow transitive `<jsp:include>` from `--jsp-filter` |
| `--extensions <list>` | no | Comma-separated file extensions (default: `jsp,jspf,xhtml`) |
| `--output <file>` | no | Write flat graph JSON to file (writes stdout if omitted) |

### Examples

```bash
# Basic (piped from merge-beans)
uv --directory python run merge-beans \
  --jsf jsf-beans.json \
  --spring spring-beans.json \
  | uv --directory python run jspmap \
      --jsp-dir /path/to/jsps \
      --beans - \
      --call-graph callgraph.json \
      | uv --directory python run calltree-print

# With pattern and rendering
uv --directory python run jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --jsp-dir /path/to/jsps \
  --pattern '^com\.example\.' \
  | uv --directory python run calltree-to-dot --svg --output jspmap.svg

# Single JSP with includes
uv --directory python run jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --jsp-dir /path/to/jsps \
  --jsp-filter admin/orders.jsp \
  --recurse \
  --output admin-orders.json
```

### Root-seeded call graphs

See [`buildcg`](buildcg.md#rooted-mode-root-seeded-cha) for what `--from`/`seededFrom` mean.
jspmap's entry points come from JSP EL expressions (`bean.method`), each resolved to a Java
signature at grafting time. `jspmap` refuses to graft an EL action whose resolved entry point is
not in `seededFrom`, naming the offending entry point, rather than silently walking a call graph
that cannot answer for it. In practice this means `--call-graph` almost always needs to be a
whole-program graph (no `--from`) for `jspmap` — a rooted graph would have to have been seeded
from every one of the JSPs' resolved entry points to be usable, which is rarely the case.

---

## Full J2EE Pipeline Example

```bash
WEB=ClientWar/WEB-INF
APP=ServerWar/WEB-INF

# Entry points: JSF managed beans
uv --directory python run parse-faces-config \
  --faces-config $WEB/faces-config.xml > jsf-beans.json

# Cross-WAR bridge
uv --directory python run parse-spring-beans \
  --config $WEB/applicationContext.xml > spring-beans-web.json
uv --directory python run extract-http-invokers \
  --beans spring-beans-web.json > proxies.json
uv --directory python run parse-remoting-config \
  --remoting-config $APP/remoting-servlet.xml > endpoints.json
uv --directory python run bridge-cross-war \
  --proxies proxies.json --endpoints endpoints.json > bridges.json

# Merge and scan for implicit wiring
uv --directory python run merge-beans \
  --jsf jsf-beans.json --spring spring-beans-web.json > merged.json
uv --directory python run scan-getbean \
  --beans merged.json --source-root ClientWar/src > scanned.json
uv --directory python run merge-beans \
  --spring merged.json --spring scanned.json > unified-beans.json

# Map JSP actions through the call graph
uv --directory python run jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --jsp-dir ClientWar/WebContent \
  | uv --directory python run calltree-to-dot --svg --output jspmap.svg
```
