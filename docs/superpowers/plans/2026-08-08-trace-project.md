# Trace Projection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Resolve each invocation's line steps onto the blocks of its method's source CFG, then read
off what the execution decided — which if-arm ran, which switch-arm, and where each loop iteration
began.

**Architecture:** Stage 2 of unit 3. Consumes `trace-walk`'s invocation tree and `java-src-cfg`'s
per-method CFG (blocks, edges, and the `structure` tree from unit 2). Produces the same invocation
tree annotated with a resolved block sequence and a decision list per construct. No signatures and
no folding — those are stage 3.

**Tech Stack:** Python 3.13, pytest, uv. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-08-08-trace-explanation-design.md` (section "3. The fold",
subsection "Project onto regions")

## Global Constraints

- Run Python commands as `uv run --project python <cmd>`; tests as
  `uv run --project python pytest python/tests/test_trace_project.py`.
- Project style (`CLAUDE.md`): functional core, imperative shell. **No `None`, no `Optional`, no
  `X | None`.** Null objects only: `()`, `""`, `{}`, `False`. **No defensive `.get()` without a
  concrete default.** `Enum` for fixed value sets; **`StrEnum` is banned**. Frozen dataclasses.
- **A step resolves by following CFG successors, never by a global line lookup.** Several blocks can
  report the same source line — `java-src-cfg` splits short-circuit operands and ternaries, and a
  loop header shares its line with the condition. A global `line -> block` map is therefore not a
  function, and picking any match would silently claim a block ran when it did not. Resolution walks
  from the current block through its successors, so only reachable candidates are considered and
  revisits (loops) work naturally.
- **An unresolvable step yields the empty block id `""`, not an exception and not a guess.** A trace
  can legitimately contain lines absent from the CFG: a method compiled from source that has since
  changed, or a construct `java-src-cfg` models differently from javac. Failing the whole projection
  over one step would make the tool unusable on real code; silently inventing a block would corrupt
  every decision downstream. `""` is visible and countable.
- Black formatting, enforced by the pre-commit hook. Never `git commit --no-verify`.
- Assert behaviour, not shape.

## Input contract

From `java-src-cfg` (one CFG per method, `trace` object):

```json
{"class": "...", "method": "...",
 "blocks": [{"id": "B0", "stmts": [{"line": 17, "text": "..."}]}],
 "edges": [{"fromBlock": "B0", "toBlock": "B1", "label": "T"}],
 "structure": {"kind": "method", "line": 12, "parts": {}, "children": [...]}}
```

From `trace-walk`: the invocation tree, whose `body` items are `step` and `call` entries.

## File Structure

- `python/org/mojo/tools/trace_project.py` — **create.** CFG model, step resolution, decision
  extraction, JSON output, `main()`.
- `python/tests/test_trace_project.py` — **create.**
- `python/pyproject.toml` — **modify** in Task 3.
- `docs/tools/trace-project.md` — **create** in Task 3.

---

### Task 1: CFG model and step resolution

**Files:**
- Create: `python/org/mojo/tools/trace_project.py`
- Test: `python/tests/test_trace_project.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  `@dataclass(frozen=True) class Cfg` with `entry: str`, `lines: dict[str, frozenset[int]]`,
  `successors: dict[str, tuple[str, ...]]`;
  `cfg_of(trace: dict) -> Cfg`;
  `resolve_blocks(cfg: Cfg, lines: tuple[int, ...]) -> tuple[str, ...]`.

`resolve_blocks` takes bare line numbers rather than `Step` objects so it has no dependency on
`trace_walk`'s types; the caller in Task 2 maps `Step.line` across.

- [ ] **Step 1: Write the failing test**

Create `python/tests/test_trace_project.py`:

```python
"""Tests for trace_project: resolving trace steps onto source CFG blocks."""

from org.mojo.tools.trace_project import Cfg, cfg_of, resolve_blocks

# ── helpers ───────────────────────────────────────────────────────────────────


def _trace(blocks: dict[str, list[int]], edges: list[tuple[str, str]]) -> dict:
    return {
        "class": "C",
        "method": "m",
        "blocks": [
            {"id": bid, "stmts": [{"line": n, "text": f"s{n}"} for n in lines]}
            for bid, lines in blocks.items()
        ],
        "edges": [{"fromBlock": a, "toBlock": b} for a, b in edges],
        "structure": {"kind": "method", "line": 1, "parts": {}, "children": []},
    }


# ── cfg_of ────────────────────────────────────────────────────────────────────


class TestCfgOf:
    def test_reads_blocks_edges_and_entry(self):
        cfg = cfg_of(_trace({"B0": [10, 11], "B1": [12]}, [("B0", "B1")]))
        assert cfg.entry == "B0"
        assert cfg.lines == {"B0": frozenset({10, 11}), "B1": frozenset({12})}
        assert cfg.successors == {"B0": ("B1",), "B1": ()}

    def test_the_entry_is_the_first_block_in_declaration_order(self):
        cfg = cfg_of(_trace({"B3": [10], "B0": [11]}, []))
        assert cfg.entry == "B3"

    def test_a_block_with_no_statements_has_no_lines(self):
        cfg = cfg_of(_trace({"B0": []}, []))
        assert cfg.lines == {"B0": frozenset()}


# ── resolve_blocks ────────────────────────────────────────────────────────────


class TestResolveBlocks:
    def test_consecutive_lines_in_one_block_stay_in_that_block(self):
        cfg = cfg_of(_trace({"B0": [10, 11, 12]}, []))
        assert resolve_blocks(cfg, (10, 11, 12)) == ("B0", "B0", "B0")

    def test_a_step_beyond_the_current_block_moves_to_the_matching_successor(self):
        cfg = cfg_of(_trace({"B0": [10], "B1": [11], "B2": [12]},
                            [("B0", "B1"), ("B0", "B2")]))
        assert resolve_blocks(cfg, (10, 12)) == ("B0", "B2")

    def test_a_line_shared_by_two_blocks_resolves_to_the_reachable_one(self):
        # B1 and B2 both report line 11 -- the short-circuit case. Only B2 is reachable from B0,
        # so a global line lookup could pick B1 and claim a block ran that never did.
        cfg = cfg_of(
            _trace({"B0": [10], "B1": [11], "B2": [11]}, [("B0", "B2"), ("B1", "B2")])
        )
        assert resolve_blocks(cfg, (10, 11)) == ("B0", "B2")

    def test_a_loop_revisits_its_header(self):
        # B0 header, B1 body, back to B0, then exit B2.
        cfg = cfg_of(
            _trace(
                {"B0": [10], "B1": [11], "B2": [12]},
                [("B0", "B1"), ("B1", "B0"), ("B0", "B2")],
            )
        )
        assert resolve_blocks(cfg, (10, 11, 10, 11, 10, 12)) == (
            "B0", "B1", "B0", "B1", "B0", "B2",
        )

    def test_the_nearest_matching_block_wins_when_several_are_reachable(self):
        # Both B1 and B3 report line 11; B1 is one hop away, B3 is two.
        cfg = cfg_of(
            _trace(
                {"B0": [10], "B1": [11], "B2": [99], "B3": [11]},
                [("B0", "B1"), ("B0", "B2"), ("B2", "B3")],
            )
        )
        assert resolve_blocks(cfg, (10, 11)) == ("B0", "B1")

    def test_an_unresolvable_line_yields_the_empty_block_and_does_not_stop_the_walk(self):
        cfg = cfg_of(_trace({"B0": [10], "B1": [11]}, [("B0", "B1")]))
        assert resolve_blocks(cfg, (10, 999, 11)) == ("B0", "", "B1")

    def test_an_unresolvable_line_does_not_move_the_cursor(self):
        # After the unknown line the walk must still be at B0, so 11 resolves normally.
        cfg = cfg_of(_trace({"B0": [10], "B1": [11]}, [("B0", "B1")]))
        assert resolve_blocks(cfg, (999, 10, 11)) == ("", "B0", "B1")

    def test_no_steps_resolves_to_nothing(self):
        assert resolve_blocks(cfg_of(_trace({"B0": [10]}, [])), ()) == ()
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --project python pytest python/tests/test_trace_project.py -x`
Expected: FAIL at collection — `ModuleNotFoundError: No module named 'org.mojo.tools.trace_project'`.

- [ ] **Step 3: Write the module**

Create `python/org/mojo/tools/trace_project.py`:

```python
"""Resolve a runtime trace's line steps onto the blocks of a source CFG.

A step carries a source line, and several blocks can report the same line: java-src-cfg splits
short-circuit operands and ternaries into their own blocks, and a loop header shares its line with
the condition it tests. A global line-to-block map is therefore not a function. Resolution instead
follows the CFG from the block the execution is currently in, so only reachable candidates are
considered, and a loop's revisit of its header falls out naturally.
"""

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass

NO_BLOCK = ""


@dataclass(frozen=True)
class Cfg:
    entry: str
    lines: dict[str, frozenset[int]]
    successors: dict[str, tuple[str, ...]]


def cfg_of(trace: dict) -> Cfg:
    """Read the blocks and edges of one java-src-cfg method CFG."""
    blocks = trace.get("blocks", [])
    lines = {
        b["id"]: frozenset(s["line"] for s in b.get("stmts", [])) for b in blocks
    }
    successors: dict[str, list[str]] = {b["id"]: [] for b in blocks}
    for edge in trace.get("edges", []):
        successors.setdefault(edge["fromBlock"], []).append(edge["toBlock"])
    return Cfg(
        entry=blocks[0]["id"] if blocks else NO_BLOCK,
        lines=lines,
        successors={bid: tuple(succ) for bid, succ in successors.items()},
    )


def _nearest_with_line(cfg: Cfg, start: str, line: int) -> str:
    """Breadth-first search from start for the closest block reporting line.

    Breadth-first so that "nearest" means fewest edges, and edges are followed in declaration
    order, which makes the choice deterministic when two candidates sit at the same distance.
    The start block is not a candidate -- the caller has already checked it.
    """
    seen = {start}
    queue = deque(cfg.successors.get(start, ()))
    while queue:
        block = queue.popleft()
        if block in seen:
            continue
        seen.add(block)
        if line in cfg.lines.get(block, frozenset()):
            return block
        queue.extend(cfg.successors.get(block, ()))
    return NO_BLOCK


def resolve_blocks(cfg: Cfg, lines: Iterable[int]) -> tuple[str, ...]:
    """Map each executed line to the block it ran in, following the CFG.

    An unresolvable line yields NO_BLOCK and leaves the cursor where it was: a trace can carry lines
    the CFG does not model, and neither raising nor guessing a block is acceptable there.
    """
    resolved: list[str] = []
    current = cfg.entry
    for line in lines:
        if line in cfg.lines.get(current, frozenset()):
            resolved.append(current)
            continue
        found = _nearest_with_line(cfg, current, line)
        resolved.append(found)
        if found:
            current = found
    return tuple(resolved)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --project python pytest python/tests/test_trace_project.py -x`
Expected: PASS, 11 tests.

If `test_a_loop_revisits_its_header` fails by staying in `B1`, the "current block still contains the
line" check is winning when it should not — but note that in that fixture `B1` does not contain line
10, so the check cannot fire. Read the actual resolution before changing anything.

- [ ] **Step 5: Commit**

```bash
git add python/org/mojo/tools/trace_project.py python/tests/test_trace_project.py
git commit -m "feat(trace-project): resolve trace steps onto source CFG blocks"
```

---

### Task 2: Decisions from the resolved sequence

**Files:**
- Modify: `python/org/mojo/tools/trace_project.py`
- Test: `python/tests/test_trace_project.py`

**Interfaces:**
- Consumes: `Cfg`, `resolve_blocks` from Task 1.
- Produces:
  `@dataclass(frozen=True) class Decision` with `kind: str`, `line: int`, `taken: tuple[str, ...]`,
  `iterations: int`, `children: tuple["Decision", ...]`;
  `decisions_of(structure: dict, visited: tuple[str, ...]) -> tuple[Decision, ...]`.

`taken` holds the role names whose entry block appears in `visited` — `("then",)`, `("arm:1",)`,
`("header", "body", "exit")`. `iterations` counts how many times a loop's `header` block appears in
`visited`, and is `0` for non-loop constructs. `children` mirrors the structure tree's nesting.

A construct that was never entered still appears, with `taken=()` and `iterations=0`. Omitting it
would make "this branch never ran" indistinguishable from "this branch does not exist", and the
first is a fact worth reporting.

- [ ] **Step 1: Write the failing test**

Append to `python/tests/test_trace_project.py`:

```python
# ── decisions_of ──────────────────────────────────────────────────────────────


def _construct(kind, line, parts, children=()):
    return {
        "kind": kind,
        "line": line,
        "parts": parts,
        "children": [dict(c) for c in children],
    }


class TestDecisionsOf:
    def test_an_if_reports_the_arm_whose_entry_block_was_visited(self):
        structure = _construct(
            "method", 1, {}, [_construct("if", 3, {"then": "B3", "else": "B4"})]
        )
        (decision,) = decisions_of(structure, ("B0", "B3", "B5"))
        assert (decision.kind, decision.line) == ("if", 3)
        assert decision.taken == ("then",)

    def test_an_if_taken_both_ways_across_the_invocation_reports_both(self):
        structure = _construct(
            "method", 1, {}, [_construct("if", 3, {"then": "B3", "else": "B4"})]
        )
        (decision,) = decisions_of(structure, ("B3", "B4"))
        assert decision.taken == ("then", "else")

    def test_a_construct_never_entered_is_reported_with_nothing_taken(self):
        structure = _construct(
            "method", 1, {}, [_construct("if", 3, {"then": "B3", "else": "B4"})]
        )
        (decision,) = decisions_of(structure, ("B0", "B9"))
        assert decision.taken == ()
        assert decision.iterations == 0

    def test_a_loop_counts_header_visits_as_iterations(self):
        structure = _construct(
            "method",
            1,
            {},
            [_construct("loop:while", 3, {"header": "B1", "body": "B2", "exit": "B7"})],
        )
        (decision,) = decisions_of(structure, ("B0", "B1", "B2", "B1", "B2", "B1", "B7"))
        assert decision.kind == "loop:while"
        assert decision.iterations == 3
        assert set(decision.taken) == {"header", "body", "exit"}

    def test_a_loop_whose_body_never_ran_reports_the_header_but_no_body(self):
        structure = _construct(
            "method",
            1,
            {},
            [_construct("loop:while", 3, {"header": "B1", "body": "B2", "exit": "B7"})],
        )
        (decision,) = decisions_of(structure, ("B0", "B1", "B7"))
        assert decision.iterations == 1
        assert set(decision.taken) == {"header", "exit"}

    def test_nesting_is_preserved(self):
        structure = _construct(
            "method",
            1,
            {},
            [
                _construct(
                    "loop:while",
                    3,
                    {"header": "B1", "body": "B2", "exit": "B7"},
                    [_construct("if", 4, {"then": "B3"})],
                )
            ],
        )
        (loop,) = decisions_of(structure, ("B1", "B2", "B3", "B1", "B7"))
        assert loop.iterations == 2
        (inner,) = loop.children
        assert (inner.kind, inner.line, inner.taken) == ("if", 4, ("then",))

    def test_a_switch_reports_only_the_arms_that_ran(self):
        structure = _construct(
            "method",
            1,
            {},
            [_construct("switch", 3, {"arm:0": "B3", "arm:1": "B4", "default": "B5"})],
        )
        (decision,) = decisions_of(structure, ("B0", "B4"))
        assert decision.taken == ("arm:1",)

    def test_role_order_follows_the_structure_not_the_visit_order(self):
        # parts are declared then/else; visiting else first must not reorder them, or two
        # invocations taking the same arms in different orders would look different.
        structure = _construct(
            "method", 1, {}, [_construct("if", 3, {"then": "B3", "else": "B4"})]
        )
        assert decisions_of(structure, ("B4", "B3"))[0].taken == ("then", "else")

    def test_the_method_root_itself_produces_no_decision(self):
        structure = _construct("method", 1, {}, [])
        assert decisions_of(structure, ("B0",)) == ()
```

Add `Decision` and `decisions_of` to the import block.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --project python pytest python/tests/test_trace_project.py -x`
Expected: FAIL at collection — `ImportError: cannot import name 'Decision'`.

- [ ] **Step 3: Implement**

Append to `trace_project.py`:

```python
@dataclass(frozen=True)
class Decision:
    kind: str
    line: int
    taken: tuple[str, ...]
    iterations: int
    children: tuple["Decision", ...]


def _decision_of(node: dict, visited: tuple[str, ...]) -> Decision:
    parts = node.get("parts", {})
    seen = set(visited)
    return Decision(
        kind=node.get("kind", ""),
        line=node.get("line", 0),
        taken=tuple(role for role, block in parts.items() if block in seen),
        iterations=visited.count(parts.get("header", NO_BLOCK)),
        children=tuple(
            _decision_of(child, visited) for child in node.get("children", [])
        ),
    )


def decisions_of(structure: dict, visited: tuple[str, ...]) -> tuple[Decision, ...]:
    """Decisions for every construct beneath the method root, nesting preserved.

    A construct that was never entered is still reported, with taken=(). Dropping it would make
    "this branch never ran" indistinguishable from "this branch does not exist".
    """
    return tuple(
        _decision_of(child, visited) for child in structure.get("children", [])
    )
```

`taken` iterates `parts` rather than `visited`, so role order follows the structure and two
invocations that took the same arms compare equal regardless of visit order. `iterations` uses
`parts.get("header", NO_BLOCK)` and `visited.count`, which is `0` for any construct without a
`header` role — `NO_BLOCK` never appears in a resolved sequence as a real block, and a step that
failed to resolve contributes `""`, which would inflate the count. Guard it: if the header role is
absent, the count must be `0`.

Read that last point carefully — `visited.count("")` counts unresolved steps. Write it so a
construct with no `header` part yields `0`:

```python
        iterations=visited.count(parts["header"]) if "header" in parts else 0,
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --project python pytest python/tests/test_trace_project.py -x`
Expected: PASS, 20 tests.

- [ ] **Step 5: Add the regression test for the unresolved-step trap**

The bug guarded above is not covered by any test yet. Add one:

```python
    def test_unresolved_steps_do_not_inflate_a_non_loop_constructs_iterations(self):
        # An unresolved step contributes "" to visited. A construct with no header role must not
        # count those as iterations.
        structure = _construct(
            "method", 1, {}, [_construct("if", 3, {"then": "B3", "else": "B4"})]
        )
        (decision,) = decisions_of(structure, ("B3", "", "", ""))
        assert decision.iterations == 0
```

Run it, confirm it passes, and confirm it FAILS against the naive
`visited.count(parts.get("header", NO_BLOCK))` form by temporarily substituting that line back. A
guard never seen failing is not a guard. Restore with a targeted edit, not `git checkout`.

- [ ] **Step 6: Commit**

```bash
git add python/org/mojo/tools/trace_project.py python/tests/test_trace_project.py
git commit -m "feat(trace-project): extract per-construct decisions from the resolved walk"
```

---

### Task 3: Wiring, CLI, real-trace verification, and docs

**Files:**
- Modify: `python/org/mojo/tools/trace_project.py`
- Modify: `python/pyproject.toml`
- Create: `docs/tools/trace-project.md`
- Test: `python/tests/test_trace_project.py`

**Interfaces:**
- Consumes: everything above, plus `trace_walk`'s JSON output.
- Produces: `project_walk(walk: dict, cfgs: dict[tuple[str, str, str], dict]) -> dict`;
  `main(argv: list[str] = []) -> None`, registered as `trace-project`.

`cfgs` is keyed by `(cls, method, desc)` — the same identity `trace-walk` emits — so an overloaded
method gets its own CFG. Since `java-src-cfg` has no descriptor concept, the CLI builds this map by
asking for a CFG per distinct `(cls, method)` seen in the walk and, when a class has overloads,
disambiguating with `find_method_overload_lines`. Where that cannot be resolved, the invocation is
emitted with an empty `visited` and `decisions`, and a `cfgMissing: true` marker.

- [ ] **Step 1: Write the failing test**

Append to `python/tests/test_trace_project.py`:

```python
class TestProjectWalk:
    def _walk(self, body):
        return {
            "sources": {"C": "C.java"},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "body": body,
                }
            ],
        }

    def _cfg_trace(self):
        trace = _trace(
            {"B0": [10], "B1": [11], "B2": [12]}, [("B0", "B1"), ("B0", "B2")]
        )
        trace["structure"] = _construct(
            "method", 9, {}, [_construct("if", 10, {"then": "B1", "else": "B2"})]
        )
        return trace

    def test_an_invocation_gains_its_visited_blocks_and_decisions(self):
        walk = self._walk(
            [{"what": "step", "line": 10, "site": 0}, {"what": "step", "line": 12, "site": 1}]
        )
        out = project_walk(walk, {("C", "m", "()V"): self._cfg_trace()})

        root = out["roots"][0]
        assert root["visited"] == ["B0", "B2"]
        assert root["decisions"] == [
            {"kind": "if", "line": 10, "taken": ["else"], "iterations": 0, "children": []}
        ]
        assert root["cfgMissing"] is False

    def test_a_method_with_no_cfg_is_marked_rather_than_dropped(self):
        walk = self._walk([{"what": "step", "line": 10, "site": 0}])
        out = project_walk(walk, {})

        root = out["roots"][0]
        assert root["cfgMissing"] is True
        assert root["visited"] == []
        assert root["decisions"] == []
        # The invocation itself survives -- a missing CFG must not delete evidence of execution.
        assert root["method"]["method"] == "m"

    def test_callees_are_projected_too(self):
        walk = self._walk(
            [
                {
                    "what": "call",
                    "line": 10,
                    "site": 0,
                    "target": {"cls": "C", "method": "m", "desc": "()V"},
                    "callees": [
                        {
                            "method": {"cls": "C", "method": "m", "desc": "()V"},
                            "exitKind": "normal",
                            "body": [{"what": "step", "line": 11, "site": 0}],
                        }
                    ],
                }
            ]
        )
        out = project_walk(walk, {("C", "m", "()V"): self._cfg_trace()})

        callee = out["roots"][0]["body"][0]["callees"][0]
        assert callee["visited"] == ["B1"]
        assert callee["decisions"][0]["taken"] == ["then"]
```

Add `project_walk` to the import block.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --project python pytest python/tests/test_trace_project.py -x`
Expected: FAIL at collection — `ImportError: cannot import name 'project_walk'`.

- [ ] **Step 3: Implement `project_walk`**

Append to `trace_project.py`. Steps come from the invocation's `body` entries whose `what` is
`"step"`; `call` entries recurse into their `callees`.

```python
def _decision_json(d: Decision) -> dict:
    return {
        "kind": d.kind,
        "line": d.line,
        "taken": list(d.taken),
        "iterations": d.iterations,
        "children": [_decision_json(c) for c in d.children],
    }


def _project_invocation(inv: dict, cfgs: dict) -> dict:
    method = inv.get("method", {})
    key = (method.get("cls", ""), method.get("method", ""), method.get("desc", ""))
    trace = cfgs.get(key, {})
    body = [
        item if item.get("what", "") == "step" else _project_call(item, cfgs)
        for item in inv.get("body", [])
    ]
    if not trace:
        return {**inv, "body": body, "visited": [], "decisions": [], "cfgMissing": True}

    cfg = cfg_of(trace)
    steps = tuple(
        item["line"] for item in inv.get("body", []) if item.get("what", "") == "step"
    )
    visited = resolve_blocks(cfg, steps)
    decisions = decisions_of(trace.get("structure", {}), visited)
    return {
        **inv,
        "body": body,
        "visited": list(visited),
        "decisions": [_decision_json(d) for d in decisions],
        "cfgMissing": False,
    }


def _project_call(item: dict, cfgs: dict) -> dict:
    return {
        **item,
        "callees": [_project_invocation(c, cfgs) for c in item.get("callees", [])],
    }


def project_walk(walk: dict, cfgs: dict) -> dict:
    return {
        **walk,
        "roots": [_project_invocation(r, cfgs) for r in walk.get("roots", [])],
    }
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --project python pytest python/tests/test_trace_project.py -x`
Expected: PASS, 24 tests.

- [ ] **Step 5: Write the CLI**

Read `python/org/mojo/tools/xtrace_source_enrich.py`'s `main()` for the source-root discovery
conventions this repo uses (`--source-root`, `--source-pattern`, `--source-dir`), then write `main`:

- `--walk <file>` (required): `trace-walk` output JSON.
- `--source-dir <dir>` (repeatable) and `--source-root <dir>` / `--source-pattern`: where to find
  `.java` files, following `xtrace_source_enrich`'s discovery exactly.
- `--output <file>`: writes stdout if omitted.

Build `cfgs` by collecting every distinct `(cls, method, desc)` from the walk — including nested
callees — locating the class's source file via the walk's `sources` map first and falling back to
source-root search by class name, and calling `java_src_cfg.build_method_cfg` +
`java_src_cfg.cfg_to_json` for each. Use `find_method_overload_lines` to pass a `line_hint` when a
class has more than one method of that name; when the hint cannot be determined, leave the entry out
so the invocation is marked `cfgMissing` rather than projected against the wrong overload.

Log a one-line summary through `logging`: how many methods were resolved, how many were missing, and
how many steps resolved to `""`. Those three counts are the tool's own honesty check and must be
visible without reading the JSON.

- [ ] **Step 6: Register the entry point**

In `python/pyproject.toml`, under `[project.scripts]`:

```toml
trace-project = "org.mojo.tools.trace_project:main"
```

- [ ] **Step 7: Verify on a real trace, end to end**

Reuse the `Demo` fixture from the trace-walk plan's Step 6. Work in the scratchpad
`/private/tmp/claude-501/-home-dev-code-java-bytecode-tools/889b1243-0402-4f9a-ad50-2b870c61e202/scratchpad/project`.

Produce a real trace exactly as that plan does (build the agent, `javac -g`, run under
`-javaagent` with `-Dlogging.agent.json=true -Dlogging.agent.trace=true`), run `trace-walk`, then
`trace-project` with `--source-dir` pointing at the generated sources.

`Demo.run` is:

```java
void run(int limit) {
  for (int i = 0; i < limit; i++) {
    if (i % 2 == 0) { add(i); }
  }
}
```

called with `limit=5`. Confirm in the projected output:
- `run`'s decisions contain one `loop:for` with **`iterations == 6`** — the header is evaluated once
  per iteration plus once more to fail the test. If you observe 5, the exit evaluation is being
  missed; if 11, the header block is being double-counted. Report the actual number and reconcile it
  with the source before accepting it.
- nested beneath that loop, one `if` whose `taken` is `["then"]` — `i % 2 == 0` held on 0, 2, 4.
- `cfgMissing` is `false` for `main`, `run` and `add`.
- the count of `""` entries across all `visited` arrays is **0**. Any non-zero value means the CFG
  and the bytecode disagree about a line, and must be explained, not ignored.

**Prove the projection can fail.** Re-run `trace-project` against a *different* method's CFG by
temporarily editing the fixture source (add a statement to `run` and recompile the source only, not
the class file, so the CFG's lines no longer match the trace). Confirm the `""` count rises and the
loop's `iterations` changes. Restore. A projection that reports the same answer against a mismatched
CFG is not reading the CFG at all.

Record all observed numbers in the commit message.

- [ ] **Step 8: Write the tool doc**

Create `docs/tools/trace-project.md` following the neighbouring tool docs: summary, invocation,
options table, input requirements, output schema, and a worked example using `Demo` with its real
numbers.

State explicitly: steps resolve by following CFG successors rather than by a global line lookup, and
why (several blocks can report one line); an unresolvable step yields `""` and is counted in the
summary log; and a construct that never ran is still reported with `taken: []`.

- [ ] **Step 9: Run the full Python suite**

Run: `uv run --project python pytest python/tests/`
Expected: PASS.

- [ ] **Step 10: Commit**

```bash
git add python/org/mojo/tools/trace_project.py python/tests/test_trace_project.py \
        python/pyproject.toml docs/tools/trace-project.md README.md
git commit -m "feat(trace-project): CLI, walk projection and tool documentation"
```
