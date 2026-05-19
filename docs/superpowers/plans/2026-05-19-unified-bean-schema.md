# Unified Bean Schema Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Migrate all J2EE tools to emit and consume a single `UnifiedBeans` schema, replacing the current ad-hoc per-tool JSON formats.

**Architecture:** Define `UnifiedBeans` TypedDicts in `j2ee/protocols.py`, then migrate each tool one at a time (each migration is an independent commit). Retire `merge-wiring` and `bean-registry`. Add `merge-beans` and `parse-web-xml` as new tools.

**Tech Stack:** Python 3.13+, pytest, tree-sitter-java, xml.etree.ElementTree

---

## File Map

| Action | File | Responsibility |
|--------|------|----------------|
| Create | `python/j2ee/protocols.py` | `WiringEntry`, `UnifiedBean`, `UnifiedBeans`, `NavigationEntry`, `NavigationRules` TypedDicts |
| Modify | `python/j2ee/spring_beans_parser.py` | Emit `UnifiedBeans` instead of `{class, properties, autowire}` |
| Modify | `python/j2ee/tests/test_spring_beans_parser.py` | Updated assertions for new schema |
| Modify | `python/j2ee/faces_config_parser.py` | Emit `UnifiedBeans` (beans only, no navigation) instead of `{entry_points, navigation}` |
| Create | `python/j2ee/jsf_navigation_parser.py` | `parse-jsf-navigation` CLI emitting `NavigationRules` |
| Create | `python/j2ee/tests/test_jsf_navigation_parser.py` | Tests for parse-jsf-navigation |
| Modify | `python/j2ee/tests/test_faces_config_parser.py` | Updated assertions for new schema |
| Modify | `python/j2ee/http_invoker.py` | Read `fqcn` + `metadata` instead of `class` + `properties` |
| Modify | `python/j2ee/tests/test_http_invoker.py` | Updated fixture to use `UnifiedBeans` schema |
| Modify | `python/j2ee/scan_getbean.py` | Accept `UnifiedBeans`, emit `UnifiedBeans` with wiring populated |
| Modify | `python/j2ee/tests/test_scan_getbean.py` | Updated for new interface |
| Create | `python/j2ee/merge_beans.py` | `merge-beans` CLI |
| Create | `python/j2ee/tests/test_merge_beans.py` | Tests for merge-beans |
| Modify | `python/j2ee/jspmap/jspmap.py` | Read `UnifiedBeans` (minimal change — `fqcn`/`scope` already present) |
| Modify | `python/j2ee/jspmap/tests/test_jspmap.py` | Update `BEAN_REGISTRY` fixture to `UnifiedBeans` schema |
| Create | `python/j2ee/web_xml_parser_cli.py` | `parse-web-xml` CLI wrapping existing `jspmap/web_xml_parser.py` |
| Create | `python/j2ee/tests/test_web_xml_parser_cli.py` | Tests for parse-web-xml CLI |
| Delete | `python/j2ee/merge_wiring.py` | Retired — replaced by merge-beans |
| Delete | `python/j2ee/tests/test_merge_wiring.py` | Retired |
| Delete | `python/j2ee/bean_registry.py` | Retired — replaced by parse-web-xml + merge-beans |
| Modify | `python/pyproject.toml` | Add `merge-beans`, `parse-web-xml`, `parse-jsf-navigation`; remove `merge-wiring`, `bean-registry` |

### Navigation is a separate artifact

Navigation is emitted by `parse-jsf-navigation` (a new dedicated tool) and consumed independently. `UnifiedBeans` carries **only beans**. No tool in the beans pipeline carries `navigation: []` or passes navigation through.

```python
class UnifiedBeans(TypedDict):
    beans: dict[str, UnifiedBean]   # that's all

class NavigationRules(TypedDict):
    framework: str                   # "jsf" | "struts"
    navigation: list[NavigationEntry]
```

---

## Task 1: Define UnifiedBeans TypedDicts in `j2ee/protocols.py`

**Files:**
- Create: `python/j2ee/protocols.py`

- [ ] **Step 1: Write the failing import test**

Create `python/j2ee/tests/test_protocols.py`:

```python
from j2ee.protocols import UnifiedBeans, UnifiedBean, WiringEntry, NavigationRules, NavigationEntry


class TestProtocols:
    def test_wiring_entry_keys(self):
        entry: WiringEntry = {"source": "explicit", "via": '<property ref="x"/>'}
        assert entry["source"] == "explicit"
        assert entry["via"] == '<property ref="x"/>'

    def test_unified_bean_keys(self):
        bean: UnifiedBean = {
            "fqcn": "com.example.Foo",
            "scope": "singleton",
            "framework": "spring",
            "wiring": {},
            "metadata": {},
        }
        assert bean["fqcn"] == "com.example.Foo"
        assert bean["framework"] == "spring"

    def test_unified_beans_has_only_beans_key(self):
        ub: UnifiedBeans = {"beans": {}}
        assert "beans" in ub

    def test_navigation_rules_keys(self):
        nav: NavigationRules = {
            "framework": "jsf",
            "navigation": [
                {
                    "from_view": "/login.jsp",
                    "from_action": "#{LoginBean.login}",
                    "outcome": "success",
                    "to_view": "/home.jsp",
                }
            ],
        }
        assert nav["framework"] == "jsf"
        assert nav["navigation"][0]["outcome"] == "success"
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest j2ee/tests/test_protocols.py -v
```

Expected: `ImportError: cannot import name 'UnifiedBeans'` (or `NavigationRules`)

- [ ] **Step 3: Create `python/j2ee/protocols.py`**

```python
"""Shared TypedDict types for the J2EE unified bean schema."""

from typing import TypedDict


class WiringEntry(TypedDict):
    source: str  # "explicit" | "implicit"
    via: str     # '<property ref="x"/>' | 'getBean("x")'


class UnifiedBean(TypedDict):
    fqcn: str
    scope: str
    framework: str                    # "jsf" | "spring" | "struts"
    wiring: dict[str, WiringEntry]   # keyed by dep bean name
    metadata: dict                    # framework-specific extras


class UnifiedBeans(TypedDict):
    beans: dict[str, UnifiedBean]    # keyed by bean name


class NavigationEntry(TypedDict):
    from_view: str     # source JSP path; null for Struts
    from_action: str   # EL expression or action class; null if absent
    outcome: str
    to_view: str


class NavigationRules(TypedDict):
    framework: str                    # "jsf" | "struts"
    navigation: list[NavigationEntry]
```

- [ ] **Step 4: Run test to verify it passes**

```bash
uv run pytest j2ee/tests/test_protocols.py -v
```

Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add python/j2ee/protocols.py python/j2ee/tests/test_protocols.py
git commit -m "feat(j2ee): add UnifiedBeans TypedDict schema in protocols.py"
```

---

## Task 2: Migrate `parse-spring-beans` to emit `UnifiedBeans`

**Files:**
- Modify: `python/j2ee/spring_beans_parser.py`
- Modify: `python/j2ee/tests/test_spring_beans_parser.py`

The key schema changes:
- `"class"` → `"fqcn"`
- `"properties"` (mixed refs+values) → `"wiring"` (refs only) + `"metadata"` (scalar values)
- `"autowire"` moves into `"metadata"`
- Add `"framework": "spring"`

- [ ] **Step 1: Update tests to assert new schema**

Replace the `TestParseSpringBeans` class in `python/j2ee/tests/test_spring_beans_parser.py`:

```python
class TestParseSpringBeans:
    def test_output_has_beans_key(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        assert "beans" in out

    def test_bean_fqcn_in_output(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        assert out["beans"]["userService"]["fqcn"] == (
            "org.springframework.remoting.httpinvoker.HttpInvokerProxyFactoryBean"
        )

    def test_bean_scope_in_output(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        assert out["beans"]["userService"]["scope"] == "singleton"

    def test_bean_framework_is_spring(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        assert out["beans"]["userService"]["framework"] == "spring"

    def test_ref_property_in_wiring(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        wiring = out["beans"]["userService"]["wiring"]
        assert "httpParamObject" in wiring
        assert wiring["httpParamObject"] == {
            "source": "explicit",
            "via": '<property ref="httpParamObject"/>',
        }

    def test_value_property_in_metadata(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        metadata = out["beans"]["userService"]["metadata"]
        assert metadata["serviceInterface"] == {
            "value": "com.example.ejb.um.IUserServiceFacade"
        }

    def test_autowire_in_metadata(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-with-autowire.xml")
        assert out["beans"]["userManager"]["metadata"]["autowire"] == "byName"

    def test_no_class_key_in_output(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        assert "class" not in out["beans"]["userService"]

    def test_no_properties_key_in_output(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        assert "properties" not in out["beans"]["userService"]

    def test_output_is_json_serialisable(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        assert "userService" in json.dumps(out)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest j2ee/tests/test_spring_beans_parser.py::TestParseSpringBeans -v
```

Expected: multiple failures on `fqcn`, `framework`, `wiring`, `metadata` key assertions.

- [ ] **Step 3: Update `python/j2ee/spring_beans_parser.py`**

```python
"""parse-spring-beans CLI — parse Spring applicationContext XML into UnifiedBeans JSON."""

import argparse
import json
import sys
from pathlib import Path

from j2ee.jspmap.spring_bean_map import SpringBeanResolver


def _split_properties(
    properties: dict, autowire: str
) -> tuple[dict, dict]:
    """Split BeanInfo.properties into (wiring, metadata).

    wiring:   {name: {source, via}} for ref properties
    metadata: {name: {value: ...}} for value properties, plus autowire if set
    """
    wiring = {
        name: {"source": "explicit", "via": f'<property ref="{name}"/>'}
        for name, val in properties.items()
        if "ref" in val
    }
    metadata = {
        name: val
        for name, val in properties.items()
        if "value" in val
    }
    if autowire:
        metadata["autowire"] = autowire
    return wiring, metadata


def parse_spring_beans(config_path: Path) -> dict:
    """Parse Spring XML at config_path and return UnifiedBeans dict."""
    beans = SpringBeanResolver().resolve(config_path)
    result = {}
    for name, info in beans.items():
        wiring, metadata = _split_properties(info.properties, info.autowire)
        result[name] = {
            "fqcn": info.fqcn,
            "scope": info.scope,
            "framework": "spring",
            "wiring": wiring,
            "metadata": metadata,
        }
    return {"beans": result}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Parse Spring applicationContext XML into UnifiedBeans JSON."
    )
    parser.add_argument(
        "--spring-config", type=Path, required=True, help="Entry Spring XML file"
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    out = parse_spring_beans(args.spring_config)
    out_json = json.dumps(out, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote spring beans to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run all spring beans tests**

```bash
uv run pytest j2ee/tests/test_spring_beans_parser.py -v
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add python/j2ee/spring_beans_parser.py python/j2ee/tests/test_spring_beans_parser.py
git commit -m "feat(j2ee): migrate parse-spring-beans to UnifiedBeans schema"
```

---

## Task 3: Migrate `parse-faces-config` to emit `UnifiedBeans`

**Files:**
- Modify: `python/j2ee/faces_config_parser.py`
- Modify: `python/j2ee/tests/test_faces_config_parser.py`

Schema changes:
- Top-level `entry_points` list → `beans[name].metadata.entry_points` per bean
- Top-level `navigation` list removed — navigation is now emitted by `parse-jsf-navigation` (separate tool)
- Add `"framework": "jsf"`, `"wiring": {}` to each bean

- [ ] **Step 1: Update `TestEntryPoints` and `TestNavigation` in the test file**

Replace the test classes in `python/j2ee/tests/test_faces_config_parser.py`:

```python
class TestEntryPoints:
    def test_output_has_beans_key(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        assert "beans" in out

    def test_output_has_no_navigation_key(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        assert "navigation" not in out

    def test_beans_contains_both_beans(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        fqcns = {b["fqcn"] for b in out["beans"].values()}
        assert "com.example.web.login.RememberMeLogin" in fqcns
        assert "com.example.web.order.OrderAction" in fqcns

    def test_bean_framework_is_jsf(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        assert all(b["framework"] == "jsf" for b in out["beans"].values())

    def test_bean_wiring_is_empty_dict(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        assert all(b["wiring"] == {} for b in out["beans"].values())

    def test_bean_has_fqcn(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        assert out["beans"]["RememberMeLogin"]["fqcn"] == (
            "com.example.web.login.RememberMeLogin"
        )

    def test_namespaced_xml_produces_same_beans(self):
        basic = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        ns = parse_faces_config(FIXTURES / "faces-config-namespaced.xml")
        assert {b["fqcn"] for b in basic["beans"].values()} == {
            b["fqcn"] for b in ns["beans"].values()
        }

    def test_does_not_mutate_input_fixture(self):
        path = FIXTURES / "faces-config-basic.xml"
        content_before = path.read_text()
        parse_faces_config(path)
        assert path.read_text() == content_before


class TestOutputSchema:
    def test_output_is_json_serialisable(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        serialised = json.dumps(out)
        assert "beans" in serialised


class TestMethodLevelEntryPoints:
    def test_two_string_methods_produce_two_entry_points(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "checkLogin"),
            _ctag("com.example.web.login.RememberMeLogin", "logout"),
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        eps = out["beans"]["RememberMeLogin"]["metadata"]["entry_points"]
        assert len(eps) == 2

    def test_entry_point_method_field_populated(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "CheckLogin"),
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        eps = out["beans"]["RememberMeLogin"]["metadata"]["entry_points"]
        assert eps[0]["method"] == "CheckLogin"

    def test_trigger_uses_el_expression_format(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "CheckLogin"),
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        eps = out["beans"]["RememberMeLogin"]["metadata"]["entry_points"]
        ep = next(e for e in eps if e.get("method") == "CheckLogin")
        assert ep["trigger"] == "#{RememberMeLogin.CheckLogin}"

    def test_non_string_methods_not_included(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "init", return_type="void"),
            _ctag("com.example.web.login.RememberMeLogin", "checkLogin"),
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        eps = out["beans"]["RememberMeLogin"]["metadata"]["entry_points"]
        methods = {e.get("method") for e in eps}
        assert "init" not in methods
        assert "checkLogin" in methods

    def test_no_ctags_gives_empty_entry_points_list(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        eps = out["beans"]["RememberMeLogin"]["metadata"].get("entry_points", [])
        assert eps == []

    def test_missing_class_in_ctags_gives_empty_entry_points(self, tmp_path):
        ctags = _ctags_file(tmp_path)
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        eps = out["beans"]["RememberMeLogin"]["metadata"].get("entry_points", [])
        assert eps == []

    def test_multiple_beans_all_enumerated(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "CheckLogin"),
            _ctag("com.example.web.order.OrderAction", "placeOrder"),
            _ctag("com.example.web.order.OrderAction", "cancelOrder"),
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        login_eps = out["beans"]["RememberMeLogin"]["metadata"]["entry_points"]
        order_eps = out["beans"]["orderAction"]["metadata"]["entry_points"]
        assert any(e["method"] == "CheckLogin" for e in login_eps)
        assert any(e["method"] == "placeOrder" for e in order_eps)
        assert any(e["method"] == "cancelOrder" for e in order_eps)

    def test_string_in_param_not_confused_with_string_return(self, tmp_path):
        tag = _ctag(
            "com.example.web.login.RememberMeLogin", "setName", return_type="void"
        )
        tag["pattern"] = "/^\tpublic void setName(String name) {$/"
        ctags = _ctags_file(tmp_path, tag)
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        eps = out["beans"]["RememberMeLogin"]["metadata"].get("entry_points", [])
        assert not any(e.get("method") == "setName" for e in eps)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest j2ee/tests/test_faces_config_parser.py -v
```

Expected: failures on `beans`, `metadata`, `entry_points` key assertions.

- [ ] **Step 3: Update `python/j2ee/faces_config_parser.py`**

```python
"""parse-faces-config CLI — parse faces-config.xml into UnifiedBeans JSON."""

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from j2ee.jspmap.jsf_bean_map import JsfBeanResolver

_STRING_RETURN_RE = re.compile(r"public\s+String\s+(\w+)\s*\(")


def _local(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


def _child_text(elem: ET.Element, local_name: str) -> str:
    return next(
        (
            (child.text or "").strip()
            for child in elem
            if _local(child.tag) == local_name
        ),
        "",
    )


def _load_ctags(ctags_path: Path) -> list[dict]:
    return [t for t in json.loads(ctags_path.read_text()) if t.get("_type") == "tag"]


def _fqcn_path_suffix(fqcn: str) -> str:
    return fqcn.replace(".", "/") + ".java"


def _action_methods(fqcn: str, tags: list[dict]) -> list[str]:
    suffix = _fqcn_path_suffix(fqcn)
    return [
        tag["name"].split(".")[-1]
        for tag in tags
        if tag.get("kind") == "method"
        and tag.get("access") == "public"
        and tag.get("path", "").endswith(suffix)
        and _STRING_RETURN_RE.search(tag.get("pattern", ""))
    ]


def _bean_metadata(name: str, fqcn: str, tags: list[dict]) -> dict:
    methods = _action_methods(fqcn, tags)
    if not methods:
        return {"entry_points": []}
    return {
        "entry_points": [
            {"method": method, "trigger": f"#{{{name}.{method}}}"}
            for method in methods
        ]
    }


def parse_faces_config(config_path: Path, ctags_path: Path = Path("")) -> dict:
    """Parse faces-config.xml and return UnifiedBeans dict."""
    jsf_beans = JsfBeanResolver().resolve(config_path)
    tags = _load_ctags(ctags_path) if ctags_path.parts else []

    beans = {
        name: {
            "fqcn": info.fqcn,
            "scope": info.scope,
            "framework": "jsf",
            "wiring": {},
            "metadata": _bean_metadata(name, info.fqcn, tags),
        }
        for name, info in jsf_beans.items()
    }

    return {"beans": beans}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Parse faces-config.xml into UnifiedBeans JSON."
    )
    parser.add_argument(
        "--faces-config", type=Path, required=True, help="Path to faces-config.xml"
    )
    parser.add_argument(
        "--ctags",
        type=Path,
        default=Path(""),
        help="ctags JSON file for action-method enumeration (optional)",
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    out = parse_faces_config(args.faces_config, args.ctags)
    out_json = json.dumps(out, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote faces config to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run all faces config tests**

```bash
uv run pytest j2ee/tests/test_faces_config_parser.py -v
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add python/j2ee/faces_config_parser.py python/j2ee/tests/test_faces_config_parser.py
git commit -m "feat(j2ee): migrate parse-faces-config to UnifiedBeans schema"
```

---

## Task 4: Migrate `extract-http-invokers` to read `UnifiedBeans`

**Files:**
- Modify: `python/j2ee/http_invoker.py`
- Modify: `python/j2ee/tests/test_http_invoker.py`

Changes: `info["class"]` → `info["fqcn"]`; `info["properties"]["x"]` → `info["metadata"]["x"]`.

- [ ] **Step 1: Update test fixture and assertions in `test_http_invoker.py`**

Replace the `_spring_beans_output` helper and the inline fixture in `test_url_tail_strips_placeholder_prefix`:

```python
def _spring_beans_output() -> dict:
    """Simulate parse-spring-beans UnifiedBeans output."""
    from j2ee.spring_beans_parser import parse_spring_beans
    return parse_spring_beans(FIXTURES / "applicationContext-basic.xml")


class TestExtractHttpInvokers:
    def test_filters_to_http_invoker_beans_only(self):
        beans = _spring_beans_output()
        out = extract_http_invokers(beans)
        assert "userService" in out["proxies"]
        assert "httpParamObject" not in out["proxies"]

    def test_output_has_proxies_key(self):
        out = extract_http_invokers(_spring_beans_output())
        assert "proxies" in out

    def test_extracts_service_interface(self):
        out = extract_http_invokers(_spring_beans_output())
        assert out["proxies"]["userService"]["service_interface"] == (
            "com.example.ejb.um.IUserServiceFacade"
        )

    def test_extracts_url_tail_from_service_url(self):
        out = extract_http_invokers(_spring_beans_output())
        assert out["proxies"]["userService"]["url_tail"] == "userService"

    def test_url_tail_strips_placeholder_prefix(self):
        beans = {
            "beans": {
                "gmService": {
                    "fqcn": "org.springframework.remoting.httpinvoker.HttpInvokerProxyFactoryBean",
                    "scope": "singleton",
                    "framework": "spring",
                    "wiring": {},
                    "metadata": {
                        "serviceUrl": {
                            "value": "${gm.serverName}/${contextPath}/remoting/gmService"
                        },
                        "serviceInterface": {
                            "value": "com.example.ejb.gm.IGmServiceFacade"
                        },
                    },
                }
            },
        }
        out = extract_http_invokers(beans)
        assert out["proxies"]["gmService"]["url_tail"] == "gmService"

    def test_empty_beans_returns_empty_proxies(self):
        out = extract_http_invokers({"beans": {}})
        assert out["proxies"] == {}

    def test_output_is_json_serialisable(self):
        out = extract_http_invokers(_spring_beans_output())
        assert "userService" in json.dumps(out)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest j2ee/tests/test_http_invoker.py -v
```

Expected: failures — `info["class"]` KeyError or wrong filter.

- [ ] **Step 3: Update `python/j2ee/http_invoker.py`**

```python
"""extract-http-invokers — filter UnifiedBeans JSON to HttpInvoker proxies."""

import argparse
import json
import sys
from pathlib import Path

_HTTP_INVOKER_CLASS = (
    "org.springframework.remoting.httpinvoker.HttpInvokerProxyFactoryBean"
)


def _url_tail(service_url: str) -> str:
    return service_url.rstrip("/").split("/")[-1]


def extract_http_invokers(unified_beans: dict) -> dict:
    """Filter UnifiedBeans to HttpInvokerProxyFactoryBean entries."""
    return {
        "proxies": {
            name: {
                "service_interface": info["metadata"]["serviceInterface"]["value"],
                "url_tail": _url_tail(info["metadata"]["serviceUrl"]["value"]),
            }
            for name, info in unified_beans.get("beans", {}).items()
            if info.get("fqcn") == _HTTP_INVOKER_CLASS
        }
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Filter UnifiedBeans JSON to HttpInvokerProxyFactoryBean proxies."
    )
    parser.add_argument(
        "--beans", type=Path, help="Path to UnifiedBeans JSON (default: stdin)"
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    raw = Path(args.beans).read_text() if args.beans else sys.stdin.read()
    beans = json.loads(raw)
    out = extract_http_invokers(beans)
    out_json = json.dumps(out, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote http invokers to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests**

```bash
uv run pytest j2ee/tests/test_http_invoker.py -v
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add python/j2ee/http_invoker.py python/j2ee/tests/test_http_invoker.py
git commit -m "feat(j2ee): migrate extract-http-invokers to read UnifiedBeans"
```

---

## Task 5: Migrate `scan-getbean` to accept and emit `UnifiedBeans`

**Files:**
- Modify: `python/j2ee/scan_getbean.py`
- Modify: `python/j2ee/tests/test_scan_getbean.py`

Changes:
- Input: `UnifiedBeans` (merged, from `merge-beans`) instead of `{beans: {name: {class}}}`
- Output: `UnifiedBeans` with `wiring` populated from `getBean()` calls; all other fields passthrough
- Bean name is now the key (not FQCN); FQCN is in `info["fqcn"]`

- [ ] **Step 1: Rewrite tests in `python/j2ee/tests/test_scan_getbean.py`**

```python
"""TDD tests for scan_getbean — find implicit getBean() deps, emit UnifiedBeans."""

import json
from pathlib import Path

from j2ee.scan_getbean import scan_getbean


def _unified_beans(*entries: tuple[str, str]) -> dict:
    """Build minimal UnifiedBeans input. entries = [(bean_name, fqcn), ...]"""
    return {
        "beans": {
            name: {
                "fqcn": fqcn,
                "scope": "singleton",
                "framework": "spring",
                "wiring": {},
                "metadata": {},
            }
            for name, fqcn in entries
        },
    }


def _java(tmp_path: Path, fqcn: str, source: str) -> None:
    parts = fqcn.split(".")
    pkg_dir = tmp_path.joinpath(*parts[:-1])
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / f"{parts[-1]}.java").write_text(source)


class TestScanGetbean:
    def test_finds_getbean_literal_in_source(self, tmp_path):
        beans = _unified_beans(("loginBean", "com.example.LoginBean"))
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("userService");')
        out = scan_getbean(beans, tmp_path)
        wiring = out["beans"]["loginBean"]["wiring"]
        assert "userService" in wiring

    def test_wiring_entry_has_implicit_source(self, tmp_path):
        beans = _unified_beans(("loginBean", "com.example.LoginBean"))
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("userService");')
        out = scan_getbean(beans, tmp_path)
        assert out["beans"]["loginBean"]["wiring"]["userService"]["source"] == "implicit"

    def test_wiring_entry_via_contains_bean_name(self, tmp_path):
        beans = _unified_beans(("loginBean", "com.example.LoginBean"))
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("userService");')
        out = scan_getbean(beans, tmp_path)
        assert "userService" in out["beans"]["loginBean"]["wiring"]["userService"]["via"]

    def test_no_getbean_produces_empty_wiring(self, tmp_path):
        beans = _unified_beans(("loginBean", "com.example.LoginBean"))
        _java(tmp_path, "com.example.LoginBean", 'logger.info("hello");')
        out = scan_getbean(beans, tmp_path)
        assert out["beans"]["loginBean"]["wiring"] == {}

    def test_multiple_getbean_calls_all_in_wiring(self, tmp_path):
        beans = _unified_beans(("loginBean", "com.example.LoginBean"))
        _java(
            tmp_path,
            "com.example.LoginBean",
            'helper.getBean("userService"); helper.getBean("authService");',
        )
        out = scan_getbean(beans, tmp_path)
        wiring = out["beans"]["loginBean"]["wiring"]
        assert "userService" in wiring
        assert "authService" in wiring

    def test_deduplicates_bean_names_within_class(self, tmp_path):
        beans = _unified_beans(("loginBean", "com.example.LoginBean"))
        _java(
            tmp_path,
            "com.example.LoginBean",
            'helper.getBean("userService"); helper.getBean("userService");',
        )
        out = scan_getbean(beans, tmp_path)
        assert len(out["beans"]["loginBean"]["wiring"]) == 1

    def test_passthrough_preserves_existing_wiring(self, tmp_path):
        existing_wiring = {"existingDep": {"source": "explicit", "via": '<property ref="existingDep"/>'}}
        beans = {
            "beans": {
                "loginBean": {
                    "fqcn": "com.example.LoginBean",
                    "scope": "singleton",
                    "framework": "spring",
                    "wiring": existing_wiring,
                    "metadata": {},
                }
            },
        }
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("newDep");')
        out = scan_getbean(beans, tmp_path)
        wiring = out["beans"]["loginBean"]["wiring"]
        assert "existingDep" in wiring
        assert "newDep" in wiring

    def test_missing_source_file_bean_preserved_with_original_wiring(self, tmp_path):
        beans = _unified_beans(
            ("loginBean", "com.example.LoginBean"),
            ("missingBean", "com.example.Missing"),
        )
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("svc");')
        out = scan_getbean(beans, tmp_path)
        assert "missingBean" in out["beans"]
        assert out["beans"]["missingBean"]["wiring"] == {}

    def test_scans_multiple_beans(self, tmp_path):
        beans = _unified_beans(
            ("beanA", "com.example.A"),
            ("beanB", "com.example.B"),
        )
        _java(tmp_path, "com.example.A", 'helper.getBean("svcA");')
        _java(tmp_path, "com.example.B", 'helper.getBean("svcB");')
        out = scan_getbean(beans, tmp_path)
        assert "svcA" in out["beans"]["beanA"]["wiring"]
        assert "svcB" in out["beans"]["beanB"]["wiring"]

    def test_output_is_json_serialisable(self, tmp_path):
        beans = _unified_beans(("loginBean", "com.example.LoginBean"))
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("svc");')
        out = scan_getbean(beans, tmp_path)
        assert json.loads(json.dumps(out)) == out

    def test_does_not_mutate_input(self, tmp_path):
        import copy
        beans = _unified_beans(("loginBean", "com.example.LoginBean"))
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("svc");')
        original = copy.deepcopy(beans)
        scan_getbean(beans, tmp_path)
        assert beans == original
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest j2ee/tests/test_scan_getbean.py -v
```

Expected: failures — wrong output shape.

- [ ] **Step 3: Rewrite `python/j2ee/scan_getbean.py`**

```python
"""scan-getbean CLI — find implicit getBean() deps, emit UnifiedBeans."""

import argparse
import json
import sys
from pathlib import Path

import tree_sitter_java as tsjava
from tree_sitter import Language, Parser

_JAVA_LANGUAGE = Language(tsjava.language())


def _fqcn_to_source_path(fqcn: str) -> Path:
    return Path(fqcn.replace(".", "/") + ".java")


def _getbean_args(source_bytes: bytes) -> list[str]:
    parser = Parser(_JAVA_LANGUAGE)
    tree = parser.parse(source_bytes)
    seen: set[str] = set()
    result: list[str] = []
    _collect_getbean_args(tree.root_node, seen, result)
    return result


def _collect_getbean_args(node, seen: set[str], result: list[str]) -> None:
    if node.type == "method_invocation":
        name_node = node.child_by_field_name("name")
        args_node = node.child_by_field_name("arguments")
        if name_node and args_node and name_node.text == b"getBean":
            for arg in args_node.named_children:
                if arg.type == "string_literal":
                    value = arg.text.decode("utf-8").strip('"')
                    if value not in seen:
                        seen.add(value)
                        result.append(value)
    for child in node.named_children:
        _collect_getbean_args(child, seen, result)


def _scan_wiring(fqcn: str, source_root: Path) -> dict:
    source_file = source_root / _fqcn_to_source_path(fqcn)
    if not source_file.exists():
        return {}
    return {
        dep: {"source": "implicit", "via": f'getBean("{dep}")'}
        for dep in _getbean_args(source_file.read_bytes())
    }


def scan_getbean(unified_beans: dict, source_root: Path) -> dict:
    """Scan each bean's source for getBean() calls; return UnifiedBeans with wiring populated."""
    beans = {
        name: {
            **info,
            "wiring": {**info.get("wiring", {}), **_scan_wiring(info["fqcn"], source_root)},
        }
        for name, info in unified_beans.get("beans", {}).items()
    }
    return {"beans": beans}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Scan bean source files for getBean() calls; emit UnifiedBeans."
    )
    parser.add_argument(
        "--beans",
        type=Path,
        required=True,
        help="Path to UnifiedBeans JSON (merged)",
    )
    parser.add_argument(
        "--source-root", type=Path, required=True, help="Java source root directory"
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    unified_beans = json.loads(args.beans.read_text())
    out = scan_getbean(unified_beans, args.source_root)
    out_json = json.dumps(out, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote scan-getbean output to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests**

```bash
uv run pytest j2ee/tests/test_scan_getbean.py -v
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add python/j2ee/scan_getbean.py python/j2ee/tests/test_scan_getbean.py
git commit -m "feat(j2ee): migrate scan-getbean to accept and emit UnifiedBeans"
```

---

## Task 6: Create `merge-beans`

**Files:**
- Create: `python/j2ee/merge_beans.py`
- Create: `python/j2ee/tests/test_merge_beans.py`

`merge-beans` merges multiple `UnifiedBeans` inputs. Strategy `jsf-first`: JSF beans win on name conflict; wiring is unioned; metadata is last-writer-wins. Warnings go to stderr.

- [ ] **Step 1: Write failing tests in `python/j2ee/tests/test_merge_beans.py`**

```python
"""TDD tests for merge-beans — merge multiple UnifiedBeans inputs."""

import json
import warnings
from io import StringIO
from pathlib import Path

import pytest

from j2ee.merge_beans import merge_beans


def _jsf_bean(name: str, fqcn: str) -> dict:
    return {
        "fqcn": fqcn,
        "scope": "session",
        "framework": "jsf",
        "wiring": {},
        "metadata": {"entry_points": []},
    }


def _spring_bean(name: str, fqcn: str, wiring: dict = None, metadata: dict = None) -> dict:
    return {
        "fqcn": fqcn,
        "scope": "singleton",
        "framework": "spring",
        "wiring": wiring or {},
        "metadata": metadata or {},
    }


def _ub(beans: dict) -> dict:
    return {"beans": beans}


class TestMergeBeans:
    def test_single_input_passthrough(self):
        inp = _ub({"loginBean": _jsf_bean("loginBean", "com.example.Login")})
        out = merge_beans([inp])
        assert "loginBean" in out["beans"]
        assert out["beans"]["loginBean"]["fqcn"] == "com.example.Login"

    def test_merges_disjoint_beans(self):
        jsf = _ub({"loginBean": _jsf_bean("loginBean", "com.example.Login")})
        spring = _ub({"userService": _spring_bean("userService", "com.example.UserSvc")})
        out = merge_beans([jsf, spring])
        assert "loginBean" in out["beans"]
        assert "userService" in out["beans"]

    def test_jsf_wins_on_name_conflict(self, capsys):
        jsf = _ub({"svc": _jsf_bean("svc", "com.example.JsfSvc")})
        spring = _ub({"svc": _spring_bean("svc", "com.example.SpringSvc")})
        out = merge_beans([jsf, spring])
        assert out["beans"]["svc"]["fqcn"] == "com.example.JsfSvc"
        assert out["beans"]["svc"]["framework"] == "jsf"

    def test_conflict_emits_warning(self, capsys):
        jsf = _ub({"svc": _jsf_bean("svc", "com.example.JsfSvc")})
        spring = _ub({"svc": _spring_bean("svc", "com.example.SpringSvc")})
        merge_beans([jsf, spring])
        captured = capsys.readouterr()
        assert "svc" in captured.err

    def test_wiring_is_unioned(self):
        b1 = _ub({"svc": {**_spring_bean("svc", "com.example.Svc"),
                           "wiring": {"depA": {"source": "explicit", "via": '<property ref="depA"/>'}}}})
        b2 = _ub({"svc": {**_spring_bean("svc", "com.example.Svc"),
                           "wiring": {"depB": {"source": "implicit", "via": 'getBean("depB")'}}}})
        out = merge_beans([b1, b2])
        assert "depA" in out["beans"]["svc"]["wiring"]
        assert "depB" in out["beans"]["svc"]["wiring"]

    def test_metadata_last_writer_wins(self, capsys):
        b1 = _ub({"svc": {**_spring_bean("svc", "com.example.Svc"),
                           "metadata": {"serviceUrl": {"value": "http://a/svc"}}}})
        b2 = _ub({"svc": {**_spring_bean("svc", "com.example.Svc"),
                           "metadata": {"serviceUrl": {"value": "http://b/svc"}}}})
        out = merge_beans([b1, b2])
        assert out["beans"]["svc"]["metadata"]["serviceUrl"]["value"] == "http://b/svc"

    def test_metadata_conflict_emits_warning(self, capsys):
        b1 = _ub({"svc": {**_spring_bean("svc", "com.example.Svc"),
                           "metadata": {"serviceUrl": {"value": "http://a/svc"}}}})
        b2 = _ub({"svc": {**_spring_bean("svc", "com.example.Svc"),
                           "metadata": {"serviceUrl": {"value": "http://b/svc"}}}})
        merge_beans([b1, b2])
        captured = capsys.readouterr()
        assert "serviceUrl" in captured.err or "svc" in captured.err

    def test_multiple_spring_inputs(self):
        s1 = _ub({"beanA": _spring_bean("beanA", "com.example.A")})
        s2 = _ub({"beanB": _spring_bean("beanB", "com.example.B")})
        s3 = _ub({"beanC": _spring_bean("beanC", "com.example.C")})
        out = merge_beans([s1, s2, s3])
        assert "beanA" in out["beans"]
        assert "beanB" in out["beans"]
        assert "beanC" in out["beans"]

    def test_empty_inputs_returns_empty(self):
        out = merge_beans([])
        assert out == {"beans": {}}

    def test_output_is_json_serialisable(self):
        jsf = _ub({"loginBean": _jsf_bean("loginBean", "com.example.Login")})
        spring = _ub({"userService": _spring_bean("userService", "com.example.UserSvc")})
        out = merge_beans([jsf, spring])
        assert json.loads(json.dumps(out)) == out

    def test_does_not_mutate_inputs(self):
        import copy
        jsf = _ub({"loginBean": _jsf_bean("loginBean", "com.example.Login")})
        spring = _ub({"userService": _spring_bean("userService", "com.example.UserSvc")})
        original_jsf = copy.deepcopy(jsf)
        original_spring = copy.deepcopy(spring)
        merge_beans([jsf, spring])
        assert jsf == original_jsf
        assert spring == original_spring
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest j2ee/tests/test_merge_beans.py -v
```

Expected: `ImportError: cannot import name 'merge_beans'`

- [ ] **Step 3: Create `python/j2ee/merge_beans.py`**

```python
"""merge-beans CLI — merge multiple UnifiedBeans inputs with conflict resolution."""

import argparse
import json
import sys
from pathlib import Path

_FRAMEWORK_PRIORITY = {"jsf": 0, "struts": 1, "spring": 2}


def _priority(bean: dict) -> int:
    return _FRAMEWORK_PRIORITY.get(bean.get("framework", "spring"), 99)


def _merge_two_beans(name: str, existing: dict, incoming: dict) -> dict:
    if _priority(incoming) < _priority(existing):
        print(
            f"Warning: bean '{name}' conflict — '{incoming['framework']}' overrides "
            f"'{existing['framework']}' (strategy: jsf-first)",
            file=sys.stderr,
        )
        base, override = incoming, existing
    else:
        print(
            f"Warning: bean '{name}' conflict — '{existing['framework']}' wins over "
            f"'{incoming['framework']}' (strategy: jsf-first)",
            file=sys.stderr,
        )
        base, override = existing, incoming

    merged_wiring = {**override.get("wiring", {}), **base.get("wiring", {})}

    merged_metadata = dict(override.get("metadata", {}))
    for key, val in base.get("metadata", {}).items():
        if key in merged_metadata and merged_metadata[key] != val:
            print(
                f"Warning: bean '{name}' metadata key '{key}' conflict — "
                f"last-writer wins",
                file=sys.stderr,
            )
        merged_metadata[key] = val

    return {**base, "wiring": merged_wiring, "metadata": merged_metadata}


def merge_beans(inputs: list[dict], strategy: str = "jsf-first") -> dict:
    """Merge a list of UnifiedBeans dicts into one.

    Conflict resolution (strategy='jsf-first'):
    - Bean name conflicts: JSF > Spring; warns on every conflict.
    - Wiring: union of all entries.
    - Metadata: last-writer-wins per key; warns on conflict.
    """
    merged_beans: dict = {}

    for ub in inputs:
        for name, bean in ub.get("beans", {}).items():
            if name not in merged_beans:
                merged_beans[name] = dict(bean)
            else:
                merged_beans[name] = _merge_two_beans(name, merged_beans[name], bean)

    return {"beans": merged_beans}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge multiple UnifiedBeans JSON inputs into one."
    )
    parser.add_argument(
        "--jsf", type=Path, help="JSF UnifiedBeans JSON input"
    )
    parser.add_argument(
        "--spring", type=Path, action="append", default=[], dest="spring",
        help="Spring UnifiedBeans JSON input (repeatable)"
    )
    parser.add_argument(
        "--strategy", default="jsf-first",
        help="Conflict resolution strategy (default: jsf-first)"
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    inputs = []
    if args.jsf:
        inputs.append(json.loads(args.jsf.read_text()))
    for path in args.spring:
        inputs.append(json.loads(path.read_text()))

    out = merge_beans(inputs, strategy=args.strategy)
    out_json = json.dumps(out, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote merged beans to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests**

```bash
uv run pytest j2ee/tests/test_merge_beans.py -v
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add python/j2ee/merge_beans.py python/j2ee/tests/test_merge_beans.py
git commit -m "feat(j2ee): add merge-beans tool for UnifiedBeans merging"
```

---

## Task 7: Update `jspmap` to read `UnifiedBeans`

**Files:**
- Modify: `python/j2ee/jspmap/jspmap.py`
- Modify: `python/j2ee/jspmap/tests/test_jspmap.py`

`_load_bean_registry` already reads `entry["fqcn"]` and `entry["scope"]` — both present in `UnifiedBeans`. The only change needed is removing the assumption of a top-level `metadata` tool block in the test fixture, and updating the CLI flag from `--bean-registry` to `--beans`.

- [ ] **Step 1: Update `BEAN_REGISTRY` fixture in `test_jspmap.py`**

Replace `BEAN_REGISTRY` at the top of the file:

```python
# UnifiedBeans JSON — the format produced by merge-beans / parse-faces-config
BEAN_REGISTRY = {
    "beans": {
        "orderAction": {
            "fqcn": "com.example.web.OrderAction",
            "scope": "session",
            "framework": "jsf",
            "wiring": {},
            "metadata": {"entry_points": []},
        }
    },
}
```

- [ ] **Step 2: Run jspmap tests to verify they still pass (should be green already)**

```bash
uv run pytest j2ee/jspmap/tests/test_jspmap.py -v
```

Expected: all pass (no code change needed — `_load_bean_registry` only reads `fqcn` and `scope`).

- [ ] **Step 3: Rename CLI flag `--bean-registry` → `--beans` in `jspmap.py`**

In `python/j2ee/jspmap/jspmap.py`, find the `argparse` block and update:

```python
parser.add_argument(
    "--beans",
    type=Path,
    default=None,
    dest="bean_registry",
    help="UnifiedBeans JSON from merge-beans (or - for stdin)",
)
```

- [ ] **Step 4: Run full jspmap test suite**

```bash
uv run pytest j2ee/jspmap/tests/ -v
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add python/j2ee/jspmap/jspmap.py python/j2ee/jspmap/tests/test_jspmap.py
git commit -m "feat(j2ee): update jspmap to read UnifiedBeans; rename --bean-registry to --beans"
```

---

## Task 8: Create `parse-jsf-navigation` CLI

**Files:**
- Create: `python/j2ee/jsf_navigation_parser.py`
- Create: `python/j2ee/tests/test_jsf_navigation_parser.py`

`parse-jsf-navigation` reads `faces-config.xml` and emits `NavigationRules` — a completely separate artifact from `UnifiedBeans`. No beans pipeline tool touches navigation.

- [ ] **Step 1: Write failing tests in `python/j2ee/tests/test_jsf_navigation_parser.py`**

```python
"""TDD tests for parse_jsf_navigation — emit NavigationRules from faces-config.xml."""

from pathlib import Path

import pytest

from j2ee.jsf_navigation_parser import parse_jsf_navigation

FIXTURES = Path(__file__).parent / "fixtures"


class TestParseJsfNavigation:
    def test_framework_field_is_jsf(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        assert out["framework"] == "jsf"

    def test_navigation_list_present(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        assert "navigation" in out
        assert isinstance(out["navigation"], list)

    def test_navigation_rule_produces_two_cases(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        assert len(out["navigation"]) == 2

    def test_from_view_correct(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        from_views = {n["from_view"] for n in out["navigation"]}
        assert "/pages/home/login.jsp" in from_views

    def test_from_action_populated_when_present(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        # at least one entry has a from_action in the fixture
        from_actions = {n.get("from_action") for n in out["navigation"]}
        assert "#{RememberMeLogin.checkLogin}" in from_actions

    def test_from_action_empty_string_when_absent(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        # fixture has one case without <from-action>; its from_action is ""
        actions = [n["from_action"] for n in out["navigation"]]
        assert "" in actions

    def test_outcome_correct(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        outcomes = {n["outcome"] for n in out["navigation"]}
        assert "success" in outcomes
        assert "failure" in outcomes

    def test_to_view_correct(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        success = next(n for n in out["navigation"] if n["outcome"] == "success")
        assert success["to_view"] == "/pages/home/index.jsp"

    def test_namespaced_xml_parses_same(self):
        basic = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        ns = parse_jsf_navigation(FIXTURES / "faces-config-namespaced.xml")
        assert basic["navigation"] == ns["navigation"]

    def test_output_is_json_serialisable(self):
        import json
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        assert json.loads(json.dumps(out)) == out

    def test_does_not_mutate_fixture_file(self):
        path = FIXTURES / "faces-config-basic.xml"
        content_before = path.read_text()
        parse_jsf_navigation(path)
        assert path.read_text() == content_before
```

The `faces-config-basic.xml` fixture must include a `<navigation-rule>` with two `<navigation-case>` entries — one with `<from-action>` and one without. Update the fixture if needed:

```xml
<navigation-rule>
  <from-view-id>/pages/home/login.jsp</from-view-id>
  <navigation-case>
    <from-action>#{RememberMeLogin.checkLogin}</from-action>
    <from-outcome>success</from-outcome>
    <to-view-id>/pages/home/index.jsp</to-view-id>
  </navigation-case>
  <navigation-case>
    <from-outcome>failure</from-outcome>
    <to-view-id>/pages/home/login.jsp</to-view-id>
  </navigation-case>
</navigation-rule>
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest j2ee/tests/test_jsf_navigation_parser.py -v
```

Expected: `ModuleNotFoundError: No module named 'j2ee.jsf_navigation_parser'`

- [ ] **Step 3: Implement `python/j2ee/jsf_navigation_parser.py`**

```python
"""parse-jsf-navigation CLI — emit NavigationRules from faces-config.xml."""

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path


def _local(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


def _child_text(elem: ET.Element, local_name: str) -> str:
    return next(
        (
            (child.text or "").strip()
            for child in elem
            if _local(child.tag) == local_name
        ),
        "",
    )


def parse_jsf_navigation(config_path: Path) -> dict:
    """Parse faces-config.xml and return NavigationRules dict."""
    root = ET.parse(config_path).getroot()
    navigation = [
        {
            "from_view": _child_text(rule, "from-view-id"),
            "from_action": _child_text(case, "from-action"),
            "outcome": _child_text(case, "from-outcome"),
            "to_view": _child_text(case, "to-view-id"),
        }
        for rule in root.iter()
        if _local(rule.tag) == "navigation-rule"
        for case in rule
        if _local(case.tag) == "navigation-case"
    ]
    return {"framework": "jsf", "navigation": navigation}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Parse faces-config.xml into NavigationRules JSON."
    )
    parser.add_argument(
        "--faces-config", type=Path, required=True, help="Path to faces-config.xml"
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    out = parse_jsf_navigation(args.faces_config)
    out_json = json.dumps(out, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote navigation rules to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest j2ee/tests/test_jsf_navigation_parser.py -v
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add python/j2ee/jsf_navigation_parser.py python/j2ee/tests/test_jsf_navigation_parser.py
git commit -m "feat(j2ee): add parse-jsf-navigation tool emitting NavigationRules"
```

---

## Task 9: Create `parse-web-xml` CLI (was Task 8)

**Files:**
- Create: `python/j2ee/web_xml_parser_cli.py`
- Create: `python/j2ee/tests/test_web_xml_parser_cli.py`

Wraps `jspmap/web_xml_parser.py:parse_web_xml`. The `--faces` flag prints the faces-config path; `--spring` prints spring config paths one per line.

- [ ] **Step 1: Write failing tests**

Create `python/j2ee/tests/test_web_xml_parser_cli.py`:

```python
"""Tests for parse-web-xml CLI — emit config file paths from web.xml."""

from pathlib import Path

import pytest

from j2ee.web_xml_parser_cli import emit_faces_config, emit_spring_configs

FIXTURES = Path(__file__).parent / "fixtures"


class TestEmitFacesConfig:
    def test_returns_faces_config_path_string(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        faces = tmp_path / "WEB-INF" / "faces-config.xml"
        faces.write_text("<faces-config/>")
        web_xml.write_text(
            '<?xml version="1.0"?><web-app>'
            "<context-param><param-name>javax.faces.CONFIG_FILES</param-name>"
            "<param-value>WEB-INF/faces-config.xml</param-value></context-param>"
            "</web-app>"
        )
        result = emit_faces_config(web_xml)
        assert "faces-config.xml" in result

    def test_returns_empty_string_when_absent(self, tmp_path):
        web_xml = tmp_path / "web.xml"
        web_xml.write_text('<?xml version="1.0"?><web-app></web-app>')
        result = emit_faces_config(web_xml)
        assert result == ""


class TestEmitSpringConfigs:
    def test_returns_spring_config_paths_one_per_line(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        cfg = tmp_path / "WEB-INF" / "applicationContext.xml"
        cfg.write_text("<beans/>")
        web_xml.write_text(
            '<?xml version="1.0"?><web-app>'
            "<context-param><param-name>contextConfigLocation</param-name>"
            "<param-value>WEB-INF/applicationContext.xml</param-value></context-param>"
            "</web-app>"
        )
        result = emit_spring_configs(web_xml)
        assert "applicationContext.xml" in result

    def test_returns_empty_string_when_absent(self, tmp_path):
        web_xml = tmp_path / "web.xml"
        web_xml.write_text('<?xml version="1.0"?><web-app></web-app>')
        result = emit_spring_configs(web_xml)
        assert result == ""

    def test_multiple_configs_one_per_line(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        for name in ("appCtx.xml", "security.xml"):
            (tmp_path / "WEB-INF" / name).write_text("<beans/>")
        web_xml.write_text(
            '<?xml version="1.0"?><web-app>'
            "<context-param><param-name>contextConfigLocation</param-name>"
            "<param-value>WEB-INF/appCtx.xml,WEB-INF/security.xml</param-value>"
            "</context-param></web-app>"
        )
        result = emit_spring_configs(web_xml)
        lines = [l for l in result.splitlines() if l.strip()]
        assert len(lines) == 2
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest j2ee/tests/test_web_xml_parser_cli.py -v
```

Expected: `ImportError: cannot import name 'emit_faces_config'`

- [ ] **Step 3: Create `python/j2ee/web_xml_parser_cli.py`**

```python
"""parse-web-xml CLI — emit config file paths from web.xml."""

import argparse
import sys
from pathlib import Path

from j2ee.jspmap.web_xml_parser import parse_web_xml


def emit_faces_config(web_xml_path: Path) -> str:
    """Return the faces-config path as a string, or '' if absent."""
    config = parse_web_xml(web_xml_path)
    return str(config.faces_config) if config.faces_config else ""


def emit_spring_configs(web_xml_path: Path) -> str:
    """Return spring config paths, one per line."""
    config = parse_web_xml(web_xml_path)
    return "\n".join(str(p) for p in config.spring_configs)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Emit config file paths discovered from web.xml."
    )
    parser.add_argument("--web-xml", type=Path, required=True, help="Path to web.xml")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--faces", action="store_true", help="Emit faces-config.xml path"
    )
    group.add_argument(
        "--spring", action="store_true", help="Emit Spring config paths (one per line)"
    )
    args = parser.parse_args()

    if args.faces:
        result = emit_faces_config(args.web_xml)
    else:
        result = emit_spring_configs(args.web_xml)

    if result:
        print(result)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run tests**

```bash
uv run pytest j2ee/tests/test_web_xml_parser_cli.py -v
```

Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add python/j2ee/web_xml_parser_cli.py python/j2ee/tests/test_web_xml_parser_cli.py
git commit -m "feat(j2ee): add parse-web-xml CLI for config path discovery"
```

---

## Task 10: Retire `merge-wiring` and `bean-registry`; update `pyproject.toml`

**Files:**
- Delete: `python/j2ee/merge_wiring.py`
- Delete: `python/j2ee/tests/test_merge_wiring.py`
- Delete: `python/j2ee/bean_registry.py`
- Modify: `python/pyproject.toml`

- [ ] **Step 1: Delete retired files**

```bash
rm python/j2ee/merge_wiring.py
rm python/j2ee/tests/test_merge_wiring.py
rm python/j2ee/bean_registry.py
```

- [ ] **Step 2: Update `python/pyproject.toml` scripts section**

Remove these entries:
```
bean-registry = "j2ee.bean_registry:main"
merge-wiring = "j2ee.merge_wiring:main"
```

Add these entries:
```
merge-beans = "j2ee.merge_beans:main"
parse-web-xml = "j2ee.web_xml_parser_cli:main"
parse-jsf-navigation = "j2ee.jsf_navigation_parser:main"
```

- [ ] **Step 3: Run full test suite**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest j2ee/ -v
```

Expected: all pass, no references to deleted modules.

- [ ] **Step 4: Commit**

```bash
git add python/pyproject.toml
git rm python/j2ee/merge_wiring.py python/j2ee/tests/test_merge_wiring.py python/j2ee/bean_registry.py
git commit -m "feat(j2ee): retire merge-wiring and bean-registry; add merge-beans and parse-web-xml to pyproject"
```

---

## Task 11: Update docs

**Files:**
- Modify: `docs/j2ee-pipeline.md`
- Modify: `README.md`

- [ ] **Step 1: Update `docs/j2ee-pipeline.md`**

Replace the Tool Summary table with the updated tool list (remove `bean-registry`, `merge-wiring`; add `merge-beans`, `parse-web-xml`). Update the composition example to use the new two-pass `merge-beans` pipeline with `scan-getbean` in between.

- [ ] **Step 2: Update `README.md` J2EE tools-at-a-glance table**

Replace the 9-row table with the updated tool list matching the new pipeline.

- [ ] **Step 3: Run full test suite one final time**

```bash
uv run pytest j2ee/ -v
```

Expected: all pass.

- [ ] **Step 4: Commit**

```bash
git add docs/j2ee-pipeline.md README.md
git commit -m "docs: update j2ee pipeline diagram and README for unified bean schema"
```
