# Trace Narrate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Render the folded trace as indented pseudocode — the artifact this whole pipeline exists to
produce. `loop@7 ×100 { 1-37: else → step(); 38: then → hiccup(); 39-100: else → step() }`.

**Architecture:** Unit 4, plus the two prerequisites the renderer needs. Passes must carry the body
items that ran in them (so a call can be shown inside the pass it happened in), and pass signatures
must cover those calls (so a pass that differs only in what it called splits out). Then the renderer
is pure formatting.

**Tech Stack:** Python 3.13, pytest, uv. No new dependencies.

**Spec:** `docs/superpowers/specs/2026-08-08-trace-explanation-design.md` (section "4. The renderer")

## Global Constraints

- `uv run --project python <cmd>`; tests via `uv run --project python pytest`.
- Python style (`CLAUDE.md`): **no `None`/`Optional`**, null objects only, `Enum` not `StrEnum`,
  frozen dataclasses, no bare `.get()` without a concrete default. `print` only in `main()`.
- **The renderer performs no analysis.** Every number it prints comes from the folded JSON. If it
  needs to compute something, that computation belongs upstream.
- Output is text, not a diagram: nesting depth is the only visual dimension, and nesting is exactly
  what is being shown.
- Black, enforced by the pre-commit hook. Never `git commit --no-verify`.

---

### Task 1: Passes carry their body items

**Files:**
- Modify: `python/org/mojo/tools/trace_project.py`
- Modify: `docs/tools/trace-project.md`
- Test: `python/tests/test_trace_project.py`

**Interfaces:**
- Changes: a loop decision's `passes` entries become
  `{"decisions": [...], "items": [<index into the invocation's body>, ...]}` instead of a bare
  decision list. `Decision.passes` becomes `tuple[Pass, ...]` where
  `@dataclass(frozen=True) class Pass` has `decisions: tuple["Decision", ...]` and
  `items: tuple[int, ...]`.

Indices rather than copies, so a body item is never duplicated and the renderer can reach the full
item — including its nested `callees` — without the projection having to inline it.

`_pass_slices` currently slices `visited`. It must also yield the *index range* into the per-item
block sequence Task 1 of the fold plan added, since `visited` drops unvisited entries and so cannot
be indexed against `body`.

- [ ] **Step 1: Write the failing test**

Append to `python/tests/test_trace_project.py`:

```python
class TestPassItems:
    def _cfg(self):
        # B0 header@3, B1 body@4 calling f, B2 exit@6.
        return {
            "class": "C",
            "method": "m",
            "blocks": [
                {"id": "B0", "stmts": [{"line": 3, "text": "i < n"}]},
                {"id": "B1", "stmts": [{"line": 4, "text": "f();"}]},
                {"id": "B2", "stmts": [{"line": 6, "text": "return;"}]},
            ],
            "edges": [
                {"fromBlock": "B0", "toBlock": "B1", "label": "T"},
                {"fromBlock": "B0", "toBlock": "B2", "label": "F"},
                {"fromBlock": "B1", "toBlock": "B0"},
            ],
            "structure": _construct(
                "method", 2, {}, [_construct("loop:for", 3, {"header": "B0", "body": "B1", "exit": "B2"})]
            ),
        }

    def _walk(self):
        def call(n):
            return {
                "what": "call",
                "line": 4,
                "site": 1,
                "target": {"cls": "C", "method": "f", "desc": "()V"},
                "callees": [
                    {
                        "method": {"cls": "C", "method": "f", "desc": "()V"},
                        "exitKind": "normal",
                        "body": [],
                    }
                ],
            }

        body = []
        for _ in range(2):
            body.append({"what": "step", "line": 3, "site": 0})
            body.append({"what": "step", "line": 4, "site": 1})
            body.append(call(1))
        body.append({"what": "step", "line": 3, "site": 0})
        body.append({"what": "step", "line": 6, "site": 2})
        return {
            "sources": {},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "body": body,
                }
            ],
        }

    def test_each_pass_names_the_body_items_that_ran_in_it(self):
        root = project_walk(self._walk(), {("C", "m", "()V"): self._cfg()})["roots"][0]
        loop = root["decisions"][0]

        assert loop["iterations"] == 2
        assert [p["items"] for p in loop["passes"]] == [[1, 2], [4, 5]]

    def test_the_indices_address_the_real_body_items(self):
        root = project_walk(self._walk(), {("C", "m", "()V"): self._cfg()})["roots"][0]
        loop = root["decisions"][0]
        body = root["body"]

        first = [body[i] for i in loop["passes"][0]["items"]]
        assert [item["what"] for item in first] == ["step", "call"]
        assert first[1]["target"]["method"] == "f"

    def test_passes_still_carry_their_decisions(self):
        root = project_walk(self._walk(), {("C", "m", "()V"): self._cfg()})["roots"][0]
        assert root["decisions"][0]["passes"][0]["decisions"] == []
```

Existing tests assert `passes` as a bare list of decision lists and will break — update them to the
`{"decisions": ..., "items": ...}` shape. That includes `test_passes_appear_in_the_json` and every
`p[0].taken` access in `TestPerIterationDecisions`, which becomes `p.decisions[0].taken`.

- [ ] **Step 2: Run to verify it fails**

Run: `uv run --project python pytest python/tests/test_trace_project.py::TestPassItems -x`
Expected: FAIL — `TypeError: list indices must be integers or slices, not str` on `p["items"]`,
`passes` still being a bare list.

- [ ] **Step 3: Implement**

Add the `Pass` dataclass, change `_pass_slices` to return index ranges into the per-item block
sequence, and have `_decision_of` take that sequence so it can build both the decision list (from
the corresponding `visited` sub-sequence) and the item indices.

Serialise as `{"decisions": [...], "items": [...]}`.

- [ ] **Step 4: Run the whole suite**

Run: `uv run --project python pytest python/tests/`
Expected: PASS after updating the existing `passes` assertions. `trace_fold.runs_of` reads
`decision["passes"]` and must be updated to read `["decisions"]` from each entry — its tests will
catch this.

- [ ] **Step 5: Document and commit**

```bash
git add python/org/mojo/tools/trace_project.py python/org/mojo/tools/trace_fold.py \
        python/tests/ docs/tools/trace-project.md
git commit -m "feat(trace-project): passes carry the body items that ran in them"
```

---

### Task 2: Pass signatures cover the calls

**Files:**
- Modify: `python/org/mojo/tools/trace_fold.py`
- Test: `python/tests/test_trace_fold.py`

**Interfaces:**
- Changes: `runs_of(decision, body)` gains the invocation's body so a pass's signature can include
  the shapes of the calls made during it.

Without this, two passes that took the same arm but called different things sign identically and are
folded into one run — the exact failure the deep-signature rule exists to prevent, and it would be
invisible in the rendered output.

- [ ] **Step 1: Write the failing test**

Append to `python/tests/test_trace_fold.py`:

```python
class TestPassCalls:
    def _body(self, targets):
        return [
            {
                "what": "call",
                "line": 4,
                "site": 0,
                "block": "B1",
                "target": {"cls": "C", "method": t, "desc": "()V"},
                "callees": [],
            }
            for t in targets
        ]

    def _loop(self, targets):
        return _decision(
            kind="loop:for",
            iterations=len(targets),
            passes=[{"decisions": [], "items": [i]} for i in range(len(targets))],
        )

    def test_passes_calling_different_methods_do_not_fold_together(self):
        # Same arm every pass; only the callee differs. A decisions-only signature would report
        # one run and hide the anomaly entirely.
        targets = ["step"] * 3 + ["hiccup"] + ["step"] * 3
        runs = runs_of(self._loop(targets), self._body(targets))

        assert [(r.first, r.last) for r in runs] == [(1, 3), (4, 4), (5, 7)]

    def test_passes_calling_the_same_method_fold(self):
        targets = ["step"] * 7
        runs = runs_of(self._loop(targets), self._body(targets))

        assert [(r.first, r.last) for r in runs] == [(1, 7)]
```

- [ ] **Step 2: Run to verify it fails**

Run: `uv run --project python pytest python/tests/test_trace_fold.py::TestPassCalls -x`
Expected: FAIL — one run `(1, 7)` where three are expected, the callee difference being invisible.

- [ ] **Step 3: Implement**

`runs_of` takes the body; a pass's signature is computed over its decisions **and** the call shapes
of the body items its `items` indices name. Reuse `_call_shape`. `fold` passes the invocation's body
down.

- [ ] **Step 4: Run the suite and commit**

```bash
git add python/org/mojo/tools/trace_fold.py python/tests/test_trace_fold.py
git commit -m "feat(trace-fold): pass signatures cover the calls made during the pass"
```

---

### Task 3: The renderer

**Files:**
- Create: `python/org/mojo/tools/trace_narrate.py`
- Create: `python/tests/test_trace_narrate.py`
- Modify: `python/pyproject.toml`
- Create: `docs/tools/trace-narrate.md`

**Interfaces:**
- Produces: `narrate(folded: dict) -> str`; `main(argv: list[str] = []) -> None` registered as
  `trace-narrate`.

**Format.** Two spaces per level. One line per thing that happened:

```
demo.Demo.main([Ljava/lang/String;)V
  call demo.Demo.<init>()V
  call demo.Demo.run(I)V
    loop:for @7 ×100
      passes 1-37
        if @8 → else
        call demo.Demo.step(I)V
      pass 38
        if @8 → then
        call demo.Demo.hiccup(I)V
      passes 39-100
        if @8 → else
        call demo.Demo.step(I)V
  call java/io/PrintStream.println(Ljava/lang/String;)V [uninstrumented]
```

- A method line is `cls.method desc`, with ` [threw]` appended when `exitKind` is not `normal` and
  ` [unterminated]` when it is `unterminated`.
- `pass N` for a single-pass run, `passes N-M` for a range.
- An `if` prints `→ <arm>`, or `→ (not taken)` when `taken` is empty.
- A loop with `degraded: true` prints `×N (N distinct passes — not folded)` and no runs.
- A call with no `callees` prints ` [uninstrumented]`.
- A method with `cfgMissing: true` prints ` [no source]` and its calls, but no constructs.

- [ ] **Step 1: Write the failing test**

Create `python/tests/test_trace_narrate.py` with, at minimum, tests asserting: the full expected
text for a folded fixture matching the layout above; that a single-pass run says `pass 38` and a
multi-pass run says `passes 1-37`; that a throwing invocation is marked; that an uninstrumented call
is marked; that a degraded loop prints the count and no runs; and that a method with no constructs
still prints its calls.

Assert whole strings, not substrings — the layout *is* the deliverable, and a substring check would
pass on badly broken indentation.

- [ ] **Step 2: Run to verify it fails**

Expected: FAIL at collection — module does not exist.

- [ ] **Step 3: Implement**

Pure recursion over the folded tree, returning lines. No I/O outside `main`.

- [ ] **Step 4: CLI and registration**

`--folded <file>` (required), `--output <file>`. Register:

```toml
trace-narrate = "org.mojo.tools.trace_narrate:main"
```

- [ ] **Step 5: Verify on the real pipeline, end to end**

Work in
`/private/tmp/claude-501/-home-dev-code-java-bytecode-tools/889b1243-0402-4f9a-ad50-2b870c61e202/scratchpad/narrate`.

Use the anomaly fixture from the fold plan — a 100-iteration loop calling `step(i)` except at
`i == 37`, which calls `hiccup(i)`. Run all five stages: agent, `trace-walk`, `trace-project`,
`trace-fold`, `trace-narrate`. **Paste the complete rendered output.**

Required: three runs, `1-37` / `38` / `39-100`, with `hiccup` appearing only in the middle one and
`step` in the other two. That single rendered block is the deliverable of the entire pipeline —
read it and confirm it describes what `Demo.java` actually does.

**Prove it discriminates:** re-run with the anomaly removed and confirm one run `1-100` calling only
`step`.

Record both in the commit message.

- [ ] **Step 6: Document and commit**

Create `docs/tools/trace-narrate.md`: summary, invocation, options, input, the format legend above,
and the real worked example. Add a README row. Add a short "the whole pipeline" section showing the
five commands in order, since this is the first point at which the chain produces something a person
reads.

```bash
git add python/org/mojo/tools/trace_narrate.py python/tests/test_trace_narrate.py \
        python/pyproject.toml docs/tools/trace-narrate.md README.md
git commit -m "feat(trace-narrate): render the folded trace as pseudocode"
```
