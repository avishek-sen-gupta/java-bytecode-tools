# java-src-cfg: Class-Scoped Method Lookup — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `java-src-cfg` resolve a `(class, method)` to the RIGHT class's declaration, instead of the first same-named declaration anywhere in the file.

**Architecture:** Two pure helpers (`_class_chain`, `_class_matches`) scope method selection by class; the three lookup entry points thread the class through. `build_method_cfg` fails loud on residual ambiguity instead of silently picking the first match. A separate two-line fix lets the UI resolve a nested class to its top-level source file.

**Tech Stack:** Python 3.13, tree-sitter (`tree_sitter_java`), pytest.

**Spec:** `docs/superpowers/specs/2026-07-15-java-src-cfg-class-scoped-method-lookup-design.md` (immutable — do not modify).

## Global Constraints

- **Pre-commit hook runs the FULL Java + Python + E2E suite, plus pyright and the formatters.** NEVER bypass with `--no-verify`.
- **Read `git diff --cached --name-only` before every commit.** Stage only the files the task touches.
- **Python style (binding):** functional; comprehensions over mutating loops where natural; no `None` checks and **no `Optional` in type hints** — use the null-object pattern. **Local pre-existing exception:** this file uses `Node | None` from tree-sitter's API and `assert x is not None` after `child_by_field_name`; match that, do not refactor it.
- **`black`-formatted; pyright-clean** (`cd python && uv run pyright org db_index tests j2ee` reports 0 errors).
- **TDD is mandatory.** Write the failing test, RUN it, confirm it fails **for the stated reason**, then implement. State the observed RED in your report.
- **A gate that cannot fail is not a gate.** The fail-loud error path MUST be seen firing before it is trusted.
- **Do not weaken or delete any existing test.** `python/tests/test_java_src_cfg.py` is large and green; every pre-existing test must still pass.
- **`class_name=""` means UNSCOPED** (match every class), preserving every existing caller's behaviour. This is the null-object default that keeps the change additive.

## Verified facts (measured — do not re-derive)

- `tree_sitter` `Node` exposes `.parent`. Walking up from a `method_declaration`/`constructor_declaration` yields its ancestor chain; the enclosing named classes are `class_declaration` / `record_declaration` / `enum_declaration` / `interface_declaration` nodes, each with a `name` field.
- **Anonymous classes:** a method inside `new Runnable(){ void run(){} }` has an `object_creation_expression` ancestor encountered BEFORE any named `class_declaration`. Such a method is NOT addressable by a class name and must never match one. (A plain `new Foo()` with no body cannot contain a method, so encountering `object_creation_expression` while walking UP from a method always means an anonymous class boundary.)
- `_find_method` is **test-only** — its only references are in `test_java_src_cfg.py`. No production caller.
- The class string reaching `find_source_file` is bytecode-form from call-graph signatures, using `$` for nesting (`com.example.Outer$Inner`).

## Existing code (exact, to be modified)

`python/org/mojo/tools/java_src_cfg.py`:
- `_find_all_methods(root, method_name)` @183 — DFS; `<init>` matches all `constructor_declaration`, else name match. Recurses `_find_all_methods(child, method_name)`.
- `_find_method(root, method_name)` @202 — returns `matches[0]` or None.
- `find_method_overload_lines(root, method_name)` @208 — `sorted(m.start_point[0]+1 ...)`.
- `build_method_cfg(root, source, class_name, method_name, line_hint=0)` @1085 — `class_name` used only in `builder.to_cfg(class_name, method_name)`; selection is `_find_all_methods(root, method_name)`; `line_hint>0` picks the match at that line else `matches[0]`.
- CLI @1152: `--method ... help="Method name (first match)"`; @1166 `build_method_cfg(tree.root_node, source, args.class_name, args.method, args.line)`.

`ui/cfg_lookup.py`:
- `find_source_file(source_root, cls)` @100 — `suffix = cls.replace(".", "/") + ".java"`.
- `find_overload_lines(source_file, cls, method)` @137 — calls `_overload_lines(tree.root_node, method)` (drops `cls`).

---

## Task 1: `_class_chain`, `_class_matches`, and class-scoped `_find_all_methods`

**Files:**
- Modify: `python/org/mojo/tools/java_src_cfg.py` (add two helpers before `_find_all_methods` @183; add `class_name` param to `_find_all_methods`)
- Test: `python/tests/test_java_src_cfg.py`

**Interfaces produced (later tasks depend on these verbatim):**
- `_class_chain(node: Node) -> list[str]` — enclosing named-class chain, outermost-first (`["Outer","Inner"]`). Returns a chain containing the empty-string sentinel `""` when the node is inside an anonymous class, which `_class_matches` can never match.
- `_class_matches(requested: str, chain: list[str]) -> bool` — separator-agnostic (`.`==`$`), package-agnostic, trailing-segment match.
- `_find_all_methods(root: Node, method_name: str, class_name: str = "") -> list[Node]` — as today, filtered to declarations whose chain matches `class_name` (unfiltered when `class_name == ""`).

- [ ] **Step 1: Write the failing tests**

Add to `python/tests/test_java_src_cfg.py` (the file already imports from `org.mojo.tools.java_src_cfg` and parses source in tests — reuse `_parse` if present, else `Parser(Language(tsjava.language())).parse(src)`):

```python
class TestClassChain:
    def _root(self, src: str):
        import tree_sitter_java as tsjava
        from tree_sitter import Language, Parser

        return Parser(Language(tsjava.language())).parse(src.encode()).root_node

    def _ctor(self, root, inner_name: str):
        """The constructor_declaration whose enclosing class simple-name is inner_name."""
        from org.mojo.tools.java_src_cfg import _class_chain

        stack = [root]
        while stack:
            n = stack.pop()
            if n.type == "constructor_declaration" and _class_chain(n)[-1:] == [inner_name]:
                return n
            stack.extend(n.children)
        raise AssertionError(f"no ctor with innermost class {inner_name}")

    def test_top_level_class_chain(self):
        from org.mojo.tools.java_src_cfg import _class_chain

        root = self._root("class Outer { Outer(){} }")
        assert _class_chain(self._ctor(root, "Outer")) == ["Outer"]

    def test_nested_class_chain_is_outermost_first(self):
        from org.mojo.tools.java_src_cfg import _class_chain

        root = self._root("class Outer { static class Inner { Inner(){} } }")
        assert _class_chain(self._ctor(root, "Inner")) == ["Outer", "Inner"]

    def test_method_in_anonymous_class_has_the_unmatchable_sentinel(self):
        """A method inside `new Runnable(){...}` must NOT inherit the enclosing class's chain,
        or it would falsely match that class. The chain carries the "" sentinel."""
        from org.mojo.tools.java_src_cfg import _class_chain

        root = self._root(
            "class Outer { void m(){ Runnable r = new Runnable(){ public void run(){} }; } }"
        )
        stack = [root]
        run = None
        while stack:
            n = stack.pop()
            if n.type == "method_declaration":
                nm = n.child_by_field_name("name")
                if nm and nm.text and nm.text.decode() == "run":
                    run = n
                    break
            stack.extend(n.children)
        assert run is not None
        assert "" in _class_chain(run), "anonymous-class method must carry the unmatchable sentinel"


class TestClassMatches:
    def test_bare_simple_name_matches_innermost(self):
        from org.mojo.tools.java_src_cfg import _class_matches

        assert _class_matches("Inner", ["Outer", "Inner"])
        assert not _class_matches("Outer", ["Outer", "Inner"])

    def test_dollar_and_dot_are_equivalent(self):
        from org.mojo.tools.java_src_cfg import _class_matches

        assert _class_matches("Outer$Inner", ["Outer", "Inner"])
        assert _class_matches("Outer.Inner", ["Outer", "Inner"])

    def test_package_is_ignored(self):
        from org.mojo.tools.java_src_cfg import _class_matches

        assert _class_matches("com.example.Outer$Inner", ["Outer", "Inner"])
        assert _class_matches("com.example.Outer", ["Outer"])

    def test_anonymous_sentinel_never_matches(self):
        from org.mojo.tools.java_src_cfg import _class_matches

        assert not _class_matches("Outer", ["Outer", ""])
        assert not _class_matches("", ["Outer", ""])


class TestFindAllMethodsScoped:
    SRC = """
    class Outer {
      Outer() { outerInit(); }
      void run() { outerRun(); }
      static class Inner {
        Inner() { innerInit(); }
        void run() { innerRun(); }
      }
    }
    """

    def _root(self):
        import tree_sitter_java as tsjava
        from tree_sitter import Language, Parser

        return Parser(Language(tsjava.language())).parse(self.SRC.encode()).root_node

    def test_unscoped_returns_all_same_name(self):
        from org.mojo.tools.java_src_cfg import _find_all_methods

        assert len(_find_all_methods(self._root(), "<init>")) == 2  # both ctors
        assert len(_find_all_methods(self._root(), "run")) == 2

    def test_scoped_to_outer(self):
        from org.mojo.tools.java_src_cfg import _find_all_methods, _class_chain

        ms = _find_all_methods(self._root(), "<init>", "Outer")
        assert len(ms) == 1 and _class_chain(ms[0]) == ["Outer"]

    def test_scoped_to_inner(self):
        from org.mojo.tools.java_src_cfg import _find_all_methods, _class_chain

        ms = _find_all_methods(self._root(), "run", "Inner")
        assert len(ms) == 1 and _class_chain(ms[0]) == ["Outer", "Inner"]
```

- [ ] **Step 2: Run the tests, confirm they FAIL**

Run: `cd python && uv run pytest tests/test_java_src_cfg.py::TestClassChain tests/test_java_src_cfg.py::TestClassMatches tests/test_java_src_cfg.py::TestFindAllMethodsScoped -q`
Expected: FAIL — `ImportError: cannot import name '_class_chain'` (and `_class_matches`), and `_find_all_methods` rejects the 3rd positional arg.

- [ ] **Step 3: Implement the helpers and the parameter**

Insert before `_find_all_methods` (@183):

```python
# Class-like declarations that contribute a name to a method's enclosing chain.
_CLASS_LIKE = frozenset(
    {
        "class_declaration",
        "record_declaration",
        "enum_declaration",
        "interface_declaration",
    }
)


def _class_chain(node: Node) -> list[str]:
    """The simple names of `node`'s enclosing classes, outermost-first.

    `["Outer", "Inner"]` for a method/constructor in `Outer.Inner`. A method inside an
    ANONYMOUS class (`new Runnable(){ void run(){} }`) is not addressable by a class name; its
    chain carries the empty-string sentinel `""`, which `_class_matches` can never match --
    walking UP from a method, an `object_creation_expression` ancestor always means such a body.
    """
    chain: list[str] = []
    parent = node.parent
    while parent is not None:
        if parent.type == "object_creation_expression":
            chain.insert(0, "")  # anonymous boundary: unaddressable, nothing above can name it
            break
        if parent.type in _CLASS_LIKE:
            name_node = parent.child_by_field_name("name")
            chain.insert(0, name_node.text.decode() if name_node and name_node.text else "")
        parent = parent.parent
    return chain


def _class_matches(requested: str, chain: list[str]) -> bool:
    """True iff `chain`'s tail equals `requested`'s simple-name tail.

    Separator-agnostic (`.` == `$`) and package-agnostic: `Outer$Inner`, `Outer.Inner`, and a
    bare `Inner` all match `["Outer","Inner"]`; `Outer` matches `["Outer"]` but not
    `["Outer","Inner"]`. The `""` anonymous sentinel matches nothing (a real class name is never
    empty).
    """
    if "" in chain:
        return False
    wanted = [seg for seg in requested.replace("$", ".").split(".") if seg]
    if not wanted or len(wanted) > len(chain):
        return False
    return chain[-len(wanted) :] == wanted
```

Change `_find_all_methods`'s signature and filter:

```python
def _find_all_methods(root: Node, method_name: str, class_name: str = "") -> list[Node]:
    """DFS for all method/constructor declarations named method_name.

    `<init>` matches constructor_declaration nodes; otherwise matches method_declaration by name.
    When class_name is non-empty, a match is kept only if its enclosing-class chain matches it
    (see _class_matches); class_name="" keeps every match (unscoped -- the default preserves
    every existing caller).
    """
    results = []
    for child in root.children:
        matched = False
        if method_name == "<init>":
            if child.type == "constructor_declaration":
                matched = True
        elif child.type == "method_declaration":
            name_node = child.child_by_field_name("name")
            if name_node and name_node.text and name_node.text.decode() == method_name:
                matched = True
        if matched and (not class_name or _class_matches(class_name, _class_chain(child))):
            results.append(child)
        results.extend(_find_all_methods(child, method_name, class_name))
    return results
```

- [ ] **Step 4: Run the tests, confirm they PASS**

Run: `cd python && uv run pytest tests/test_java_src_cfg.py -q`
Expected: PASS — the new classes AND every pre-existing test (unscoped default is unchanged).

- [ ] **Step 5: Run the full suites and commit**

```bash
cd python && uv run black org tests && uv run pyright org db_index tests j2ee && uv run pytest -q --ignore=mutants
cd ../ui && uv run pytest -q
cd .. && ./test-fixtures/run-e2e.sh
git diff --cached --name-only   # READ IT
git add python/org/mojo/tools/java_src_cfg.py python/tests/test_java_src_cfg.py
git commit -m "feat(java-src-cfg): class-scoped method selection helpers

_class_chain walks a declaration's enclosing named-class ancestors (outermost-first);
_class_matches compares separator-agnostically (. == \$), package-agnostic, trailing-segment.
_find_all_methods gains an optional class_name filter; class_name=\"\" is unscoped, preserving
every existing caller.

A method inside an anonymous class carries the \"\" sentinel and matches no class name -- else
it would falsely attribute to the enclosing named class."
```

---

## Task 2: scope `build_method_cfg` (+ fail loud), the other entry points, and the CLI help

**Files:**
- Modify: `python/org/mojo/tools/java_src_cfg.py` (`build_method_cfg` @1085, `_find_method` @202, `find_method_overload_lines` @208, CLI `--method` help @1152)
- Test: `python/tests/test_java_src_cfg.py`

**Interfaces consumed:** `_find_all_methods(root, method, class_name)`, `_class_chain` (Task 1).
**Interfaces produced:**
- `_find_method(root, method_name, class_name="") -> Node | None`
- `find_method_overload_lines(root, method_name, class_name="") -> list[int]`
- `build_method_cfg` now scopes by its existing `class_name` argument and raises on ambiguity.

- [ ] **Step 1: Write the failing tests**

```python
class TestBuildMethodCfgIsClassScoped:
    """The headline bug: build_method_cfg ignored class_name for SELECTION (used it only as a
    label), so it built the first same-named declaration in the file. These assert it now builds
    the REQUESTED class's declaration."""

    SRC = """
    class Outer {
      Outer() { outerInit(); }
      void run() { outerRun(); }
      static class Inner {
        Inner() { innerInit(); }
        void run() { innerRun(); }
      }
    }
    """

    def _cfg(self, cls, method):
        import tree_sitter_java as tsjava
        from tree_sitter import Language, Parser
        from org.mojo.tools.java_src_cfg import build_method_cfg, cfg_to_json

        src = self.SRC.encode()
        root = Parser(Language(tsjava.language())).parse(src).root_node
        return cfg_to_json(build_method_cfg(root, src, cls, method))["trace"]

    def _body(self, trace):
        return [s["text"] for b in trace["blocks"] for s in b["stmts"]]

    def test_outer_constructor(self):
        assert self._body(self._cfg("Outer", "<init>")) == ["outerInit();"]

    def test_inner_constructor_is_not_the_outer_one(self):
        # THE bug: this returned outerInit() before.
        assert self._body(self._cfg("Inner", "<init>")) == ["innerInit();"]

    def test_qualified_inner_constructor(self):
        assert self._body(self._cfg("Outer.Inner", "<init>")) == ["innerInit();"]

    def test_outer_and_inner_run_are_distinct(self):
        assert self._body(self._cfg("Outer", "run")) == ["outerRun();"]
        assert self._body(self._cfg("Inner", "run")) == ["innerRun();"]

    def test_sibling_top_level_classes(self):
        import tree_sitter_java as tsjava
        from tree_sitter import Language, Parser
        from org.mojo.tools.java_src_cfg import build_method_cfg, cfg_to_json

        src = b"class A { void foo(){ aWork(); } } class B { void foo(){ bWork(); } }"
        root = Parser(Language(tsjava.language())).parse(src).root_node
        a = cfg_to_json(build_method_cfg(root, src, "A", "foo"))["trace"]
        b = cfg_to_json(build_method_cfg(root, src, "B", "foo"))["trace"]
        atext = [s["text"] for blk in a["blocks"] for s in blk["stmts"]]
        btext = [s["text"] for blk in b["blocks"] for s in blk["stmts"]]
        assert atext == ["aWork();"] and btext == ["bWork();"]

    def test_unknown_class_raises(self):
        import pytest

        with pytest.raises(ValueError, match="not found"):
            self._cfg("Nope", "<init>")


class TestBuildMethodCfgAmbiguityFailsLoud:
    """Real overloads in ONE class with no --line must FAIL LOUD, not silently pick the first."""

    SRC = """
    class Foo {
      void process(int n) { viaInt(); }
      void process(String s) { viaStr(); }
    }
    """

    def _build(self, line_hint=0):
        import tree_sitter_java as tsjava
        from tree_sitter import Language, Parser
        from org.mojo.tools.java_src_cfg import build_method_cfg, cfg_to_json

        src = self.SRC.encode()
        root = Parser(Language(tsjava.language())).parse(src).root_node
        return cfg_to_json(build_method_cfg(root, src, "Foo", "process", line_hint))["trace"]

    def test_ambiguous_without_line_raises_naming_both_lines(self):
        import pytest

        with pytest.raises(ValueError) as e:
            self._build()
        msg = str(e.value)
        # both overload declaration lines are named, and the fix is stated
        assert "--line" in msg
        assert msg.count(":") >= 1  # names candidate lines; exact format checked below
        assert "3" in msg and "4" in msg  # process(int) @ line 3, process(String) @ line 4

    def test_line_hint_selects_the_right_overload(self):
        body = [s["text"] for b in self._build(3)["blocks"] for s in b["stmts"]]
        assert body == ["viaInt();"]
        body = [s["text"] for b in self._build(4)["blocks"] for s in b["stmts"]]
        assert body == ["viaStr();"]


class TestOverloadLinesScoped:
    def test_overload_lines_are_scoped_to_the_class(self):
        import tree_sitter_java as tsjava
        from tree_sitter import Language, Parser
        from org.mojo.tools.java_src_cfg import find_method_overload_lines

        src = b"class Outer { Outer(){} static class Inner { Inner(){} } }"
        root = Parser(Language(tsjava.language())).parse(src).root_node
        # Unscoped: both constructor lines.
        assert len(find_method_overload_lines(root, "<init>")) == 2
        # Scoped to Inner: only Inner's constructor line.
        assert len(find_method_overload_lines(root, "<init>", "Inner")) == 1
```

- [ ] **Step 2: Run, confirm they FAIL for the stated reason**

Run: `cd python && uv run pytest tests/test_java_src_cfg.py::TestBuildMethodCfgIsClassScoped tests/test_java_src_cfg.py::TestBuildMethodCfgAmbiguityFailsLoud tests/test_java_src_cfg.py::TestOverloadLinesScoped -q`
Expected: FAIL — `test_inner_constructor_is_not_the_outer_one` asserts `["innerInit();"]` but gets `["outerInit();"]`; the ambiguity test does not raise (currently returns `matches[0]`).

- [ ] **Step 3: Implement**

`build_method_cfg` — scope by `class_name`, then the residual-ambiguity policy:

```python
def build_method_cfg(
    root: Node, source: bytes, class_name: str, method_name: str, line_hint: int = 0
) -> MethodCfg:
    """Build an intraprocedural CFG for class_name.method_name.

    Selection is scoped to class_name (see _class_matches): a same-named method in a different
    class -- nested, sibling, anonymous -- is not a candidate. With multiple candidates remaining
    (real overloads) and no line_hint, raises rather than silently picking the first: a plausible
    wrong CFG is worse than an error. line_hint selects the declaration at that line precisely.
    """
    matches = _find_all_methods(root, method_name, class_name)
    if not matches:
        raise ValueError(f"Method not found: {class_name}.{method_name}")
    if line_hint > 0:
        method_node = next(
            (m for m in matches if m.start_point[0] + 1 == line_hint), None
        )
        if method_node is None:
            raise ValueError(
                f"No {class_name}.{method_name} declaration starts at line {line_hint}"
            )
    elif len(matches) == 1:
        method_node = matches[0]
    else:
        lines = ", ".join(str(m.start_point[0] + 1) for m in matches)
        raise ValueError(
            f"{class_name}.{method_name} is ambiguous (declarations at lines {lines}); "
            f"pass --line <n> to select one"
        )
    body = method_node.child_by_field_name("body")
    assert body is not None, f"Method {method_name} has no body"
    builder = _Builder()
    entry = builder.new_block()
    ctx = _BuildContext(builder=builder, source=source)
    _build_stmts(_block_children(body), entry, ctx)
    return builder.to_cfg(class_name, method_name)
```

`_find_method` and `find_method_overload_lines` gain the optional param and thread it:

```python
def _find_method(root: Node, method_name: str, class_name: str = "") -> Node | None:
    """DFS for the first method/constructor named method_name (test-only helper)."""
    matches = _find_all_methods(root, method_name, class_name)
    return matches[0] if matches else None


def find_method_overload_lines(
    root: Node, method_name: str, class_name: str = ""
) -> list[int]:
    """Sorted declaration start lines for all overloads of class_name.method_name."""
    return sorted(m.start_point[0] + 1 for m in _find_all_methods(root, method_name, class_name))
```

CLI `--method` help (@1152): change `"Method name (first match)"` to
`"Method name; scoped to --class. If overloaded, pass --line to disambiguate."`

- [ ] **Step 4: Run, confirm PASS**

Run: `cd python && uv run pytest tests/test_java_src_cfg.py -q`
Expected: PASS — new classes and all pre-existing tests.

- [ ] **Step 5: VERIFY THE GUARD FIRES ON THE CLI (not just the unit)**

The ambiguity error is a guard; see it fire end to end.

```bash
cd /home/dev/code/java-bytecode-tools
cat > /tmp/Ambig.java <<'JAVA'
class Foo {
  void process(int n) {}
  void process(String s) {}
}
JAVA
uv run --project python java-src-cfg --source-file /tmp/Ambig.java --class Foo --method process; echo "exit=$?"
# EXPECT: non-zero exit, message naming lines 2 and 3 and telling the user to pass --line.
uv run --project python java-src-cfg --source-file /tmp/Ambig.java --class Foo --method process --line 2 >/dev/null; echo "with --line exit=$?"
# EXPECT: exit 0.
```

- [ ] **Step 6: Commit**

```bash
git diff --cached --name-only   # READ IT
git add python/org/mojo/tools/java_src_cfg.py python/tests/test_java_src_cfg.py
git commit -m "fix(java-src-cfg): build the requested class's method, not the first same-named one

build_method_cfg used class_name only as an output LABEL; selection was name-only across the
whole file, so (Inner, '<init>') built the OUTER constructor and labelled it Inner. Now selection
is scoped by class_name via _find_all_methods.

Residual ambiguity (real overloads in the class, no --line) now FAILS LOUD naming the candidate
lines, instead of silently returning matches[0]. The single-match common case is unchanged;
--line stays the precise override. find_method_overload_lines and the test-only _find_method
gain the same optional class_name."
```

---

## Task 3: UI reaches nested classes — `find_source_file` and `find_overload_lines`

**Files:**
- Modify: `ui/cfg_lookup.py` (`find_source_file` @100, `find_overload_lines` @137)
- Test: `ui/tests/test_cfg_lookup.py` (exists; else create alongside the other ui tests)

**Interfaces consumed:** `find_method_overload_lines(root, method, class_name)` (Task 2).

**Why:** a nested class arrives as `com.example.Outer$Inner`; `find_source_file` maps it to `Outer$Inner.java` (nonexistent). And `find_overload_lines` drops its `cls`, so the UI's overload picker mixes in other classes' same-named methods.

- [ ] **Step 1: Write the failing tests**

Add to `ui/tests/test_cfg_lookup.py`:

```python
class TestNestedClassSourceLookup:
    def test_nested_class_resolves_to_top_level_file(self, tmp_path):
        from pathlib import Path
        from cfg_lookup import find_source_file

        pkg = tmp_path / "com" / "example"
        pkg.mkdir(parents=True)
        (pkg / "Outer.java").write_text("package com.example; class Outer { static class Inner {} }")
        found = find_source_file(tmp_path, "com.example.Outer$Inner")
        assert found.name == "Outer.java"

    def test_plain_class_still_resolves(self, tmp_path):
        from pathlib import Path
        from cfg_lookup import find_source_file

        pkg = tmp_path / "com" / "example"
        pkg.mkdir(parents=True)
        (pkg / "Outer.java").write_text("package com.example; class Outer {}")
        assert find_source_file(tmp_path, "com.example.Outer").name == "Outer.java"


class TestOverloadLinesForwardsClass:
    def test_overload_picker_is_scoped_to_the_requested_class(self, tmp_path):
        from cfg_lookup import find_overload_lines

        f = tmp_path / "Outer.java"
        f.write_text("class Outer { Outer(){} static class Inner { Inner(){} } }")
        # Inner has exactly one constructor; the picker must not also list Outer's.
        assert len(find_overload_lines(f, "Outer.Inner", "<init>")) == 1
```

- [ ] **Step 2: Run, confirm FAIL**

Run: `cd ui && uv run pytest tests/test_cfg_lookup.py::TestNestedClassSourceLookup tests/test_cfg_lookup.py::TestOverloadLinesForwardsClass -q`
Expected: FAIL — `find_source_file` raises `FileNotFoundError` for `Outer$Inner` (looks for `Outer$Inner.java`); the overload test returns 2, not 1 (class dropped).

- [ ] **Step 3: Implement**

`find_source_file` — resolve from the top-level class (strip the nested tail at `$`):

```python
def find_source_file(source_root: Path, cls: str) -> Path:
    # A nested class (com.example.Outer$Inner) lives in its TOP-LEVEL class's file
    # (Outer.java), not Outer$Inner.java. Strip at the first `$`.
    top_level = cls.split("$", 1)[0]
    suffix = top_level.replace(".", "/") + ".java"
    matches = [p for p in source_root.rglob("*.java") if p.as_posix().endswith(suffix)]
    if not matches:
        raise FileNotFoundError(f"Source not found for class: {cls}")
    return matches[0]
```

`find_overload_lines` — forward `cls`:

```python
def find_overload_lines(source_file: Path, cls: str, method: str) -> list[int]:
    """Declaration start lines for method's overloads IN cls (not other classes in the file)."""
    source = source_file.read_bytes()
    tree = Parser(_JAVA_LANGUAGE).parse(source)
    return _overload_lines(tree.root_node, method, cls)
```

(Confirm the import alias at `ui/cfg_lookup.py:12` — `find_method_overload_lines as _overload_lines` — now accepts the third arg from Task 2.)

- [ ] **Step 4: Run, confirm PASS**

Run: `cd ui && uv run pytest -q`
Expected: PASS — new tests and all pre-existing ui tests.

- [ ] **Step 5: Run every suite and commit**

```bash
cd /home/dev/code/java-bytecode-tools
cd python && uv run pytest -q --ignore=mutants && uv run pyright org db_index tests j2ee
cd ../ui && uv run black . >/dev/null 2>&1; uv run pyright . 2>&1 | tail -1; uv run pytest -q
cd .. && ./test-fixtures/run-e2e.sh
git diff --cached --name-only   # READ IT — stage ONLY ui/cfg_lookup.py and its test
git add ui/cfg_lookup.py ui/tests/test_cfg_lookup.py
git commit -m "fix(cfg-ui): resolve nested classes to their top-level source, scope overload picker

find_source_file mapped com.example.Outer\$Inner -> Outer\$Inner.java (nonexistent), so the UI
died at source discovery before the class-scoped selector could run. Resolve from the top-level
class (strip at \$). find_overload_lines now forwards its cls to find_method_overload_lines, so
the overload picker lists only the requested class's overloads, not sibling classes' same-named
methods."
```

---

## Self-Review

**Spec coverage:**

| Spec requirement | Task |
|---|---|
| `_class_chain` (nesting chain, anonymous sentinel) | 1 |
| `_class_matches` (separator/package-agnostic, trailing) | 1 |
| `_find_all_methods` gains `class_name`, `""`=unscoped | 1 |
| `build_method_cfg` scopes by class | 2 |
| Fail loud on residual ambiguity, list lines | 2 |
| `line_hint` still precise | 2 |
| `_find_method` optional param (test-only) | 2 |
| `find_method_overload_lines` scoped | 2 |
| CLI `--method` help updated | 2 |
| `find_source_file` top-level resolution | 3 |
| UI `find_overload_lines` forwards class | 3 |
| Anonymous method not falsely matched | 1 (chain) + tested |
| Prove the fail-loud error fires | 2 (unit + CLI step 5) |

No gaps.

**Type consistency:** `_class_chain(node) -> list[str]`; `_class_matches(requested: str, chain: list[str]) -> bool`; `_find_all_methods(root, method_name, class_name="") -> list[Node]`; `_find_method(root, method_name, class_name="") -> Node | None`; `find_method_overload_lines(root, method_name, class_name="") -> list[int]`; `build_method_cfg(root, source, class_name, method_name, line_hint=0)` (signature unchanged, behaviour scoped); `find_source_file(source_root, cls) -> Path`; `find_overload_lines(source_file, cls, method) -> list[int]`. Consistent across tasks.

**Ordering:** Task 1 (pure helpers) has no dependencies; Task 2 consumes them; Task 3 consumes Task 2's scoped `find_method_overload_lines`. Each is independently testable and leaves the tool strictly better.

**No-`Optional` note:** the plan uses `Node | None` only where the file already does (`_find_method`), matching the stated local exception; new helpers return `list[str]` / `bool`, no `Optional`.
