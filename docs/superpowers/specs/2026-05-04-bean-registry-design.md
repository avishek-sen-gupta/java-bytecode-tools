# bean-registry: Unified Bean Registry Tool

## Purpose

A Python CLI that merges JSF `faces-config.xml` and Spring XML `<bean>` definitions into a single JSON registry. Both `jspmap` (Python) and `el-precompute` (Java) consume this JSON instead of parsing XML themselves.

**Design principle:** parse XML once, resolve collisions once, pass the result as data. Consumers never touch XML.

## CLI

```bash
bean-registry \
  --faces-config faces-config.xml \
  --spring-configs applicationContext.xml \
  --output beans.json
```

| Flag | Required | Description |
|------|----------|-------------|
| `--faces-config` | No | Path to `faces-config.xml` (JSF managed beans) |
| `--spring-configs` | No | Comma-separated Spring XML config paths (follows `<import>` directives transitively) |
| `--output` | No | Write JSON to file (default: stdout) |

At least one of `--faces-config` or `--spring-configs` must be provided.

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
bean-registry --faces-config fc.xml --spring-configs app.xml \
  | jspmap --bean-registry - --jsps ./jsps --call-graph cg.json \
  | calltree-to-dot --pattern 'com\.example' > flow.dot

# Java path: resolve EL to declaring class via reflection
bean-registry --faces-config fc.xml --spring-configs app.xml \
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

The tool resolves beans from two XML formats:

1. **JSF `faces-config.xml`** — `<managed-bean>` elements with `<managed-bean-name>`, `<managed-bean-class>`, `<managed-bean-scope>`
2. **Spring XML** — `<bean id="..." class="..." scope="...">` elements, with transitive `<import resource="..."/>` following

These are the two sources that define beans reachable from JSF EL expressions (`#{beanName.method}`). Other infrastructure (EJB MDBs, backend Spring contexts in non-web modules) lives in separate application contexts not reachable from the web layer's EL scope.

In a typical deployment, the web app's `web.xml` declares a `contextConfigLocation` pointing to a root Spring XML file. Passing that root to `--spring-configs` is sufficient — the resolver follows all `<import>` directives transitively.

## Implementation scope

### New files

| File | Description |
|------|-------------|
| `python/bean_registry.py` | CLI + core logic (extracts from existing `_resolve_beans()`) |
| `python/tests/test_bean_registry.py` | Unit tests |

### Modified files

| File | Change |
|------|--------|
| `python/jspmap/jspmap.py` | Replace XML flags with `--bean-registry`, simplify `run()` |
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
