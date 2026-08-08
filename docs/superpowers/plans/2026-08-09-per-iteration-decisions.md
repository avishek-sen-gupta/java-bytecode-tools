# Per-Iteration Decisions Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `trace-project` report what each loop iteration did, and make `iterations` mean body
executions rather than header evaluations — the two things the fold needs and the projection does
not yet provide.

**Architecture:** Stage 3a. `trace-project` already holds `visited` and the structure tree, so
segmenting the block sequence into per-iteration slices belongs here. The fold that follows then
needs no knowledge of CFGs at all: it groups and hashes decisions that are already computed.

**Tech Stack:** Python 3.13, pytest, uv.

**Spec:** `docs/superpowers/specs/2026-08-08-trace-explanation-design.md` (section "3. The fold")

## Two problems, both visible in real output

Running the pipeline over `Demo.run(5)`, whose loop body executes five times:

```json
{"kind": "loop:for", "line": 5, "taken": ["header", "body"], "iterations": 6,
 "children": [{"kind": "if", "line": 6, "taken": ["then"], "iterations": 0, "children": []}]}
```

1. **`iterations` is 6, not 5.** It counts visits to the header block, and a `for` loop evaluates its
   condition once more than it runs its body — the final evaluation is what ends the loop. A
   narrative saying "6 iterations" of a body that ran 5 times is wrong. `iterations` must count
   **body entries**.
2. **The nested `if` says `taken: ["then"]` for the whole invocation.** The arm ran on i = 0, 2, 4
   and not on 1, 3, but the aggregate cannot express that. Folding iterations into runs — the point
   of the exercise — needs each iteration's own decisions.

## Global Constraints

- `uv run --project python <cmd>`; tests via `uv run --project python pytest`.
- Python style (`CLAUDE.md`): **no `None`/`Optional`**, null objects only, `Enum` not `StrEnum`,
  frozen dataclasses, no bare `.get()` without a concrete default.
- **`iterations` changes meaning.** This is a deliberate breaking change to the schema, not an
  addition. Any test asserting `iterations == 6` for a five-pass loop was asserting the bug and must
  be inverted, not preserved.
- Black, enforced by the pre-commit hook. Never `git commit --no-verify`.
- Assert behaviour, not shape.

---

### Task 1: `iterations` counts body executions

**Files:**
- Modify: `python/org/mojo/tools/trace_project.py`
- Modify: `docs/tools/trace-project.md`
- Test: `python/tests/test_trace_project.py`

**Interfaces:**
- Consumes: nothing new.
- Produces: `Decision.iterations` counting occurrences of the `body` role's entry block in
  `visited`, `0` for a construct with no `body` role.

- [ ] **Step 1: Write the failing test**

Append to `TestDecisionsOf` in `python/tests/test_trace_project.py`:

```python
    def test_iterations_counts_body_executions_not_header_evaluations(self):
        # A for loop evaluates its condition once more than it runs its body -- the last evaluation
        # is what ends the loop. Counting header visits reports one iteration too many.
        structure = _construct(
            "method",
            1,
            {},
            [_construct("loop:for", 3, {"header": "B1", "body": "B2", "exit": "B7"})],
        )
        visited = ("B1", "B2", "B1", "B2", "B1", "B2", "B1", "B7")

        (decision,) = decisions_of(structure, visited)

        assert decision.iterations == 3

    def test_a_loop_whose_body_never_ran_reports_zero_iterations(self):
        structure = _construct(
            "method",
            1,
            {},
            [_construct("loop:while", 3, {"header": "B1", "body": "B2", "exit": "B7"})],
        )

        (decision,) = decisions_of(structure, ("B0", "B1", "B7"))

        assert decision.iterations == 0
        assert set(decision.taken) == {"header", "exit"}
```

Then find every existing assertion about `iterations` and correct the ones that encode the old
meaning. `test_a_loop_counts_header_visits_as_iterations` is named for the bug — rename it and fix
its expectation. `test_nesting_is_preserved` and `test_a_loop_whose_body_never_ran_reports_the_header_but_no_body`
also assert header counts.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --project python pytest python/tests/test_trace_project.py -k iterations -x`
Expected: FAIL — `assert 4 == 3`, the header being visited four times for three body passes.

- [ ] **Step 3: Implement**

In `_decision_of`, replace the `header`-based count:

```python
        iterations=visited.count(parts["body"]) if "body" in parts else 0,
```

- [ ] **Step 4: Run the whole suite**

Run: `uv run --project python pytest python/tests/`
Expected: PASS. Any remaining failure is a test that encoded the old meaning — fix the test's
expectation, and say which ones in the commit message.

- [ ] **Step 5: Update the docs**

In `docs/tools/trace-project.md`, correct the description of `iterations` to *how many times the
loop's body executed*, and state explicitly that this is fewer than the number of condition
evaluations, because the evaluation that ends the loop does not run the body. Update the worked
example's numbers by re-running it.

- [ ] **Step 6: Commit**

```bash
git add python/org/mojo/tools/trace_project.py python/tests/test_trace_project.py \
        docs/tools/trace-project.md
git commit -m "fix(trace-project): iterations counts body executions, not header evaluations"
```

---

### Task 2: Per-iteration decisions

**Files:**
- Modify: `python/org/mojo/tools/trace_project.py`
- Test: `python/tests/test_trace_project.py`

**Interfaces:**
- Consumes: Task 1's `iterations`.
- Produces: `Decision.passes: tuple[tuple["Decision", ...], ...]` — one entry per body execution,
  each holding the decisions of the constructs nested in that loop *for that pass alone*. Empty for
  a non-loop construct. JSON key `passes`.

Named `passes` rather than `iterations` because `iterations` is already the count; a reader seeing
both `iterations: 5` and `passes: [...]` of length 5 should not have to work out which is which.

**How to segment.** A pass runs from one occurrence of the `body` entry block in `visited` up to the
next occurrence of the `body` block, or to the end of the sequence — whichever comes first. The
header evaluation that ends the loop falls outside every pass, which is correct: it ran no body.
Slice indices come from `visited`, so nested constructs are evaluated against exactly the blocks
that executed during that pass.

- [ ] **Step 1: Write the failing test**

Append to `python/tests/test_trace_project.py`:

```python
class TestPerIterationDecisions:
    def _loop_with_if(self):
        return _construct(
            "method",
            1,
            {},
            [
                _construct(
                    "loop:for",
                    3,
                    {"header": "B1", "body": "B2", "exit": "B9"},
                    [_construct("if", 4, {"then": "B3", "else": "B4"})],
                )
            ],
        )

    def test_each_pass_reports_only_the_arms_that_ran_in_it(self):
        # then, else, then -- the aggregate cannot say this, which is the whole point.
        visited = (
            "B1", "B2", "B3",
            "B1", "B2", "B4",
            "B1", "B2", "B3",
            "B1", "B9",
        )

        (loop,) = decisions_of(self._loop_with_if(), visited)

        assert loop.iterations == 3
        assert len(loop.passes) == 3
        assert [p[0].taken for p in loop.passes] == [("then",), ("else",), ("then",)]

    def test_the_aggregate_still_reports_both_arms(self):
        visited = ("B1", "B2", "B3", "B1", "B2", "B4", "B1", "B9")

        (loop,) = decisions_of(self._loop_with_if(), visited)

        assert loop.children[0].taken == ("then", "else")

    def test_the_final_header_evaluation_is_not_a_pass(self):
        # The condition is evaluated once more to end the loop; that evaluation ran no body.
        visited = ("B1", "B2", "B3", "B1", "B9")

        (loop,) = decisions_of(self._loop_with_if(), visited)

        assert len(loop.passes) == 1
        assert loop.passes[0][0].taken == ("then",)

    def test_a_non_loop_construct_has_no_passes(self):
        structure = _construct(
            "method", 1, {}, [_construct("if", 3, {"then": "B3", "else": "B4"})]
        )

        (decision,) = decisions_of(structure, ("B3",))

        assert decision.passes == ()

    def test_a_loop_that_never_ran_its_body_has_no_passes(self):
        (loop,) = decisions_of(self._loop_with_if(), ("B1", "B9"))

        assert loop.iterations == 0
        assert loop.passes == ()

    def test_a_nested_loop_segments_within_its_enclosing_pass(self):
        structure = _construct(
            "method",
            1,
            {},
            [
                _construct(
                    "loop:for",
                    3,
                    {"header": "B1", "body": "B2", "exit": "B9"},
                    [
                        _construct(
                            "loop:while",
                            4,
                            {"header": "B5", "body": "B6", "exit": "B8"},
                        )
                    ],
                )
            ],
        )
        # Outer pass 1 runs the inner body twice, outer pass 2 runs it once.
        visited = (
            "B1", "B2", "B5", "B6", "B5", "B6", "B5", "B8",
            "B1", "B2", "B5", "B6", "B5", "B8",
            "B1", "B9",
        )

        (outer,) = decisions_of(structure, visited)

        assert outer.iterations == 2
        assert [p[0].iterations for p in outer.passes] == [2, 1]

    def test_passes_appear_in_the_json(self):
        visited = ("B1", "B2", "B3", "B1", "B9")
        walk = {
            "sources": {},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "body": [],
                }
            ],
        }
        decision = _decision_json(decisions_of(self._loop_with_if(), visited)[0])
        assert decision["passes"] == [
            [
                {
                    "kind": "if",
                    "line": 4,
                    "taken": ["then"],
                    "iterations": 0,
                    "passes": [],
                    "children": [],
                }
            ]
        ]
        assert walk["roots"][0]["body"] == []
```

Add `_decision_json` to the import block.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --project python pytest python/tests/test_trace_project.py::TestPerIterationDecisions -x`
Expected: FAIL — `AttributeError: 'Decision' object has no attribute 'passes'`.

- [ ] **Step 3: Implement**

Add the field to `Decision`:

```python
    passes: tuple[tuple["Decision", ...], ...] = ()
```

Add the slicer and use it in `_decision_of`:

```python
def _pass_slices(visited: tuple[str, ...], body: str) -> tuple[tuple[str, ...], ...]:
    """One slice of `visited` per execution of a loop body.

    A pass starts where the body's entry block appears and runs to the next such appearance, or to
    the end. The condition evaluation that ends the loop falls outside every slice, which is right:
    it ran no body.
    """
    starts = [i for i, block in enumerate(visited) if block == body]
    bounds = starts[1:] + [len(visited)]
    return tuple(visited[start:end] for start, end in zip(starts, bounds))
```

```python
def _decision_of(node: dict, visited: tuple[str, ...]) -> Decision:
    parts = node.get("parts", {})
    seen = set(visited)
    children = node.get("children", [])
    body = parts.get("body", NO_BLOCK)
    slices = _pass_slices(visited, body) if body else ()
    return Decision(
        kind=node.get("kind", ""),
        line=node.get("line", 0),
        taken=tuple(role for role, block in parts.items() if block in seen),
        iterations=len(slices),
        children=tuple(_decision_of(child, visited) for child in children),
        passes=tuple(
            tuple(_decision_of(child, chunk) for child in children) for chunk in slices
        ),
    )
```

`iterations` is now `len(slices)`, which is the same count Task 1 established and keeps the two
values consistent by construction rather than by two separate computations agreeing.

Add `passes` to `_decision_json`:

```python
        "passes": [[_decision_json(d) for d in group] for group in d.passes],
```

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run --project python pytest python/tests/test_trace_project.py`
Then: `uv run --project python pytest python/tests/`
Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add python/org/mojo/tools/trace_project.py python/tests/test_trace_project.py
git commit -m "feat(trace-project): report per-iteration decisions for loop bodies"
```

---

### Task 3: Real-trace verification and docs

**Files:**
- Modify: `docs/tools/trace-project.md`
- Test: real pipeline run

- [ ] **Step 1: Run the real pipeline**

Work in
`/private/tmp/claude-501/-home-dev-code-java-bytecode-tools/889b1243-0402-4f9a-ad50-2b870c61e202/scratchpad/passes`.

```bash
cd logging-agent && mvn -q -DskipTests package && cd ..
W=/private/tmp/claude-501/-home-dev-code-java-bytecode-tools/889b1243-0402-4f9a-ad50-2b870c61e202/scratchpad/passes
mkdir -p "$W/demo"
cat > "$W/demo/Demo.java" <<'EOF'
package demo;
public class Demo {
  int total = 0;
  void run(int limit) {
    for (int i = 0; i < limit; i++) {
      if (i % 2 == 0) { total = total + i; }
    }
  }
  public static void main(String[] a) { new Demo().run(5); }
}
EOF
echo '{"class_patterns": ["demo\\.Demo"]}' > "$W/patterns.json"
javac -g -d "$W" "$W/demo/Demo.java"
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns="$W/patterns.json" \
     -Dlogging.agent.json=true -Dlogging.agent.trace=true -cp "$W" demo.Demo 2> "$W/t.ndjson"
uv run --project python trace-walk --input "$W/t.ndjson" --output "$W/w.json"
uv run --project python trace-project --walk "$W/w.json" --source-dir "$W" --output "$W/p.json"
python3 -c "
import json
p = json.load(open('$W/p.json'))
def find(i):
    if i['method']['method'] == 'run':
        d = i['decisions'][0]
        print('iterations:', d['iterations'])
        print('per-pass arms:', [g[0]['taken'] for g in d['passes']])
    for b in i['body']:
        if b.get('what') == 'call':
            for c in b['callees']:
                find(c)
for r in p['roots']:
    find(r)
"
```

Required, reading `Demo.run(5)` — the body runs for i = 0, 1, 2, 3, 4 and the arm is taken on the
even ones:

```
iterations: 5
per-pass arms: [['then'], [], ['then'], [], ['then']]
```

`iterations` must be **5**, not 6. The pass list must be `then, empty, then, empty, then` — that
alternation is the whole deliverable, and a run that reports five identical passes has lost it.

**Prove it discriminates:** re-run with the condition changed to `i % 2 == 1` and confirm the
alternation inverts to `[[], ['then'], [], ['then'], []]`. A segmenter that emitted a constant would
pass the first check alone.

Record both outputs in the commit message.

- [ ] **Step 2: Document**

In `docs/tools/trace-project.md`, add `passes` to the output schema and the field list: one entry per
body execution, each the decisions of the constructs nested in that loop for that pass alone; empty
for a non-loop construct. Note that `len(passes) == iterations` by construction, and that the
condition evaluation ending the loop belongs to no pass.

Use the real `Demo` numbers above as the worked example, including the alternation.

- [ ] **Step 3: Commit**

```bash
git add docs/tools/trace-project.md
git commit -m "docs(trace-project): document per-iteration passes"
```
