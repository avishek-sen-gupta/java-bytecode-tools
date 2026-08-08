# Trace Fold Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Collapse a projected trace into a summary: sign every invocation by what it decided and
what it called, then group consecutive identical loop passes into runs — `1-36 ABCD, 37 ABXD,
38-1000 ABCD`.

**Architecture:** Stage 3b. A prerequisite in `trace-project` (annotate each body item with the block
it resolved to, so a callee can be attributed to the pass it ran in), then a new `trace-fold` tool
that is pure computation over the projected JSON — no CFGs, no source, no trace.

**Tech Stack:** Python 3.13, pytest, uv. No new dependencies; hashing via `hashlib`.

**Spec:** `docs/superpowers/specs/2026-08-08-trace-explanation-design.md` (section "3. The fold",
subsections "Sign bottom-up", "Fold into runs, not buckets", "Degrade honestly")

## Global Constraints

- `uv run --project python <cmd>`; tests via `uv run --project python pytest`.
- Python style (`CLAUDE.md`): **no `None`/`Optional`**, null objects only, `Enum` not `StrEnum`,
  frozen dataclasses, no bare `.get()` without a concrete default.
- **Trip-count magnitude is excluded from signatures**, a `bodyRan?` bit is included. With the count
  in, `process(10 items)` and `process(11 items)` never fold, and since nearly every real loop is
  data-dependent almost nothing would fold at all. Zero-versus-nonzero is a shape difference; ten
  versus eleven is a magnitude and becomes an annotation.
- **`cls` comes from the invocation's own `method.cls`** — the runtime class — never from a call
  site's `target.cls`, which is the static type. Folding `ArrayList.add` together with
  `LinkedList.add` would be the single most misleading thing this tool could do.
- **Runs are consecutive**, not buckets. `999× A, 1× B` says an anomaly existed; `1-36 A, 37 B,
  38-1000 A` says where. The position is in the data and costs nothing to keep.
- Black, enforced by the pre-commit hook. Never `git commit --no-verify`.

---

### Task 1: Body items carry their resolved block

**Files:**
- Modify: `python/org/mojo/tools/trace_project.py`
- Modify: `docs/tools/trace-project.md`
- Test: `python/tests/test_trace_project.py`

**Interfaces:**
- Produces: every `body` item gains `"block": "<id>"` — the block it resolved to, `""` when
  unresolved. `resolve_body` already computes exactly this sequence; it is currently discarded
  except as the aggregate `visited`.

Without this, `passes` segments `visited` while calls live in `body`, so there is no way to say which
pass a callee ran in — and a signature that cannot see that is not deep.

- [ ] **Step 1: Write the failing test**

Append to `python/tests/test_trace_project.py`:

```python
class TestBodyItemBlocks:
    def _cfg(self):
        return {
            "class": "C",
            "method": "m",
            "blocks": [
                {"id": "B0", "stmts": [{"line": 3, "text": "f();"}]},
                {"id": "B1", "stmts": [{"line": 4, "text": "g();"}]},
            ],
            "edges": [{"fromBlock": "B0", "toBlock": "B1"}],
            "structure": _construct("method", 2, {}, []),
        }

    def test_each_body_item_records_the_block_it_resolved_to(self):
        walk = {
            "sources": {},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "body": [
                        {"what": "step", "line": 3, "site": 0},
                        {"what": "step", "line": 4, "site": 1},
                    ],
                }
            ],
        }
        body = project_walk(walk, {("C", "m", "()V"): self._cfg()})["roots"][0]["body"]
        assert [item["block"] for item in body] == ["B0", "B1"]

    def test_the_blocks_agree_with_visited(self):
        walk = {
            "sources": {},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "body": [
                        {"what": "step", "line": 3, "site": 0},
                        {"what": "step", "line": 4, "site": 1},
                    ],
                }
            ],
        }
        root = project_walk(walk, {("C", "m", "()V"): self._cfg()})["roots"][0]
        assert [item["block"] for item in root["body"]] == root["visited"]

    def test_an_unresolved_item_records_the_empty_block(self):
        walk = {
            "sources": {},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "body": [{"what": "step", "line": 99, "site": 0}],
                }
            ],
        }
        body = project_walk(walk, {("C", "m", "()V"): self._cfg()})["roots"][0]["body"]
        assert body[0]["block"] == ""
```

- [ ] **Step 2: Run to verify it fails**

Run: `uv run --project python pytest python/tests/test_trace_project.py::TestBodyItemBlocks -x`
Expected: FAIL — `KeyError: 'block'`.

- [ ] **Step 3: Implement**

`resolve_body` returns one entry per item already. In `_project_invocation`, zip that sequence onto
the body items when building the output, so `body[i]["block"] == visited[i]`.

Note the existing code builds `body` (recursing into calls) *before* computing `visited`. Reorder so
`visited` is available, then attach. Keep the recursion into `callees` exactly as it is.

Where `resolve_body` appends nothing for an item — a branch whose destination is not recorded — the
lengths would diverge. Make `resolve_body` append **one entry per input item**, using `NO_BLOCK` for
items it does not resolve, so the two sequences are the same length by construction. `visited` is
then `[b for b in blocks if b]`... **no** — that would change `visited`'s meaning and break
`decisions_of`. Instead return both: a per-item sequence for annotation and the existing
`visited` for decisions. Add a second function rather than overloading the first, and give it a name
that says which is which.

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run --project python pytest python/tests/`
Expected: PASS. If `test_the_blocks_agree_with_visited` fails, the two sequences have diverged —
that is the bug this step exists to prevent, so fix the production code, not the test.

- [ ] **Step 5: Document and commit**

Add `block` to the body-item schema in `docs/tools/trace-project.md`.

```bash
git add python/org/mojo/tools/trace_project.py python/tests/test_trace_project.py \
        docs/tools/trace-project.md
git commit -m "feat(trace-project): annotate each body item with its resolved block"
```

---

### Task 2: Signatures

**Files:**
- Create: `python/org/mojo/tools/trace_fold.py`
- Test: `python/tests/test_trace_fold.py`

**Interfaces:**
- Produces: `signature(inv: dict) -> str` — a hex digest;
  `decision_shape(decision: dict) -> tuple` — the hashable shape of one decision;
  `pass_signature(decisions: list, calls: list) -> str`.

- [ ] **Step 1: Write the failing test**

Create `python/tests/test_trace_fold.py`:

```python
"""Tests for trace_fold: signing and folding a projected trace."""

from org.mojo.tools.trace_fold import signature

# ── helpers ───────────────────────────────────────────────────────────────────


def _inv(cls="C", method="m", desc="()V", exit_kind="normal", decisions=(), body=()):
    return {
        "method": {"cls": cls, "method": method, "desc": desc},
        "exitKind": exit_kind,
        "decisions": list(decisions),
        "body": list(body),
    }


def _decision(kind="if", line=3, taken=(), iterations=0, passes=(), children=()):
    return {
        "kind": kind,
        "line": line,
        "taken": list(taken),
        "iterations": iterations,
        "passes": [list(p) for p in passes],
        "children": list(children),
    }


def _call(target_method="n", callees=()):
    return {
        "what": "call",
        "line": 3,
        "site": 0,
        "block": "B0",
        "target": {"cls": "C", "method": target_method, "desc": "()V"},
        "callees": list(callees),
    }


class TestSignature:
    def test_identical_invocations_share_a_signature(self):
        a = _inv(decisions=[_decision(taken=["then"])])
        b = _inv(decisions=[_decision(taken=["then"])])
        assert signature(a) == signature(b)

    def test_a_different_arm_changes_the_signature(self):
        then = _inv(decisions=[_decision(taken=["then"])])
        other = _inv(decisions=[_decision(taken=["else"])])
        assert signature(then) != signature(other)

    def test_the_runtime_class_is_part_of_the_signature(self):
        # ArrayList.add and LinkedList.add must never fold together.
        array = _inv(cls="java.util.ArrayList", method="add")
        linked = _inv(cls="java.util.LinkedList", method="add")
        assert signature(array) != signature(linked)

    def test_returning_and_throwing_differ_even_on_the_same_path(self):
        returned = _inv(decisions=[_decision(taken=["then"])])
        threw = _inv(exit_kind="threw", decisions=[_decision(taken=["then"])])
        assert signature(returned) != signature(threw)

    def test_trip_count_magnitude_does_not_change_the_signature(self):
        # process(10 items) and process(11 items) are the same shape. With counts in the
        # signature, no data-dependent loop would ever fold.
        ten = _inv(decisions=[_decision(kind="loop:for", iterations=10)])
        eleven = _inv(decisions=[_decision(kind="loop:for", iterations=11)])
        assert signature(ten) == signature(eleven)

    def test_a_body_that_never_ran_differs_from_one_that_ran(self):
        never = _inv(decisions=[_decision(kind="loop:for", iterations=0)])
        once = _inv(decisions=[_decision(kind="loop:for", iterations=1)])
        assert signature(never) != signature(once)

    def test_a_callee_that_behaved_differently_changes_the_callers_signature(self):
        # Deep by construction: a shallow signature would call these identical.
        quiet = _inv(body=[_call(callees=[_inv(method="n", decisions=[_decision(taken=["then"])])])])
        loud = _inv(body=[_call(callees=[_inv(method="n", decisions=[_decision(taken=["else"])])])])
        assert signature(quiet) != signature(loud)

    def test_an_uninstrumented_callee_is_identified_by_its_target(self):
        one = _inv(body=[_call(target_method="n")])
        two = _inv(body=[_call(target_method="other")])
        assert signature(one) != signature(two)

    def test_the_order_of_calls_matters(self):
        forward = _inv(body=[_call(target_method="a"), _call(target_method="b")])
        reverse = _inv(body=[_call(target_method="b"), _call(target_method="a")])
        assert signature(forward) != signature(reverse)

    def test_line_numbers_of_steps_do_not_affect_the_signature(self):
        # Steps are implied by the decisions; including them would split invocations that made
        # identical decisions merely because a step landed on a different line.
        a = _inv(body=[{"what": "step", "line": 3, "site": 0, "block": "B0"}])
        b = _inv(body=[{"what": "step", "line": 99, "site": 4, "block": "B0"}])
        assert signature(a) == signature(b)
```

- [ ] **Step 2: Run to verify it fails**

Run: `uv run --project python pytest python/tests/test_trace_fold.py -x`
Expected: FAIL at collection — `ModuleNotFoundError: No module named 'org.mojo.tools.trace_fold'`.

- [ ] **Step 3: Implement**

Create `python/org/mojo/tools/trace_fold.py`:

```python
"""Fold a projected trace into a summary of what the execution did.

Signing is bottom-up and deep: an invocation's signature covers its own decisions and, recursively,
the signatures of everything it called. Two invocations share a signature only when the whole
subtree beneath them matched, so "1000 identical iterations" is a claim that has been checked rather
than one that merely looks true from the top.

Trip-count magnitude is deliberately excluded and only a ran/did-not-run bit is kept: with counts in
the signature, no data-dependent loop would ever fold, and almost every real loop is data-dependent.
"""

import hashlib
import json
from collections.abc import Iterable

_STEP = "step"
_CALL = "call"


def _calls(body: Iterable[dict]) -> list[dict]:
    return [item for item in body if item.get("what", "") == _CALL]


def decision_shape(decision: dict) -> tuple:
    """The part of a decision that distinguishes one execution shape from another."""
    return (
        decision.get("kind", ""),
        decision.get("line", 0),
        tuple(decision.get("taken", [])),
        decision.get("iterations", 0) > 0,
        tuple(_run_shapes(decision)),
        tuple(decision_shape(c) for c in decision.get("children", [])),
    )


def _run_shapes(decision: dict) -> list:
    """One entry per group of consecutive identical passes -- the loop's shape, not its length."""
    shapes = [
        tuple(decision_shape(d) for d in group) for group in decision.get("passes", [])
    ]
    return [shape for i, shape in enumerate(shapes) if i == 0 or shape != shapes[i - 1]]


def _call_shape(call: dict) -> tuple:
    target = call.get("target", {})
    callees = call.get("callees", [])
    if callees:
        return ("callee", tuple(_invocation_shape(c) for c in callees))
    return (
        "opaque",
        target.get("cls", ""),
        target.get("method", ""),
        target.get("desc", ""),
    )


def _invocation_shape(inv: dict) -> tuple:
    method = inv.get("method", {})
    return (
        method.get("cls", ""),
        method.get("method", ""),
        method.get("desc", ""),
        inv.get("exitKind", ""),
        tuple(decision_shape(d) for d in inv.get("decisions", [])),
        tuple(_call_shape(c) for c in _calls(inv.get("body", []))),
    )


def signature(inv: dict) -> str:
    """A digest of an invocation's whole execution shape, computed bottom-up."""
    payload = json.dumps(_invocation_shape(inv), separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]
```

`_run_shapes` collapses consecutive identical passes before hashing, so a loop that ran the same
shape 1000 times signs the same as one that ran it twice — the count is a magnitude, the number of
*distinct consecutive groups* is the shape.

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run --project python pytest python/tests/test_trace_fold.py`
Then: `uv run --project python pytest python/tests/`
Expected: PASS, 10 new tests.

- [ ] **Step 5: Commit**

```bash
git add python/org/mojo/tools/trace_fold.py python/tests/test_trace_fold.py
git commit -m "feat(trace-fold): deep signatures over projected invocations"
```

---

### Task 3: Runs, degradation, CLI and verification

**Files:**
- Modify: `python/org/mojo/tools/trace_fold.py`
- Modify: `python/pyproject.toml`
- Create: `docs/tools/trace-fold.md`
- Test: `python/tests/test_trace_fold.py`

**Interfaces:**
- Produces: `@dataclass(frozen=True) class Run` with `first: int`, `last: int`, `signature: str`,
  `decisions: tuple`; `runs_of(decision: dict) -> tuple[Run, ...]`;
  `fold(projected: dict, split_ratio: float = 0.5) -> dict`;
  `main(argv: list[str] = []) -> None` registered as `trace-fold`.

Pass indices in `Run` are **1-based and inclusive**, matching how a person counts iterations.

- [ ] **Step 1: Write the failing test**

Append to `python/tests/test_trace_fold.py`:

```python
class TestRuns:
    def _loop(self, arms):
        return _decision(
            kind="loop:for",
            iterations=len(arms),
            passes=[[_decision(line=4, taken=list(a))] for a in arms],
        )

    def test_uniform_passes_collapse_to_one_run(self):
        runs = runs_of(self._loop([["then"]] * 1000))
        assert [(r.first, r.last) for r in runs] == [(1, 1000)]

    def test_a_single_divergent_pass_is_broken_out_with_its_position(self):
        arms = [["then"]] * 36 + [["else"]] + [["then"]] * 963
        runs = runs_of(self._loop(arms))
        assert [(r.first, r.last) for r in runs] == [(1, 36), (37, 37), (38, 1000)]

    def test_runs_either_side_of_an_anomaly_share_a_signature(self):
        arms = [["then"]] * 3 + [["else"]] + [["then"]] * 3
        first, odd, last = runs_of(self._loop(arms))
        assert first.signature == last.signature
        assert odd.signature != first.signature

    def test_a_loop_that_never_ran_has_no_runs(self):
        assert runs_of(_decision(kind="loop:for", iterations=0)) == ()

    def test_alternating_passes_produce_a_run_each(self):
        runs = runs_of(self._loop([["then"], ["else"], ["then"], ["else"]]))
        assert [(r.first, r.last) for r in runs] == [(1, 1), (2, 2), (3, 3), (4, 4)]


class TestDegradation:
    def _accumulator(self, n):
        # Every pass differs from the last: the shape a stateful body produces.
        return _decision(
            kind="loop:for",
            iterations=n,
            passes=[[_decision(line=4, taken=[f"arm:{i}"])] for i in range(n)],
        )

    def test_a_loop_whose_passes_all_differ_is_reported_as_degraded(self):
        folded = fold({"roots": [_inv(decisions=[self._accumulator(100)])]})
        loop = folded["roots"][0]["decisions"][0]
        assert loop["degraded"] is True
        assert loop["distinctPasses"] == 100
        assert loop["runs"] == []

    def test_a_uniform_loop_is_not_degraded(self):
        uniform = _decision(
            kind="loop:for",
            iterations=100,
            passes=[[_decision(line=4, taken=["then"])] for _ in range(100)],
        )
        folded = fold({"roots": [_inv(decisions=[uniform])]})
        loop = folded["roots"][0]["decisions"][0]
        assert loop["degraded"] is False
        assert len(loop["runs"]) == 1

    def test_the_split_ratio_is_a_knob(self):
        # Six passes in three runs: degraded at a strict threshold, not at a lax one.
        arms = [["a"], ["a"], ["b"], ["b"], ["c"], ["c"]]
        loop = _decision(
            kind="loop:for",
            iterations=6,
            passes=[[_decision(line=4, taken=a)] for a in arms],
        )
        strict = fold({"roots": [_inv(decisions=[loop])]}, split_ratio=0.4)
        lax = fold({"roots": [_inv(decisions=[loop])]}, split_ratio=0.9)
        assert strict["roots"][0]["decisions"][0]["degraded"] is True
        assert lax["roots"][0]["decisions"][0]["degraded"] is False
```

Add `Run`, `runs_of` and `fold` to the import block.

- [ ] **Step 2: Run to verify it fails**

Run: `uv run --project python pytest python/tests/test_trace_fold.py -x`
Expected: FAIL at collection — `ImportError: cannot import name 'Run'`.

- [ ] **Step 3: Implement runs and degradation**

Group consecutive passes by signature; a run records its 1-based inclusive bounds and the decisions
of its first pass (they are identical across the run by definition).

Degradation: when the number of distinct runs exceeds `split_ratio × iterations`, emit
`degraded: true`, `distinctPasses: <count>` and an empty `runs` list. Emitting a thousand runs
drowns the reader; folding them as though uniform lies. The threshold is a knob with no evidence
behind its default — say so in the docstring.

`fold` walks the projected tree, replacing each loop decision's `passes` with `runs` (plus
`degraded` / `distinctPasses`), attaching `signature` to every invocation, and recursing into
callees.

- [ ] **Step 4: Write the CLI**

`--projected <file>` (required), `--output <file>`, `--split-ratio <float>` defaulting to `0.5`.
Follow `trace_project.main`'s conventions. Log a summary: invocations signed, distinct signatures,
loops folded, loops degraded.

Register in `python/pyproject.toml`:

```toml
trace-fold = "org.mojo.tools.trace_fold:main"
```

- [ ] **Step 5: Verify on a real trace**

Work in
`/private/tmp/claude-501/-home-dev-code-java-bytecode-tools/889b1243-0402-4f9a-ad50-2b870c61e202/scratchpad/fold`.

Build the agent, then a fixture whose loop is uniform except for one pass — the case the whole tool
exists for:

```java
package demo;
public class Demo {
  int total = 0;
  void step(int n) { total = total + n; }
  void hiccup(int n) { total = total - n; }
  void run(int limit) {
    for (int i = 0; i < limit; i++) {
      if (i == 37) { hiccup(i); } else { step(i); }
    }
  }
  public static void main(String[] a) { new Demo().run(100); }
}
```

Run it under the agent with `-Dlogging.agent.json=true -Dlogging.agent.trace=true`, then
`trace-walk`, `trace-project`, `trace-fold`, and print `run`'s loop runs.

Required: **three runs — `(1,37)`, `(38,38)`, `(39,100)`** — and the first and third sharing a
signature while the middle differs. Note the off-by-one against the source: `i == 37` is the *38th*
pass because `i` starts at 0, and passes are numbered from 1. If you observe `(1,36)/(37,37)/(38,100)`
the numbering is 0-based and must be fixed; if you observe one run, the fold has lost the anomaly.

**Prove it discriminates:** re-run with the `if` condition changed to `i == -1` (never true) and
confirm a single run `(1,100)`.

Record both outputs in the commit message.

- [ ] **Step 6: Document and commit**

Create `docs/tools/trace-fold.md` following the neighbouring tool docs: summary, invocation, options,
input, output schema, worked example with the real numbers above. State what the signature covers
and what it deliberately excludes (trip-count magnitude, step lines, values), that runs are
consecutive and 1-based inclusive, and that `degraded` means the fold declined to summarise rather
than that the loop was uniform.

State the limit plainly: the trace carries no values, so two passes that made identical decisions
fold together even if they computed different things. The signature answers "same control flow", not
"same computation".

```bash
git add python/org/mojo/tools/trace_fold.py python/tests/test_trace_fold.py \
        python/pyproject.toml docs/tools/trace-fold.md README.md
git commit -m "feat(trace-fold): fold loop passes into runs with honest degradation"
```
