# bean-registry: Unified Bean Registry Tool

## Purpose

A Python CLI that merges JSF `faces-config.xml` and Spring XML `<bean>` definitions into a single JSON registry. Both `jspmap` (Python) and `el-precompute` (Java) consume this JSON instead of parsing XML themselves.

**Design principle:** parse XML once, resolve collisions once, pass the result as data. Consumers never touch XML.

## CLI

```bash
bean-registry --web-xml WEB-INF/web.xml --output beans.json
```

| Flag | Required | Description |
|------|----------|-------------|
| `--web-xml` | Yes | Path to `web.xml`. The tool reads `contextConfigLocation` (Spring root configs) and `javax.faces.CONFIG_FILES` / default `WEB-INF/faces-config.xml` (JSF config) from it, then resolves all beans transitively. |
| `--output` | No | Write JSON to file (default: stdout) |

### How `web.xml` is used

The tool extracts two things from `web.xml`:

1. **JSF config path** — from `javax.faces.CONFIG_FILES` context-param, or defaults to `WEB-INF/faces-config.xml` relative to the `web.xml` parent directory. Parsed for `<managed-bean>` elements.
2. **Spring config path(s)** — from `contextConfigLocation` context-param. May be comma/newline-separated. Each root is resolved relative to the `web.xml` parent directory, then `<import resource="..."/>` directives are followed transitively.

If a config path is declared but the file doesn't exist, the tool warns on stderr and continues. If neither JSF nor Spring configs are found, the tool errors.

This approach means the user doesn't need to know which XML files define beans — `web.xml` is the single source of truth for what the web layer loads. Backend modules (EJB contexts, non-web Spring contexts) are excluded automatically because `web.xml` doesn't reference them.

### Collision resolution

When a bean name appears in both JSF and Spring configs, JSF wins. This mirrors the standard `DelegatingVariableResolver` fallback order (JSF first, then Spring).

## Output schema

```json
{
  "beans": {
    "<bean-name>": {
      "fqcn": "<fully.qualified.ClassName>",
      "scope": "<session|request|singleton|prototype|application|none>",
      "source": "<jsf|spring>"
    }
  },
  "metadata": {
    "tool": "bean-registry",
    "web_xml": "<path>",
    "faces_config": "<path or absent>",
    "spring_configs": ["<path>", "..."],
    "jsf_count": 0,
    "spring_count": 0,
    "collision_count": 0,
    "collisions": ["<bean-names that appeared in both>"]
  }
}
```

The `source` field records the winning source after collision resolution.

## Pipeline integration

`bean-registry` produces JSON on stdout. Consumers accept `--bean-registry -` to read from stdin.

```bash
# Python path: trace EL through call graph
bean-registry --web-xml WEB-INF/web.xml \
  | jspmap --bean-registry - --jsps ./jsps --call-graph cg.json \
  | calltree-to-dot --pattern 'com\.example' > flow.dot

# Java path: resolve EL to declaring class via reflection
bean-registry --web-xml WEB-INF/web.xml \
  | java -cp tool.jar:app-jars/* tools.bytecode.el.ElPrecompute \
      --bean-registry - --jsps ./jsps > resolved.json
```

## Consumer changes

### Python `jspmap`

- Remove `--faces-config` and `--spring-configs` flags
- Add `--bean-registry` flag (required, accepts file path or `-` for stdin)
- Remove `_resolve_beans()` function
- Remove imports of `JsfBeanResolver` and `SpringBeanResolver` from `jspmap.py`
- `run()` signature changes: `faces_config`/`spring_configs` params replaced by `bean_registry: Path`
- Load JSON, convert `beans` dict entries to `dict[str, BeanInfo]`

### Java `el-precompute`

- Remove `--faces-config` flag
- Add `--bean-registry` flag (required, accepts file path or `-` for stdin)
- Delete `FacesConfigParser.java`
- Read JSON with Jackson, extract `name -> fqcn` for `Class.forName`

## Bean sources covered

The tool resolves beans from two XML formats, both discovered automatically from `web.xml`:

1. **JSF `faces-config.xml`** — `<managed-bean>` elements with `<managed-bean-name>`, `<managed-bean-class>`, `<managed-bean-scope>`
2. **Spring XML** — `<bean id="..." class="..." scope="...">` elements, with transitive `<import resource="..."/>` following

These are the two sources that define beans reachable from JSF EL expressions (`#{beanName.method}`). Other infrastructure (EJB MDBs, backend Spring contexts in non-web modules) lives in separate application contexts not reachable from the web layer's EL scope — and is excluded automatically because `web.xml` doesn't reference it.

## Implementation scope

### New files

| File | Description |
|------|-------------|
| `python/bean_registry.py` | CLI + core logic |
| `python/web_xml_parser.py` | Parses `web.xml` to extract `contextConfigLocation` and JSF config paths |
| `python/tests/test_bean_registry.py` | Unit tests for bean-registry CLI and merge logic |
| `python/tests/test_web_xml_parser.py` | Unit tests for web.xml parsing |

### Modified files

| File | Change |
|------|--------|
| `python/jspmap/jspmap.py` | Replace `--faces-config`/`--spring-configs` with `--bean-registry`, simplify `run()` |
| `python/jspmap/tests/test_jspmap.py` | Fixtures produce registry JSON instead of raw XML |
| `java/.../ElPrecompute.java` | Replace `--faces-config` with `--bean-registry`, read JSON |
| `java/.../FacesConfigParser.java` | Delete |
| `python/pyproject.toml` | Add `bean-registry` script entry point |
| `CHEATSHEET.md` | Update pipeline examples |
| `README.md` | Add tool to list, update pipeline diagram |

### Untouched files

| File | Reason |
|------|--------|
| `python/jspmap/jsf_bean_map.py` | `bean-registry` imports and uses it |
| `python/jspmap/spring_bean_map.py` | `bean-registry` imports and uses it |
| `python/jspmap/protocols.py` | `BeanInfo` and `BeanResolver` protocol remain |
| `python/jspmap/jsp_parser.py` | Unrelated |
