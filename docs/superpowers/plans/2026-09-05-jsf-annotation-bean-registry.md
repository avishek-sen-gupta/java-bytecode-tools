# Annotation-Declared JSF Managed Beans Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Teach `bean-registry` to read `@ManagedBean`-declared JSF managed beans from Java source, so `jspmap` can resolve the 330 bean names (42 applications, 10,321 EL bindings) it currently drops in silence.

**Architecture:** `BeanResolver` implementors take their input at construction instead of at `resolve()`, which lets a third implementor take source roots rather than a config file. A new `AnnotationBeanResolver` walks Java source with tree-sitter and yields the same `dict[str, BeanInfo]`. `bean_registry` merges three sources by a priority table instead of a two-argument dict union, tagging each bean with the source that won. Separately, `jspmap` learns to write the bindings it could not resolve to a file, so the gap is observable at all.

**Tech Stack:** Python 3.13, `tree-sitter` + `tree-sitter-java` (already dependencies of `python/pyproject.toml`), pytest. Companion changes in `trace_pipeline` (a separate uv project, stdlib only).

**Spec:** `docs/superpowers/specs/2026-09-05-jsf-annotation-bean-registry-design.md`

## Global Constraints

- **Two repositories.** Tasks 1-4 are in the worktree `/home/dev/code/jbt-annotation-bean-registry` (branch `feat/annotation-bean-registry`). Task 5 is in `<trace-pipeline>`, which is a *different git repository with other work in progress* — commit only the files that task names.
- **`trace_pipeline` depends on nothing.** Its `pyproject.toml` has no runtime dependencies and calls jbt through `subprocess`. Do not import jbt from it.
- **No regex for Java source analysis.** `scan_getbean.py` states this rule in its docstring; `AnnotationBeanResolver` follows it. tree-sitter only.
- **Python tests run from `python/`:** `uv run pytest tests/ j2ee/tests/ j2ee/jspmap/tests/ -q`. Individual files as shown per task.
- **`run-all-tests.sh` currently fails on `main`** at an unrelated E2E case: `✗ cfg_lookup.load_callgraph_index failed, but not with the seeded-graph error`. Do not try to fix it. Judge your work by the Python unit tests named in each task. The pre-commit hook runs the whole suite, so commits in this worktree need `--no-verify`.
- **JSF 2 defaults, used verbatim:** a `@ManagedBean` with no `name` attribute is named after the decapitalized simple class name; a bean with no `@…Scoped` annotation has scope `request`.
- **Source priority, exact:** `{"jsf": 0, "jsf-annotation": 1, "spring": 2}`. Lower wins. `faces-config.xml` overrides an annotation on the same name.

---

## File Structure

**Task 1 — protocol change (jbt worktree, `python/`)**
- Modify: `org/mojo/tools/j2ee/jspmap/protocols.py:19-20` — `BeanResolver.resolve` loses its parameter
- Modify: `org/mojo/tools/j2ee/jspmap/jsf_bean_map.py:15-29` — `__init__(faces_config)`
- Modify: `org/mojo/tools/j2ee/jspmap/spring_bean_map.py:85-99` — `__init__(configs: list[Path])`, absorbs the caller's loop
- Modify: `org/mojo/tools/j2ee/bean_registry.py:107-114` — drops the `type: ignore` and the `isinstance` guard
- Modify: `org/mojo/tools/j2ee/faces_config_parser.py:56`, `org/mojo/tools/j2ee/spring_beans_parser.py:30` — the other two call sites
- Modify (mechanical, ~35 call sites): `j2ee/jspmap/tests/test_jsf_bean_map.py`, `j2ee/jspmap/tests/test_spring_bean_map.py`, `j2ee/tests/test_spring_beans_parser.py`

**Task 2 — the new resolver (jbt worktree, `python/`)**
- Create: `org/mojo/tools/j2ee/jspmap/annotation_bean_map.py` — one responsibility: Java source in, `dict[str, BeanInfo]` out. Knows nothing about registries, merging, or applications.
- Create: `j2ee/jspmap/tests/test_annotation_bean_map.py`

**Task 3 — multi-source registry (jbt worktree, `python/`)**
- Modify: `org/mojo/tools/j2ee/bean_registry.py` — `merge_beans`, new `find_collisions`, `build_output`, `main`
- Modify: `tests/test_bean_registry.py`

**Task 4 — unresolved-binding output (jbt worktree, `python/`)**
- Modify: `org/mojo/tools/j2ee/jspmap/jspmap.py` — `_graft_action`, `run`, `main`
- Create: `j2ee/jspmap/tests/test_jspmap_unresolved_beans.py` (separate from the existing `test_jspmap_unresolved.py`, which covers `unresolved_actions` — a different bucket with a different cause)

**Task 5 — pipeline wiring (downstream trace pipeline)**
- Modify: `<trace-pipeline>/views.py`
- Modify: `<trace-pipeline>/README.md`

**Task 6 — corpus re-run.** No files created; regenerates gitignored artifacts under `<trace-pipeline-output>/`.

---

### Task 1: `BeanResolver` takes its input at construction

**Files:**
- Modify: `python/org/mojo/tools/j2ee/jspmap/protocols.py:19-20`
- Modify: `python/org/mojo/tools/j2ee/jspmap/jsf_bean_map.py:15-29`
- Modify: `python/org/mojo/tools/j2ee/jspmap/spring_bean_map.py:85-99`
- Modify: `python/org/mojo/tools/j2ee/bean_registry.py:107-114`
- Modify: `python/org/mojo/tools/j2ee/faces_config_parser.py:56`
- Modify: `python/org/mojo/tools/j2ee/spring_beans_parser.py:30`
- Test: `python/j2ee/jspmap/tests/test_jsf_bean_map.py`, `python/j2ee/jspmap/tests/test_spring_bean_map.py`, `python/j2ee/tests/test_spring_beans_parser.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `JsfBeanResolver(faces_config: Path).resolve() -> dict[str, BeanInfo]`; `SpringBeanResolver(configs: list[Path]).resolve() -> dict[str, BeanInfo]`; `BeanResolver` protocol with `resolve(self) -> dict[str, BeanInfo]`. Tasks 2 and 3 depend on these exact shapes.

This is a pure refactor. No behaviour changes; the existing tests are the specification, so they get rewritten to the new call shape and must pass unchanged in what they assert.

Why: `bean_registry.py:107-110` currently reads

```python
jsf_beans: dict[str, BeanInfo] = (
    JsfBeanResolver().resolve(faces_config_path)  # type: ignore[arg-type]
    if isinstance(faces_config_path, Path)
    else {}
)
```

The `isinstance` check stands in for "is there a faces-config at all" and the `type: ignore` papers over `faces_config_path` being `Path | str`. Both disappear when the resolver is only constructed if there is something to construct it from. `SpringBeanResolver` gets the list because its caller has a list (`bean_registry.py:113-114` loops).

- [ ] **Step 1: Rewrite the JSF resolver's tests to the new call shape**

In `python/j2ee/jspmap/tests/test_jsf_bean_map.py`, delete the fixture at lines 54-56:

```python
@pytest.fixture()
def resolver():
    return JsfBeanResolver()
```

Then rewrite every test to construct with the path. The mechanical rule is: drop the `resolver` parameter, and turn `resolver.resolve(config)` into `JsfBeanResolver(config).resolve()`. All 8 call sites, e.g. lines 60-64 become:

```python
class TestJsfBeanResolverBasic:
    def test_parses_two_beans(self, tmp_path):
        config = tmp_path / "faces-config.xml"
        config.write_text(FACES_CONFIG_BASIC)
        result = JsfBeanResolver(config).resolve()
        assert set(result.keys()) == {"orderAction", "userBean"}
```

If `pytest` is now an unused import in that file, remove it.

- [ ] **Step 2: Run the JSF resolver tests to verify they fail**

```bash
cd /home/dev/code/jbt-annotation-bean-registry/python
uv run pytest j2ee/jspmap/tests/test_jsf_bean_map.py -q
```

Expected: FAIL — `TypeError: JsfBeanResolver() takes no arguments`.

- [ ] **Step 3: Change the protocol and the JSF resolver**

`python/org/mojo/tools/j2ee/jspmap/protocols.py`, replacing lines 19-20:

```python
class BeanResolver(Protocol):
    """Resolves a bean registry from an input supplied at construction.

    Implementors take unlike inputs -- a config file, a list of config files, a set of source
    roots -- which is why the input is not a parameter here: the only thing they share is what
    they produce.
    """

    def resolve(self) -> dict[str, BeanInfo]: ...
```

`Path` may now be unused in that file's imports; remove it if so.

`python/org/mojo/tools/j2ee/jspmap/jsf_bean_map.py`, replacing lines 15-29:

```python
class JsfBeanResolver:
    """Implements BeanResolver for JSF faces-config.xml managed-bean registration."""

    def __init__(self, faces_config: Path) -> None:
        self._faces_config = faces_config

    def resolve(self) -> dict[str, BeanInfo]:
        root = ET.parse(self._faces_config).getroot()
        return dict(
            filter(
                None,
                (
                    _parse_bean(elem)
                    for elem in root.iter()
                    if _local(elem.tag) == "managed-bean"
                ),
            )
        )
```

- [ ] **Step 4: Run the JSF resolver tests to verify they pass**

```bash
uv run pytest j2ee/jspmap/tests/test_jsf_bean_map.py -q
```

Expected: PASS.

- [ ] **Step 5: Rewrite the Spring resolver's tests to the new call shape**

In `python/j2ee/jspmap/tests/test_spring_bean_map.py`, delete the fixture at lines 60-62 and rewrite all 14 call sites. Note the resolver now takes a **list**:

```python
class TestSpringBeanResolverBasic:
    def test_parses_beans(self, tmp_path):
        config = tmp_path / "applicationContext.xml"
        config.write_text(SPRING_BASIC)
        result = SpringBeanResolver([config]).resolve()
        assert set(result.keys()) == {"orderDao", "userService"}
```

Same rewrite in `python/j2ee/tests/test_spring_beans_parser.py`, 8 call sites, e.g. lines 41-42:

```python
        result = SpringBeanResolver([FIXTURES / "applicationContext-basic.xml"]).resolve()
```

- [ ] **Step 6: Run the Spring resolver tests to verify they fail**

```bash
uv run pytest j2ee/jspmap/tests/test_spring_bean_map.py j2ee/tests/test_spring_beans_parser.py -q
```

Expected: FAIL — `TypeError: SpringBeanResolver() takes no arguments`.

- [ ] **Step 7: Change the Spring resolver**

`python/org/mojo/tools/j2ee/jspmap/spring_bean_map.py`, replacing lines 85-99:

```python
class SpringBeanResolver:
    """Implements BeanResolver for Spring XML <bean> definitions.

    Takes the whole list of contexts, not one: later contexts override earlier ones on a
    repeated id, which is a decision about the set and so belongs here rather than in a
    caller's loop.
    """

    def __init__(self, configs: list[Path]) -> None:
        self._configs = list(configs)

    def resolve(self) -> dict[str, BeanInfo]:
        beans: dict[str, BeanInfo] = {}
        for config_path in self._configs:
            beans.update(
                dict(
                    filter(
                        None,
                        (
                            _parse_spring_bean(elem)
                            for xml_path in _collect_xml_paths(config_path)
                            for elem in ET.parse(xml_path).getroot()
                            if _local(elem.tag) == "bean"
                        ),
                    )
                )
            )
        return beans
```

- [ ] **Step 8: Run the Spring resolver tests to verify they pass**

```bash
uv run pytest j2ee/jspmap/tests/test_spring_bean_map.py j2ee/tests/test_spring_beans_parser.py -q
```

Expected: PASS.

- [ ] **Step 9: Update the three production call sites**

`python/org/mojo/tools/j2ee/faces_config_parser.py:56`:

```python
    beans = JsfBeanResolver(config_path).resolve()
```

`python/org/mojo/tools/j2ee/spring_beans_parser.py:30`:

```python
    beans = SpringBeanResolver([config_path]).resolve()
```

`python/org/mojo/tools/j2ee/bean_registry.py`, replacing lines 107-114:

```python
    jsf_beans: dict[str, BeanInfo] = (
        JsfBeanResolver(faces_config_path).resolve()
        if isinstance(faces_config_path, Path)
        else {}
    )
    spring_beans: dict[str, BeanInfo] = (
        SpringBeanResolver(all_spring).resolve() if all_spring else {}
    )
```

The `isinstance` guard stays for now — `faces_config_path` is still `Path | str` in this function. Task 3 replaces this whole block.

- [ ] **Step 10: Run the full Python suite**

```bash
uv run pytest tests/ j2ee/tests/ j2ee/jspmap/tests/ -q
```

Expected: PASS. Everything, including `tests/test_bean_registry.py` and `j2ee/tests/test_faces_config_parser.py`, which exercise the changed call sites.

- [ ] **Step 11: Commit**

```bash
cd /home/dev/code/jbt-annotation-bean-registry
git add python/org/mojo/tools/j2ee/jspmap/protocols.py \
        python/org/mojo/tools/j2ee/jspmap/jsf_bean_map.py \
        python/org/mojo/tools/j2ee/jspmap/spring_bean_map.py \
        python/org/mojo/tools/j2ee/bean_registry.py \
        python/org/mojo/tools/j2ee/faces_config_parser.py \
        python/org/mojo/tools/j2ee/spring_beans_parser.py \
        python/j2ee/jspmap/tests/test_jsf_bean_map.py \
        python/j2ee/jspmap/tests/test_spring_bean_map.py \
        python/j2ee/tests/test_spring_beans_parser.py
git commit --no-verify -m "refactor(j2ee): BeanResolver takes its input at construction

resolve() had a config_path parameter, which forced a type: ignore and an
isinstance guard in bean_registry for 'is there a faces-config at all', and
made SpringBeanResolver's caller loop over contexts. Constructor injection
moves that question to the call site and lets an implementor take an input
that is not a config file at all."
```

---

### Task 2: `AnnotationBeanResolver`

**Files:**
- Create: `python/org/mojo/tools/j2ee/jspmap/annotation_bean_map.py`
- Test: `python/j2ee/jspmap/tests/test_annotation_bean_map.py`

**Interfaces:**
- Consumes: `BeanInfo` from `org.mojo.tools.j2ee.jspmap.protocols`; the `resolve(self) -> dict[str, BeanInfo]` protocol from Task 1.
- Produces: `AnnotationBeanResolver(source_roots: list[Path]).resolve() -> dict[str, BeanInfo]`. Task 3 constructs it.

Rules, each from the JSF 2 spec and each measured against the corpus:

| rule | corpus evidence |
|---|---|
| bean name is `@ManagedBean(name = "…")` | 290 distinct explicit names |
| absent `name` ⇒ decapitalized simple class name | 3 sites have arguments but no `name` |
| scope from a sibling `@…Scoped`, else `request` | JSF 2 default |
| FQCN is `package` + simple class name | — |
| only top-level classes | all 362 live annotations are at column 0 |
| `//@ManagedBean` in a comment registers nothing | exactly 1 in the corpus |

tree-sitter node shapes used: a `class_declaration` has a `modifiers` child holding `marker_annotation` (no arguments) and `annotation` (with arguments) nodes; both have a `name` field. An `annotation`'s `arguments` field is an `annotation_argument_list` of `element_value_pair` nodes with `key` and `value` fields. The compilation unit's `package_declaration` gives the package. A commented-out annotation parses as a `comment` node and so is never reached.

- [ ] **Step 1: Write the failing tests**

Create `python/j2ee/jspmap/tests/test_annotation_bean_map.py`:

```python
"""Tests for AnnotationBeanResolver."""

import textwrap

from org.mojo.tools.j2ee.jspmap.annotation_bean_map import AnnotationBeanResolver
from org.mojo.tools.j2ee.jspmap.protocols import BeanInfo


def _write(root, rel_path, body):
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(body))
    return path


class TestExplicitName:
    def test_reads_name_attribute(self, tmp_path):
        _write(tmp_path, "demo/mb/OrderMB.java", """\
            package demo.mb;

            import javax.faces.bean.ManagedBean;
            import javax.faces.bean.SessionScoped;

            @ManagedBean(name = "XYOrderMasterMB")
            @SessionScoped
            public class OrderMB {
            }
        """)
        result = AnnotationBeanResolver([tmp_path]).resolve()
        assert set(result) == {"XYOrderMasterMB"}

    def test_fqcn_is_package_plus_class(self, tmp_path):
        _write(tmp_path, "demo/mb/OrderMB.java", """\
            package demo.mb;

            @ManagedBean(name = "orderMB")
            public class OrderMB {
            }
        """)
        bean = AnnotationBeanResolver([tmp_path]).resolve()["orderMB"]
        assert bean.fqcn == "demo.mb.OrderMB"

    def test_returns_bean_info(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @ManagedBean(name = "a")
            public class A {
            }
        """)
        assert isinstance(AnnotationBeanResolver([tmp_path]).resolve()["a"], BeanInfo)

    def test_name_field_matches_key(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @ManagedBean(name = "aliased")
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve()["aliased"].name == "aliased"


class TestDefaultName:
    def test_no_arguments_decapitalizes_class_name(self, tmp_path):
        _write(tmp_path, "demo/UploadBean.java", """\
            package demo;

            @ManagedBean
            @SessionScoped
            public class UploadBean {
            }
        """)
        result = AnnotationBeanResolver([tmp_path]).resolve()
        assert set(result) == {"uploadBean"}
        assert result["uploadBean"].fqcn == "demo.UploadBean"

    def test_arguments_without_name_decapitalizes_class_name(self, tmp_path):
        _write(tmp_path, "EagerBean.java", """\
            @ManagedBean(eager = true)
            public class EagerBean {
            }
        """)
        assert set(AnnotationBeanResolver([tmp_path]).resolve()) == {"eagerBean"}


class TestScope:
    def test_session_scoped(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @ManagedBean(name = "a")
            @SessionScoped
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve()["a"].scope == "session"

    def test_view_scoped(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @ManagedBean(name = "a")
            @ViewScoped
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve()["a"].scope == "view"

    def test_application_scoped(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @ManagedBean(name = "a")
            @ApplicationScoped
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve()["a"].scope == "application"

    def test_no_scope_annotation_defaults_to_request(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @ManagedBean(name = "a")
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve()["a"].scope == "request"

    def test_fully_qualified_scope_annotation(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @ManagedBean(name = "a")
            @javax.faces.bean.SessionScoped
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve()["a"].scope == "session"


class TestWhatIsNotABean:
    def test_commented_out_annotation_registers_nothing(self, tmp_path):
        _write(tmp_path, "A.java", """\
            //@ManagedBean(name = "a")
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve() == {}

    def test_annotation_name_in_a_string_registers_nothing(self, tmp_path):
        _write(tmp_path, "A.java", """\
            public class A {
                String s = "@ManagedBean(name = \\"a\\")";
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve() == {}

    def test_nested_class_is_skipped(self, tmp_path):
        _write(tmp_path, "Outer.java", """\
            @ManagedBean(name = "outer")
            public class Outer {
                @ManagedBean(name = "inner")
                public static class Inner {
                }
            }
        """)
        assert set(AnnotationBeanResolver([tmp_path]).resolve()) == {"outer"}

    def test_unannotated_class_registers_nothing(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @SessionScoped
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve() == {}

    def test_non_java_file_ignored(self, tmp_path):
        (tmp_path / "notes.txt").write_text('@ManagedBean(name = "a")')
        assert AnnotationBeanResolver([tmp_path]).resolve() == {}


class TestRoots:
    def test_qualified_annotation_name(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @javax.faces.bean.ManagedBean(name = "a")
            public class A {
            }
        """)
        assert set(AnnotationBeanResolver([tmp_path]).resolve()) == {"a"}

    def test_two_roots_are_unioned(self, tmp_path):
        one, two = tmp_path / "one", tmp_path / "two"
        _write(one, "A.java", '@ManagedBean(name = "a")\npublic class A {\n}\n')
        _write(two, "B.java", '@ManagedBean(name = "b")\npublic class B {\n}\n')
        assert set(AnnotationBeanResolver([one, two]).resolve()) == {"a", "b"}

    def test_missing_root_is_skipped(self, tmp_path):
        _write(tmp_path, "A.java", '@ManagedBean(name = "a")\npublic class A {\n}\n')
        result = AnnotationBeanResolver([tmp_path, tmp_path / "nope"]).resolve()
        assert set(result) == {"a"}

    def test_no_roots_gives_empty_registry(self, tmp_path):
        assert AnnotationBeanResolver([]).resolve() == {}

    def test_unparseable_file_does_not_abort_the_walk(self, tmp_path):
        _write(tmp_path, "Broken.java", "this is not java {{{")
        _write(tmp_path, "A.java", '@ManagedBean(name = "a")\npublic class A {\n}\n')
        assert set(AnnotationBeanResolver([tmp_path]).resolve()) == {"a"}
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
cd /home/dev/code/jbt-annotation-bean-registry/python
uv run pytest j2ee/jspmap/tests/test_annotation_bean_map.py -q
```

Expected: FAIL at collection — `ModuleNotFoundError: No module named 'org.mojo.tools.j2ee.jspmap.annotation_bean_map'`.

- [ ] **Step 3: Write the resolver**

Create `python/org/mojo/tools/j2ee/jspmap/annotation_bean_map.py`:

```python
"""AnnotationBeanResolver — reads @ManagedBean-declared JSF beans from Java source.

JSF 2 lets a managed bean register itself with @ManagedBean(name = "..."), with no entry in
faces-config.xml. Source rather than bytecode: the annotation is RUNTIME-retained so a
bytecode scan is possible, but there is no class-file reader on the Python side, and the
per-application source roots are already known -- whereas the per-application classpath is
the corpus-wide analysis classpath, which would attribute every application's beans to every
application.

Uses tree-sitter Java AST parsing. No regex is used for source analysis.
"""

import sys
from pathlib import Path

import tree_sitter_java as tsjava
from tree_sitter import Language, Parser

from org.mojo.tools.j2ee.jspmap.protocols import BeanInfo

_JAVA_LANGUAGE = Language(tsjava.language())

_MANAGED_BEAN = "ManagedBean"

# JSF 2's scope annotations, mapped to the strings faces-config.xml uses for the same thing,
# so a bean's scope reads the same whichever way it was declared.
_SCOPES = {
    "RequestScoped": "request",
    "ViewScoped": "view",
    "SessionScoped": "session",
    "ApplicationScoped": "application",
    "NoneScoped": "none",
    "CustomScoped": "custom",
}

_DEFAULT_SCOPE = "request"  # JSF 2's default for a @ManagedBean with no scope annotation


def _simple_name(node) -> str:
    """The last segment of an annotation's name: `ManagedBean` for `@javax.faces.bean.ManagedBean`."""
    return node.text.decode("utf-8", "replace").rsplit(".", 1)[-1]


def _annotations(class_node) -> list:
    """The annotation nodes on a class declaration, marker and argument-bearing alike."""
    modifiers = next(
        (c for c in class_node.named_children if c.type == "modifiers"), None
    )
    if modifiers is None:
        return []
    return [
        c for c in modifiers.named_children if c.type in ("marker_annotation", "annotation")
    ]


def _string_literal_value(node) -> str:
    """The text inside a Java string literal's quotes."""
    return node.text.decode("utf-8", "replace").strip('"')


def _annotation_argument(node, key: str) -> str:
    """The value of one `key = "literal"` pair in an annotation's argument list, or ""."""
    args = node.child_by_field_name("arguments")
    if args is None:
        return ""
    for pair in args.named_children:
        if pair.type != "element_value_pair":
            continue
        key_node = pair.child_by_field_name("key")
        value_node = pair.child_by_field_name("value")
        if key_node is None or value_node is None:
            continue
        if key_node.text == key.encode() and value_node.type == "string_literal":
            return _string_literal_value(value_node)
    return ""


def _decapitalize(name: str) -> str:
    """JSF 2's default managed-bean name for a class with no explicit `name`."""
    return name[:1].lower() + name[1:] if name else name


def _package(root_node) -> str:
    for child in root_node.named_children:
        if child.type == "package_declaration":
            name = next(
                (c for c in child.named_children if c.type in ("identifier", "scoped_identifier")),
                None,
            )
            if name is not None:
                return name.text.decode("utf-8", "replace")
    return ""


def _bean_from_class(class_node, package: str) -> tuple[str, BeanInfo] | None:
    annotations = _annotations(class_node)
    names = {_simple_name(a.child_by_field_name("name")): a for a in annotations}
    managed = names.get(_MANAGED_BEAN)
    if managed is None:
        return None

    class_name_node = class_node.child_by_field_name("name")
    if class_name_node is None:
        return None
    class_name = class_name_node.text.decode("utf-8", "replace")

    bean_name = (
        _annotation_argument(managed, "name") if managed.type == "annotation" else ""
    ) or _decapitalize(class_name)

    scope = next(
        (_SCOPES[n] for n in names if n in _SCOPES),
        _DEFAULT_SCOPE,
    )
    fqcn = f"{package}.{class_name}" if package else class_name
    return bean_name, BeanInfo(name=bean_name, fqcn=fqcn, scope=scope)


def _beans_in_source(source: bytes) -> dict[str, BeanInfo]:
    """Top-level classes only. Every live @ManagedBean in the DEMO corpus is on one."""
    root = Parser(_JAVA_LANGUAGE).parse(source).root_node
    package = _package(root)
    return dict(
        filter(
            None,
            (
                _bean_from_class(child, package)
                for child in root.named_children
                if child.type == "class_declaration"
            ),
        )
    )


class AnnotationBeanResolver:
    """Implements BeanResolver for JSF @ManagedBean annotations in Java source."""

    def __init__(self, source_roots: list[Path]) -> None:
        self._source_roots = list(source_roots)

    def resolve(self) -> dict[str, BeanInfo]:
        beans: dict[str, BeanInfo] = {}
        for root in self._source_roots:
            if not root.is_dir():
                print(f"Warning: source root '{root}' not found, skipping", file=sys.stderr)
                continue
            for path in sorted(root.rglob("*.java")):
                try:
                    beans.update(_beans_in_source(path.read_bytes()))
                except OSError as e:
                    print(f"Warning: could not read '{path}': {e}", file=sys.stderr)
        return beans
```

- [ ] **Step 4: Run the tests to verify they pass**

```bash
uv run pytest j2ee/jspmap/tests/test_annotation_bean_map.py -q
```

Expected: PASS, 20 tests.

If `test_unparseable_file_does_not_abort_the_walk` fails: tree-sitter is error-tolerant and returns a tree with `ERROR` nodes rather than raising, so no `try` is needed around the parse. Do not add one to make a test pass — find out what actually raised.

- [ ] **Step 5: Check the resolver against the real corpus**

```bash
cd /home/dev/code/jbt-annotation-bean-registry/python
uv run python -c "
from pathlib import Path
from org.mojo.tools.j2ee.jspmap.annotation_bean_map import AnnotationBeanResolver
root = Path('<corpus>/app')
beans = AnnotationBeanResolver([root]).resolve()
for n in sorted(beans): print(n, beans[n].fqcn, beans[n].scope)
"
```

Expected: exactly these 6 names —

```
XYQuotaMB
XYOrderMasterMB   demo.app.managedBean.XYOrderMasterMB   session
XYEnquiry
XYRecordBean
XYSalesSampleBean
XYSampleBean
```

`XYOrderMasterMB` resolving to `demo.app.managedBean.XYOrderMasterMB` is the point of the whole change: that is the class `XYRegistrationView.java:121` fetches at runtime with `getManagedBean("XYOrderMasterMB")`, and it is in no `faces-config.xml`.

- [ ] **Step 6: Commit**

```bash
cd /home/dev/code/jbt-annotation-bean-registry
git add python/org/mojo/tools/j2ee/jspmap/annotation_bean_map.py \
        python/j2ee/jspmap/tests/test_annotation_bean_map.py
git commit --no-verify -m "feat(j2ee): AnnotationBeanResolver reads @ManagedBean from Java source

JSF 2 lets a bean register itself with @ManagedBean(name = \"...\") and no
faces-config entry. 362 classes in the DEMO corpus do exactly that. tree-sitter,
top-level classes only, JSF 2's defaults for an absent name and an absent scope.

Not wired into bean-registry yet."
```

---

### Task 3: `bean_registry` merges three sources by priority

**Files:**
- Modify: `python/org/mojo/tools/j2ee/bean_registry.py`
- Test: `python/tests/test_bean_registry.py`

**Interfaces:**
- Consumes: `AnnotationBeanResolver(source_roots).resolve()` from Task 2; the constructor-injected resolvers from Task 1.
- Produces: the registry JSON schema Task 4 and Task 5 read. Bean entries gain `source: "jsf" | "jsf-annotation" | "spring"`. `metadata.jsf_count` and `metadata.spring_count` are **replaced** by `metadata.counts`, an object keyed by source name. `metadata.collisions` becomes a list of objects, not strings. New `metadata.source_roots` when source roots were given. New CLI flag `--source-roots`.
- Python signatures other tasks do not call but the tests do: `merge_beans(sources: list[tuple[str, dict[str, BeanInfo]]]) -> dict[str, tuple[str, BeanInfo]]`; `find_collisions(sources: list[tuple[str, dict[str, BeanInfo]]]) -> list[dict]`; `build_output(merged, sources, collisions, web_xml_path, faces_config_path, spring_config_paths, source_root_paths) -> dict`.

`jsf_count`/`spring_count` and the string-list `collisions` have no consumers beyond tests and `trace_pipeline.views.empty_registry` (Task 5), so replacing them is safe — checked by grep across both repositories.

- [ ] **Step 1: Write the failing tests for priority merging**

In `python/tests/test_bean_registry.py`, replace `class TestMergeBeans` (lines 12-50) with:

```python
class TestMergeBeans:
    """merge_beans resolves a repeated name by source priority: jsf, jsf-annotation, spring."""

    def test_single_source(self):
        jsf = {"foo": BeanInfo(name="foo", fqcn="com.Foo", scope="session")}
        result = merge_beans([("jsf", jsf)])
        assert result["foo"] == ("jsf", jsf["foo"])

    def test_faces_config_beats_annotation(self):
        jsf = {"dup": BeanInfo(name="dup", fqcn="com.XmlDup", scope="session")}
        ann = {"dup": BeanInfo(name="dup", fqcn="com.AnnDup", scope="request")}
        source, bean = merge_beans([("jsf-annotation", ann), ("jsf", jsf)])["dup"]
        assert source == "jsf"
        assert bean.fqcn == "com.XmlDup"

    def test_annotation_beats_spring(self):
        ann = {"dup": BeanInfo(name="dup", fqcn="com.AnnDup", scope="request")}
        spring = {"dup": BeanInfo(name="dup", fqcn="com.SpringDup", scope="singleton")}
        source, bean = merge_beans([("spring", spring), ("jsf-annotation", ann)])["dup"]
        assert source == "jsf-annotation"
        assert bean.fqcn == "com.AnnDup"

    def test_faces_config_wins_a_three_way_collision(self):
        jsf = {"d": BeanInfo(name="d", fqcn="com.Xml", scope="session")}
        ann = {"d": BeanInfo(name="d", fqcn="com.Ann", scope="request")}
        spring = {"d": BeanInfo(name="d", fqcn="com.Spring", scope="singleton")}
        source, bean = merge_beans(
            [("spring", spring), ("jsf", jsf), ("jsf-annotation", ann)]
        )["d"]
        assert (source, bean.fqcn) == ("jsf", "com.Xml")

    def test_argument_order_does_not_decide(self):
        jsf = {"d": BeanInfo(name="d", fqcn="com.Xml", scope="session")}
        spring = {"d": BeanInfo(name="d", fqcn="com.Spring", scope="singleton")}
        assert (
            merge_beans([("jsf", jsf), ("spring", spring)])["d"]
            == merge_beans([("spring", spring), ("jsf", jsf)])["d"]
        )

    def test_non_colliding_beans_merged(self):
        jsf = {"a": BeanInfo(name="a", fqcn="com.A", scope="request")}
        ann = {"b": BeanInfo(name="b", fqcn="com.B", scope="request")}
        spring = {"c": BeanInfo(name="c", fqcn="com.C", scope="singleton")}
        result = merge_beans([("jsf", jsf), ("jsf-annotation", ann), ("spring", spring)])
        assert set(result) == {"a", "b", "c"}

    def test_empty_inputs(self):
        assert merge_beans([]) == {}
        assert merge_beans([("jsf", {}), ("spring", {})]) == {}

    def test_does_not_mutate_input(self):
        jsf = {"a": BeanInfo(name="a", fqcn="com.A", scope="request")}
        jsf_copy = dict(jsf)
        merge_beans([("jsf", jsf)])
        assert jsf == jsf_copy


class TestFindCollisions:
    """A name declared by more than one source, with the sources and the winner named."""

    def test_no_collision(self):
        jsf = {"a": BeanInfo(name="a", fqcn="com.A", scope="request")}
        spring = {"b": BeanInfo(name="b", fqcn="com.B", scope="singleton")}
        assert find_collisions([("jsf", jsf), ("spring", spring)]) == []

    def test_two_way_collision_records_sources_and_winner(self):
        jsf = {"d": BeanInfo(name="d", fqcn="com.Xml", scope="session")}
        ann = {"d": BeanInfo(name="d", fqcn="com.Ann", scope="request")}
        assert find_collisions([("jsf-annotation", ann), ("jsf", jsf)]) == [
            {"name": "d", "sources": ["jsf", "jsf-annotation"], "winner": "jsf"}
        ]

    def test_three_way_collision(self):
        b = BeanInfo(name="d", fqcn="com.D", scope="request")
        result = find_collisions(
            [("spring", {"d": b}), ("jsf-annotation", {"d": b}), ("jsf", {"d": b})]
        )
        assert result[0]["sources"] == ["jsf", "jsf-annotation", "spring"]
        assert result[0]["winner"] == "jsf"

    def test_collisions_sorted_by_name(self):
        b = BeanInfo(name="x", fqcn="com.X", scope="request")
        result = find_collisions(
            [("jsf", {"z": b, "a": b}), ("spring", {"z": b, "a": b})]
        )
        assert [c["name"] for c in result] == ["a", "z"]
```

Update the import at line 8:

```python
from org.mojo.tools.j2ee.bean_registry import (
    merge_beans,
    find_collisions,
    build_output,
    main as br_main,
)
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
cd /home/dev/code/jbt-annotation-bean-registry/python
uv run pytest tests/test_bean_registry.py -q
```

Expected: FAIL at collection — `ImportError: cannot import name 'find_collisions'`.

- [ ] **Step 3: Write the priority merge**

In `python/org/mojo/tools/j2ee/bean_registry.py`, replace `merge_beans` (lines 14-19) with:

```python
# Lower wins. jsf first because JSF 2 says an XML <managed-bean> entry overrides the
# annotation on the same name; spring last because DelegatingVariableResolver consults the
# JSF context before the Spring one.
_PRIORITY = {"jsf": 0, "jsf-annotation": 1, "spring": 2}

Sources = list[tuple[str, dict[str, BeanInfo]]]


def merge_beans(sources: Sources) -> dict[str, tuple[str, BeanInfo]]:
    """Merge bean maps by source priority. Returns name -> (winning source, bean).

    Sorted by priority rather than folded in argument order, so the caller cannot decide the
    winner by accident.
    """
    merged: dict[str, tuple[str, BeanInfo]] = {}
    for source, beans in sorted(sources, key=lambda pair: _PRIORITY[pair[0]]):
        for name, info in beans.items():
            merged.setdefault(name, (source, info))
    return merged


def find_collisions(sources: Sources) -> list[dict]:
    """Names declared by more than one source, each with its sources and the winner.

    The name alone was enough when there were two sources. With three it is not: which two
    of the three collided is the part worth recording.
    """
    by_name: dict[str, list[str]] = {}
    for source, beans in sources:
        for name in beans:
            by_name.setdefault(name, []).append(source)
    return [
        {
            "name": name,
            "sources": sorted(found, key=lambda s: _PRIORITY[s]),
            "winner": min(found, key=lambda s: _PRIORITY[s]),
        }
        for name, found in sorted(by_name.items())
        if len(found) > 1
    ]
```

- [ ] **Step 4: Run the tests to verify the merge tests pass**

```bash
uv run pytest tests/test_bean_registry.py -q -k "MergeBeans or FindCollisions"
```

Expected: PASS. Other classes in the file still fail — `build_output` has the old signature.

- [ ] **Step 5: Write the failing tests for the output schema**

In `python/tests/test_bean_registry.py`, replace `class TestBuildOutput` with:

```python
class TestBuildOutput:
    """build_output produces the registry JSON schema."""

    def _merged(self, sources):
        return merge_beans(sources)

    def test_output_has_beans_and_metadata(self):
        jsf = {"foo": BeanInfo(name="foo", fqcn="com.Foo", scope="session")}
        sources = [("jsf", jsf)]
        out = build_output(
            merged=self._merged(sources),
            sources=sources,
            collisions=[],
            web_xml_path="WEB-INF/web.xml",
            faces_config_path="WEB-INF/faces-config.xml",
            spring_config_paths=[],
            source_root_paths=[],
        )
        assert set(out) == {"beans", "metadata"}

    def test_bean_entry_has_fqcn_scope_source(self):
        jsf = {"foo": BeanInfo(name="foo", fqcn="com.Foo", scope="session")}
        sources = [("jsf", jsf)]
        out = build_output(
            merged=self._merged(sources),
            sources=sources,
            collisions=[],
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=[],
            source_root_paths=[],
        )
        assert out["beans"]["foo"] == {
            "fqcn": "com.Foo",
            "scope": "session",
            "source": "jsf",
        }

    def test_annotation_bean_is_tagged_jsf_annotation(self):
        ann = {"bar": BeanInfo(name="bar", fqcn="com.Bar", scope="request")}
        sources = [("jsf-annotation", ann)]
        out = build_output(
            merged=self._merged(sources),
            sources=sources,
            collisions=[],
            web_xml_path="w.xml",
            faces_config_path="",
            spring_config_paths=[],
            source_root_paths=["/src"],
        )
        assert out["beans"]["bar"]["source"] == "jsf-annotation"

    def test_counts_are_per_source_before_merging(self):
        jsf = {"d": BeanInfo(name="d", fqcn="com.Xml", scope="session")}
        ann = {"d": BeanInfo(name="d", fqcn="com.Ann", scope="request")}
        sources = [("jsf", jsf), ("jsf-annotation", ann)]
        out = build_output(
            merged=self._merged(sources),
            sources=sources,
            collisions=find_collisions(sources),
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=[],
            source_root_paths=["/src"],
        )
        assert out["metadata"]["counts"] == {"jsf": 1, "jsf-annotation": 1}
        assert len(out["beans"]) == 1

    def test_collisions_carried_through(self):
        jsf = {"d": BeanInfo(name="d", fqcn="com.Xml", scope="session")}
        ann = {"d": BeanInfo(name="d", fqcn="com.Ann", scope="request")}
        sources = [("jsf", jsf), ("jsf-annotation", ann)]
        out = build_output(
            merged=self._merged(sources),
            sources=sources,
            collisions=find_collisions(sources),
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=[],
            source_root_paths=["/src"],
        )
        assert out["metadata"]["collision_count"] == 1
        assert out["metadata"]["collisions"][0]["winner"] == "jsf"

    def test_source_roots_recorded_when_given(self):
        sources = [("jsf-annotation", {})]
        out = build_output(
            merged={},
            sources=sources,
            collisions=[],
            web_xml_path="",
            faces_config_path="",
            spring_config_paths=[],
            source_root_paths=["/a", "/b"],
        )
        assert out["metadata"]["source_roots"] == ["/a", "/b"]

    def test_source_roots_omitted_when_absent(self):
        out = build_output(
            merged={},
            sources=[],
            collisions=[],
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=[],
            source_root_paths=[],
        )
        assert "source_roots" not in out["metadata"]
```

- [ ] **Step 6: Run the tests to verify they fail**

```bash
uv run pytest tests/test_bean_registry.py -q -k BuildOutput
```

Expected: FAIL — `TypeError: build_output() got an unexpected keyword argument 'merged'`.

- [ ] **Step 7: Rewrite `build_output`**

In `python/org/mojo/tools/j2ee/bean_registry.py`, replace `build_output` (lines 22-63) with:

```python
def build_output(
    merged: dict[str, tuple[str, BeanInfo]],
    sources: Sources,
    collisions: list[dict],
    web_xml_path: str,
    faces_config_path: str,
    spring_config_paths: list[str],
    source_root_paths: list[str],
) -> dict:
    """Build the registry JSON.

    `counts` is per source and counts what each source declared, before the merge -- so the
    numbers do not add up to len(beans) when a name was declared twice, which is the point.
    """
    return {
        "beans": {
            name: {"fqcn": info.fqcn, "scope": info.scope, "source": source}
            for name, (source, info) in merged.items()
        },
        "metadata": {
            "tool": "bean-registry",
            "web_xml": web_xml_path,
            **({"faces_config": faces_config_path} if faces_config_path else {}),
            **({"spring_configs": spring_config_paths} if spring_config_paths else {}),
            **({"source_roots": source_root_paths} if source_root_paths else {}),
            "counts": {source: len(beans) for source, beans in sources},
            "collision_count": len(collisions),
            "collisions": collisions,
        },
    }
```

- [ ] **Step 8: Run the tests to verify they pass**

```bash
uv run pytest tests/test_bean_registry.py -q -k "MergeBeans or FindCollisions or BuildOutput"
```

Expected: PASS.

- [ ] **Step 9: Write the failing CLI test**

Append to `python/tests/test_bean_registry.py`:

```python
class TestSourceRootsCli:
    """--source-roots registers annotated beans, and faces-config still overrides them."""

    def _faces_config(self, path, name, fqcn):
        path.write_text(
            textwrap.dedent(f"""\
                <?xml version="1.0"?>
                <faces-config>
                  <managed-bean>
                    <managed-bean-name>{name}</managed-bean-name>
                    <managed-bean-class>{fqcn}</managed-bean-class>
                    <managed-bean-scope>session</managed-bean-scope>
                  </managed-bean>
                </faces-config>
            """)
        )

    def _web_xml(self, web_inf, faces_config_name):
        (web_inf / "web.xml").write_text(
            textwrap.dedent(f"""\
                <?xml version="1.0"?>
                <web-app>
                  <context-param>
                    <param-name>javax.faces.CONFIG_FILES</param-name>
                    <param-value>/WEB-INF/{faces_config_name}</param-value>
                  </context-param>
                </web-app>
            """)
        )

    def _annotated(self, src, rel, body):
        path = src / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(body))

    def test_annotated_bean_reaches_the_registry(self, tmp_path, monkeypatch, capsys):
        web_inf = tmp_path / "WebContent" / "WEB-INF"
        web_inf.mkdir(parents=True)
        self._faces_config(web_inf / "faces-config.xml", "xmlBean", "com.XmlBean")
        self._web_xml(web_inf, "faces-config.xml")
        src = tmp_path / "src"
        self._annotated(src, "com/AnnBean.java", """\
            package com;

            @ManagedBean(name = "annBean")
            @SessionScoped
            public class AnnBean {
            }
        """)
        out = tmp_path / "beans.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "bean-registry",
                "--web-xml", str(web_inf / "web.xml"),
                "--source-roots", str(src),
                "--output", str(out),
            ],
        )
        br_main()
        data = json.loads(out.read_text())
        assert data["beans"]["annBean"] == {
            "fqcn": "com.AnnBean",
            "scope": "session",
            "source": "jsf-annotation",
        }
        assert data["beans"]["xmlBean"]["source"] == "jsf"
        assert data["metadata"]["counts"] == {"jsf": 1, "jsf-annotation": 1, "spring": 0}

    def test_faces_config_overrides_the_annotation(self, tmp_path, monkeypatch):
        web_inf = tmp_path / "WebContent" / "WEB-INF"
        web_inf.mkdir(parents=True)
        self._faces_config(web_inf / "faces-config.xml", "dup", "com.FromXml")
        self._web_xml(web_inf, "faces-config.xml")
        src = tmp_path / "src"
        self._annotated(src, "com/Dup.java", """\
            package com;

            @ManagedBean(name = "dup")
            @RequestScoped
            public class Dup {
            }
        """)
        out = tmp_path / "beans.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "bean-registry",
                "--web-xml", str(web_inf / "web.xml"),
                "--source-roots", str(src),
                "--output", str(out),
            ],
        )
        br_main()
        data = json.loads(out.read_text())
        assert data["beans"]["dup"]["fqcn"] == "com.FromXml"
        assert data["beans"]["dup"]["source"] == "jsf"
        assert data["metadata"]["collisions"] == [
            {"name": "dup", "sources": ["jsf", "jsf-annotation"], "winner": "jsf"}
        ]

    def test_source_roots_alone_is_enough(self, tmp_path, monkeypatch):
        src = tmp_path / "src"
        self._annotated(src, "com/Only.java", """\
            package com;

            @ManagedBean(name = "only")
            public class Only {
            }
        """)
        out = tmp_path / "beans.json"
        monkeypatch.setattr(
            "sys.argv",
            ["bean-registry", "--source-roots", str(src), "--output", str(out)],
        )
        br_main()
        data = json.loads(out.read_text())
        assert data["beans"]["only"]["source"] == "jsf-annotation"

    def test_no_inputs_at_all_still_exits_1(self, tmp_path, monkeypatch):
        web_inf = tmp_path / "WEB-INF"
        web_inf.mkdir(parents=True)
        (web_inf / "web.xml").write_text('<?xml version="1.0"?><web-app/>')
        monkeypatch.setattr(
            "sys.argv", ["bean-registry", "--web-xml", str(web_inf / "web.xml")]
        )
        with pytest.raises(SystemExit) as exc:
            br_main()
        assert exc.value.code == 1
```

If the `javax.faces.CONFIG_FILES` context-param is not how `parse_web_xml` finds a
faces-config, read `python/org/mojo/tools/j2ee/jspmap/web_xml_parser.py` and follow whatever
it actually does, and check `python/j2ee/jspmap/tests/test_web_xml_parser.py` for a working
`web.xml` to copy.

- [ ] **Step 10: Run the CLI tests to verify they fail**

```bash
uv run pytest tests/test_bean_registry.py -q -k SourceRootsCli
```

Expected: FAIL — `unrecognized arguments: --source-roots`.

- [ ] **Step 11: Wire `main`**

In `python/org/mojo/tools/j2ee/bean_registry.py`, add the import:

```python
from org.mojo.tools.j2ee.jspmap.annotation_bean_map import AnnotationBeanResolver
```

Add the argument after `--spring-configs`:

```python
    parser.add_argument(
        "--source-roots",
        help="Comma-separated Java source roots to scan for @ManagedBean annotations",
    )
```

Replace the guard at lines 86-87:

```python
    source_roots: list[Path] = (
        [Path(p.strip()) for p in args.source_roots.split(",") if p.strip()]
        if args.source_roots
        else []
    )

    if not args.web_xml and not explicit_spring and not source_roots:
        parser.error(
            "at least one of --web-xml, --spring-configs or --source-roots is required"
        )
```

Replace lines 100-127 — the "no configs" exit, the two resolver calls, the collision set and
the `build_output` call — with:

```python
    if faces_config_path == "" and not all_spring and not source_roots:
        print("Error: no JSF or Spring configs and no source roots found", file=sys.stderr)
        sys.exit(1)

    sources: Sources = [
        (
            "jsf",
            JsfBeanResolver(faces_config_path).resolve()
            if isinstance(faces_config_path, Path)
            else {},
        ),
        ("jsf-annotation", AnnotationBeanResolver(source_roots).resolve()),
        ("spring", SpringBeanResolver(all_spring).resolve() if all_spring else {}),
    ]

    collisions = find_collisions(sources)
    merged = merge_beans(sources)

    out = build_output(
        merged=merged,
        sources=sources,
        collisions=collisions,
        web_xml_path=str(args.web_xml) if args.web_xml else "",
        faces_config_path=str(faces_config_path) if faces_config_path else "",
        spring_config_paths=[str(p) for p in all_spring],
        source_root_paths=[str(p) for p in source_roots],
    )
```

All three sources are always in `sources`, empty or not, so `counts` always has all three
keys — that is what `test_annotated_bean_reaches_the_registry` asserts.

- [ ] **Step 12: Run the whole Python suite**

```bash
uv run pytest tests/ j2ee/tests/ j2ee/jspmap/tests/ -q
```

Expected: PASS. If `j2ee/jspmap/tests/test_jspmap_recurse.py:172-173` fails, it hardcodes a
registry fixture with `jsf_count`/`spring_count` in its metadata. `jspmap` reads only
`beans[*].fqcn` and `beans[*].scope`, so update the fixture to `"counts": {"jsf": 1}`.

- [ ] **Step 13: Commit**

```bash
cd /home/dev/code/jbt-annotation-bean-registry
git add python/org/mojo/tools/j2ee/bean_registry.py python/tests/test_bean_registry.py
git commit --no-verify -m "feat(j2ee): bean-registry merges three sources by priority

--source-roots adds annotation-declared beans. Precedence is a table, not the
argument order of a dict union: jsf, then jsf-annotation, then spring, so
faces-config keeps overriding an annotation on the same name.

Schema: bean entries gain source: jsf-annotation; metadata.jsf_count and
spring_count are replaced by metadata.counts; collisions become objects naming
the sources and the winner, since with three sources the name alone no longer
says what happened."
```

---

### Task 4: `jspmap` writes the bindings it could not resolve

**Files:**
- Modify: `python/org/mojo/tools/j2ee/jspmap/jspmap.py:195-228` (`_graft_action`), `:277-400` (`run`), `:403-490` (`main`)
- Test: `python/j2ee/jspmap/tests/test_jspmap_unresolved_beans.py`

**Interfaces:**
- Consumes: nothing from Tasks 1-3. Independent; can be done in any order relative to them.
- Produces: `run(..., unresolved_output: Path | None = None)`; CLI flag `--unresolved-output`; the JSON file Task 5 points at, shape `{"unresolved": [{"jsp", "el", "bean_name"}], "metadata": {"total_el_actions", "unresolved_count"}}`.

The bug: `jspmap.py:206-209` returns on `bean is None` before creating any node, edge, or
diagnostic. `_assert_resolvable_on_seeded`, which fills `metadata.unresolved_actions`, only
runs when the bean *was* found (line 227). So across the DEMO corpus 22,562 of 34,676 EL
actions vanish while `jspmap` reports "2 of 883 did not resolve".

`_graft_action` gets a list to append to, matching how `nodes`, `calls` and `visited` are
already passed.

- [ ] **Step 1: Write the failing tests**

Create `python/j2ee/jspmap/tests/test_jspmap_unresolved_beans.py`:

```python
"""Tests for jspmap's inventory of EL rooted at a bean the registry does not have.

A different bucket from metadata.unresolved_actions: that one is a bean the registry HAS
whose member the call graph cannot account for. This one is a bean the registry never heard
of, which until now produced no diagnostic at all.
"""

import json

from org.mojo.tools.j2ee.jspmap.jspmap import run


def _registry(tmp_path, beans):
    path = tmp_path / "beans.json"
    path.write_text(json.dumps({"beans": beans}))
    return path


def _call_graph(tmp_path, callees=None):
    path = tmp_path / "cg.json"
    path.write_text(json.dumps({"callees": callees or {}}))
    return path


def _view(jsp_dir, name, body):
    jsp_dir.mkdir(parents=True, exist_ok=True)
    (jsp_dir / name).write_text(body)


class TestUnresolvedBeans:
    def test_unknown_bean_is_listed(self, tmp_path):
        jsps = tmp_path / "web"
        _view(jsps, "a.xhtml", '<h:inputText value="#{varRow.field}"/>')
        out = tmp_path / "unresolved.json"
        run(
            jsps=jsps,
            call_graph_path=_call_graph(tmp_path),
            bean_registry=_registry(tmp_path, {}),
            on_unresolved="skip",
            unresolved_output=out,
        )
        data = json.loads(out.read_text())
        assert data["unresolved"] == [
            {"jsp": "a.xhtml", "el": "#{varRow.field}", "bean_name": "varRow"}
        ]

    def test_metadata_counts(self, tmp_path):
        jsps = tmp_path / "web"
        _view(
            jsps,
            "a.xhtml",
            '<h:inputText value="#{one.f}"/><h:inputText value="#{two.f}"/>',
        )
        out = tmp_path / "unresolved.json"
        run(
            jsps=jsps,
            call_graph_path=_call_graph(tmp_path),
            bean_registry=_registry(tmp_path, {}),
            on_unresolved="skip",
            unresolved_output=out,
        )
        data = json.loads(out.read_text())
        assert data["metadata"]["total_el_actions"] == 2
        assert data["metadata"]["unresolved_count"] == 2

    def test_known_bean_is_not_listed(self, tmp_path):
        jsps = tmp_path / "web"
        _view(jsps, "a.xhtml", '<h:inputText value="#{known.field}"/>')
        out = tmp_path / "unresolved.json"
        run(
            jsps=jsps,
            call_graph_path=_call_graph(tmp_path),
            bean_registry=_registry(
                tmp_path, {"known": {"fqcn": "com.Known", "scope": "request"}}
            ),
            on_unresolved="skip",
            unresolved_output=out,
        )
        assert json.loads(out.read_text())["unresolved"] == []

    def test_no_output_path_writes_nothing(self, tmp_path):
        jsps = tmp_path / "web"
        _view(jsps, "a.xhtml", '<h:inputText value="#{varRow.field}"/>')
        result = run(
            jsps=jsps,
            call_graph_path=_call_graph(tmp_path),
            bean_registry=_registry(tmp_path, {}),
            on_unresolved="skip",
        )
        assert not list(tmp_path.glob("unresolved*.json"))
        assert result["nodes"]

    def test_graph_is_unchanged_by_the_new_argument(self, tmp_path):
        jsps = tmp_path / "web"
        _view(jsps, "a.xhtml", '<h:inputText value="#{varRow.field}"/>')
        args = dict(
            jsps=jsps,
            call_graph_path=_call_graph(tmp_path),
            bean_registry=_registry(tmp_path, {}),
            on_unresolved="skip",
        )
        without = run(**args)
        with_output = run(**args, unresolved_output=tmp_path / "u.json")
        assert without == with_output
```

- [ ] **Step 2: Run the tests to verify they fail**

```bash
cd /home/dev/code/jbt-annotation-bean-registry/python
uv run pytest j2ee/jspmap/tests/test_jspmap_unresolved_beans.py -q
```

Expected: FAIL — `TypeError: run() got an unexpected keyword argument 'unresolved_output'`.

- [ ] **Step 3: Record the drop in `_graft_action`**

In `python/org/mojo/tools/j2ee/jspmap/jspmap.py`, add a parameter to `_graft_action`'s
signature (after `visited: set[str]`):

```python
    unresolved_beans: list[dict],
```

and replace lines 206-212:

```python
    bean = bean_map.get(action.bean_name)

    jsp_key = _jsp_node_key(action.jsp)
    nodes[jsp_key] = _make_jsp_node(action.jsp)

    if bean is None:
        # No node, no edge -- and until this list existed, no record either. A great many of
        # these are dataTable `var` aliases, which are not beans and never will be; the rest
        # are beans the registry does not have. Telling those apart is a consumer's job.
        unresolved_beans.append(
            {"jsp": action.jsp, "el": action.el, "bean_name": action.bean_name}
        )
        return
    if not action.member:
        return
```

- [ ] **Step 4: Collect and write in `run`**

Add the parameter to `run`'s signature after `on_unresolved: str = "error"`:

```python
    unresolved_output: Path | None = None,
```

Append to `run`'s docstring:

```
    `unresolved_output`, when given, is a path to write the EL bindings whose *bean* the
    registry does not have. Those never reached `unresolved_actions` -- that inventory is for
    a bean the registry has whose member the call graph cannot account for -- so without this
    file they leave no trace at all.
```

Before the graft loop, next to `unresolved: list[dict] = []` (line 359):

```python
    unresolved_beans: list[dict] = []
```

Pass it as the last argument of the `_graft_action(...)` call (after `visited`):

```python
                visited,
                unresolved_beans,
```

After the `if unresolved:` block (line 390-397) and before the final `log.info`:

```python
    if unresolved_output is not None:
        unresolved_output.parent.mkdir(parents=True, exist_ok=True)
        unresolved_output.write_text(
            json.dumps(
                {
                    "unresolved": unresolved_beans,
                    "metadata": {
                        "total_el_actions": len(el_actions),
                        "unresolved_count": len(unresolved_beans),
                    },
                },
                indent=2,
            )
        )
        log.info(
            "%d of %d EL action(s) rooted at a bean the registry does not have; written to %s",
            len(unresolved_beans),
            len(el_actions),
            unresolved_output,
        )
```

- [ ] **Step 5: Add the CLI flag**

After the `--on-unresolved` argument (line 464):

```python
    parser.add_argument(
        "--unresolved-output",
        dest="unresolved_output",
        type=Path,
        help="Write the EL bindings whose bean is absent from the registry to this file. "
        "Those are dropped silently otherwise, and are a different bucket from "
        "metadata.unresolved_actions.",
    )
```

And in the `run(...)` call at lines 470-479, after `on_unresolved=args.on_unresolved,`:

```python
            unresolved_output=args.unresolved_output,
```

- [ ] **Step 6: Run the tests to verify they pass**

```bash
uv run pytest j2ee/jspmap/tests/test_jspmap_unresolved_beans.py -q
```

Expected: PASS, 5 tests.

- [ ] **Step 7: Run the whole Python suite**

```bash
uv run pytest tests/ j2ee/tests/ j2ee/jspmap/tests/ -q
```

Expected: PASS. `_graft_action` has other callers in `test_jspmap.py` and
`test_jspmap_recurse.py` only through `run`, so the new parameter should not reach them — if
a test calls `_graft_action` directly, pass it a fresh `[]`.

- [ ] **Step 8: Commit**

```bash
cd /home/dev/code/jbt-annotation-bean-registry
git add python/org/mojo/tools/j2ee/jspmap/jspmap.py \
        python/j2ee/jspmap/tests/test_jspmap_unresolved_beans.py
git commit --no-verify -m "feat(jspmap): --unresolved-output inventories EL whose bean is unknown

_graft_action returned on bean is None before creating any node, edge or
diagnostic, and unresolved_actions only ever saw bindings whose bean WAS found.
So 22,562 of 34,676 EL actions in the DEMO corpus vanished while jspmap
reported '2 of 883 did not resolve'. Now they are written to a file.

Off unless the flag is given; the graph is byte-identical either way."
```

---

### Task 5: `trace_pipeline.views` passes source roots and keeps the new artifact

**Files:**
- Modify: `<trace-pipeline>/views.py:53-73` (`empty_registry`), `:76-87` (`registry_command`), `:90-105` (`jspmap_command`), `:108-117` (`registry`), `:120-143` (`run`), and the module docstring
- Modify: `<trace-pipeline>/README.md`

**Interfaces:**
- Consumes: `--source-roots` and the `counts` metadata key from Task 3; `--unresolved-output` from Task 4.
- Produces: `$TRACE_OUT/views/<app>.unresolved-el.json`, a third artifact from the `views` stage.

**This is a different repository with other work in progress.** `git add` only the two files
named above.

The source roots come from the scope record's `module_dirs`, which `run` already has in
`record` — `views.py:120` takes it as a parameter. Nothing new needs reading.

- [ ] **Step 1: Pass the source roots and the new output path**

Replace `registry_command` (lines 76-87):

```python
def registry_command(web_xml, source_roots, out):
    return [
        "uv",
        "run",
        "python",
        "-m",
        "org.mojo.tools.j2ee.bean_registry",
        "--web-xml",
        web_xml,
        "--source-roots",
        ",".join(source_roots),
        "--output",
        str(out),
    ]
```

Replace `jspmap_command` (lines 90-105):

```python
def jspmap_command(content, beans, cg, out, unresolved):
    return [
        "uv",
        "run",
        "jspmap",
        "--jsp-dir",
        content,
        "--beans",
        str(beans),
        "--call-graph",
        str(cg),
        "--on-unresolved",
        "skip",
        "--unresolved-output",
        str(unresolved),
        "--output",
        str(out),
    ]
```

Replace `registry` (lines 108-117):

```python
def registry(app, web_xml, source_roots, layout):
    """Write the bean registry, whether bean-registry could produce one or not."""
    path = layout.out("views", app + ".beans.json")
    command = registry_command(web_xml, source_roots, path)
    if subprocess.run(command, cwd=jbt_python()).returncode:
        # flush: the next thing to write to this terminal is jspmap, and an unflushed line
        # would appear after everything the subprocess printed.
        print("%s: no managed beans -- continuing with an empty registry" % app, flush=True)
        with open(path, "w") as f:
            json.dump(empty_registry(web_xml), f, indent=2)
    return path
```

In `run` (lines 139-143):

```python
    beans = registry(app, web_xml, record.get("module_dirs") or [], layout)
    out = layout.out("views", app + ".views.json")
    unresolved = layout.out("views", app + ".unresolved-el.json")
    code = subprocess.run(
        jspmap_command(content, beans, cg, out, unresolved), cwd=jbt_python()
    ).returncode
    if code:
        sys.exit(code)
```

- [ ] **Step 2: Match `empty_registry` to the new schema**

Replace lines 63-73 (the returned dict) so the fallback registry has the same metadata shape
`bean-registry` now writes:

```python
    return {
        "beans": {},
        "metadata": {
            "tool": "trace_pipeline.views",
            "web_xml": web_xml,
            "counts": {"jsf": 0, "jsf-annotation": 0, "spring": 0},
            "collision_count": 0,
            "collisions": [],
        },
    }
```

Also update the docstring at lines 56-58, which says the fallback fires for applications with
"neither a faces-config nor a Spring context" — add that a source root with no `@ManagedBean`
in it is now a third way to reach the same place, and that all 28 applications taking this
path today are exactly that.

- [ ] **Step 3: Update the module docstring**

At lines 5-7 and 20-21, replace the two-artifact description:

```
Two stages, both from java-bytecode-tools: bean-registry reads web.xml, follows it to
faces-config.xml and to any Spring context, scans the application's own source roots for
@ManagedBean annotations, and emits managed-bean-name -> FQCN; jspmap parses every view's EL
and grafts each binding onto the call graph.
```

```
Input:   $TRACE_IN/cg/<app>.json, which cics-path builds and keeps
Output:  $TRACE_OUT/views/<app>.beans.json, <app>.views.json and <app>.unresolved-el.json
```

Add a paragraph after the `--on-unresolved skip` one, on the third artifact:

```
--unresolved-output, because a binding whose *bean* the registry does not have never reached
metadata.unresolved_actions at all: jspmap dropped it before any diagnostic. Corpus-wide that
was 22,562 of 34,676 EL actions, so the file is the only account of what the view map does
not cover. Many of its entries are dataTable `var` aliases, which are not beans.
```

- [ ] **Step 4: Run one application end to end**

```bash
cd <trace-pipeline>
uv run views demoapp
```

Expected: exits 0, and

```bash
cd <trace-pipeline-output>/views
python3 -c "
import json
app='demoapp'
b=json.load(open(app+'.beans.json'))
print('counts', b['metadata']['counts'])
print('annotated', sum(1 for v in b['beans'].values() if v['source']=='jsf-annotation'))
print('XYOrderMasterMB ->', b['beans'].get('XYOrderMasterMB'))
u=json.load(open(app+'.unresolved-el.json'))
print('unresolved', u['metadata'])
"
```

Expected: 6 beans tagged `jsf-annotation`; `XYOrderMasterMB` present with fqcn
`demo.app.managedBean.XYOrderMasterMB` and source `jsf-annotation`;
`unresolved_count` around 307, down from the 682 measured before the change — the difference
is the 375 bindings rooted at the three annotated beans this application binds.

- [ ] **Step 5: Update the trace README**

In `<trace-pipeline>/README.md`:

- The wiring diagram (around line 35): stage 3 `views` now writes three files, and its
  "reads" column gains the application's `module_dirs`.
- The stage table (line 66): `views` reads `scope/apps.json` web root **and `module_dirs`**,
  `cg/<app>.json`; writes `views/<app>.{beans,views,unresolved-el}.json`.
- The artifact list (around line 235): add
  `views/<app>.unresolved-el.json    EL whose bean the registry does not have`.
- The `views` prose section (around line 119): say that `bean-registry` also scans the
  application's source roots for `@ManagedBean`, since faces-config is not the only way a JSF
  2 bean registers.

- [ ] **Step 6: Commit — only these two files**

```bash
cd <trace-pipeline-repo>
git add <trace-pipeline>/views.py <trace-pipeline>/README.md
git status --porcelain   # confirm nothing else is staged
git commit -m "feat(trace): views passes source roots to bean-registry, keeps unresolved EL

bean-registry now reads @ManagedBean from the application's module_dirs, which
scope/apps.json already records, so annotation-declared managed beans reach the
registry and jspmap can resolve bindings rooted at them.

Third artifact: views/<app>.unresolved-el.json. A binding whose bean the
registry lacks never reached metadata.unresolved_actions -- jspmap dropped it
before any diagnostic -- so 22,562 of 34,676 EL actions were unaccounted for."
```

---

### Task 6: Re-run the affected stages over the corpus

**Files:** none. Regenerates gitignored artifacts under `<trace-pipeline-output>/`.

**Interfaces:**
- Consumes: everything above.
- Produces: rebuilt `views/`, `map/` and `corpus-map.json`.

Only two stages read beans. `gen-scope`, `buildcg` (the call graph is an *input* to `views`),
`cics-program-resolve` with its ~80 MB DDG, and `join-non-el-methods` are all untouched —
`views` and `join-el-methods` are console scripts taking application ids, so `cics-path-corpus`
is not used and the DDG is never rebuilt.

- [ ] **Step 1: Record the before state**

```bash
cd <trace-pipeline-output>
python3 -c "
import json, glob
nodes = calls = 0
for f in glob.glob('views/*.views.json'):
    d = json.load(open(f)); nodes += len(d['nodes']); calls += len(d['calls'])
print('views:', len(glob.glob('views/*.views.json')), 'nodes:', nodes, 'edges:', calls)
print('map:', len(glob.glob('map/*.json')))
" | tee /tmp/trace-before.txt
```

- [ ] **Step 2: Re-run the two stages**

```bash
cd <trace-pipeline>
uv run views 2>&1 | tail -5
uv run join-el-methods 2>&1 | tail -5
```

Expected: both exit 0. `views` takes roughly three minutes — 2.2s on the largest
application, 82 with view maps.

- [ ] **Step 3: Rebuild the corpus index**

```bash
uv run cics-path-corpus-aggregate
uv run cics-path-corpus-aggregate-report --markdown
```

- [ ] **Step 4: Check the result against the measurements this change was designed from**

```bash
cd <trace-pipeline-output>
python3 -c "
import json, glob
ann = apps = 0
for f in glob.glob('views/*.beans.json'):
    b = json.load(open(f))['beans']
    n = sum(1 for v in b.values() if v.get('source') == 'jsf-annotation')
    ann += n
    apps += 1 if n else 0
print('annotated beans registered:', ann, 'in', apps, 'applications')
tot = unres = 0
for f in glob.glob('views/*.unresolved-el.json'):
    m = json.load(open(f))['metadata']
    tot += m['total_el_actions']; unres += m['unresolved_count']
print('EL actions:', tot, 'still unresolved:', unres)
"
cat /tmp/trace-before.txt
```

Expected, against the pre-change measurements in the spec:

- annotated beans registered: **330**, in **42** applications
- EL actions: **34,676**; still unresolved: about **12,241** — the 22,562 that were dropped,
  less the 10,321 rooted at an annotated bean. The remainder is 10,321 dataTable `var`
  aliases and 1,920 unknowns, neither of which this change addresses.
- nodes and edges in `views/*.views.json` both up substantially from
  `/tmp/trace-before.txt`.

A materially different number means the resolver is finding a different set than the probe
did; do not adjust the expectation to match the output. Compare
`views/<app>.beans.json` against `AnnotationBeanResolver` run by hand on that application's
`module_dirs` and find out which one is wrong.

- [ ] **Step 5: Spot-check the binding this change was traced from**

```bash
cd <trace-pipeline-output>
python3 -c "
import json
d = json.load(open('views/demoapp.views.json'))
els = [n['expression'] for n in d['nodes'].values()
       if n.get('node_type') == 'el_expression' and 'XYZ12Dto' in n.get('expression', '')]
print(len(els), 'XYZ12Dto bindings; e.g.', els[:3])
"
```

Expected: non-empty, including `#{XYOrderMasterMB.XYZ12Dto.FLD}` — the "Example Input
Field" input at `XYRegistrationView.xhtml:417-420`, which resolved to nothing before this
change.

- [ ] **Step 6: Report, do not commit**

Nothing here is tracked; `build/` is gitignored. Report the before/after numbers and any
application whose `views` run failed.

---

## Notes for the executor

**Task order.** 1 → 2 → 3 → 5 → 6 is the dependency chain. Task 4 is independent of 1-3 and
can be done any time before Task 5, which uses its flag.

**The `--no-verify` commits are deliberate.** `run-all-tests.sh` fails on `main` at
`cfg_lookup.load_callgraph_index`, which no task here touches. Each task names the Python
tests that judge it; run those.

**Do not weaken a test to make it pass.** Every expected number in Tasks 2, 5 and 6 was
measured against the real corpus before the plan was written. A mismatch is information about
the implementation, not about the expectation.
