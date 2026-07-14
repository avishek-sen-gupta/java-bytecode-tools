# java-src-cfg: Control Flow Inside Expressions — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `java-src-cfg` model control flow that lives inside expressions — ternary, `&&`/`||`, and switch expressions — so it stops emitting CFGs that assert paths which do not exist.

**Architecture:** Replace the single-shot `_find_nested_switch_expr` with two mutually-recursive builders: `_expand_value` (a branching subexpression in value position becomes a diamond) and `_build_condition` (a condition fuses short-circuit into the branch, Dragon-Book `B.true`/`B.false`).

**Tech Stack:** Python 3.13, tree-sitter (`tree_sitter_java`), pytest.

**Spec:** `docs/superpowers/specs/2026-07-15-java-src-cfg-expression-control-flow-design.md` (immutable — do not modify).

## Global Constraints

- **The pre-commit hook runs the FULL Java + Python + E2E suite, plus pyright and the formatters.** NEVER bypass it with `--no-verify`.
- **Read `git diff --cached --name-only` before every commit.** Formatters and `git add -A` sweep in unrelated files.
- **Python style (binding):** functional; no `for` loops with mutation where a comprehension works; no `None` checks and no `Optional` in type hints — use the null-object pattern (`""`, `[]`, `{}`); frozen dataclasses; constants not magic strings; `black`-formatted; pyright-clean (`cd python && uv run pyright org db_index tests j2ee` must report 0 errors).
  - **EXCEPTION, and it is pre-existing:** this file already uses `Node | None` from tree-sitter's API and `assert x is not None` after `child_by_field_name`. Match the file's existing local style; do not refactor it.
- **TDD is mandatory.** Write the failing test, RUN it, confirm it fails **for the stated reason**, then implement. State the observed failure in your report.
- **A gate that cannot fail is not a gate.** For each new test, confirm it fails before the fix.
- **Do not weaken or delete any existing test.** `python/tests/test_java_src_cfg.py` covers labelled break/continue, `synchronized`, `finally` unwinding, try-with-resources, colon and arrow switch, and guarded patterns. All of it must keep passing.

## Verified tree-sitter facts (do not re-derive; these were measured)

| construct | node type | fields |
|---|---|---|
| `c ? a : b` | `ternary_expression` | `condition`, `consequence`, `alternative` |
| `a && b`, `a \|\| b`, **and `a > b`** | `binary_expression` | `left`, `right`, `operator` |
| `!a` | `unary_expression` | `operand`, `operator` |
| `(expr)` | `parenthesized_expression` | **none — get the inner node from `children`** |
| `switch (x) {...}` as a value | `switch_expression` | — |

**Two traps in that table:**
1. `binary_expression` covers **every** binary operator. `a > b` and `a && b` are the same node type. You MUST read the `operator` field's text to tell them apart.
2. `parenthesized_expression` has **no named field**. If you do not unwrap it, `(a && b) || c` will not see the `&&`.

## Existing API you will use

```python
ctx.builder.new_block() -> str          # create + register, returns id
ctx.builder.reserve_block() -> str      # create id WITHOUT registering (register later, to control block order)
ctx.builder.register_block(bid) -> None
ctx.builder.add_edge(from_id, to_id, label="") -> None
_add_stmt(block_id, node, ctx, text="") -> None   # appends node's text; flags the block as throwing if it can raise
_join(exits: list[str], ctx) -> str               # merge exits into one continuation block
_build_switch(node, entry, ctx) -> list[str]      # already exists; works for switch_expression AND switch_statement
_stmt_text(node, source) -> str                   # first source line, truncated
```

---

## File Structure

| File | Responsibility |
|---|---|
| `python/org/mojo/tools/java_src_cfg.py` | All production changes. `_expand_value`, `_build_condition`, and their wiring. |
| `python/tests/test_java_src_cfg.py` | All tests. Follow the existing per-construct class style (`TestSwitch`, `TestTryCatch`, …). |

No new files. No changes to consumers — the output schema (blocks + edges) does not change.

## Test helper (Task 1 adds it; every later task uses it)

`test_java_src_cfg.py` already parses source in its tests. Add this helper near the top so the later
tasks can assert on structure rather than eyeballing:

```python
def _cfg(src: str, method: str, cls: str = "T") -> dict:
    """Build the CFG for one method of a source snippet and return its `trace` dict."""
    import tree_sitter_java as tsjava
    from tree_sitter import Language, Parser
    from org.mojo.tools.java_src_cfg import build_method_cfg, cfg_to_json

    source = src.encode()
    tree = Parser(Language(tsjava.language())).parse(source)
    return cfg_to_json(build_method_cfg(tree.root_node, source, cls, method))["trace"]


def _texts(trace: dict) -> dict[str, str]:
    """block id -> all statement text in that block, concatenated."""
    return {
        b["id"]: " ; ".join(s["text"] for s in b["stmts"]) for b in trace["blocks"]
    }


def _block_with(trace: dict, needle: str) -> str:
    """The id of the single block whose text contains `needle`. Fails if 0 or >1 match."""
    hits = [bid for bid, txt in _texts(trace).items() if needle in txt]
    assert len(hits) == 1, f"expected exactly one block containing {needle!r}, got {hits}"
    return hits[0]


def _succs(trace: dict, bid: str) -> set[str]:
    return {e["toBlock"] for e in trace["edges"] if e["fromBlock"] == bid}
```

---

## Task 1: `_expand_value` replaces `_find_nested_switch_expr`

Switch expressions only — no new node types yet. This is plumbing: it makes the expansion
**recursive** and **repeatable**, which alone fixes the "only the first switch expands" bug.

**Files:**
- Modify: `python/org/mojo/tools/java_src_cfg.py` (delete `_find_nested_switch_expr` at :257-265; add `_expand_value`; rewire the `else` branch of `_build_stmts` at :466-474)
- Test: `python/tests/test_java_src_cfg.py`

**Interfaces produced (later tasks depend on these exact signatures):**
- `_expand_value(node: Node, entry: str, ctx: _BuildContext) -> str` — expands every branching subexpression of `node` in source (= evaluation) order; returns the block where evaluation of `node` completes. Returns `entry` unchanged when there is nothing to expand.
- Constant `_SHORT_CIRCUIT_OPS = frozenset({"&&", "||"})` (defined now, used in Task 4).

- [ ] **Step 1: Write the failing test**

Add to `python/tests/test_java_src_cfg.py`, plus the `_cfg` / `_texts` / `_block_with` / `_succs`
helpers above:

```python
class TestMultipleSwitchExpressions:
    """`_find_nested_switch_expr` returned the FIRST switch_expression descendant and stopped, so a
    statement containing two switch expressions expanded only one of them. The second one's cases
    vanished from the CFG entirely."""

    SRC = """
    class T {
      int two(Object o) {
        int r = (switch (o) { case Integer i -> 1; default -> 0; })
              + (switch (o) { case String s -> 2; default -> 0; });
        return r;
      }
    }
    """

    def test_both_switch_expressions_are_expanded(self):
        trace = _cfg(self.SRC, "two")
        labels = [e.get("label", "") for e in trace["edges"]]
        assert "case Integer i" in labels, f"first switch missing: {labels}"
        assert "case String s" in labels, f"SECOND switch missing: {labels}"

    def test_the_two_switches_are_sequential_not_nested(self):
        """The first switch's join must lead into the second switch's test, because Java evaluates
        left-to-right. If they were built in the wrong order the CFG would claim the wrong
        evaluation order."""
        trace = _cfg(self.SRC, "two")
        # 2 switches x (2 arms + default) => at least 6 case/default edges
        case_edges = [e for e in trace["edges"] if e.get("label", "").startswith(("case", "default"))]
        assert len(case_edges) >= 6, f"expected >= 6 case/default edges, got {len(case_edges)}"
```

- [ ] **Step 2: Run it, confirm it FAILS for the stated reason**

Run: `cd python && uv run pytest tests/test_java_src_cfg.py::TestMultipleSwitchExpressions -q`
Expected: FAIL — `SECOND switch missing`. Only `case Integer i` / `default` appear.

- [ ] **Step 3: Implement `_expand_value` (switch only)**

DELETE `_find_nested_switch_expr` (:257-265). Add, near the other builders:

```python
_SHORT_CIRCUIT_OPS = frozenset({"&&", "||"})


def _paren_inner(node: Node) -> Node | None:
    """The expression inside a `parenthesized_expression`.

    It has NO named field, so this digs it out of `children`. Without this,
    `(a && b) || c` would never see the `&&`.
    """
    return next((c for c in node.children if c.is_named), None)


def _expand_value(node: Node, entry: str, ctx: _BuildContext) -> str:
    """Expand every branching subexpression of `node` that lives in VALUE position.

    Returns the block where evaluation of `node` completes -- `entry` itself when there is
    nothing to expand, so callers can use it unconditionally.

    Children are walked in source order, which is Java's evaluation order: `f(a) + g(b)`
    evaluates `f(a)` first, so its blocks must come first.
    """
    if node.type == "parenthesized_expression":
        inner = _paren_inner(node)
        return _expand_value(inner, entry, ctx) if inner is not None else entry

    if node.type == "switch_expression":
        return _join(_build_switch(node, entry, ctx), ctx)

    current = entry
    for child in node.children:
        current = _expand_value(child, current, ctx)
    return current
```

Rewire the `else` branch of `_build_stmts` (was :466-474) to:

```python
        else:
            current = _expand_value(stmt, current, ctx)
            _add_stmt(current, stmt, ctx)
```

Note the statement's text lands in the block where its evaluation **completes** (the join) — the same
placement the old switch handling used.

- [ ] **Step 4: Run the tests, confirm they pass**

Run: `cd python && uv run pytest tests/test_java_src_cfg.py -q`
Expected: PASS — the new class AND every pre-existing test.

- [ ] **Step 5: Run the full suites and commit**

```bash
cd python && uv run black org tests && uv run pyright org db_index tests j2ee && uv run pytest -q --ignore=mutants
cd ../ui && uv run pytest -q
cd .. && ./test-fixtures/run-e2e.sh
git diff --cached --name-only   # READ IT
git add python/org/mojo/tools/java_src_cfg.py python/tests/test_java_src_cfg.py
git commit -m "refactor(java-src-cfg): _expand_value replaces the single-shot switch lookup

_find_nested_switch_expr returned the FIRST switch_expression descendant and stopped, so a
statement with two switch expressions expanded only one -- the second one's cases vanished.

_expand_value walks the whole expression tree in source (= evaluation) order and expands
EVERY branching subexpression. Switch expressions only for now; ternary and &&/|| follow.

parenthesized_expression has no named field, so it is unwrapped explicitly -- without that,
(a && b) || c would never see the &&."
```

---

## Task 2: wire `_expand_value` into `return` / `throw`

**Files:**
- Modify: `python/org/mojo/tools/java_src_cfg.py` (the `return_statement` / `throw_statement` branch of `_build_stmts`, was :451-455)
- Test: `python/tests/test_java_src_cfg.py`

**Interfaces consumed:** `_expand_value` (Task 1).

**Why this is broken today:** `return_statement` is dispatched **before** the `else` branch where the
expansion lives, so it returns immediately and the expansion never runs. `String r = switch(o){...};`
works (6 blocks) while `return switch(o){...};` gives 1 block — the *same* switch, opposite outcome.

- [ ] **Step 1: Write the failing test**

```python
class TestSwitchExpressionInReturn:
    """`return switch (...)` gave 1 block, 0 edges, while the identical switch assigned to a local
    gave 6 blocks. return_statement is dispatched BEFORE the fall-through branch that expands
    subexpressions, so the expansion never ran. `return switch` is the idiomatic modern form."""

    SRC = """
    class T {
      String viaReturn(Object o) {
        return switch (o) { case Integer i -> "i"; case String s -> "s"; default -> "d"; };
      }
      String viaLocal(Object o) {
        String r = switch (o) { case Integer i -> "i"; case String s -> "s"; default -> "d"; };
        return r;
      }
    }
    """

    def test_return_switch_is_expanded(self):
        trace = _cfg(self.SRC, "viaReturn")
        labels = [e.get("label", "") for e in trace["edges"]]
        assert "case Integer i" in labels, f"return switch was not expanded: {trace['edges']}"
        assert "case String s" in labels
        assert "default" in labels

    def test_return_switch_matches_the_local_declaration_form(self):
        """Identical switch, two syntactic positions. They must produce the same branching."""
        ret = _cfg(self.SRC, "viaReturn")
        loc = _cfg(self.SRC, "viaLocal")
        ret_labels = sorted(e.get("label", "") for e in ret["edges"] if e.get("label", ""))
        loc_labels = sorted(e.get("label", "") for e in loc["edges"] if e.get("label", ""))
        assert ret_labels == loc_labels, f"{ret_labels} != {loc_labels}"

    def test_throw_switch_is_expanded(self):
        src = """
        class T {
          void t(Object o) {
            throw switch (o) { case Integer i -> new RuntimeException("i");
                               default -> new IllegalStateException("d"); };
          }
        }
        """
        labels = [e.get("label", "") for e in _cfg(src, "t")["edges"]]
        assert "case Integer i" in labels, f"throw switch was not expanded: {labels}"
```

- [ ] **Step 2: Run it, confirm it FAILS**

Run: `cd python && uv run pytest tests/test_java_src_cfg.py::TestSwitchExpressionInReturn -q`
Expected: FAIL — `return switch was not expanded`; the edge list is empty.

- [ ] **Step 3: Implement**

In `_build_stmts`, change the `return`/`throw` branch to expand **before** jumping:

```python
        elif t in ("return_statement", "throw_statement"):
            # Expand any branching subexpression FIRST: `return switch (o) {...}` and
            # `return c ? a : b` carry real control flow, and this branch is dispatched
            # BEFORE the fall-through `else` where the expansion otherwise happens.
            current = _expand_value(stmt, current, ctx)
            _add_stmt(current, stmt, ctx)
            # Leaving the method unwinds every pending finally.
            _jump(current, _Target(), ctx)
            return []
```

- [ ] **Step 4: Run the tests, confirm they pass**

Run: `cd python && uv run pytest tests/test_java_src_cfg.py -q`
Expected: PASS, including every pre-existing test (`finally` unwinding on `return` still works — the
`_jump` is unchanged, only the block it jumps *from* moved to the join).

- [ ] **Step 5: Run the full suites and commit**

```bash
cd python && uv run black org tests && uv run pyright org db_index tests j2ee && uv run pytest -q --ignore=mutants
cd ../ui && uv run pytest -q
cd .. && ./test-fixtures/run-e2e.sh
git diff --cached --name-only   # READ IT
git add python/org/mojo/tools/java_src_cfg.py python/tests/test_java_src_cfg.py
git commit -m "fix(java-src-cfg): expand branching subexpressions in return/throw

`return switch (o) {...}` gave 1 block and 0 edges while the IDENTICAL switch assigned to a
local gave 6 blocks and 7 edges. return_statement is dispatched before the fall-through
branch where the expansion lives, so it returned early and the expansion never ran.

`return switch` is the idiomatic modern form, so this was the most visible instance."
```

---

## Task 3: ternary — the first false-path bug

**Files:**
- Modify: `python/org/mojo/tools/java_src_cfg.py` (add `_build_condition` leaf form + `_expand_ternary`; extend `_expand_value`)
- Test: `python/tests/test_java_src_cfg.py`

**Interfaces consumed:** `_expand_value` (Task 1).
**Interfaces produced:**
- `_build_condition(node: Node, entry: str, true_target: str, false_target: str, ctx: _BuildContext) -> None` — emits blocks for `node` as a CONDITION, wiring its true and false outcomes to the given targets. Task 4 extends it with `&&`/`||`/`!`; Task 5 wires it into `if`/loops. **Callers must have RESERVED `true_target` and `false_target` beforehand.**
- `_expand_ternary(node: Node, entry: str, ctx: _BuildContext) -> str`

**Why this one matters most:** `return n > 0 ? pos() : neg();` currently puts **both** `pos()` and
`neg()` in ONE block. A consumer asking "is `neg()` called on this path?" is told **yes**. That is not
a gap in the answer — it is the wrong answer.

- [ ] **Step 1: Write the failing test**

```python
class TestTernary:
    """`return n > 0 ? pos() : neg();` put BOTH pos() and neg() in one block -- the CFG asserted a
    path that does not exist. This is not a missing edge (a smaller CFG); it is a FALSE one."""

    SRC = """
    class T {
      String t(int n) { return n > 0 ? pos() : neg(); }
      String pos() { return "p"; }
      String neg() { return "n"; }
    }
    """

    def test_the_two_arms_are_NOT_in_the_same_block(self):
        """THE bug, stated directly. If any single block holds both calls, the CFG is lying."""
        trace = _cfg(self.SRC, "t")
        for bid, txt in _texts(trace).items():
            assert not ("pos()" in txt and "neg()" in txt), (
                f"block {bid} claims pos() and neg() BOTH run: {txt!r}"
            )

    def test_the_arms_are_on_opposite_branches_of_the_condition(self):
        trace = _cfg(self.SRC, "t")
        cond = _block_with(trace, "n > 0")
        t_edge = [e for e in trace["edges"] if e["fromBlock"] == cond and e.get("label") == "T"]
        f_edge = [e for e in trace["edges"] if e["fromBlock"] == cond and e.get("label") == "F"]
        assert len(t_edge) == 1 and len(f_edge) == 1, f"condition must branch T/F: {trace['edges']}"
        assert "pos()" in _texts(trace)[t_edge[0]["toBlock"]]
        assert "neg()" in _texts(trace)[f_edge[0]["toBlock"]]

    def test_both_arms_rejoin(self):
        trace = _cfg(self.SRC, "t")
        pos_b = _block_with(trace, "pos()")
        neg_b = _block_with(trace, "neg()")
        assert _succs(trace, pos_b) == _succs(trace, neg_b) != set(), "arms must rejoin at one block"

    def test_nested_ternary_in_an_arm(self):
        src = """
        class T {
          String t(int n) { return n > 0 ? (n > 5 ? a() : b()) : c(); }
          String a() { return "a"; } String b() { return "b"; } String c() { return "c"; }
        }
        """
        trace = _cfg(src, "t")
        for bid, txt in _texts(trace).items():
            assert not ("a()" in txt and "b()" in txt), f"nested arms collapsed in {bid}: {txt!r}"
```

- [ ] **Step 2: Run it, confirm it FAILS for the stated reason**

Run: `cd python && uv run pytest tests/test_java_src_cfg.py::TestTernary -q`
Expected: FAIL — `block b0 claims pos() and neg() BOTH run`.

- [ ] **Step 3: Implement**

Add `_build_condition` in its LEAF-ONLY form (Task 4 extends it), and `_expand_ternary`:

```python
def _build_condition(
    node: Node, entry: str, true_target: str, false_target: str, ctx: _BuildContext
) -> None:
    """Build `node` as a CONDITION: wire its true outcome to `true_target` and its false
    outcome to `false_target`.

    `true_target` and `false_target` must already be RESERVED by the caller (they are
    typically registered after the condition's blocks, to keep block order readable).

    Leaf form: expand any branching subexpression the condition itself contains (so
    `if (c ? a : b)` becomes a diamond, then a test on its result), then emit the test.
    """
    if node.type == "parenthesized_expression":
        inner = _paren_inner(node)
        if inner is not None:
            _build_condition(inner, entry, true_target, false_target, ctx)
            return

    test = _expand_value(node, entry, ctx)
    _add_stmt(test, node, ctx)
    ctx.builder.add_edge(test, true_target, "T")
    ctx.builder.add_edge(test, false_target, "F")


def _expand_ternary(node: Node, entry: str, ctx: _BuildContext) -> str:
    """`c ? a : b` -- a diamond. The two arms are on OPPOSITE branches and rejoin.

    Collapsing them into one block is what made the CFG assert that both arms run.
    """
    cond = node.child_by_field_name("condition")
    cons = node.child_by_field_name("consequence")
    alt = node.child_by_field_name("alternative")
    assert cond is not None and cons is not None and alt is not None

    t_blk = ctx.builder.reserve_block()
    f_blk = ctx.builder.reserve_block()
    _build_condition(cond, entry, t_blk, f_blk, ctx)

    ctx.builder.register_block(t_blk)
    t_end = _expand_value(cons, t_blk, ctx)
    _add_stmt(t_end, cons, ctx)

    ctx.builder.register_block(f_blk)
    f_end = _expand_value(alt, f_blk, ctx)
    _add_stmt(f_end, alt, ctx)

    return _join([t_end, f_end], ctx)
```

Add the dispatch to `_expand_value`, BEFORE the generic child walk:

```python
    if node.type == "ternary_expression":
        return _expand_ternary(node, entry, ctx)
```

- [ ] **Step 4: Run the tests, confirm they pass**

Run: `cd python && uv run pytest tests/test_java_src_cfg.py -q`
Expected: PASS, all of it.

- [ ] **Step 5: Run the full suites and commit**

```bash
cd python && uv run black org tests && uv run pyright org db_index tests j2ee && uv run pytest -q --ignore=mutants
cd ../ui && uv run pytest -q
cd .. && ./test-fixtures/run-e2e.sh
git diff --cached --name-only   # READ IT
git add python/org/mojo/tools/java_src_cfg.py python/tests/test_java_src_cfg.py
git commit -m "fix(java-src-cfg): the ternary is a branch, not a statement

`return n > 0 ? pos() : neg();` put BOTH pos() and neg() in ONE block. A consumer asking
'is neg() called on this path?' was told YES. That is the WRONG answer, not an incomplete
one -- a missing edge yields a smaller CFG, this yielded a FALSE one.

The ternary now builds a diamond: the arms sit on opposite branches of the condition and
rejoin. The test asserts directly that no single block contains both arms."
```

---

## Task 4: `&&` / `||` — the second false-path bug

**Files:**
- Modify: `python/org/mojo/tools/java_src_cfg.py` (`_expand_value` gains short-circuit; `_build_condition` gains fusion)
- Test: `python/tests/test_java_src_cfg.py`

**Interfaces consumed:** `_expand_value`, `_build_condition`, `_expand_ternary`, `_SHORT_CIRCUIT_OPS` (Tasks 1, 3).

**The fact being recorded:** in `a() && b()`, `b()` runs ONLY if `a()` is true. Today both sit in one
block, so the CFG says `b()` always runs.

**Two positions, two shapes:**
- **Value position** (`boolean r = a() && b();`) — a diamond whose `F` edge **SKIPS** `b()`'s block and
  goes straight to the join. That skipping edge IS the fact.
- **Condition position** (`if (a() && b())`) — **fused** into the branch (Dragon-Book), so no redundant
  value-then-test block. This is the shape javac emits.

- [ ] **Step 1: Write the failing test**

```python
class TestShortCircuit:
    """In `a() && b()`, b() runs only if a() is true. Both sat in one block, so the CFG claimed
    b() always runs -- the same class of FALSE-path bug as the ternary."""

    def test_value_position_has_an_edge_that_SKIPS_the_rhs(self):
        src = """
        class T {
          boolean t(int n) { boolean r = a(n) && b(n); return r; }
          boolean a(int n) { return n > 0; } boolean b(int n) { return n < 9; }
        }
        """
        trace = _cfg(src, "t")
        a_blk = _block_with(trace, "a(n)")
        b_blk = _block_with(trace, "b(n)")
        assert a_blk != b_blk, "a() and b() must not share a block -- b() is conditional"
        # the F edge from a() must go somewhere that is NOT b(): it skips it.
        f_targets = {
            e["toBlock"] for e in trace["edges"]
            if e["fromBlock"] == a_blk and e.get("label") == "F"
        }
        assert f_targets, f"a() must have an F edge: {trace['edges']}"
        assert b_blk not in f_targets, "the F edge must SKIP b() -- that is the short-circuit"

    def test_or_skips_the_rhs_when_the_lhs_is_true(self):
        src = """
        class T {
          boolean t(int n) { boolean r = a(n) || b(n); return r; }
          boolean a(int n) { return n > 0; } boolean b(int n) { return n < 9; }
        }
        """
        trace = _cfg(src, "t")
        a_blk = _block_with(trace, "a(n)")
        b_blk = _block_with(trace, "b(n)")
        t_targets = {
            e["toBlock"] for e in trace["edges"]
            if e["fromBlock"] == a_blk and e.get("label") == "T"
        }
        assert t_targets and b_blk not in t_targets, "|| must SKIP the rhs when the lhs is true"

    def test_condition_position_is_FUSED_not_value_then_test(self):
        """`if (a && b)` -> a --T--> b --T--> then ; a --F--> else ; b --F--> else.
        No extra 'test the materialised value' block."""
        src = """
        class T {
          void t(int n) { if (a(n) && b(n)) { x(); } else { y(); } }
          boolean a(int n) { return n > 0; } boolean b(int n) { return n < 9; }
          void x() {} void y() {}
        }
        """
        trace = _cfg(src, "t")
        a_blk = _block_with(trace, "a(n)")
        b_blk = _block_with(trace, "b(n)")
        x_blk = _block_with(trace, "x()")
        y_blk = _block_with(trace, "y()")

        a_t = {e["toBlock"] for e in trace["edges"] if e["fromBlock"] == a_blk and e.get("label") == "T"}
        a_f = {e["toBlock"] for e in trace["edges"] if e["fromBlock"] == a_blk and e.get("label") == "F"}
        b_t = {e["toBlock"] for e in trace["edges"] if e["fromBlock"] == b_blk and e.get("label") == "T"}
        b_f = {e["toBlock"] for e in trace["edges"] if e["fromBlock"] == b_blk and e.get("label") == "F"}

        assert a_t == {b_blk}, f"a TRUE must go to b: {a_t}"
        assert a_f == {y_blk}, f"a FALSE must go straight to the else: {a_f}"
        assert b_t == {x_blk}, f"b TRUE must go to the then: {b_t}"
        assert b_f == {y_blk}, f"b FALSE must go to the else: {b_f}"

    def test_negation_swaps_the_targets(self):
        src = """
        class T {
          void t(int n) { if (!a(n)) { x(); } else { y(); } }
          boolean a(int n) { return n > 0; } void x() {} void y() {}
        }
        """
        trace = _cfg(src, "t")
        a_blk = _block_with(trace, "a(n)")
        x_blk = _block_with(trace, "x()")
        a_t = {e["toBlock"] for e in trace["edges"] if e["fromBlock"] == a_blk and e.get("label") == "T"}
        assert x_blk not in a_t, "!a: a being TRUE must NOT reach the then-branch"

    def test_parenthesised_short_circuit_is_still_seen(self):
        """parenthesized_expression has no named field. Fail to unwrap it and the && is invisible."""
        src = """
        class T {
          boolean t(int n) { boolean r = (a(n) && b(n)) || c(n); return r; }
          boolean a(int n) { return true; } boolean b(int n) { return true; }
          boolean c(int n) { return true; }
        }
        """
        trace = _cfg(src, "t")
        assert _block_with(trace, "a(n)") != _block_with(trace, "b(n)"), "&& inside parens was missed"
```

- [ ] **Step 2: Run it, confirm it FAILS**

Run: `cd python && uv run pytest tests/test_java_src_cfg.py::TestShortCircuit -q`
Expected: FAIL — `a() and b() must not share a block`.

- [ ] **Step 3: Implement**

Add a helper and the value-position builder:

```python
def _op_text(node: Node) -> str:
    """The operator of a binary/unary expression.

    `binary_expression` covers EVERY binary operator: `a > b` and `a && b` are the same node
    type. Only the operator text tells them apart.
    """
    op = node.child_by_field_name("operator")
    return op.text.decode() if op is not None else ""


def _expand_short_circuit(node: Node, entry: str, ctx: _BuildContext) -> str:
    """`a && b` / `a || b` in VALUE position -- a diamond whose skip edge is the point.

    For `&&`: a TRUE -> evaluate b; a FALSE -> SKIP b, straight to the join.
    For `||`: mirrored.

    The edge that SKIPS the right-hand side is exactly the fact being recorded: b may not
    run. Collapsing both operands into one block asserted that it always does.
    """
    left = node.child_by_field_name("left")
    right = node.child_by_field_name("right")
    assert left is not None and right is not None

    rhs = ctx.builder.reserve_block()
    join = ctx.builder.reserve_block()

    if _op_text(node) == "&&":
        _build_condition(left, entry, rhs, join, ctx)  # F skips the rhs
    else:  # ||
        _build_condition(left, entry, join, rhs, ctx)  # T skips the rhs

    ctx.builder.register_block(rhs)
    rhs_end = _expand_value(right, rhs, ctx)
    _add_stmt(rhs_end, right, ctx)
    ctx.builder.add_edge(rhs_end, join)

    ctx.builder.register_block(join)
    return join
```

Add to `_expand_value`, BEFORE the generic child walk:

```python
    if node.type == "binary_expression" and _op_text(node) in _SHORT_CIRCUIT_OPS:
        return _expand_short_circuit(node, entry, ctx)
```

Extend `_build_condition` with fusion — insert BEFORE its leaf fallback:

```python
    if node.type == "unary_expression" and _op_text(node) == "!":
        operand = node.child_by_field_name("operand")
        if operand is not None:
            # Negation just swaps the outcomes. No block of its own.
            _build_condition(operand, entry, false_target, true_target, ctx)
            return

    if node.type == "binary_expression" and _op_text(node) in _SHORT_CIRCUIT_OPS:
        left = node.child_by_field_name("left")
        right = node.child_by_field_name("right")
        assert left is not None and right is not None
        rhs = ctx.builder.reserve_block()
        if _op_text(node) == "&&":
            # a FALSE short-circuits STRAIGHT to false_target: no value is materialised
            # and no redundant test block is emitted. This is the shape javac produces.
            _build_condition(left, entry, rhs, false_target, ctx)
        else:  # ||
            _build_condition(left, entry, true_target, rhs, ctx)
        ctx.builder.register_block(rhs)
        _build_condition(right, rhs, true_target, false_target, ctx)
        return
```

- [ ] **Step 4: Run the tests, confirm they pass**

Run: `cd python && uv run pytest tests/test_java_src_cfg.py -q`
Expected: PASS, all of it.

- [ ] **Step 5: Run the full suites and commit**

```bash
cd python && uv run black org tests && uv run pyright org db_index tests j2ee && uv run pytest -q --ignore=mutants
cd ../ui && uv run pytest -q
cd .. && ./test-fixtures/run-e2e.sh
git diff --cached --name-only   # READ IT
git add python/org/mojo/tools/java_src_cfg.py python/tests/test_java_src_cfg.py
git commit -m "fix(java-src-cfg): && and || short-circuit

In `a() && b()`, b() runs only if a() is true. Both sat in ONE block, so the CFG claimed
b() always runs -- the same FALSE-path bug as the ternary.

Value position gets a diamond whose F edge SKIPS the rhs; that skipping edge IS the fact.
Condition position is FUSED into the branch (Dragon-Book B.true/B.false), which is the
shape javac emits, so the source CFG agrees with the bytecode CFG buildcg/SootUp see -- and
`if (x != null && x.foo())` does not pay for a redundant value-then-test block.

binary_expression covers EVERY binary operator (`a > b` is the same node type as `a && b`),
so the operator text is what distinguishes them. parenthesized_expression has no named
field and is unwrapped explicitly, or `(a && b) || c` would never see the &&."
```

---

## Task 5: conditions of `if` / `while` / `for` / `do` — AND THE LOOP TRAP

**Files:**
- Modify: `python/org/mojo/tools/java_src_cfg.py` (`_build_if`, `_build_while`, `_build_for`, `_build_do_while`)
- Test: `python/tests/test_java_src_cfg.py`

**Interfaces consumed:** `_build_condition` (Tasks 3, 4).

### READ THIS BEFORE WRITING ANY CODE — THE TRAP

**A loop condition is re-evaluated on EVERY iteration.**

`while (a() ? b() : c())` — the ternary runs each time round. If you expand it into blocks placed
**before** the loop header, the CFG says it happens **once**. That graph is well-formed, renders
fine in cfg-ui, and is **WRONG**. The failure is silent.

Concretely, in `_build_while` today:
- `header` holds the condition and is the target of the **back edge** (`body_exits -> header`) and of
  `continue_target`.
- After this change, `header` must be **the first block of the condition's expansion**, and the back
  edge must still target `header` — NOT the final test block the expansion ends at.

A test that merely asserts "the ternary produced blocks" **passes on the broken CFG**. The test MUST
assert the back edge's target.

`do { } while (c)` has the same requirement for its condition block.

- [ ] **Step 1: Write the failing test**

```python
class TestConditionsWithBranchingExpressions:
    def test_switch_expression_in_an_if_condition_is_expanded(self):
        src = """
        class T {
          void t(Object o) { if (switch (o) { case Integer i -> true; default -> false; }) { x(); } }
          void x() {}
        }
        """
        labels = [e.get("label", "") for e in _cfg(src, "t")["edges"]]
        assert "case Integer i" in labels, f"switch in an if-condition was not expanded: {labels}"

    def test_ternary_in_an_if_condition_is_expanded(self):
        src = """
        class T {
          void t(int n) { if (n > 0 ? a() : b()) { x(); } }
          boolean a() { return true; } boolean b() { return false; } void x() {}
        }
        """
        trace = _cfg(src, "t")
        assert _block_with(trace, "a()") != _block_with(trace, "b()"), "ternary arms collapsed"


class TestLoopConditionIsReEvaluated:
    """THE TRAP. A loop condition runs EVERY iteration. Hoist its expansion before the header and
    the CFG says it runs once -- well-formed, renders fine, silently WRONG.

    Asserting merely that 'the ternary produced blocks' PASSES on the broken CFG. These tests
    assert the BACK EDGE's target, which is the only thing that distinguishes the two."""

    SRC = """
    class T {
      void t(int n) { while (n > 0 ? a() : b()) { body(); } }
      boolean a() { return true; } boolean b() { return false; } void body() {}
    }
    """

    def test_the_ternary_in_the_condition_is_expanded(self):
        trace = _cfg(self.SRC, "t")
        assert _block_with(trace, "a()") != _block_with(trace, "b()"), "arms collapsed"

    def test_the_back_edge_targets_the_START_of_the_condition_expansion(self):
        """The body must loop back to where the condition BEGINS being evaluated -- i.e. to the
        block holding `n > 0` -- not to a later block inside the expansion. Otherwise the ternary
        is evaluated once and the CFG lies about every iteration after the first."""
        trace = _cfg(self.SRC, "t")
        body = _block_with(trace, "body()")
        cond_start = _block_with(trace, "n > 0")
        assert cond_start in _succs(trace, body), (
            f"back edge from body must target the condition's FIRST block {cond_start}; "
            f"it goes to {_succs(trace, body)}"
        )

    def test_continue_also_targets_the_start_of_the_condition(self):
        src = """
        class T {
          void t(int n) { while (n > 0 ? a() : b()) { if (n == 1) { continue; } body(); } }
          boolean a() { return true; } boolean b() { return false; } void body() {}
        }
        """
        trace = _cfg(src, "t")
        cont = _block_with(trace, "continue;")
        cond_start = _block_with(trace, "n > 0")
        assert cond_start in _succs(trace, cont), (
            f"continue must re-enter the condition at {cond_start}, not {_succs(trace, cont)}"
        )
```

- [ ] **Step 2: Run it, confirm it FAILS**

Run: `cd python && uv run pytest tests/test_java_src_cfg.py::TestConditionsWithBranchingExpressions tests/test_java_src_cfg.py::TestLoopConditionIsReEvaluated -q`
Expected: FAIL — `switch in an if-condition was not expanded` and `arms collapsed`.

- [ ] **Step 3: Implement — `_build_if`**

Reserve the branch targets first, then let `_build_condition` wire them:

```python
def _build_if(node: Node, entry: str, ctx: _BuildContext) -> list[str]:
    cond = node.child_by_field_name("condition")
    assert cond is not None, "if_statement must have condition"

    t_block = ctx.builder.reserve_block()
    f_block = ctx.builder.reserve_block()
    # The condition may itself branch (`a && b`, a ternary, a switch expression). This emits
    # its blocks and wires the T/F outcomes to the reserved targets.
    _build_condition(cond, entry, t_block, f_block, ctx)

    ctx.builder.register_block(t_block)
    consequence = node.child_by_field_name("consequence")
    assert consequence is not None, "if_statement must have consequence"
    t_exits = _build_stmts(_body_stmts(consequence), t_block, ctx)

    ctx.builder.register_block(f_block)
    alternative = node.child_by_field_name("alternative")
    if alternative is None:
        return t_exits + [f_block]
    alt_stmts = _body_stmts(alternative)
    f_exits = _build_stmts(alt_stmts, f_block, ctx)
    return t_exits + f_exits
```

- [ ] **Step 4: Implement — `_build_while` (THE TRAP LIVES HERE)**

```python
def _build_while(
    node: Node, entry: str, ctx: _BuildContext, label: str = ""
) -> list[str]:
    after = ctx.builder.reserve_block()  # reserve before body so break_target is valid
    body_block = ctx.builder.reserve_block()

    # `header` is the FIRST block of the condition's expansion, and it stays the target of the
    # back edge and of `continue`. A loop condition is re-evaluated EVERY iteration: if the
    # expansion were hoisted before `header`, the CFG would say it runs once. That graph is
    # well-formed and WRONG.
    header = ctx.builder.new_block()
    ctx.builder.add_edge(entry, header)

    cond = node.child_by_field_name("condition")
    assert cond is not None, "while_statement must have condition"
    _build_condition(cond, header, body_block, after, ctx)

    ctx.builder.register_block(body_block)
    body = node.child_by_field_name("body")
    assert body is not None, "while_statement must have body"
    brk, cont = _Target(after, ctx.finally_stack), _Target(header, ctx.finally_stack)
    body_ctx = replace(
        ctx,
        break_target=brk,
        continue_target=cont,
        label_targets=_with_label(ctx.label_targets, label, brk, cont),
    )
    body_exits = _build_stmts(_body_stmts(body), body_block, body_ctx)
    for ex in body_exits:
        ctx.builder.add_edge(ex, header)  # back edge -> START of the condition expansion
    ctx.builder.register_block(after)
    return [after]
```

Apply the same shape to `_build_for` (its condition, when present — a `for(;;)` with no condition
keeps its current unconditional edge) and to `_build_do_while` (whose condition block is the
back-edge test; its expansion must likewise sit inside the loop, with `continue_target` pointing at
the FIRST block of that expansion).

- [ ] **Step 5: Run the tests, confirm they pass**

Run: `cd python && uv run pytest tests/test_java_src_cfg.py -q`
Expected: PASS — the new classes AND every pre-existing test (labelled `break`/`continue`, `finally`
unwinding, nested loops).

- [ ] **Step 6: MEASURE THE BLOWUP — this is required, not optional**

`if (x != null && x.foo())` now becomes a diamond. Compound conditions are everywhere. Measure it;
do not assume it is acceptable.

Save this as `/tmp/cfg_size.py` — it drives `build_method_cfg` in-process over every method of the
repo's own Java sources:

```python
import glob, sys
import tree_sitter_java as tsjava
from tree_sitter import Language, Parser

sys.path.insert(0, ".")
from org.mojo.tools.java_src_cfg import build_method_cfg, cfg_to_json

LANG = Language(tsjava.language())


def methods(root, source):
    """(class_name, method_name) for every method declaration in the file."""
    out = []
    stack = [(root, "")]
    while stack:
        node, cls = stack.pop()
        if node.type in ("class_declaration", "interface_declaration", "record_declaration"):
            n = node.child_by_field_name("name")
            cls = n.text.decode() if n is not None else cls
        if node.type == "method_declaration":
            n = node.child_by_field_name("name")
            if n is not None and cls:
                out.append((cls, n.text.decode()))
        stack.extend((c, cls) for c in node.children)
    return out


files = sorted(
    glob.glob("../java/**/src/main/java/**/*.java", recursive=True)
    + glob.glob("../test-fixtures/src/**/*.java", recursive=True)
)
parser = Parser(LANG)
tot_b = tot_e = n = 0
worst = (0, "")
for f in files:
    src = open(f, "rb").read()
    root = parser.parse(src).root_node
    for cls, m in methods(root, src):
        try:
            tr = cfg_to_json(build_method_cfg(root, src, cls, m))["trace"]
        except Exception:
            continue  # a method java-src-cfg cannot build is not what we are measuring
        b, e = len(tr["blocks"]), len(tr["edges"])
        tot_b += b
        tot_e += e
        n += 1
        if b > worst[0]:
            worst = (b, f"{cls}.{m}")

print(f"  methods measured : {n:,}")
print(f"  total blocks     : {tot_b:,}")
print(f"  total edges      : {tot_e:,}")
print(f"  mean blocks/method: {tot_b / max(n, 1):.1f}")
print(f"  worst method     : {worst[1]} ({worst[0]} blocks)")
```

Run it on BOTH sides and compare:

```bash
cd /home/dev/code/java-bytecode-tools
git stash                                   # back to pre-branch state
cd python && uv run python /tmp/cfg_size.py  # BEFORE
cd .. && git stash pop
cd python && uv run python /tmp/cfg_size.py  # AFTER
```

Report, in the commit message and to the reviewer: **total blocks before/after, total edges
before/after, mean blocks per method, and the worst single method** on each side. If the growth makes
cfg-ui unusable, STOP and report it as a finding — do not merge and discover it later.

- [ ] **Step 7: Run the full suites and commit**

```bash
cd python && uv run black org tests && uv run pyright org db_index tests j2ee && uv run pytest -q --ignore=mutants
cd ../ui && uv run pytest -q
cd .. && ./test-fixtures/run-e2e.sh
git diff --cached --name-only   # READ IT
git add python/org/mojo/tools/java_src_cfg.py python/tests/test_java_src_cfg.py
git commit -m "fix(java-src-cfg): expand branching expressions in if/loop conditions

A switch expression or ternary in a condition was never expanded -- the condition went to
_add_stmt, not to a builder. `if (a && b)` is now FUSED into the branch.

THE TRAP, and why this landed last: a loop condition is re-evaluated EVERY iteration. If the
expansion is hoisted before the loop header, the CFG says it runs ONCE -- well-formed,
renders fine, silently WRONG. The header is now the FIRST block of the condition's
expansion, and the back edge and `continue` still target it.

A test asserting merely 'the ternary produced blocks' PASSES on the broken CFG. The tests
here assert the BACK EDGE's target, which is the only thing that tells the two apart.

CFG size, measured on the repo's own Java sources with the script in Step 6 (REPLACE these
with your ACTUAL numbers -- do not commit this message with the placeholders still in it):
  methods            NNN
  blocks   before N,NNN -> after N,NNN  (+NN%)
  edges    before N,NNN -> after N,NNN  (+NN%)
  worst method  Cls.method  NN -> NN blocks"
```

---

## Self-Review

**Spec coverage:**

| Spec requirement | Task |
|---|---|
| `_expand_value` replaces `_find_nested_switch_expr` | 1 |
| Multiple switch exprs per statement | 1 |
| `return` / `throw` switch | 2 |
| Ternary (false-path bug) | 3 |
| `_build_condition` | 3 (leaf), 4 (fusion) |
| `&&` / `\|\|` value diamond with the skipping edge | 4 |
| `&&` / `\|\|` FUSED in conditions | 4 |
| `!` swaps targets | 4 |
| `parenthesized_expression` unwrapped | 1 (helper), asserted in 4 |
| Switch/ternary in if/loop conditions | 5 |
| **Loop condition re-evaluated (the trap)** | 5, with a back-edge-target test |
| Statement text lands in the join block | 1 |
| Measure the CFG blowup | 5, Step 6 |
| Lambdas explicitly out of scope | not implemented — correct |
| No consumer changes (schema unchanged) | none needed |

No gaps.

**Type consistency:** `_expand_value(node, entry, ctx) -> str`; `_build_condition(node, entry, true_target, false_target, ctx) -> None`; `_expand_ternary(node, entry, ctx) -> str`; `_expand_short_circuit(node, entry, ctx) -> str`; `_op_text(node) -> str`; `_paren_inner(node) -> Node | None`. Consistent across all tasks.

**Ordering:** Tasks 1–2 are plumbing with no new semantics. Tasks 3–4 remove the two false-path bugs and are independently valuable. Task 5 carries the loop trap and goes last, so the safe wins land first.
