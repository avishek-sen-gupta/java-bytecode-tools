# J2EE pipeline — bean registries and JSP-to-Java maps

Which Java code does a JSF/JSP page call? These tools build the bean registry that
[`jspmap`](tools/jspmap.md) needs — which bean name means which class — from `web.xml`, Spring XML,
`faces-config.xml` and `@ManagedBean` source, and bridge HttpInvoker calls between a client and a
server WAR. Most of the time [`bean-registry`](#bean-registry--the-short-path) is all you need; the
[recipe](recipes.md#which-java-code-does-this-jspjsf-page-call) shows the end-to-end run.

## `bean-registry` — the short path

One command for the whole registry: it finds `faces-config.xml` and the Spring contexts through
`web.xml`, reads `@ManagedBean` annotations from source, and merges all three.

### Quick use

<!-- corpus-only -->
```bash
uv run --project python bean-registry --web-xml ClientWar/WEB-INF/web.xml \
  --source-roots ClientWar/src,ClientWar/src-gen --output unified-beans.json
jq '.metadata | {counts, collisions}' unified-beans.json
```

### Options

| Option | Meaning |
|---|---|
| `--web-xml <file>` | `web.xml` to discover `faces-config.xml` and the Spring contexts from. |
| `--spring-configs <list>` | Comma-separated Spring XML files, in addition to what `web.xml` names. |
| `--source-roots <list>` | Comma-separated Java source roots to scan for `@ManagedBean`. |
| `--output <file>` | Write JSON here instead of stdout. |

At least one of `--web-xml`, `--spring-configs`, `--source-roots` is required.

### Output

- `beans` — one entry per bean name, with its class and winning `source`: `jsf` (XML
  `<managed-bean>`), `jsf-annotation` (`@ManagedBean`) or `spring`.
- `metadata.counts` — what each source declared *before* the merge, so they need not sum to the
  bean count.
- `metadata.collisions` — each contested name, its sources, and the winner.
- **Exit 3 means "nothing to register"** (no configs, no source roots) — a fact about the
  application, not a failure; a sweep should write an empty registry and continue. Every other
  failure exits 1.

### Known limitations

- **No implicit `getBean()` wiring and no cross-WAR bridge.** For those, compose the
  [individual tools](#individual-tools) as in the [composition example](#composition-example).

### Details

Priority, lower wins: `jsf` → `jsf-annotation` → `spring`. JSF 2 lets an XML entry override the
annotation on the same name, and Spring's `DelegatingVariableResolver` consults JSF first. Sources
merge in priority order, not argument order, so argument order cannot change the winner.

A `@ManagedBean` with no name defaults to the class's simple name decapitalised the way
`java.beans.Introspector` does: `OrderBean` → `orderBean`, but `URLBean` stays `URLBean`.

## Individual tools

Each reads and writes JSON (stdout unless `--output` is given), so they pipe together. Run each
from the application root.

<!-- corpus-only -->
```bash
# JSF managed beans → registry (optionally enriched from a ctags index)
uv run --project python parse-faces-config --faces-config WEB-INF/faces-config.xml \
  --ctags ctags.json > jsf-beans.json
# JSF navigation rules {from, outcome, to_view}
uv run --project python parse-jsf-navigation --faces-config WEB-INF/faces-config.xml > nav-rules.json
# Spring beans, following <import>, with explicit <property ref> wiring
uv run --project python parse-spring-beans --spring-config WEB-INF/applicationContext.xml \
  > spring-beans.json
# Implicit getBean("literal") wiring, found with tree-sitter
uv run --project python scan-getbean --beans spring-beans.json --source-root src \
  > spring-beans-scanned.json
# Merge registries, JSF first; --spring repeats
uv run --project python merge-beans --jsf jsf-beans.json --spring spring-beans.json \
  --spring spring-beans-scanned.json --output unified-beans.json
# Config paths named in web.xml: --faces or --spring (one per line)
uv run --project python parse-web-xml --web-xml WEB-INF/web.xml --spring
# HttpInvoker proxies (client) → remoting endpoints (server) → joined bridges
uv run --project python extract-http-invokers --beans spring-beans.json > proxies.json
uv run --project python parse-remoting-config --remoting-config ../ServerWar/WEB-INF/remoting-servlet.xml \
  > endpoints.json
uv run --project python bridge-cross-war --proxies proxies.json --endpoints endpoints.json > bridges.json
```

### Tool summary

| Tool | CLI | Input | Output |
|---|---|---|---|
| `bean-registry` | `--web-xml` `--spring-configs` `--source-roots` | `web.xml` + the configs it names, Java source | UnifiedBeans `{beans}` + `metadata.counts/collisions` |
| `parse-faces-config` | `--faces-config` `--ctags` (opt) | `faces-config.xml`, ctags JSON | UnifiedBeans `{beans}` with `metadata.entry_points` |
| `parse-jsf-navigation` | `--faces-config` | `faces-config.xml` | `{framework:"jsf", navigation:[{from, outcome, to_view}]}` |
| `parse-spring-beans` | `--spring-config` | `applicationContext_*.xml` | UnifiedBeans `{beans}` with explicit wiring from `<property ref>` |
| `extract-http-invokers` | stdin / `--beans` | spring-beans JSON | `{proxies: {name: {service_interface, url_tail}}}` |
| `parse-remoting-config` | `--remoting-config` | `remoting-servlet.xml` | `{endpoints: {url_tail: {service_interface, ref}}}` |
| `bridge-cross-war` | `--proxies` `--endpoints` | proxies JSON + endpoints JSON | `{bridges: {url_tail: {service_interface, url_tail, server_ref}}}` |
| `scan-getbean` | `--beans` `--source-root` | UnifiedBeans JSON + Java source | UnifiedBeans `{beans}` with implicit wiring from `getBean()` calls |
| `merge-beans` | `--jsf` `--spring` (repeatable) | UnifiedBeans inputs | Merged UnifiedBeans `{beans}` (JSF-first conflict resolution) |
| `parse-web-xml` | `--web-xml (--faces\|--spring)` | `web.xml` | Config file path(s) — one per line for `--spring` |
| `jspmap` | `--beans` `--call-graph` `--jsp-dir` | UnifiedBeans + callgraph + JSP dir | flat `{nodes, calls, metadata}` |

### `parse-spring-configs.sh`

`python/j2ee/parse-spring-configs.sh` is a small bash wrapper (not a Python console script) that
reads one or more Spring config file paths from stdin, runs `parse-spring-beans` on each, and
merges the results with `merge-beans`. It exists so the two-step "parse each config, then merge"
pattern doesn't have to be repeated inline at every call site (see the diagram's `psc_web` /
`psc_srv` subgraphs). Because it shells out to `parse-spring-beans` and `merge-beans` by their
bare command names internally, it requires those console scripts to already be on `PATH` — i.e.
an activated `python` venv — rather than going through `uv run --project python`.

## Tool dependency diagram

```mermaid
flowchart TD
    classDef artifact fill:#f6f8fa,stroke:#6b7280,color:#111827
    classDef tool fill:#dbeafe,stroke:#1d4ed8,color:#1e3a5f
    classDef note fill:#fef9c3,stroke:#854d0e,color:#1f2937

    %% ── Inputs ────────────────────────────────────────────────────────
    facescfg[(faces-config.xml)]:::artifact
    ctags[(ctags.json\noptional)]:::artifact
    webxml[(web.xml\nweb layer)]:::artifact
    webxml_srv[(web.xml\nserver layer)]:::artifact
    remoting[(remoting-servlet.xml)]:::artifact
    cg[(callgraph.json\nfrom buildcg)]:::artifact
    java_src_web[(Java source root\nweb layer)]:::artifact
    java_src_srv[(Java source root\nserver layer)]:::artifact

    %% ── Tools ────────────────────────────────────────────────────────
    pfcfg[parse-faces-config]:::tool
    pjn[parse-jsf-navigation]:::tool
    ehi[extract-http-invokers]:::tool
    prc[parse-remoting-config]:::tool
    bcw[bridge-cross-war]:::tool
    sg_web[scan-getbean]:::tool
    sg_srv[scan-getbean]:::tool
    mb1["merge-beans (pass 1)"]:::tool
    mb2["merge-beans (pass 2)"]:::tool
    mb_srv[merge-beans]:::tool
    pwx[parse-web-xml]:::tool
    pwx_srv[parse-web-xml]:::tool
    jm[jspmap]:::tool

    %% ── parse-spring-configs.sh (web) ────────────────────────────────
    subgraph psc_web["parse-spring-configs.sh (web)"]
        appctx_web["applicationContext_*.xml\n(web layer)"]:::artifact
        psb_web[parse-spring-beans]:::tool
        mb_psc_web[merge-beans]:::tool
        appctx_web -->|for each| psb_web
        psb_web -->|one JSON per XML| mb_psc_web
    end

    %% ── parse-spring-configs.sh (server) ─────────────────────────────
    subgraph psc_srv["parse-spring-configs.sh (server)"]
        appctx_srv["applicationContext_*.xml\n(server layer)"]:::artifact
        psb_srv[parse-spring-beans]:::tool
        mb_psc_srv[merge-beans]:::tool
        appctx_srv -->|for each| psb_srv
        psb_srv -->|one JSON per XML| mb_psc_srv
    end

    style psc_web fill:transparent,stroke-dasharray:5 5,stroke:#6b7280
    style psc_srv fill:transparent,stroke-dasharray:5 5,stroke:#6b7280

    %% ── Artifacts ────────────────────────────────────────────────────
    entry_pts[("jsf-beans.json
{beans}")]:::artifact

    jsf_nav[("jsf-nav.json
{framework, navigation}")]:::artifact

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

    merged_pre_scan[("merged-pre-scan.json
{beans}")]:::artifact

    merged_scanned[("merged-scanned.json
{beans}")]:::artifact

    unified_beans[("unified-beans-web.json
{beans}")]:::artifact

    srv_scanned[("server-scanned.json
{beans}")]:::artifact

    unified_srv[("unified-beans-server.json
{beans}")]:::artifact

    calltree[("calltree JSON
{nodes, calls, metadata}")]:::artifact

    %% ── Edges: web-layer entry points ────────────────────────────────
    facescfg --> pfcfg
    ctags -.->|optional| pfcfg
    pfcfg --> entry_pts
    facescfg --> pjn
    pjn --> jsf_nav

    %% ── Edges: web-layer Spring beans (via parse-spring-configs.sh) ──
    webxml --> pwx
    pwx -.->|--faces| pfcfg
    pwx -.->|--spring, discovers paths| appctx_web
    mb_psc_web --> sb_web_out
    sb_web_out --> ehi
    ehi --> proxies

    %% ── Edges: server-layer remoting ─────────────────────────────────
    remoting --> prc
    prc --> endpoints

    %% ── Edges: cross-WAR bridge ──────────────────────────────────────
    proxies --> bcw
    endpoints --> bcw
    bcw --> bridges

    %% ── Edges: server-layer beans (via parse-spring-configs.sh, scan + merge) ──
    webxml_srv --> pwx_srv
    pwx_srv -.->|--spring, discovers paths| appctx_srv
    mb_psc_srv --> sb_srv_out
    sb_srv_out --> sg_srv
    java_src_srv --> sg_srv
    sg_srv --> srv_scanned
    sb_srv_out --> mb_srv
    srv_scanned --> mb_srv
    mb_srv --> unified_srv

    %% ── Edges: JSP/EL calltree (two-pass) ───────────────────────────
    entry_pts --> mb1
    sb_web_out --> mb1
    mb1 --> merged_pre_scan
    merged_pre_scan --> sg_web
    java_src_web --> sg_web
    sg_web --> merged_scanned
    merged_pre_scan --> mb2
    merged_scanned --> mb2
    mb2 --> unified_beans
    unified_beans --> jm
    cg --> jm
    jm --> calltree
```

## Composition example

The full hand-composed pipeline for a client WAR and a server WAR, with implicit `getBean()`
wiring layered in on both sides.

Run from the J2EE application's root. `parse-spring-configs.sh` calls `parse-spring-beans` and
`merge-beans` by bare name, so activate the venv first (`source python/.venv/bin/activate`).

<!-- corpus-only -->
```bash
UV="uv run --project python"

# 0. Get config paths from web.xml
FACES_CFG=$($UV parse-web-xml --web-xml ClientWar/WEB-INF/web.xml --faces)
SPRING_CFG=$($UV parse-web-xml --web-xml ClientWar/WEB-INF/web.xml --spring)

# 1. Parse web-layer entry points (JSF managed beans → UnifiedBeans)
$UV parse-faces-config \
  --faces-config "$FACES_CFG" \
  --ctags ctags.json \
  > jsf-beans.json

# 2. Parse web-layer Spring beans → UnifiedBeans (handles multiple contextConfigLocation entries)
echo "$SPRING_CFG" | python/j2ee/parse-spring-configs.sh > spring-beans-web.json

# 3. Extract HttpInvoker proxies (client side)
$UV extract-http-invokers --beans spring-beans-web.json > proxies.json

# 4. Parse server-side remoting config
$UV parse-remoting-config \
  --remoting-config ServerWar/WEB-INF/remoting-servlet.xml \
  > endpoints.json

# 5. Bridge the two WARs on service interface + URL tail
$UV bridge-cross-war --proxies proxies.json --endpoints endpoints.json > bridges.json

# 6. Parse server-layer Spring beans → UnifiedBeans
$UV parse-web-xml --web-xml ServerWar/WEB-INF/web.xml --spring \
  | python/j2ee/parse-spring-configs.sh \
  > spring-beans-server.json

# 6a. Scan server beans for implicit getBean() deps
$UV scan-getbean \
  --beans spring-beans-server.json \
  --source-root ServerWar/src \
  > server-scanned.json

# 6b. Merge original + scanned to layer implicit wiring back
$UV merge-beans \
  --spring spring-beans-server.json \
  --spring server-scanned.json \
  > unified-beans-server.json

# 7. First merge: combine JSF + web-layer Spring beans
$UV merge-beans \
  --jsf jsf-beans.json \
  --spring spring-beans-web.json \
  > merged-pre-scan.json

# 8. Scan merged beans for implicit getBean() deps → enriched UnifiedBeans
$UV scan-getbean \
  --beans merged-pre-scan.json \
  --source-root ClientWar/src \
  > merged-scanned.json

# 9. Second merge: layer implicit wiring back onto the pre-scan registry
$UV merge-beans \
  --spring merged-pre-scan.json \
  --spring merged-scanned.json \
  > unified-beans-web.json

# 10. Generate JSP/EL calltree (JBT_HOME points at this repository)
JBT_HOME=/path/to/java-bytecode-tools $UV jspmap \
  --beans unified-beans-web.json \
  --call-graph callgraph.json \
  --classpath app.jar:WEB-INF/lib/some.jar \
  --jsp-dir ClientWar/WEB-INF/views
```

The outputs compose: `jsf-beans.json` identifies the JSF entry bean FQCN → first `merge-beans` combines JSF + Spring beans so `scan-getbean` can scan all of them together → second `merge-beans` layers the discovered implicit wiring back in → `unified-beans-web.json` is the complete web-layer registry consumed by `jspmap`. Server-layer beans go through the same two-pass scan-getbean flow → `unified-beans-server.json` is the enriched server registry for resolving cross-WAR `server_ref` entries from `bridges.json`.
