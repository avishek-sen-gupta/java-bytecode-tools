# J2EE Static Analysis Pipeline

Tools for building a static stack map of a J2EE application — from JSP button click to DAO — without running the application. Designed for JSF + Spring HttpInvoker deployments split across two WARs (client and server).

## Tool Dependency Diagram

```mermaid
flowchart TD
    classDef artifact fill:#f6f8fa,stroke:#6b7280,color:#111827
    classDef tool fill:#dbeafe,stroke:#1d4ed8,color:#1e3a5f
    classDef note fill:#fef9c3,stroke:#854d0e,color:#1f2937

    %% ── Web-layer inputs ──────────────────────────────────────────────
    facescfg[(faces-config.xml)]:::artifact
    ctags[(ctags.json\noptional)]:::artifact
    appctx_web[(applicationContext_http.xml\nweb layer)]:::artifact
    webxml[(web.xml)]:::artifact
    cg[(callgraph.json\nfrom buildcg)]:::artifact

    %% ── Server-layer inputs ───────────────────────────────────────────
    appctx_srv[(applicationContext_bu.xml\nserver layer)]:::artifact
    remoting[(remoting-servlet.xml)]:::artifact

    %% ── Source ────────────────────────────────────────────────────────
    java_src[(Java source root)]:::artifact

    %% ── Tools ────────────────────────────────────────────────────────
    pfcfg[parse-faces-config]:::tool
    psb_web[parse-spring-beans]:::tool
    psb_srv[parse-spring-beans]:::tool
    ehi[extract-http-invokers]:::tool
    prc[parse-remoting-config]:::tool
    bcw[bridge-cross-war]:::tool
    sg_web[scan-getbean]:::tool
    sg_srv[scan-getbean]:::tool
    mb[merge-beans]:::tool
    pwx[parse-web-xml]:::tool
    jm[jspmap]:::tool

    %% ── Artifacts ────────────────────────────────────────────────────
    entry_pts[("entry-points.json
{beans}")]:::artifact

    sb_web_out[("spring-beans-web.json
{beans}")]:::artifact

    sb_srv_out[("spring-beans-server.json
{beans}")]:::artifact

    proxies[("proxies.json
{proxies}")]:::artifact

    endpoints[("endpoints.json
{endpoints}")]:::artifact

    bridges[("bridges.json
{bridges}")]:::artifact

    unified_beans[("unified-beans.json
{beans}")]:::artifact

    calltree[("calltree JSON
{nodes, calls, metadata}")]:::artifact

    %% ── Edges: web-layer entry points ────────────────────────────────
    facescfg --> pfcfg
    ctags -.->|optional| pfcfg
    pfcfg --> entry_pts

    %% ── Edges: web-layer Spring beans ────────────────────────────────
    appctx_web --> psb_web
    psb_web --> sb_web_out
    sb_web_out --> ehi
    ehi --> proxies

    %% ── Edges: server-layer remoting ─────────────────────────────────
    remoting --> prc
    prc --> endpoints

    %% ── Edges: cross-WAR bridge ──────────────────────────────────────
    proxies --> bcw
    endpoints --> bcw
    bcw --> bridges

    %% ── Edges: source scan (web) ─────────────────────────────────────
    sb_web_out --> sg_web
    java_src --> sg_web
    sg_web --> mb

    %% ── Edges: source scan (server) ──────────────────────────────────
    appctx_srv --> psb_srv
    psb_srv --> sb_srv_out
    sb_srv_out --> sg_srv
    java_src --> sg_srv
    sg_srv --> mb

    %% ── Edges: JSP/EL calltree ───────────────────────────────────────
    webxml --> pwx
    pwx -.->|--faces| pfcfg
    pwx -.->|--spring| psb_web
    entry_pts --> mb
    mb --> unified_beans
    unified_beans --> jm
    cg --> jm
    jm --> calltree
```

## Tool Summary

| Tool | CLI | Input | Output |
|---|---|---|---|
| `parse-faces-config` | `--faces-config` `--ctags` (opt) | `faces-config.xml`, ctags JSON | UnifiedBeans `{beans}` with `metadata.entry_points` |
| `parse-jsf-navigation` | `--faces-config` | `faces-config.xml` | `{framework:"jsf", navigation:[{from, outcome, to_view}]}` |
| `parse-spring-beans` | `--spring-config` | `applicationContext_*.xml` | UnifiedBeans `{beans}` with explicit wiring from `<property ref>` |
| `extract-http-invokers` | stdin / `--beans` | spring-beans JSON | `{proxies: {name: {service_interface, url_tail}}}` |
| `parse-remoting-config` | `--remoting-config` | `remoting-servlet.xml` | `{endpoints: {url_tail: {service_interface, ref}}}` |
| `bridge-cross-war` | `--proxies` `--endpoints` | proxies JSON + endpoints JSON | `{bridges: {url_tail: {service_interface, url_tail, server_ref}}}` |
| `scan-getbean` | `--beans` `--source-root` | UnifiedBeans JSON + Java source | UnifiedBeans `{beans}` with implicit wiring from `getBean()` calls |
| `merge-beans` | `--jsf` `--spring` (repeatable) | UnifiedBeans inputs | Merged UnifiedBeans `{beans}` (JSF-first conflict resolution) |
| `parse-web-xml` | `--web-xml (--faces\|--spring)` | `web.xml` | Config file path(s) — one per line for `--spring` |
| `jspmap` | `--beans` `--call-graph` `--jsp` | UnifiedBeans + callgraph + JSP dir | flat `{nodes, calls, metadata}` |

## Composition Example

```bash
# 0. Get config paths from web.xml
FACES_CFG=$(parse-web-xml --web-xml ClientWar/WEB-INF/web.xml --faces)
SPRING_CFG=$(parse-web-xml --web-xml ClientWar/WEB-INF/web.xml --spring)

# 1. Parse web-layer entry points (JSF managed beans → UnifiedBeans)
parse-faces-config \
  --faces-config "$FACES_CFG" \
  --ctags ctags.json \
  > jsf-beans.json

# 2. Parse web-layer Spring beans → UnifiedBeans
parse-spring-beans \
  --spring-config "$SPRING_CFG" \
  > spring-beans-web.json

# 3. Extract HttpInvoker proxies (client side)
extract-http-invokers --beans spring-beans-web.json > proxies.json

# 4. Parse server-side remoting config
parse-remoting-config \
  --remoting-config ServerWar/WEB-INF/remoting-servlet.xml \
  > endpoints.json

# 5. Bridge the two WARs on service interface + URL tail
bridge-cross-war --proxies proxies.json --endpoints endpoints.json > bridges.json

# 6. Parse server-layer Spring beans → UnifiedBeans
parse-spring-beans \
  --spring-config ServerWar/WEB-INF/applicationContext_bu.xml \
  > spring-beans-server.json

# 7. Scan web-layer beans for implicit getBean() deps → enriched UnifiedBeans
scan-getbean \
  --beans spring-beans-web.json \
  --source-root ClientWar/src \
  > spring-beans-web-wired.json

# 8. Scan server-layer beans for implicit getBean() deps → enriched UnifiedBeans
scan-getbean \
  --beans spring-beans-server.json \
  --source-root ServerWar/src \
  > spring-beans-server-wired.json

# 9. Merge JSF + Spring UnifiedBeans (both layers) into one registry
merge-beans \
  --jsf jsf-beans.json \
  --spring spring-beans-web-wired.json \
  --spring spring-beans-server-wired.json \
  > unified-beans.json

# 10. Generate JSP/EL calltree
jspmap \
  --beans unified-beans.json \
  --call-graph callgraph.json \
  --jsp ClientWar/WEB-INF/views
```

The outputs compose: jsf-beans.json identifies the JSF entry bean FQCN → spring-beans-web-wired.json shows which Spring beans it calls via getBean() → bridges.json maps those to the server WAR ref → spring-beans-server-wired.json shows the full server-side wiring down to DAO. merge-beans combines these into a single unified registry that jspmap consumes to trace JSP EL actions through the call graph.
