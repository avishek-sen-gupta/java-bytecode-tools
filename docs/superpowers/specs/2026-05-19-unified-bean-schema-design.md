# Unified Bean Schema Design

## Overview

All J2EE static analysis tools currently use ad-hoc per-tool JSON schemas. This design
introduces a single `UnifiedBeans` schema emitted and consumed by every tool in the
pipeline, eliminating `bean-registry` and `merge-wiring`, and making the pipeline
composable via a single `merge-beans` tool.

---

## Unified Schema

```python
class WiringEntry(TypedDict):
    source: str   # "explicit" | "implicit"
    via: str      # '<property ref="x"/>' | 'getBean("x")'

class UnifiedBean(TypedDict):
    fqcn: str
    scope: str
    framework: str            # "jsf" | "spring" | "struts"
    wiring: dict[str, WiringEntry]   # keyed by dep bean name
    metadata: dict            # framework-specific extras (see below)

class UnifiedBeans(TypedDict):
    beans: dict[str, UnifiedBean]    # keyed by bean name

class NavigationEntry(TypedDict):
    from_view: str     # source JSP path; null for Struts (action-scoped)
    from_action: str   # EL expression (JSF) or action class/path (Struts); null if absent
    outcome: str       # e.g. "success", "failure"
    to_view: str       # target JSP path

class NavigationRules(TypedDict):
    framework: str                    # "jsf" | "struts"
    navigation: list[NavigationEntry]
```

### `metadata` contents by framework

| Framework | Keys |
|-----------|------|
| `jsf` | `entry_points: list[{method, trigger}]` |
| `spring` | scalar `<property>` values: `{name: {value: "..."}}` |
| `struts` | _(future)_ `action`, etc. |

Navigation is **not** in `metadata` and **not** in `UnifiedBeans`. It is a completely separate artifact emitted by `parse-jsf-navigation` / `parse-struts-navigation`.

### Example

```json
{
  "beans": {
    "RememberMeLogin": {
      "fqcn": "com.example.web.login.RememberMeLogin",
      "scope": "session",
      "framework": "jsf",
      "wiring": {
        "userService": {"source": "implicit", "via": "getBean(\"userService\")"}
      },
      "metadata": {
        "entry_points": [
          {"method": "checkLogin", "trigger": "#{RememberMeLogin.checkLogin}"}
        ]
      }
    },
    "userService": {
      "fqcn": "com.example.service.UserServiceImpl",
      "scope": "singleton",
      "framework": "spring",
      "wiring": {
        "userDao": {"source": "explicit", "via": "<property ref=\"userDao\"/>"}
      },
      "metadata": {
        "serviceUrl": {"value": "${server}/remoting/userService"},
        "serviceInterface": {"value": "com.example.IUserService"}
      }
    }
  }
}
```

---

## Data Flow

```
parse-web-xml      ──► {faces_config, spring_configs}
                            │                │
                            ▼                ▼
parse-faces-config ──► UnifiedBeans   parse-spring-beans ──► UnifiedBeans
          (jsf)                                (spring)
                    └──────────┬──────────────┘
                               ▼
                           merge-beans ──► UnifiedBeans (merged)
                               │
                    ┌──────────┴──────────┐
                    ▼                     ▼
              scan-getbean         (other consumers)
            ──► UnifiedBeans
                 (wiring)
                    │
                    ▼
               merge-beans ──► UnifiedBeans (final)
                    │
       ┌────────────┴────────────┐
       ▼                         ▼
    jspmap            extract-http-invokers
                               │
                               ▼
                       bridge-cross-war
```

`merge-beans` is called twice: once to combine JSF + Spring before scanning, once to
fold in `getBean()` wiring discovered by `scan-getbean`.

---

## Tool Inventory

### New tools

#### `parse-jsf-navigation`

**CLI:** `--faces-config PATH`

Reads `faces-config.xml` and emits `NavigationRules`:

```json
{
  "framework": "jsf",
  "navigation": [
    {
      "from_view": "/pages/login/login.jsp",
      "from_action": "#{RememberMeLogin.checkLogin}",
      "outcome": "success",
      "to_view": "/pages/home/index.jsp"
    }
  ]
}
```

`from_action` is `null` when no `<from-action>` element is present in the navigation case.

A future `parse-struts-navigation` emits the same `NavigationRules` shape with `framework: "struts"` and `from_view: null` (Struts forwards are always action-scoped, not view-scoped).

The join to beans: parse `from_action` EL expression (`#{BeanName.method}`) to extract `BeanName`, look up in `UnifiedBeans.beans`. Done downstream when needed — not baked into either artifact.

---

#### `parse-web-xml`

**CLI:** `--web-xml PATH [--faces | --spring]`

Reads `web.xml` and emits config file paths:

- `--faces` — emits the `javax.faces.CONFIG_FILES` value (single path, stdout)
- `--spring` — emits all `contextConfigLocation` paths, one per line (stdout)

Intended for shell command substitution:

```bash
parse-faces-config \
  --faces-config $(parse-web-xml --web-xml WEB-INF/web.xml --faces) \
  > jsf-beans.json

SPRING_ARGS=""
for cfg in $(parse-web-xml --web-xml WEB-INF/web.xml --spring); do
  parse-spring-beans --spring-config $cfg > /tmp/spring-$$.json
  SPRING_ARGS="$SPRING_ARGS --spring /tmp/spring-$$.json"
done
merge-beans --jsf jsf-beans.json $SPRING_ARGS > merged.json
```

#### `merge-beans`

**CLI:** `--jsf PATH [--spring PATH]... [--strategy STRATEGY]`

Merges multiple `UnifiedBeans` inputs into one. Accepts one `--jsf` input and one or
more `--spring` inputs. Emits `UnifiedBeans`.

**Conflict resolution strategy** (selectable via `--strategy`, default: `jsf-first`):

- `jsf-first`: JSF bean wins on name conflict; Spring beans fill in names not present in JSF input.
- Emits a warning to stderr for every conflict, naming the bean and the losing input.

**Wiring merge:** union of all wiring entries across inputs for the same bean. A dep
present in multiple inputs accumulates sources — both `explicit` and `implicit` may
coexist on the same dep.

**Metadata merge:** last-writer-wins per key. Emits a warning on metadata key conflict.

---

### Changed tools

#### `parse-faces-config`

**Was:** `{entry_points: [...], navigation: [...]}`  
**Now:** `UnifiedBeans` with `framework: "jsf"`. Entry points move into `metadata.entry_points` on each bean. Navigation is no longer emitted by this tool — use `parse-jsf-navigation` instead.

#### `parse-spring-beans`

**Was:** `{beans: {name: {class, scope, properties, autowire}}}`  
**Now:** `UnifiedBeans` with `framework: "spring"`. `class` → `fqcn`. `properties` split:
refs go into `wiring` (with `source: "explicit"`, `via: '<property ref="..."/>'`);
scalar values go into `metadata`. `autowire` moves into `metadata.autowire`.

#### `scan-getbean`

**Was:** takes `parse-spring-beans` output, emits `{implicit_deps: {FQCN: [...]}}`  
**Now:** takes merged `UnifiedBeans` (post first `merge-beans`), emits `UnifiedBeans`
with `wiring` populated from `getBean()` calls (`source: "implicit"`). All other fields
passthrough from input. Keyed by bean name.

#### `extract-http-invokers`

**Was:** reads `info["class"]` and `info["properties"]["serviceInterface"]`  
**Now:** reads `info["fqcn"]` and `info["metadata"]["serviceInterface"]["value"]`.
Filter condition: `info["metadata"].get("serviceInterface")` with class check via `fqcn`.

#### `jspmap`

**Was:** reads `bean-registry` JSON `{beans: {name: {fqcn, scope}}}`  
**Now:** reads `UnifiedBeans` directly — same top-level structure, no change to
`_load_bean_registry` logic beyond field names already matching.

---

### Retired tools

| Tool | Reason |
|------|--------|
| `bean-registry` | Replaced by `parse-web-xml` (discovery) + `merge-beans` (merging) |
| `merge-wiring` | Replaced by `scan-getbean` (emits unified wiring) + `merge-beans` |

---

## TypedDict location

All shared types live in `j2ee/protocols.py` (new file at package root, separate from
`jspmap/protocols.py` which covers jspmap-internal types). This includes `WiringEntry`,
`UnifiedBean`, `UnifiedBeans`, `NavigationEntry`, and `NavigationRules`.

---

## Testing

- TDD throughout: failing test first, then implementation.
- Each tool migration is a separate commit with its own tests.
- `test_does_not_mutate_input` for every pure function taking a dict.
- `merge-beans` tests cover: single input passthrough, JSF+Spring merge no conflict,
  JSF+Spring merge with conflict (warning emitted, JSF wins), multiple `--spring` inputs,
  wiring union across inputs, metadata last-writer-wins with warning.

---

## Full pipeline example

```bash
WEB=ClientWar/WEB-INF
APP=ServerWar/WEB-INF

# Discover config paths
FACES=$(parse-web-xml --web-xml $WEB/web.xml --faces)

# Parse each layer
parse-faces-config --faces-config $FACES > jsf-beans.json
parse-spring-beans --spring-config $WEB/applicationContext_http.xml > spring-web.json

# First merge: JSF + Spring
merge-beans --jsf jsf-beans.json --spring spring-web.json > merged-web.json

# Scan for implicit getBean() deps
scan-getbean --beans merged-web.json --source-root ClientWar/src > wiring-web.json

# Second merge: fold in implicit wiring
merge-beans --jsf merged-web.json --spring wiring-web.json > final-web.json

# Server layer (multiple spring configs from web.xml)
SPRING_ARGS=""
for cfg in $(parse-web-xml --web-xml $APP/web.xml --spring); do
  parse-spring-beans --spring-config $cfg > /tmp/spring-$$.json
  SPRING_ARGS="$SPRING_ARGS --spring /tmp/spring-$$.json"
done
merge-beans $SPRING_ARGS > merged-server.json

scan-getbean --beans merged-server.json --source-root ServerWar/src > wiring-server.json
merge-beans --jsf merged-server.json --spring wiring-server.json > final-server.json

# Cross-WAR bridge
extract-http-invokers --beans final-web.json > proxies.json
parse-remoting-config --remoting-config $APP/remoting-servlet.xml > endpoints.json
bridge-cross-war --proxies proxies.json --endpoints endpoints.json > bridges.json

# JSP call graph
jspmap --beans final-web.json --call-graph callgraph.json --jsp ClientWar/jsp
```
