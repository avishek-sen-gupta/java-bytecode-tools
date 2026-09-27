# J2EE Static Analysis Pipeline

Tools for building a static stack map of a J2EE application — from JSP button click to DAO — without running the application. Designed for JSF + Spring HttpInvoker deployments split across two WARs (client and server).

## Tool Dependency Diagram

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

## Tool Summary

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

## `bean-registry` — the short path

The composition below predates `bean-registry`, which does the whole bean half in one command:
discovers `faces-config.xml` and the Spring contexts from `web.xml`, reads `@ManagedBean`
annotations from Java source, and merges all three by priority (`jsf` > `jsf-annotation` >
`spring`, lower wins).

```bash
uv run --project python bean-registry \
  --web-xml ClientWar/WEB-INF/web.xml \
  --source-roots ClientWar/src \
  --output unified-beans-web.json
```

See [`docs/tools/jspmap.md`](tools/jspmap.md#bean-registry) for the full option list, the priority
rule and the exit-status contract.

**Use the hand-composed pipeline below instead when** you need `scan-getbean`'s implicit
`getBean()` wiring layered in, or the cross-WAR bridge — `bean-registry` does neither.

## `parse-spring-configs.sh`

`python/j2ee/parse-spring-configs.sh` is a small bash wrapper (not a Python console script) that
reads one or more Spring config file paths from stdin, runs `parse-spring-beans` on each, and
merges the results with `merge-beans`. It exists so the two-step "parse each config, then merge"
pattern doesn't have to be repeated inline at every call site (see the diagram's `psc_web` /
`psc_srv` subgraphs). Because it shells out to `parse-spring-beans` and `merge-beans` by their
bare command names internally, it requires those console scripts to already be on `PATH` — i.e.
an activated `python` venv — rather than going through `uv run --project python`.

## Composition Example

The commands below follow [`docs/tools/jspmap.md`](tools/jspmap.md)'s convention and are invoked
via `uv run --project python <tool>`. The one exception is `parse-spring-configs.sh` itself
(see above): since it internally calls `parse-spring-beans`/`merge-beans` as bare commands, running
it — and therefore this whole example — requires an activated venv (e.g. `source
python/.venv/bin/activate`) so those commands resolve on `PATH`.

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

# 10. Generate JSP/EL calltree
$UV jspmap \
  --beans unified-beans-web.json \
  --call-graph callgraph.json \
  --classpath app.jar:WEB-INF/lib/some.jar \
  --jsp-dir ClientWar/WEB-INF/views
```

The outputs compose: `jsf-beans.json` identifies the JSF entry bean FQCN → first `merge-beans` combines JSF + Spring beans so `scan-getbean` can scan all of them together → second `merge-beans` layers the discovered implicit wiring back in → `unified-beans-web.json` is the complete web-layer registry consumed by `jspmap`. Server-layer beans go through the same two-pass scan-getbean flow → `unified-beans-server.json` is the enriched server registry for resolving cross-WAR `server_ref` entries from `bridges.json`.
