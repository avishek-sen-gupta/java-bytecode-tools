# bean-registry Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Python CLI (`bean-registry`) that merges JSF and Spring XML bean definitions into a single JSON registry, auto-discovered from `web.xml`. Then update `jspmap` (Python) and `ElPrecompute` (Java) to consume that JSON instead of parsing XML themselves.

**Architecture:** `web_xml_parser.py` extracts config paths from `web.xml`. `bean_registry.py` orchestrates: parse web.xml → resolve beans via existing `JsfBeanResolver`/`SpringBeanResolver` → merge with JSF-first precedence → emit JSON. Consumers (`jspmap`, `ElPrecompute`) replace their config flags with `--bean-registry` and read the JSON.

**Tech Stack:** Python 3.13+ (xml.etree.ElementTree, argparse, json), Java 21+ (Jackson, picocli), pytest, JUnit 5

---

## File Structure

| File | Action | Responsibility |
|------|--------|----------------|
| `python/jspmap/web_xml_parser.py` | Create | Parse `web.xml` → extract JSF config path + Spring config paths |
| `python/jspmap/tests/test_web_xml_parser.py` | Create | Unit tests for web.xml parsing |
| `python/bean_registry.py` | Create | CLI + merge logic: web.xml → resolvers → JSON |
| `python/tests/test_bean_registry.py` | Create | Unit tests for bean-registry CLI and merge logic |
| `python/jspmap/jspmap.py` | Modify | Replace `--faces-config`/`--spring-configs` with `--bean-registry` |
| `python/jspmap/tests/test_jspmap.py` | Modify | Fixtures produce registry JSON instead of raw XML |
| `java/.../el/ElPrecompute.java` | Modify | Replace `--faces-config` with `--bean-registry`, read JSON |
| `java/.../el/FacesConfigParser.java` | Delete | Superseded by bean-registry |
| `python/pyproject.toml` | Modify | Add `bean-registry` script entry point |
| `CHEATSHEET.md` | Modify | Update pipeline examples |
| `README.md` | Modify | Add tool to list, update pipeline diagram |

---

### Task 1: `web_xml_parser.py` — parse web.xml

**Files:**
- Create: `python/jspmap/web_xml_parser.py`
- Test: `python/jspmap/tests/test_web_xml_parser.py`

- [ ] **Step 1: Write failing tests for JSF config extraction**

Create `python/jspmap/tests/test_web_xml_parser.py`:

```python
"""Tests for web_xml_parser — extract JSF and Spring config paths from web.xml."""

import textwrap

import pytest

from jspmap.web_xml_parser import parse_web_xml, WebXmlConfig


class TestJsfConfigExtraction:
    """Extract faces-config path from web.xml."""

    def test_explicit_javax_faces_config_files(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>javax.faces.CONFIG_FILES</param-name>
                <param-value>/WEB-INF/custom-faces.xml</param-value>
              </context-param>
            </web-app>
        """))
        faces = tmp_path / "WEB-INF" / "custom-faces.xml"
        faces.write_text("<faces-config/>")
        config = parse_web_xml(web_xml)
        assert config.faces_config == faces.resolve()

    def test_default_faces_config_when_no_param(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app/>
        """))
        faces = tmp_path / "WEB-INF" / "faces-config.xml"
        faces.write_text("<faces-config/>")
        config = parse_web_xml(web_xml)
        assert config.faces_config == faces.resolve()

    def test_no_faces_config_when_default_missing(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text('<web-app/>')
        config = parse_web_xml(web_xml)
        assert config.faces_config == ""

    def test_explicit_faces_config_missing_warns(self, tmp_path, capsys):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>javax.faces.CONFIG_FILES</param-name>
                <param-value>/WEB-INF/missing.xml</param-value>
              </context-param>
            </web-app>
        """))
        config = parse_web_xml(web_xml)
        assert config.faces_config == ""
        assert "not found" in capsys.readouterr().err
```

- [ ] **Step 2: Write failing tests for Spring config extraction**

Append to the same test file:

```python
class TestSpringConfigExtraction:
    """Extract Spring contextConfigLocation paths from web.xml."""

    def test_single_spring_config(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>/WEB-INF/applicationContext.xml</param-value>
              </context-param>
            </web-app>
        """))
        ctx = tmp_path / "WEB-INF" / "applicationContext.xml"
        ctx.write_text("<beans/>")
        config = parse_web_xml(web_xml)
        assert config.spring_configs == [ctx.resolve()]

    def test_comma_separated_spring_configs(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>
                  /WEB-INF/ctx-a.xml,
                  /WEB-INF/ctx-b.xml
                </param-value>
              </context-param>
            </web-app>
        """))
        (tmp_path / "WEB-INF" / "ctx-a.xml").write_text("<beans/>")
        (tmp_path / "WEB-INF" / "ctx-b.xml").write_text("<beans/>")
        config = parse_web_xml(web_xml)
        assert len(config.spring_configs) == 2

    def test_newline_separated_spring_configs(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>
                  /WEB-INF/ctx-a.xml
                  /WEB-INF/ctx-b.xml
                </param-value>
              </context-param>
            </web-app>
        """))
        (tmp_path / "WEB-INF" / "ctx-a.xml").write_text("<beans/>")
        (tmp_path / "WEB-INF" / "ctx-b.xml").write_text("<beans/>")
        config = parse_web_xml(web_xml)
        assert len(config.spring_configs) == 2

    def test_no_spring_configs(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text('<web-app/>')
        config = parse_web_xml(web_xml)
        assert config.spring_configs == []

    def test_missing_spring_config_warns_and_skips(self, tmp_path, capsys):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>/WEB-INF/missing.xml</param-value>
              </context-param>
            </web-app>
        """))
        config = parse_web_xml(web_xml)
        assert config.spring_configs == []
        assert "not found" in capsys.readouterr().err


class TestBothConfigs:
    """web.xml with both JSF and Spring configs."""

    def test_both_jsf_and_spring(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>javax.faces.CONFIG_FILES</param-name>
                <param-value>/WEB-INF/faces-config.xml</param-value>
              </context-param>
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>/WEB-INF/applicationContext.xml</param-value>
              </context-param>
            </web-app>
        """))
        (tmp_path / "WEB-INF" / "faces-config.xml").write_text("<faces-config/>")
        (tmp_path / "WEB-INF" / "applicationContext.xml").write_text("<beans/>")
        config = parse_web_xml(web_xml)
        assert config.faces_config != ""
        assert len(config.spring_configs) == 1


class TestNamespaceHandling:
    """web.xml with XML namespaces."""

    def test_javaee_namespace(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app xmlns="http://java.sun.com/xml/ns/javaee">
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>/WEB-INF/ctx.xml</param-value>
              </context-param>
            </web-app>
        """))
        (tmp_path / "WEB-INF" / "ctx.xml").write_text("<beans/>")
        config = parse_web_xml(web_xml)
        assert len(config.spring_configs) == 1
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `cd /home/dev/code/java-bytecode-tools/python && uv run pytest jspmap/tests/test_web_xml_parser.py -v`
Expected: FAIL — `ImportError: cannot import name 'parse_web_xml' from 'jspmap.web_xml_parser'`

- [ ] **Step 4: Implement `web_xml_parser.py`**

Create `python/jspmap/web_xml_parser.py`:

```python
"""web_xml_parser — extract JSF and Spring config paths from web.xml."""

import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WebXmlConfig:
    """Config paths extracted from web.xml."""

    faces_config: Path | str  # resolved Path or "" if absent
    spring_configs: list[Path]


def _local(tag: str) -> str:
    """Strip XML namespace from a tag name."""
    return tag.split("}")[-1] if "}" in tag else tag


def _context_param(root: ET.Element, param_name: str) -> str:
    """Extract a <context-param> value by param-name, namespace-aware."""
    return next(
        (
            (
                next(
                    (c.text or "" for c in cp if _local(c.tag) == "param-value"),
                    "",
                )
            ).strip()
            for cp in root
            if _local(cp.tag) == "context-param"
            and next(
                (c.text or "" for c in cp if _local(c.tag) == "param-name"), ""
            ).strip()
            == param_name
        ),
        "",
    )


def _split_paths(raw: str) -> list[str]:
    """Split a comma-or-newline-separated path list, stripping whitespace."""
    return [p.strip() for p in re.split(r"[,\n]+", raw) if p.strip()]


def _resolve_faces_config(root: ET.Element, web_xml_dir: Path) -> Path | str:
    raw = _context_param(root, "javax.faces.CONFIG_FILES")
    if raw:
        resolved = (web_xml_dir / raw.lstrip("/")).resolve()
        if resolved.exists():
            return resolved
        print(f"Warning: faces-config '{raw}' not found at {resolved}", file=sys.stderr)
        return ""
    default = (web_xml_dir / "faces-config.xml").resolve()
    return default if default.exists() else ""


def _resolve_spring_configs(root: ET.Element, web_xml_dir: Path) -> list[Path]:
    raw = _context_param(root, "contextConfigLocation")
    if not raw:
        return []
    resolved = []
    for p in _split_paths(raw):
        candidate = (web_xml_dir / p.lstrip("/")).resolve()
        if candidate.exists():
            resolved.append(candidate)
        else:
            print(
                f"Warning: Spring config '{p}' not found at {candidate}",
                file=sys.stderr,
            )
    return resolved


def parse_web_xml(web_xml_path: Path) -> WebXmlConfig:
    """Parse web.xml and return discovered config paths.

    Paths are resolved relative to the web.xml parent directory.
    Missing files produce stderr warnings and are excluded from the result.
    """
    root = ET.parse(web_xml_path).getroot()
    web_xml_dir = web_xml_path.parent
    return WebXmlConfig(
        faces_config=_resolve_faces_config(root, web_xml_dir),
        spring_configs=_resolve_spring_configs(root, web_xml_dir),
    )
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd /home/dev/code/java-bytecode-tools/python && uv run pytest jspmap/tests/test_web_xml_parser.py -v`
Expected: all PASS

- [ ] **Step 6: Commit**

```bash
git add python/jspmap/web_xml_parser.py python/jspmap/tests/test_web_xml_parser.py
git commit -m "feat: add web_xml_parser — extract JSF and Spring config paths from web.xml"
```

---

### Task 2: `bean_registry.py` — CLI + merge logic

**Files:**
- Create: `python/bean_registry.py`
- Test: `python/tests/test_bean_registry.py`

- [ ] **Step 1: Write failing tests for `merge_beans`**

Create `python/tests/test_bean_registry.py`:

```python
"""Tests for bean_registry — merge JSF + Spring beans into JSON."""

import json
import textwrap

import pytest

from bean_registry import merge_beans, build_output, main as br_main
from jspmap.protocols import BeanInfo


class TestMergeBeans:
    """merge_beans applies JSF-first precedence."""

    def test_jsf_only(self):
        jsf = {"foo": BeanInfo(name="foo", fqcn="com.Foo", scope="session")}
        result = merge_beans(jsf, {})
        assert result["foo"].fqcn == "com.Foo"
        assert result["foo"].scope == "session"

    def test_spring_only(self):
        spring = {"bar": BeanInfo(name="bar", fqcn="com.Bar", scope="singleton")}
        result = merge_beans({}, spring)
        assert result["bar"].fqcn == "com.Bar"

    def test_jsf_wins_on_collision(self):
        jsf = {"dup": BeanInfo(name="dup", fqcn="com.JsfDup", scope="session")}
        spring = {"dup": BeanInfo(name="dup", fqcn="com.SpringDup", scope="singleton")}
        result = merge_beans(jsf, spring)
        assert result["dup"].fqcn == "com.JsfDup"
        assert result["dup"].scope == "session"

    def test_non_colliding_beans_merged(self):
        jsf = {"a": BeanInfo(name="a", fqcn="com.A", scope="request")}
        spring = {"b": BeanInfo(name="b", fqcn="com.B", scope="singleton")}
        result = merge_beans(jsf, spring)
        assert set(result.keys()) == {"a", "b"}

    def test_empty_inputs(self):
        result = merge_beans({}, {})
        assert result == {}

    def test_does_not_mutate_input(self):
        jsf = {"a": BeanInfo(name="a", fqcn="com.A", scope="request")}
        spring = {"b": BeanInfo(name="b", fqcn="com.B", scope="singleton")}
        jsf_copy = dict(jsf)
        spring_copy = dict(spring)
        merge_beans(jsf, spring)
        assert jsf == jsf_copy
        assert spring == spring_copy
```

- [ ] **Step 2: Write failing tests for `build_output`**

Append to same file:

```python
class TestBuildOutput:
    """build_output produces the JSON schema defined in the spec."""

    def test_output_has_beans_and_metadata(self):
        beans = {"foo": BeanInfo(name="foo", fqcn="com.Foo", scope="session")}
        out = build_output(
            beans=beans,
            jsf_beans=beans,
            spring_beans={},
            collisions=[],
            web_xml_path="WEB-INF/web.xml",
            faces_config_path="WEB-INF/faces-config.xml",
            spring_config_paths=[],
        )
        assert "beans" in out
        assert "metadata" in out

    def test_bean_entry_has_fqcn_scope_source(self):
        jsf = {"foo": BeanInfo(name="foo", fqcn="com.Foo", scope="session")}
        out = build_output(
            beans=jsf,
            jsf_beans=jsf,
            spring_beans={},
            collisions=[],
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=[],
        )
        entry = out["beans"]["foo"]
        assert entry["fqcn"] == "com.Foo"
        assert entry["scope"] == "session"
        assert entry["source"] == "jsf"

    def test_spring_source_tag(self):
        spring = {"bar": BeanInfo(name="bar", fqcn="com.Bar", scope="singleton")}
        out = build_output(
            beans=spring,
            jsf_beans={},
            spring_beans=spring,
            collisions=[],
            web_xml_path="w.xml",
            faces_config_path="",
            spring_config_paths=["ctx.xml"],
        )
        assert out["beans"]["bar"]["source"] == "spring"

    def test_collision_recorded_in_metadata(self):
        jsf = {"dup": BeanInfo(name="dup", fqcn="com.JsfDup", scope="session")}
        spring = {"dup": BeanInfo(name="dup", fqcn="com.SpringDup", scope="singleton")}
        merged = {**spring, **jsf}
        out = build_output(
            beans=merged,
            jsf_beans=jsf,
            spring_beans=spring,
            collisions=["dup"],
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=["ctx.xml"],
        )
        assert out["metadata"]["collision_count"] == 1
        assert "dup" in out["metadata"]["collisions"]

    def test_metadata_counts(self):
        jsf = {"a": BeanInfo(name="a", fqcn="com.A", scope="session")}
        spring = {"b": BeanInfo(name="b", fqcn="com.B", scope="singleton")}
        out = build_output(
            beans={**spring, **jsf},
            jsf_beans=jsf,
            spring_beans=spring,
            collisions=[],
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=["ctx.xml"],
        )
        assert out["metadata"]["jsf_count"] == 1
        assert out["metadata"]["spring_count"] == 1

    def test_output_is_json_serialisable(self):
        beans = {"x": BeanInfo(name="x", fqcn="com.X", scope="request")}
        out = build_output(
            beans=beans,
            jsf_beans=beans,
            spring_beans={},
            collisions=[],
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=[],
        )
        serialised = json.dumps(out)
        assert json.loads(serialised) == out
```

- [ ] **Step 3: Write failing tests for CLI integration**

Append to same file:

```python
class TestCli:
    """bean-registry CLI reads web.xml, resolves beans, emits JSON to stdout."""

    @pytest.fixture()
    def web_xml_workspace(self, tmp_path):
        """Minimal web.xml with one JSF and one Spring bean."""
        webinf = tmp_path / "WEB-INF"
        webinf.mkdir()
        (webinf / "web.xml").write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>javax.faces.CONFIG_FILES</param-name>
                <param-value>/WEB-INF/faces-config.xml</param-value>
              </context-param>
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>/WEB-INF/applicationContext.xml</param-value>
              </context-param>
            </web-app>
        """))
        (webinf / "faces-config.xml").write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <faces-config>
              <managed-bean>
                <managed-bean-name>fooAction</managed-bean-name>
                <managed-bean-class>com.example.FooAction</managed-bean-class>
                <managed-bean-scope>session</managed-bean-scope>
              </managed-bean>
            </faces-config>
        """))
        (webinf / "applicationContext.xml").write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <bean id="barService" class="com.example.BarService" scope="singleton"/>
            </beans>
        """))
        return tmp_path

    def test_stdout_json(self, web_xml_workspace, capsys, monkeypatch):
        web_xml = web_xml_workspace / "WEB-INF" / "web.xml"
        monkeypatch.setattr(
            "sys.argv", ["bean-registry", "--web-xml", str(web_xml)]
        )
        br_main()
        out = json.loads(capsys.readouterr().out)
        assert "fooAction" in out["beans"]
        assert "barService" in out["beans"]
        assert out["beans"]["fooAction"]["source"] == "jsf"
        assert out["beans"]["barService"]["source"] == "spring"

    def test_output_file(self, web_xml_workspace, tmp_path, monkeypatch):
        web_xml = web_xml_workspace / "WEB-INF" / "web.xml"
        out_file = tmp_path / "out.json"
        monkeypatch.setattr(
            "sys.argv",
            ["bean-registry", "--web-xml", str(web_xml), "--output", str(out_file)],
        )
        br_main()
        out = json.loads(out_file.read_text())
        assert out["metadata"]["tool"] == "bean-registry"

    def test_collision_jsf_wins(self, tmp_path, capsys, monkeypatch):
        webinf = tmp_path / "WEB-INF"
        webinf.mkdir()
        (webinf / "web.xml").write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>javax.faces.CONFIG_FILES</param-name>
                <param-value>/WEB-INF/faces-config.xml</param-value>
              </context-param>
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>/WEB-INF/ctx.xml</param-value>
              </context-param>
            </web-app>
        """))
        (webinf / "faces-config.xml").write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <faces-config>
              <managed-bean>
                <managed-bean-name>dup</managed-bean-name>
                <managed-bean-class>com.jsf.Dup</managed-bean-class>
                <managed-bean-scope>session</managed-bean-scope>
              </managed-bean>
            </faces-config>
        """))
        (webinf / "ctx.xml").write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <bean id="dup" class="com.spring.Dup" scope="singleton"/>
            </beans>
        """))
        monkeypatch.setattr(
            "sys.argv",
            ["bean-registry", "--web-xml", str(webinf / "web.xml")],
        )
        br_main()
        out = json.loads(capsys.readouterr().out)
        assert out["beans"]["dup"]["fqcn"] == "com.jsf.Dup"
        assert out["beans"]["dup"]["source"] == "jsf"
        assert out["metadata"]["collision_count"] == 1

    def test_no_configs_found_exits_nonzero(self, tmp_path, monkeypatch):
        webinf = tmp_path / "WEB-INF"
        webinf.mkdir()
        (webinf / "web.xml").write_text('<web-app/>')
        monkeypatch.setattr(
            "sys.argv",
            ["bean-registry", "--web-xml", str(webinf / "web.xml")],
        )
        with pytest.raises(SystemExit) as exc_info:
            br_main()
        assert exc_info.value.code != 0
```

- [ ] **Step 4: Run tests to verify they fail**

Run: `cd /home/dev/code/java-bytecode-tools/python && uv run pytest tests/test_bean_registry.py -v`
Expected: FAIL — `ImportError: cannot import name 'merge_beans' from 'bean_registry'`

- [ ] **Step 5: Implement `bean_registry.py`**

Create `python/bean_registry.py`:

```python
"""bean-registry CLI — merge JSF + Spring beans from web.xml into a single JSON registry."""

import argparse
import json
import sys
from pathlib import Path

from jspmap.jsf_bean_map import JsfBeanResolver
from jspmap.protocols import BeanInfo
from jspmap.spring_bean_map import SpringBeanResolver
from jspmap.web_xml_parser import parse_web_xml


def merge_beans(
    jsf_beans: dict[str, BeanInfo],
    spring_beans: dict[str, BeanInfo],
) -> dict[str, BeanInfo]:
    """Merge bean maps. JSF wins on collision (DelegatingVariableResolver order)."""
    return {**spring_beans, **jsf_beans}


def build_output(
    beans: dict[str, BeanInfo],
    jsf_beans: dict[str, BeanInfo],
    spring_beans: dict[str, BeanInfo],
    collisions: list[str],
    web_xml_path: str,
    faces_config_path: str,
    spring_config_paths: list[str],
) -> dict:
    """Build the output JSON conforming to the spec schema."""
    return {
        "beans": {
            name: {
                "fqcn": info.fqcn,
                "scope": info.scope,
                "source": "jsf" if name in jsf_beans else "spring",
            }
            for name, info in beans.items()
        },
        "metadata": {
            "tool": "bean-registry",
            "web_xml": web_xml_path,
            **({
                "faces_config": faces_config_path,
            } if faces_config_path else {}),
            **({
                "spring_configs": spring_config_paths,
            } if spring_config_paths else {}),
            "jsf_count": len(jsf_beans),
            "spring_count": len(spring_beans),
            "collision_count": len(collisions),
            "collisions": collisions,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge JSF + Spring beans from web.xml into a JSON registry."
    )
    parser.add_argument(
        "--web-xml", required=True, type=Path, help="Path to web.xml"
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    config = parse_web_xml(args.web_xml)

    if config.faces_config == "" and not config.spring_configs:
        print(
            "Error: no JSF or Spring configs found in web.xml",
            file=sys.stderr,
        )
        sys.exit(1)

    jsf_beans: dict[str, BeanInfo] = (
        JsfBeanResolver().resolve(config.faces_config)
        if config.faces_config
        else {}
    )
    spring_beans: dict[str, BeanInfo] = {}
    for sc in config.spring_configs:
        spring_beans.update(SpringBeanResolver().resolve(sc))

    collisions = sorted(set(jsf_beans) & set(spring_beans))
    beans = merge_beans(jsf_beans, spring_beans)

    out = build_output(
        beans=beans,
        jsf_beans=jsf_beans,
        spring_beans=spring_beans,
        collisions=collisions,
        web_xml_path=str(args.web_xml),
        faces_config_path=str(config.faces_config) if config.faces_config else "",
        spring_config_paths=[str(p) for p in config.spring_configs],
    )

    out_json = json.dumps(out, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote bean registry to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd /home/dev/code/java-bytecode-tools/python && uv run pytest tests/test_bean_registry.py -v`
Expected: all PASS

- [ ] **Step 7: Commit**

```bash
git add python/bean_registry.py python/tests/test_bean_registry.py
git commit -m "feat: add bean-registry CLI — merge JSF + Spring beans from web.xml into JSON"
```

---

### Task 3: Update `jspmap` — replace config flags with `--bean-registry`

**Files:**
- Modify: `python/jspmap/jspmap.py`
- Modify: `python/jspmap/tests/test_jspmap.py`

- [ ] **Step 1: Update test fixtures to produce registry JSON**

Replace the current `FACES_CONFIG` XML fixture and `workspace` fixture in `python/jspmap/tests/test_jspmap.py`. The file header and constants change to:

```python
"""Integration tests for jspmap CLI — flat {nodes, calls, metadata} schema."""

import json
import textwrap

import pytest

from jspmap.jspmap import run

# Bean registry JSON — the format produced by bean-registry CLI
BEAN_REGISTRY = {
    "beans": {
        "orderAction": {
            "fqcn": "com.example.web.OrderAction",
            "scope": "session",
            "source": "jsf",
        }
    },
    "metadata": {
        "tool": "bean-registry",
        "web_xml": "WEB-INF/web.xml",
        "jsf_count": 1,
        "spring_count": 0,
        "collision_count": 0,
        "collisions": [],
    },
}

# Raw callees dict — jspmap reads cg_data.get("callees", cg_data) so this works
CALL_GRAPH = {
    "<com.example.web.OrderAction: void submit()>": [
        "<com.example.svc.OrderService: void place()>"
    ],
    "<com.example.svc.OrderService: void place()>": [
        "<com.example.dao.JdbcDao: void save()>"
    ],
    "<com.example.dao.JdbcDao: void save()>": [],
}

JSP_KEY = "jsp:/order.jsp"
EL_KEY = "el:/order.jsp##{orderAction.submit}"
ENTRY_SIG = "<com.example.web.OrderAction: void submit()>"
SVC_SIG = "<com.example.svc.OrderService: void place()>"
DAO_SIG = "<com.example.dao.JdbcDao: void save()>"


@pytest.fixture()
def workspace(tmp_path):
    jsp_dir = tmp_path / "jsps"
    jsp_dir.mkdir()
    (jsp_dir / "order.jsp").write_text(
        '<h:commandButton action="#{orderAction.submit}" />'
    )
    registry = tmp_path / "beans.json"
    registry.write_text(json.dumps(BEAN_REGISTRY))
    cg = tmp_path / "callgraph.json"
    cg.write_text(json.dumps(CALL_GRAPH))
    return {"jsp_dir": jsp_dir, "registry": registry, "cg": cg, "tmp": tmp_path}


@pytest.fixture()
def result(workspace):
    return run(
        jsps=workspace["jsp_dir"],
        bean_registry=workspace["registry"],
        call_graph_path=workspace["cg"],
    )
```

- [ ] **Step 2: Update existing test classes**

The test classes remain the same but `TestFlatSchemaStructure.test_metadata_has_required_keys` changes:

```python
class TestFlatSchemaStructure:
    def test_output_has_nodes_calls_metadata(self, result):
        assert "nodes" in result
        assert "calls" in result
        assert "metadata" in result

    def test_no_legacy_meta_or_actions_keys(self, result):
        assert "meta" not in result
        assert "actions" not in result

    def test_metadata_tool_is_jspmap(self, result):
        assert result["metadata"]["tool"] == "jspmap"

    def test_metadata_has_required_keys(self, workspace, result):
        meta = result["metadata"]
        assert "jsps_root" in meta
        assert "bean_registry" in meta
        assert "call_graph" in meta

    def test_output_is_json_serialisable(self, result):
        serialised = json.dumps(result)
        assert json.loads(serialised) == result
```

- [ ] **Step 3: Replace `TestSpringResolver` and `TestCompositeResolver`**

Remove `TestSpringResolver`, `TestCompositeResolver`, and their XML fixtures (`SPRING_CONFIG`, `SPRING_CONFIG_EXTRA`). Replace with:

```python
class TestBeanRegistryWithStdin:
    """--bean-registry - reads from stdin."""

    def test_stdin_mode(self, workspace):
        """Verify run() accepts bean_registry as a path (stdin tested via CLI)."""
        result = run(
            jsps=workspace["jsp_dir"],
            bean_registry=workspace["registry"],
            call_graph_path=workspace["cg"],
        )
        assert ENTRY_SIG in result["nodes"]


class TestUnresolvedBean:
    def test_unresolved_bean_produces_only_jsp_node(self, workspace, tmp_path):
        jsp_dir = tmp_path / "j2"
        jsp_dir.mkdir()
        (jsp_dir / "page.jsp").write_text(
            '<h:commandButton action="#{unknownBean.go}" />'
        )
        result = run(
            jsps=jsp_dir,
            bean_registry=workspace["registry"],
            call_graph_path=workspace["cg"],
        )
        assert "jsp:/page.jsp" in result["nodes"]
        assert not any(k.startswith("el:") for k in result["nodes"])
        assert not any(k.startswith("<") for k in result["nodes"])


class TestPatternFiltering:
    def test_pattern_filters_out_of_scope_nodes(self, workspace):
        result = run(
            jsps=workspace["jsp_dir"],
            bean_registry=workspace["registry"],
            call_graph_path=workspace["cg"],
            pattern=r"com\.example\.web",
        )
        assert ENTRY_SIG in result["nodes"]
        assert SVC_SIG not in result["nodes"]
        assert DAO_SIG not in result["nodes"]


class TestNoRegistry:
    def test_no_bean_registry_raises(self, workspace):
        with pytest.raises((ValueError, TypeError)):
            run(
                jsps=workspace["jsp_dir"],
                call_graph_path=workspace["cg"],
            )
```

- [ ] **Step 4: Run tests to verify they fail (new signature not yet implemented)**

Run: `cd /home/dev/code/java-bytecode-tools/python && uv run pytest jspmap/tests/test_jspmap.py -v`
Expected: FAIL — `run() got an unexpected keyword argument 'bean_registry'`

- [ ] **Step 5: Modify `jspmap.py` — replace config flags with `--bean-registry`**

Changes to `python/jspmap/jspmap.py`:

1. Remove imports of `JsfBeanResolver` and `SpringBeanResolver`
2. Remove `_resolve_beans()` function
3. Add `_load_bean_registry()` function
4. Change `run()` signature: replace `faces_config`/`spring_configs` with `bean_registry: Path`
5. Update CLI argument parsing

The modified function and signature:

```python
# Remove these imports:
# from jspmap.jsf_bean_map import JsfBeanResolver
# from jspmap.spring_bean_map import SpringBeanResolver

# Add:
def _load_bean_registry(registry_path: Path) -> dict[str, BeanInfo]:
    """Load bean registry JSON (from bean-registry CLI or stdin)."""
    if str(registry_path) == "-":
        data = json.load(sys.stdin)
    else:
        data = json.loads(registry_path.read_text())
    return {
        name: BeanInfo(name=name, fqcn=entry["fqcn"], scope=entry["scope"])
        for name, entry in data["beans"].items()
    }


# Remove _resolve_beans() entirely

# Change run() signature:
def run(
    jsps: Path,
    call_graph_path: Path,
    bean_registry: Path | None = None,
    dao_pattern: str = ".",
    pattern: str = ".",
    extensions: list[str] = _DEFAULT_EXTENSIONS,
    jsp_filter: str = "",
    recurse: bool = False,
) -> dict:
    """Core pipeline. Returns flat {nodes, calls, metadata} graph."""
    if bean_registry is None:
        raise ValueError("--bean-registry is required")
    # ... (unchanged middle section)
    # Replace:
    #   bean_map = _resolve_beans(faces_config, spring_cfgs)
    # With:
    bean_map = _load_bean_registry(bean_registry)
    # ... (unchanged rest)
    # Update metadata — remove faces_config/spring_configs, add bean_registry:
    metadata: dict = {
        "tool": "jspmap",
        "jsps_root": str(jsps),
        "bean_registry": str(bean_registry),
        "call_graph": str(call_graph_path),
        "dao_pattern": dao_pattern,
    }
```

CLI argument parsing in `main()`:

```python
# Remove --faces-config and --spring-configs arguments
# Add:
parser.add_argument(
    "--bean-registry",
    required=True,
    type=Path,
    dest="bean_registry",
    help="Bean registry JSON from bean-registry CLI (or - for stdin)",
)

# Update run() call:
result = run(
    jsps=args.jsps,
    call_graph_path=args.call_graph,
    bean_registry=args.bean_registry,
    dao_pattern=args.dao_pattern,
    pattern=args.pattern,
    extensions=exts,
    jsp_filter=args.jsp_filter,
    recurse=args.recurse,
)
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd /home/dev/code/java-bytecode-tools/python && uv run pytest jspmap/tests/test_jspmap.py -v`
Expected: all PASS

- [ ] **Step 7: Run full Python test suite**

Run: `cd /home/dev/code/java-bytecode-tools/python && uv run pytest -v`
Expected: all PASS

- [ ] **Step 8: Commit**

```bash
git add python/jspmap/jspmap.py python/jspmap/tests/test_jspmap.py
git commit -m "refactor: replace --faces-config/--spring-configs with --bean-registry in jspmap"
```

---

### Task 4: Update `ElPrecompute.java` — replace `--faces-config` with `--bean-registry`

**Files:**
- Modify: `java/src/main/java/tools/bytecode/el/ElPrecompute.java`

- [ ] **Step 1: Modify `ElPrecompute.java`**

Replace the `--faces-config` option and `FacesConfigParser` usage with `--bean-registry` and Jackson JSON reading:

```java
// Replace:
//     @Option(names = "--faces-config", required = true,
//             description = "Path to faces-config.xml")
//     Path facesConfig;
// With:
    @Option(names = "--bean-registry", required = true,
            description = "Path to bean-registry JSON (or - for stdin)")
    String beanRegistry;

// In run(), replace step 1:
//     Map<String, String> beanFqcns = FacesConfigParser.parse(facesConfig);
//     System.err.printf("Loaded %d managed beans from %s%n", beanFqcns.size(), facesConfig);
// With:
    // 1. Load bean registry JSON → name → FQCN
    @SuppressWarnings("unchecked")
    Map<String, Object> registryData;
    if ("-".equals(beanRegistry)) {
        registryData = mapper.readValue(System.in, Map.class);
    } else {
        registryData = mapper.readValue(Files.readString(Path.of(beanRegistry)), Map.class);
    }
    @SuppressWarnings("unchecked")
    Map<String, Map<String, String>> beans =
            (Map<String, Map<String, String>>) registryData.get("beans");
    Map<String, String> beanFqcns = new LinkedHashMap<>();
    for (var entry : beans.entrySet()) {
        beanFqcns.put(entry.getKey(), entry.getValue().get("fqcn"));
    }
    System.err.printf("Loaded %d beans from registry%n", beanFqcns.size());
```

Also update the metadata output (step 5) — replace `"faces_config"` with `"bean_registry"`:

```java
    out.put("metadata", Map.of(
            "bean_registry", beanRegistry,
            "jsps_root", jspsRoot.toString(),
            "total_expressions", expressions.size(),
            "resolved_count", resolvedCount,
            "unresolved_count", expressions.size() - resolvedCount,
            "bean_count", beanFqcns.size(),
            "bean_load_failures", loadFailures
    ));
```

Update the Javadoc at the top:

```java
/**
 * Pre-computes a JSON map resolving JSF EL expressions to their target class and method.
 *
 * <p>Scans JSP files for EL expressions, reads a bean registry JSON for the bean→class mapping,
 * and uses reflection against loaded application classes to walk property chains.
 *
 * <p>Run with application JARs on the classpath:
 * <pre>
 * bean-registry --web-xml WEB-INF/web.xml \
 *   | java -cp tool.jar:app-jars/* tools.bytecode.el.ElPrecompute \
 *       --bean-registry - --jsps /path/to/jsps
 * </pre>
 */
```

Remove the `FacesConfigParser` import — it's no longer needed.

- [ ] **Step 2: Verify compilation**

Run: `cd /home/dev/code/java-bytecode-tools/java && mvn compile -q`
Expected: BUILD SUCCESS

- [ ] **Step 3: Commit**

```bash
git add java/src/main/java/tools/bytecode/el/ElPrecompute.java
git commit -m "refactor: replace --faces-config with --bean-registry in ElPrecompute"
```

---

### Task 5: Delete `FacesConfigParser.java`

**Files:**
- Delete: `java/src/main/java/tools/bytecode/el/FacesConfigParser.java`

- [ ] **Step 1: Delete the file**

```bash
git rm java/src/main/java/tools/bytecode/el/FacesConfigParser.java
```

- [ ] **Step 2: Verify compilation still succeeds**

Run: `cd /home/dev/code/java-bytecode-tools/java && mvn compile -q`
Expected: BUILD SUCCESS

- [ ] **Step 3: Commit**

```bash
git commit -m "chore: delete FacesConfigParser — superseded by bean-registry"
```

---

### Task 6: Add `bean-registry` entry point to `pyproject.toml`

**Files:**
- Modify: `python/pyproject.toml`

- [ ] **Step 1: Add entry point**

Add to the `[project.scripts]` section:

```toml
bean-registry = "bean_registry:main"
```

- [ ] **Step 2: Verify entry point works**

Run: `cd /home/dev/code/java-bytecode-tools/python && uv run bean-registry --help`
Expected: Help text with `--web-xml` and `--output` options

- [ ] **Step 3: Commit**

```bash
git add python/pyproject.toml
git commit -m "chore: add bean-registry script entry point to pyproject.toml"
```

---

### Task 7: Update `CHEATSHEET.md`

**Files:**
- Modify: `CHEATSHEET.md`

- [ ] **Step 1: Replace jspmap section (lines 599–686)**

Replace the `### jspmap` section with pipeline-style examples using `bean-registry`:

````markdown
### `bean-registry` — unified bean registry from web.xml

```bash
# Produce registry JSON on stdout
$UV bean-registry --web-xml path/to/WEB-INF/web.xml

# Save to file
$UV bean-registry --web-xml path/to/WEB-INF/web.xml --output beans.json
```

### `jspmap` — JSP EL to Java call graph mapping

Basic (piped from bean-registry):

```bash
$UV bean-registry --web-xml path/to/WEB-INF/web.xml \
  | $UV jspmap \
      --jsps path/to/jsps \
      --bean-registry - \
      --call-graph callgraph.json \
      --dao-pattern 'Repository$' \
      --output jspmap.json
```

From a saved registry file:

```bash
$UV jspmap \
  --jsps path/to/jsps \
  --bean-registry beans.json \
  --call-graph callgraph.json \
  --dao-pattern 'Repository$' \
  --output jspmap.json
```

Restrict the Java side of the graph:

```bash
$UV bean-registry --web-xml path/to/WEB-INF/web.xml \
  | $UV jspmap \
      --jsps path/to/jsps \
      --bean-registry - \
      --call-graph callgraph.json \
      --dao-pattern 'Repository$' \
      --pattern '^com\.example\.' \
      --output jspmap.json
```

Analyze one JSP only:

```bash
$UV bean-registry --web-xml path/to/WEB-INF/web.xml \
  | $UV jspmap \
      --jsps path/to/jsps \
      --bean-registry - \
      --call-graph callgraph.json \
      --dao-pattern 'Repository$' \
      --jsp admin/orders.jsp \
      --output admin-orders.json
```

Analyze one JSP plus its transitive includes:

```bash
$UV bean-registry --web-xml path/to/WEB-INF/web.xml \
  | $UV jspmap \
      --jsps path/to/jsps \
      --bean-registry - \
      --call-graph callgraph.json \
      --dao-pattern 'Repository$' \
      --jsp admin/orders.jsp \
      --recurse \
      --output admin-orders-recursive.json
```

Allow `.jspx` too:

```bash
$UV bean-registry --web-xml path/to/WEB-INF/web.xml \
  | $UV jspmap \
      --jsps path/to/jsps \
      --bean-registry - \
      --call-graph callgraph.json \
      --dao-pattern 'Repository$' \
      --extensions jsp,jspf,xhtml,jspx \
      --output jspmap.json
```

Render the result:

```bash
$UV calltree-to-dot --input jspmap.json --svg --output jspmap.svg
```
````

- [ ] **Step 2: Update E2E recipes if they reference `--faces-config` or `--spring-configs`**

Search the rest of `CHEATSHEET.md` for any `--faces-config` or `--spring-configs` references outside the jspmap section and update them to use the new pipeline.

- [ ] **Step 3: Commit**

```bash
git add CHEATSHEET.md
git commit -m "docs: update CHEATSHEET with bean-registry pipeline examples"
```

---

### Task 8: Update `README.md`

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Add `bean-registry` to the tools list**

Add an entry for `bean-registry` near the `jspmap` entry in the tools table/list:

```markdown
| `bean-registry` | Merge JSF + Spring bean definitions from `web.xml` into a single JSON registry |
```

- [ ] **Step 2: Update any pipeline examples**

Replace any `--faces-config`/`--spring-configs` references with the new `bean-registry | jspmap --bean-registry -` pipeline.

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: add bean-registry to README, update pipeline examples"
```

---

### Task 9: Full verification

- [ ] **Step 1: Run Python test suite**

Run: `cd /home/dev/code/java-bytecode-tools/python && uv run pytest -v`
Expected: all PASS

- [ ] **Step 2: Run Java build**

Run: `cd /home/dev/code/java-bytecode-tools/java && mvn compile -q`
Expected: BUILD SUCCESS

- [ ] **Step 3: Run E2E tests**

Run: `bash /home/dev/code/java-bytecode-tools/test-fixtures/run-e2e.sh`
Expected: all PASS

- [ ] **Step 4: Verify no stale references**

```bash
grep -rn 'faces.config\|spring.configs\|FacesConfigParser' \
  --include='*.py' --include='*.java' --include='*.md' \
  /home/dev/code/java-bytecode-tools/
```

Expected: no matches outside of `jsf_bean_map.py`, `spring_bean_map.py`, `web_xml_parser.py`, the spec file, and old plan files.
