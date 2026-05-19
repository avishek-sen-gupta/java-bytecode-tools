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
    mw_web[merge-wiring]:::tool
    mw_srv[merge-wiring]:::tool
    br[bean-registry]:::tool
    jm[jspmap]:::tool

    %% ── Artifacts ────────────────────────────────────────────────────
    entry_pts[("entry-points.json
{entry_points, navigation}")]:::artifact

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

    implicit_web[("implicit-web.json
{implicit_deps: {FQCN: [...]}}")]:::artifact

    implicit_srv[("implicit-server.json
{implicit_deps: {FQCN: [...]}}")]:::artifact

    wiring_web[("wiring-web.json
{wiring}")]:::artifact

    wiring_srv[("wiring-server.json
{wiring}")]:::artifact

    beanreg[("bean-registry.json")]:::artifact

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
    sg_web --> implicit_web

    %% ── Edges: source scan (server) ──────────────────────────────────
    appctx_srv --> psb_srv
    psb_srv --> sb_srv_out
    sb_srv_out --> sg_srv
    java_src --> sg_srv
    sg_srv --> implicit_srv

    %% ── Edges: merge wiring ──────────────────────────────────────────
    sb_web_out --> mw_web
    implicit_web --> mw_web
    mw_web --> wiring_web

    sb_srv_out --> mw_srv
    implicit_srv --> mw_srv
    mw_srv --> wiring_srv

    %% ── Edges: JSP/EL calltree ───────────────────────────────────────
    webxml --> br
    br --> beanreg
    beanreg --> jm
    cg --> jm
    jm --> calltree
```

## Tool Summary

| Tool | CLI | Input | Output |
|---|---|---|---|
| `parse-faces-config` | `--faces-config` `--ctags` (opt) | `faces-config.xml`, ctags JSON | `{entry_points, navigation}` |
| `parse-spring-beans` | `--spring-config` | `applicationContext_*.xml` | `{beans: {name: {class, scope, properties, autowire}}}` |
| `extract-http-invokers` | stdin / `--beans` | spring-beans JSON | `{proxies: {name: {service_interface, url_tail}}}` |
| `parse-remoting-config` | `--remoting-config` | `remoting-servlet.xml` | `{endpoints: {url_tail: {service_interface, ref}}}` |
| `bridge-cross-war` | `--proxies` `--endpoints` | proxies JSON + endpoints JSON | `{bridges: {url_tail: {service_interface, url_tail, server_ref}}}` |
| `scan-getbean` | `--spring-beans` `--source-root` | spring-beans JSON + Java source | `{implicit_deps: {FQCN: [dep, ...]}}` |
| `merge-wiring` | `--spring-beans` `--implicit` | spring-beans JSON + scan-getbean JSON | `{wiring: {FQCN: {deps: {name: {source, via}}}}}` |
| `bean-registry` | `--web-xml` | `web.xml` | bean registry JSON |
| `jspmap` | `--bean-registry` `--call-graph` `--jsp` | bean registry + callgraph + JSP | flat `{nodes, calls, metadata}` |

## Composition Example

```bash
# 1. Parse web-layer entry points (with action-method enumeration from ctags)
parse-faces-config \
  --faces-config ClientWar/WEB-INF/faces-config.xml \
  --ctags ctags.json \
  > entry-points.json

# 2. Parse web-layer Spring beans
parse-spring-beans \
  --spring-config ClientWar/WEB-INF/applicationContext_http.xml \
  > spring-beans-web.json

# 3. Extract HttpInvoker proxies (client side)
extract-http-invokers --beans spring-beans-web.json > proxies.json

# 4. Parse server-side remoting config
parse-remoting-config \
  --remoting-config ServerWar/WEB-INF/remoting-servlet.xml \
  > endpoints.json

# 5. Bridge the two WARs on service interface + URL tail
bridge-cross-war --proxies proxies.json --endpoints endpoints.json > bridges.json

# 6. Parse server-layer Spring beans
parse-spring-beans \
  --spring-config ServerWar/WEB-INF/applicationContext_bu.xml \
  > spring-beans-server.json

# 7. Scan web-layer beans for implicit getBean() deps
scan-getbean \
  --spring-beans spring-beans-web.json \
  --source-root ClientWar/src \
  > implicit-web.json

# 8. Scan server-layer beans for implicit getBean() deps
scan-getbean \
  --spring-beans spring-beans-server.json \
  --source-root ServerWar/src \
  > implicit-server.json

# 9. Merge explicit + implicit wiring per layer
merge-wiring \
  --spring-beans spring-beans-web.json \
  --implicit implicit-web.json \
  > wiring-web.json

merge-wiring \
  --spring-beans spring-beans-server.json \
  --implicit implicit-server.json \
  > wiring-server.json
```

The outputs compose: `entry-points.json` gives the JSF managed bean FQCN → `wiring-web.json` shows which Spring beans it calls via `getBean()` → `bridges.json` maps those to the server WAR ref → `wiring-server.json` shows the full server-side wiring down to DAO.
