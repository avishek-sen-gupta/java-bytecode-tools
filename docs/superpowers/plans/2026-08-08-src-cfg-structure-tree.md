# Source CFG Structure Tree Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `java-src-cfg` emit the source's own control-flow nesting — loops, ifs and switches,
with role-tagged entry blocks — as a `structure` tree alongside the existing flat CFG, so a trace
can be narrated against semantic constructs instead of bare blocks and edges.

**Architecture:** Unit 2 of the trace-explanation design. A construct stack on `_Builder`, opened
and closed by the existing `_build_if` / `_build_while` / `_build_for` / `_build_do_while` /
`_build_switch` functions, which already hold the exact block ids each role needs. Nesting falls out
of the stack. The existing `regions` field and its renderer are untouched.

**Tech Stack:** Python 3.13, tree-sitter (`tree_sitter_java`), pytest, uv.

**Spec:** `docs/superpowers/specs/2026-08-08-trace-explanation-design.md` (section "2.
`java-src-cfg`: structural regions")

## Global Constraints

- Run Python commands as `uv run --project python <cmd>`; tests as
  `uv run --project python pytest python/tests/test_java_src_cfg.py`.
- **`structure` is a new field. `regions` does not change, and neither does
  `java_src_cfg_to_dot.py`.** The spec called this "structural regions", but `add_region` claims
  blocks exclusively (`fresh = [bid for bid in block_ids if bid not in self._claimed]`) and
  `java_src_cfg_to_dot.render_dot` builds a flat `block → kind` dict, so a block can carry exactly
  one region kind. Nested constructs need a block to appear at several levels at once. Reusing
  `regions` would silently drop the outer construct and corrupt the DOT tags. The two representations
  answer different questions and stay separate.
- **A role maps to a single *entry block* id, not a span.** The builders already hold these ids in
  named local variables (`t_block`, `f_block`, `body_block`, `after`, `header`), so the role is exact
  rather than derived. Spans would have to be inferred from `blocks_from` snapshots, which is
  ambiguous for a condition that adds no new block. The fold only needs to know whether an arm was
  entered, which the entry block answers exactly.
- Project style (`CLAUDE.md`): functional core, imperative shell. `_Builder` is the established
  imperative shell for this module and is where the mutable construct stack belongs. No `None` in
  type hints, no `Optional`; use `""` / `[]` / `{}` as null objects.
- `structure` must be present in every CFG's JSON, even for a method with no control flow — a bare
  `{"kind": "method", "line": N, "parts": {}, "children": []}`. An absent field would force every
  consumer to branch.
- Formatter is Black, enforced by the pre-commit hook. Never `git commit --no-verify`.

## Output schema

Added to the `trace` object emitted by `cfg_to_json`:

```json
"structure": {
  "kind": "method", "line": 12, "parts": {}, "children": [
    { "kind": "loop:while", "line": 14,
      "parts": {"header": "B1", "body": "B2", "exit": "B7"},
      "children": [
        { "kind": "if", "line": 15,
          "parts": {"then": "B3", "else": "B4"}, "children": [] }
      ] }
  ]
}
```

`kind` is one of `method`, `if`, `switch`, `loop:while`, `loop:for`, `loop:do`. `line` is the source
line of the construct's keyword. `parts` maps a role to one block id. `children` are nested
constructs in source order.

## File Structure

- `python/org/mojo/tools/java_src_cfg.py` — **modify.** `CfgConstruct` dataclass, construct stack on
  `_Builder`, `open_construct` / `set_part` / `close_construct`, calls from the five `_build_*`
  functions, `structure` in `MethodCfg` and `cfg_to_json`.
- `python/tests/test_java_src_cfg.py` — **modify.** A `TestStructure` class.
- `docs/tools/java-src-cfg.md` — **modify** in Task 4, documenting the schema once it is complete.

---

### Task 1: Construct stack and the method root

**Files:**
- Modify: `python/org/mojo/tools/java_src_cfg.py`
- Test: `python/tests/test_java_src_cfg.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `@dataclass(frozen=True) class CfgConstruct` with fields
  `kind: str`, `line: int`, `parts: tuple[tuple[str, str], ...]`, `children: tuple["CfgConstruct", ...]`;
  `MethodCfg.structure: CfgConstruct`; `_Builder.open_construct(kind: str, line: int) -> None`,
  `_Builder.set_part(role: str, block_id: str) -> None`, `_Builder.close_construct() -> None`.

`parts` is a tuple of pairs rather than a dict so `CfgConstruct` stays hashable and frozen, matching
the other model classes. `cfg_to_json` converts it to a JSON object.

- [ ] **Step 1: Write the failing test**

Append to `python/tests/test_java_src_cfg.py`:

```python
# ── structure tree ────────────────────────────────────────────────────────────


class TestStructure:
    def _cfg(self, src: str, method: str = "m"):
        tree = _parse(src)
        return build_method_cfg(tree.root_node, src.encode(), "C", method)

    def test_a_method_with_no_control_flow_has_a_bare_method_root(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m() {\n"
            "    int x = 1;\n"
            "    foo(x);\n"
            "  }\n"
            "}\n"
        )
        assert cfg.structure.kind == "method"
        assert cfg.structure.line == 2
        assert cfg.structure.parts == ()
        assert cfg.structure.children == ()

    def test_structure_is_present_in_the_json_even_when_empty(self):
        cfg = self._cfg("class C {\n  void m() {\n    foo();\n  }\n}\n")
        structure = cfg_to_json(cfg)["trace"]["structure"]
        assert structure == {
            "kind": "method",
            "line": 2,
            "parts": {},
            "children": [],
        }

    def test_open_and_close_nest_constructs_on_the_stack(self):
        b = _Builder()
        b.open_construct("method", 1)
        b.open_construct("loop:while", 3)
        b.set_part("body", "B2")
        b.open_construct("if", 4)
        b.set_part("then", "B3")
        b.close_construct()
        b.close_construct()
        b.close_construct()

        root = b.to_cfg("C", "m").structure
        loop = root.children[0]
        assert (loop.kind, loop.line, loop.parts) == ("loop:while", 3, (("body", "B2"),))
        assert [c.kind for c in loop.children] == ["if"]
        assert loop.children[0].parts == (("then", "B3"),)

    def test_set_part_applies_to_the_innermost_open_construct(self):
        b = _Builder()
        b.open_construct("method", 1)
        b.open_construct("loop:for", 2)
        b.open_construct("if", 3)
        b.set_part("then", "B9")
        b.close_construct()
        b.set_part("body", "B4")
        b.close_construct()
        b.close_construct()

        loop = b.to_cfg("C", "m").structure.children[0]
        assert loop.parts == (("body", "B4"),)
        assert loop.children[0].parts == (("then", "B9"),)
```

Add `CfgConstruct` to the import block at the top of the test file.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --project python pytest python/tests/test_java_src_cfg.py::TestStructure -x`
Expected: FAIL at import — `cannot import name 'CfgConstruct'`.

- [ ] **Step 3: Add the model class**

In `java_src_cfg.py`, after `CfgRegion`:

```python
@dataclass(frozen=True)
class CfgConstruct:
    """A source control-flow construct and its nesting.

    Separate from CfgRegion because the two answer different questions. A region is a flat,
    non-overlapping claim used to tag a block with one kind; constructs nest, so one block sits
    inside a loop and an if at once. Merging them would make add_region's exclusive claim drop the
    outer construct.
    """

    kind: str  # "method", "if", "switch", "loop:while", "loop:for", "loop:do"
    line: int
    parts: tuple[tuple[str, str], ...] = ()  # role -> entry block id
    children: tuple["CfgConstruct", ...] = ()
```

and add the field to `MethodCfg`:

```python
    structure: CfgConstruct = CfgConstruct("method", 0)
```

- [ ] **Step 4: Add the construct stack to `_Builder`**

In `_Builder.__init__`, alongside the existing state:

```python
        self._construct_stack: list[dict] = []
        self._structure = CfgConstruct("method", 0)
```

and the three methods, after `add_region`:

```python
    def open_construct(self, kind: str, line: int) -> None:
        self._construct_stack.append(
            {"kind": kind, "line": line, "parts": [], "children": []}
        )

    def set_part(self, role: str, block_id: str) -> None:
        """Bind a role to its entry block on the innermost open construct."""
        self._construct_stack[-1]["parts"].append((role, block_id))

    def close_construct(self) -> None:
        frame = self._construct_stack.pop()
        node = CfgConstruct(
            frame["kind"],
            frame["line"],
            tuple(frame["parts"]),
            tuple(frame["children"]),
        )
        if self._construct_stack:
            self._construct_stack[-1]["children"].append(node)
        else:
            self._structure = node
```

Closing the outermost construct sets `_structure` rather than appending, so the method root is the
tree's root.

- [ ] **Step 5: Emit it from `to_cfg` and `cfg_to_json`**

In `_Builder.to_cfg`, pass the structure through:

```python
        return MethodCfg(
            class_name,
            method_name,
            blocks,
            tuple(self._edges),
            tuple(self._regions),
            self._structure,
        )
```

In `java_src_cfg.py`, add a serialiser beside the existing `_edge_json`:

```python
def _construct_json(c: CfgConstruct) -> dict:
    return {
        "kind": c.kind,
        "line": c.line,
        "parts": dict(c.parts),
        "children": [_construct_json(child) for child in c.children],
    }
```

and add to the `trace` dict built by `cfg_to_json`:

```python
        "structure": _construct_json(cfg.structure),
```

- [ ] **Step 6: Open and close the method root**

In `build_method_cfg`, wrap the body build. Find where the builder is created and `_build_stmts` is
called on the method body, and bracket it:

```python
    ctx.builder.open_construct("method", method_node.start_point[0] + 1)
    ...existing body build...
    ctx.builder.close_construct()
```

Read the surrounding function before editing — the exact variable names and the position of the
`_build_stmts` call must be preserved. The `open_construct` call must come before any `_build_*`
runs, or nested constructs will have no parent frame to attach to and `close_construct` will raise
`IndexError`.

- [ ] **Step 7: Run the tests to verify they pass**

Run: `uv run --project python pytest python/tests/test_java_src_cfg.py::TestStructure -x`
Expected: PASS, 4 tests.

- [ ] **Step 8: Run the whole module's tests**

Run: `uv run --project python pytest python/tests/test_java_src_cfg.py python/tests/test_java_src_cfg_to_dot.py`
Expected: PASS. `MethodCfg` gained a defaulted field, so positional construction elsewhere still
works; if a test constructs `MethodCfg` positionally with `regions` last, it is unaffected.

- [ ] **Step 9: Commit**

```bash
git add python/org/mojo/tools/java_src_cfg.py python/tests/test_java_src_cfg.py
git commit -m "feat(java-src-cfg): construct stack and method-root structure tree"
```

---

### Task 2: `if` constructs

**Files:**
- Modify: `python/org/mojo/tools/java_src_cfg.py` (`_build_if`)
- Test: `python/tests/test_java_src_cfg.py` (`TestStructure`)

**Interfaces:**
- Consumes: `open_construct` / `set_part` / `close_construct` from Task 1.
- Produces: `if` construct nodes with parts `then` and, when an `else` exists, `else`.

- [ ] **Step 1: Write the failing test**

Append to `TestStructure`:

```python
    def test_an_if_records_its_then_and_else_entry_blocks(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int x) {\n"
            "    if (x > 0) {\n"
            "      a();\n"
            "    } else {\n"
            "      b();\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        node = cfg.structure.children[0]
        assert node.kind == "if"
        assert node.line == 3
        roles = dict(node.parts)
        assert set(roles) == {"then", "else"}

        # The recorded blocks must be the real arms: the then-block holds a(), the else-block b().
        text_of = {b.id: [s["text"] for s in b.stmts] for b in cfg.blocks}
        assert text_of[roles["then"]] == ["a()"]
        assert text_of[roles["else"]] == ["b()"]

    def test_an_if_without_an_else_records_only_then(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int x) {\n"
            "    if (x > 0) {\n"
            "      a();\n"
            "    }\n"
            "    c();\n"
            "  }\n"
            "}\n"
        )
        node = cfg.structure.children[0]
        roles = dict(node.parts)
        assert set(roles) == {"then"}

        text_of = {b.id: [s["text"] for s in b.stmts] for b in cfg.blocks}
        assert text_of[roles["then"]] == ["a()"]

    def test_sibling_ifs_are_siblings_in_the_tree(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int x) {\n"
            "    if (x > 0) { a(); }\n"
            "    if (x > 1) { b(); }\n"
            "  }\n"
            "}\n"
        )
        assert [c.kind for c in cfg.structure.children] == ["if", "if"]
        assert [c.line for c in cfg.structure.children] == [3, 4]
```

The `["a()"]` assertions may need the exact statement text the builder records — run the test, read
the actual value from the failure, and use that. Do not weaken them to a length or membership check;
the point is that the role names the *correct* block, and a weaker assertion would pass with the arms
swapped.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --project python pytest python/tests/test_java_src_cfg.py::TestStructure -x`
Expected: FAIL — `cfg.structure.children` is empty, so `children[0]` raises `IndexError`.

- [ ] **Step 3: Record the construct in `_build_if`**

`_build_if` already holds both arm blocks in named locals. Wrap its body:

```python
def _build_if(node: Node, entry: str, ctx: _BuildContext) -> list[str]:
    cond = node.child_by_field_name("condition")
    assert cond is not None, "if_statement must have condition"

    ctx.builder.open_construct("if", node.start_point[0] + 1)

    t_block = ctx.builder.reserve_block()
    f_block = ctx.builder.reserve_block()
    # The condition may itself branch (`a && b`, a ternary, a switch expression). This emits
    # its blocks and wires the T/F outcomes to the reserved targets.
    _build_condition(cond, entry, t_block, f_block, ctx)

    ctx.builder.register_block(t_block)
    consequence = node.child_by_field_name("consequence")
    assert consequence is not None, "if_statement must have consequence"
    ctx.builder.set_part("then", t_block)
    t_exits = _build_stmts(_body_stmts(consequence), t_block, ctx)

    ctx.builder.register_block(f_block)
    alternative = node.child_by_field_name("alternative")
    if alternative is None:
        ctx.builder.close_construct()
        return t_exits + [f_block]
    alt_stmts = _body_stmts(alternative)
    ctx.builder.set_part("else", f_block)
    f_exits = _build_stmts(alt_stmts, f_block, ctx)
    ctx.builder.close_construct()
    return t_exits + f_exits
```

`set_part("then", ...)` is called **before** `_build_stmts` on the arm so that any construct nested
inside the arm opens after the part is bound — `set_part` targets the innermost frame, and a nested
`if` would otherwise receive it.

Note the two return paths: both must `close_construct()`, or the stack unbalances and every later
construct nests inside this one.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --project python pytest python/tests/test_java_src_cfg.py::TestStructure -x`
Expected: PASS, 7 tests.

- [ ] **Step 5: Run the whole module's tests**

Run: `uv run --project python pytest python/tests/test_java_src_cfg.py python/tests/test_java_src_cfg_to_dot.py`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add python/org/mojo/tools/java_src_cfg.py python/tests/test_java_src_cfg.py
git commit -m "feat(java-src-cfg): record if constructs with then/else entry blocks"
```

---

### Task 3: loop constructs

**Files:**
- Modify: `python/org/mojo/tools/java_src_cfg.py` (`_build_while`, `_build_for`, `_build_do_while`)
- Test: `python/tests/test_java_src_cfg.py` (`TestStructure`)

**Interfaces:**
- Consumes: Task 1's stack API.
- Produces: `loop:while`, `loop:for`, `loop:do` construct nodes with parts `header`, `body`, `exit`.

`_build_for` handles both `for_statement` and `enhanced_for_statement`; both emit kind `loop:for`.

- [ ] **Step 1: Write the failing test**

Append to `TestStructure`:

```python
    def test_a_while_loop_records_header_body_and_exit(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int n) {\n"
            "    while (n > 0) {\n"
            "      a();\n"
            "    }\n"
            "    done();\n"
            "  }\n"
            "}\n"
        )
        node = cfg.structure.children[0]
        assert (node.kind, node.line) == ("loop:while", 3)
        roles = dict(node.parts)
        assert set(roles) == {"header", "body", "exit"}

        text_of = {b.id: [s["text"] for s in b.stmts] for b in cfg.blocks}
        assert text_of[roles["body"]] == ["a()"]
        assert text_of[roles["exit"]] == ["done()"]
        # The header carries the condition and is the target of the back edge.
        assert any(
            e.from_id != roles["header"] and e.to_id == roles["header"] for e in cfg.edges
        )

    @pytest.mark.parametrize(
        "src,kind",
        [
            ("for (int i = 0; i < n; i++) { a(); }", "loop:for"),
            ("for (String s : list) { a(); }", "loop:for"),
            ("do { a(); } while (n > 0);", "loop:do"),
        ],
    )
    def test_every_loop_form_is_recorded_with_its_kind(self, src, kind):
        cfg = self._cfg(
            "class C {\n  void m(int n) {\n    " + src + "\n  }\n}\n"
        )
        node = cfg.structure.children[0]
        assert (node.kind, node.line) == (kind, 3)
        assert set(dict(node.parts)) == {"header", "body", "exit"}

    def test_a_loop_containing_an_if_nests_the_if_beneath_it(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int n) {\n"
            "    while (n > 0) {\n"
            "      if (n > 5) {\n"
            "        a();\n"
            "      }\n"
            "      b();\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        assert [c.kind for c in cfg.structure.children] == ["loop:while"]
        loop = cfg.structure.children[0]
        assert [c.kind for c in loop.children] == ["if"]
        assert loop.children[0].line == 4
        # The if's then-block is a different block from the loop's body entry — nesting is real,
        # not two constructs pointing at the same block.
        assert dict(loop.children[0].parts)["then"] != dict(loop.parts)["body"]
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --project python pytest python/tests/test_java_src_cfg.py::TestStructure -x`
Expected: FAIL — `cfg.structure.children` is empty for a loop-only method, raising `IndexError`.

- [ ] **Step 3: Record the construct in `_build_while`**

The three block ids are already named locals. Open before `after` is reserved so the construct's
line is bound first, and close after `register_block(after)`:

```python
def _build_while(
    node: Node, entry: str, ctx: _BuildContext, label: str = ""
) -> list[str]:
    ctx.builder.open_construct("loop:while", node.start_point[0] + 1)
    after = ctx.builder.reserve_block()  # reserve before body so break_target is valid
    body_block = ctx.builder.reserve_block()
    ...
    header = ctx.builder.new_block()
    ctx.builder.add_edge(entry, header)
    ctx.builder.set_part("header", header)
    ...
    ctx.builder.register_block(body_block)
    ctx.builder.set_part("body", body_block)
    ...
    body_exits = _build_stmts(_body_stmts(body), body_block, body_ctx)
    for ex in body_exits:
        ctx.builder.add_edge(ex, header)
    ctx.builder.register_block(after)  # after block appears after all body blocks
    ctx.builder.set_part("exit", after)
    ctx.builder.close_construct()
    return [after]
```

All three `set_part` calls must precede `_build_stmts` on the body *or* follow it — but `body` must
be set **before** the body is built, so a construct nested in the body does not receive it.
`header` likewise. `exit` is set after, when no construct is open beneath.

Read the current function body and insert only the four new lines; leave every existing line,
including the comments, exactly as it is.

- [ ] **Step 4: Do the same for `_build_for` and `_build_do_while`**

Read both functions. They follow the same shape as `_build_while` — an `after` block, a `body_block`,
and a header block — with different loop mechanics. Apply the identical four calls:
`open_construct` first, `set_part("header", ...)` and `set_part("body", ...)` before the body is
built, `set_part("exit", ...)` and `close_construct()` at the end.

Kinds: `_build_for` emits `loop:for` for both `for_statement` and `enhanced_for_statement`;
`_build_do_while` emits `loop:do`.

In `_build_do_while` the condition is evaluated *after* the body, so its header block is created
later in the function than in the other two. Bind `header` to whichever block is the target of the
back edge — the same block the loop re-enters — not to the body entry. If the two coincide in that
builder, record what is actually there and note it in the commit message rather than forcing a
distinction that does not exist.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run --project python pytest python/tests/test_java_src_cfg.py::TestStructure -x`
Expected: PASS, 12 tests.

- [ ] **Step 6: Run the whole module's tests**

Run: `uv run --project python pytest python/tests/test_java_src_cfg.py python/tests/test_java_src_cfg_to_dot.py`
Expected: PASS.

- [ ] **Step 7: Commit**

```bash
git add python/org/mojo/tools/java_src_cfg.py python/tests/test_java_src_cfg.py
git commit -m "feat(java-src-cfg): record while/for/do loops with header, body and exit"
```

---

### Task 4: `switch` constructs, real-source verification, and docs

**Files:**
- Modify: `python/org/mojo/tools/java_src_cfg.py` (`_build_switch`)
- Modify: `docs/tools/java-src-cfg.md`
- Test: `python/tests/test_java_src_cfg.py` (`TestStructure`)

**Interfaces:**
- Consumes: Task 1's stack API.
- Produces: `switch` construct nodes with parts `arm:<n>` per arm in source order and `default` when
  a default arm exists.

- [ ] **Step 1: Write the failing test**

Append to `TestStructure`:

```python
    def test_a_switch_records_one_part_per_arm(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int k) {\n"
            "    switch (k) {\n"
            "      case 1: a(); break;\n"
            "      case 2: b(); break;\n"
            "      default: c();\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        node = cfg.structure.children[0]
        assert (node.kind, node.line) == ("switch", 3)
        roles = dict(node.parts)
        assert set(roles) == {"arm:0", "arm:1", "default"}

        text_of = {b.id: [s["text"] for s in b.stmts] for b in cfg.blocks}
        assert text_of[roles["arm:0"]][0] == "a()"
        assert text_of[roles["arm:1"]][0] == "b()"
        assert text_of[roles["default"]][0] == "c()"

    def test_a_switch_without_a_default_records_only_arms(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int k) {\n"
            "    switch (k) {\n"
            "      case 1: a(); break;\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        assert set(dict(cfg.structure.children[0].parts)) == {"arm:0"}
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --project python pytest python/tests/test_java_src_cfg.py::TestStructure -x`
Expected: FAIL — the switch produces no construct node, so `children[0]` raises `IndexError`.

- [ ] **Step 3: Record the construct in `_build_switch`**

Read the function first — it handles both colon-style and arrow-style switches, and both
`switch_statement` and `switch_expression`. Wrap it with `open_construct("switch",
node.start_point[0] + 1)` and a matching `close_construct()` on **every** return path.

Bind one part per arm as each arm's entry block becomes known, before that arm's statements are
built: `arm:0`, `arm:1`, … in source order for the non-default arms, and `default` for the default
arm. The arm index is the position among non-default arms, so a default appearing in the middle does
not shift the numbering of the arms after it.

If the builder does not currently distinguish the default arm from the others by a named local,
determine it from the tree-sitter node type of the arm's label rather than from its position — a
default arm is not required to be last in Java.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --project python pytest python/tests/test_java_src_cfg.py::TestStructure -x`
Expected: PASS, 14 tests.

- [ ] **Step 5: Run the full Python suite**

Run: `uv run --project python pytest python/tests/`
Expected: PASS. `java_src_cfg` output is consumed by other tools' tests; a new JSON field should not
disturb them, but this confirms it.

- [ ] **Step 6: Verify on real source, not fixtures**

Every test so far uses hand-written snippets. Run the tool against a real file from this repository
and read the result:

```bash
uv run --project python java-src-cfg \
  --source-file python/../logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java \
  --class tools.bytecode.agent.LoggingAgent --method premain \
  | python3 -c "import json,sys; t=json.load(sys.stdin)['trace']; \
      import pprint; pprint.pprint(t['structure'])"
```

Confirm the nesting matches what the source actually does — `premain` contains an `if`/`else` chain
and a `for` over `agentArgs.split(\";\")`. Then pick a method with a loop containing an if and check
the tree nests them, rather than emitting two siblings.

**Prove the tree can be wrong:** temporarily delete one `close_construct()` call, re-run, and confirm
the output visibly mis-nests (later siblings swallowed into the unclosed construct). Restore it. A
nesting check that has never been seen failing is not a check.

- [ ] **Step 7: Document the schema**

In `docs/tools/java-src-cfg.md`, add a `## Structure Tree` section after the output schema, giving
the JSON shape from this plan's "Output schema" section, the list of `kind` values, the role names
per kind, and one worked example of a loop containing an if.

State explicitly that `structure` is separate from `regions` and why: regions are a flat
non-overlapping claim used to tag each block with one kind for the DOT renderer, while constructs
nest, so a block inside a loop's body and an if's then-arm appears under both.

- [ ] **Step 8: Commit**

```bash
git add python/org/mojo/tools/java_src_cfg.py python/tests/test_java_src_cfg.py \
        docs/tools/java-src-cfg.md
git commit -m "feat(java-src-cfg): record switch constructs and document the structure tree"
```
