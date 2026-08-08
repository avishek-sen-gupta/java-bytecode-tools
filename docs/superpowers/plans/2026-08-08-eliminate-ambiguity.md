# Eliminate Projection Ambiguity Implementation Plan

> **STATUS: executed, then superseded in part.** Tasks 1-3 landed. The `undetermined` field this
> plan introduced was itself removed immediately afterwards: it was the same error as `ambiguous`
> under a new name. Missing branch capture is now rejected by `require_branch_capture` rather than
> reported as a value. Read the tool docs, not this plan, for current behaviour.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Remove the `ambiguous` concept from `trace-project` entirely by making every branch outcome
determinable: the agent emits each conditional jump's target source line, and the projection uses
`taken` to select a concrete destination block.

**Architecture:** A deterministic trace of a deterministic program over known source cannot be
ambiguous. The residual ambiguity is missing capture, not missing information. Three changes: the
agent emits `targetLine` on branch events; `trace-walk` preserves branch events in the invocation
body; `trace-project` consumes them to move the block cursor, and the `ambiguous` field is deleted.

**Tech Stack:** Java 21, ASM 9.10.1 (including `org.objectweb.asm.tree`), Python 3.13, pytest, uv.

**Spec:** `docs/superpowers/specs/2026-08-08-trace-explanation-design.md`

## Why `targetLine` and not a polarity rule

The obvious shortcut is to assume javac's conditional jump always jumps *away* from the guarded
block, so `taken == true` means the `F` edge. That holds for `if` and for `while`, and is **false**
for `do { } while (c)`, whose back-edge branch jumps *into* the body when the condition is true. A
polarity rule is therefore construct-dependent, and getting it backwards silently swaps every arm in
the output — strictly worse than the bug being fixed.

Emitting the jump target's line removes the question. `taken == true` means control went to
`targetLine`; `taken == false` means it fell through. Both are then resolved through the CFG the
same way an ordinary step is.

## Global Constraints

- Java: run Maven from `logging-agent/`. Python: `uv run --project python <cmd>`.
- Runtime probe methods must be `public static` — woven bytecode can only `INVOKESTATIC`.
- Python style (`CLAUDE.md`): **no `None`/`Optional`**, null objects only, `Enum` not `StrEnum`,
  frozen dataclasses, no bare `.get()` without a concrete default.
- **`ambiguous` is deleted, not deprecated.** No field, no tests, no documentation of it. Its
  existence was a claim about the trace that is not true.
- Branch events are only emitted under `-Dlogging.agent.branch=true`. The projection must therefore
  **report** when a construct's outcome was not determined because branch data was absent — as a
  capture problem naming the missing flag, never as a property of the trace.
- Formatters and the full suite run in the pre-commit hook. Never `git commit --no-verify`.

---

### Task 1: Agent emits the jump target line

**Files:**
- Modify: `logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java`
- Modify: `docs/tools/logging-agent.md`
- Test: `logging-agent/src/test/java/tools/bytecode/agent/TraceIdentityTest.java`
- Modify: `logging-agent/src/test/java/tools/bytecode/agent/fixtures/HookFixture.java`

**Interfaces:**
- Produces: `targetLine` on every `branch` event. The six branch probes
  (`logBranch`, `logNullBranch`, `logCmpBranch`, `logRefCmpBranch`, `logTableSwitch`,
  `logLookupSwitch`) each gain a trailing `int targetLine` parameter.

**How to obtain the target line.** `Label.getOffset()` is unresolved during a `ClassReader`-driven
visit (established by an earlier spike), and a jump's target label is a forward reference whose
`visitLineNumber` has not been seen yet. Use a **two-pass approach on the same class bytes**:

1. Analysis stage — parse the class with `org.objectweb.asm.tree.ClassNode`. For each `MethodNode`,
   walk `instructions`; for every `JumpInsnNode` / `TableSwitchInsnNode` / `LookupSwitchInsnNode`,
   walk **forward from its target `LabelNode`** to the first `LineNumberNode` and record that line.
   Collect them into a `List<Integer>` per `(methodName, methodDescriptor)`, in instruction order.
2. Weaving stage — the existing `LoggingMethodVisitor` visits jumps in the *same* order, so an index
   counter into that list yields each jump's target line.

For a switch, record the `dflt` label's line; the per-arm destinations are already conveyed by the
existing `arm` field.

Where no `LineNumberNode` follows the target (a synthetic tail), record `0`. Downstream treats `0`
as "no target line captured", which the projection reports rather than guesses around.

- [ ] **Step 1: Write the failing test**

Add to `TraceIdentityTest.java`. First append a fixture method to `HookFixture.java` (at the end, so
existing line constants do not shift):

```java
  /** A one-line if whose arm contains no call — the case line steps alone cannot resolve. */
  public int oneLineIf(int n) {
    int total = 0;
    if (n > 0) { total = total + n; }
    return total;
  }
```

Then the test:

```java
  @Test
  void branch_events_carry_the_line_control_reaches_when_the_jump_is_taken() throws Exception {
    System.setProperty("logging.agent.json", "true");
    System.setProperty("logging.agent.branch", "true");

    Class<?> fixture = instrumentedFixture();
    fixture.getMethod("oneLineIf", int.class)
        .invoke(fixture.getDeclaredConstructor().newInstance(), -1);

    // n > 0 is false, so the jump IS taken and control reaches the `return total;` line.
    List<String> events = eventsOfMethod("oneLineIf", "branch");
    assertEquals(1, events.size(), String.join("\n", stderrLines()));
    assertTrue(events.get(0).contains("\"taken\":true"), events.get(0));
    assertEquals(
        returnLineOf("oneLineIf"), Integer.parseInt(numField(events.get(0), "targetLine")));
  }

  @Test
  void the_target_line_is_the_same_whichever_way_the_branch_goes() throws Exception {
    System.setProperty("logging.agent.json", "true");
    System.setProperty("logging.agent.branch", "true");

    Class<?> fixture = instrumentedFixture();
    fixture.getMethod("oneLineIf", int.class)
        .invoke(fixture.getDeclaredConstructor().newInstance(), 5);

    // targetLine is a static property of the instruction; only `taken` varies at runtime.
    List<String> events = eventsOfMethod("oneLineIf", "branch");
    assertTrue(events.get(0).contains("\"taken\":false"), events.get(0));
    assertEquals(
        returnLineOf("oneLineIf"), Integer.parseInt(numField(events.get(0), "targetLine")));
  }
```

Add a helper that reads the expected line from the fixture source rather than hard-coding it, so the
test does not silently rot when the fixture moves:

```java
  /** Source line of `return total;` in the named fixture method. */
  private int returnLineOf(String method) throws IOException {
    List<String> src =
        Files.readAllLines(
            Path.of("src/test/java/tools/bytecode/agent/fixtures/HookFixture.java"));
    int start = 0;
    for (int i = 0; i < src.size(); i++) {
      if (src.get(i).contains(method + "(int n)")) {
        start = i;
      }
    }
    for (int i = start; i < src.size(); i++) {
      if (src.get(i).contains("return total;")) {
        return i + 1;
      }
    }
    throw new IllegalStateException("no `return total;` after " + method);
  }
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd logging-agent && mvn -q test -Dtest=TraceIdentityTest`
Expected: FAIL — no `targetLine` field, so `numField` returns an empty string and
`Integer.parseInt` throws `NumberFormatException`.

- [ ] **Step 3: Build the jump-target index**

Add to `LoggingAgent.java`, above `LoggingClassVisitor`:

```java
    /**
     * Source line each conditional jump reaches when taken, per method, in instruction order.
     *
     * <p>A jump's target label is a forward reference during a streaming visit, so its line is not
     * yet known when the probe is woven. This reads the same class bytes through ASM's tree API
     * first; the weaving pass then visits jumps in identical order, so an index into this list
     * identifies each one.
     */
    static Map<String, java.util.List<Integer>> jumpTargetLines(byte[] classfileBuffer) {
        org.objectweb.asm.tree.ClassNode node = new org.objectweb.asm.tree.ClassNode();
        new ClassReader(classfileBuffer).accept(node, ClassReader.SKIP_FRAMES);
        Map<String, java.util.List<Integer>> byMethod = new java.util.HashMap<>();
        for (org.objectweb.asm.tree.MethodNode m : node.methods) {
            java.util.List<Integer> targets = new java.util.ArrayList<>();
            for (org.objectweb.asm.tree.AbstractInsnNode insn : m.instructions) {
                if (insn instanceof org.objectweb.asm.tree.JumpInsnNode jump) {
                    targets.add(lineAtOrAfter(jump.label));
                } else if (insn instanceof org.objectweb.asm.tree.TableSwitchInsnNode table) {
                    targets.add(lineAtOrAfter(table.dflt));
                } else if (insn instanceof org.objectweb.asm.tree.LookupSwitchInsnNode lookup) {
                    targets.add(lineAtOrAfter(lookup.dflt));
                }
            }
            byMethod.put(m.name + m.desc, targets);
        }
        return byMethod;
    }

    /** First line number at or after a label; 0 when the target has no line information. */
    private static int lineAtOrAfter(org.objectweb.asm.tree.LabelNode label) {
        for (org.objectweb.asm.tree.AbstractInsnNode insn = label;
                insn != null;
                insn = insn.getNext()) {
            if (insn instanceof org.objectweb.asm.tree.LineNumberNode line) {
                return line.line;
            }
        }
        return 0;
    }
```

`GOTO` and `JSR` are `JumpInsnNode`s too and are counted here, which is required: the weaving pass
must index the same sequence. Only conditional jumps get a probe, but both passes walk every
`JumpInsnNode`, so the indices stay aligned — see Step 4.

- [ ] **Step 4: Thread the targets into the method visitor**

In the transformer, compute the index once per class and pass the per-method list down:

```java
                    Map<String, java.util.List<Integer>> targets =
                            jumpTargetLines(classfileBuffer);
```

Pass `targets` into `LoggingClassVisitor`, and in `visitMethod` hand
`targets.getOrDefault(name + descriptor, java.util.List.of())` to `LoggingMethodVisitor`.

In `LoggingMethodVisitor`, add:

```java
        private final java.util.List<Integer> jumpTargets;
        private int nextJump = 0;

        /** Target line of the jump currently being visited; 0 when none was captured. */
        private int takeJumpTarget() {
            return nextJump < jumpTargets.size() ? jumpTargets.get(nextJump++) : 0;
        }
```

**`nextJump` must advance for every jump instruction, conditional or not.** Increment it in
`visitJumpInsn` before the opcode switch — including for `GOTO` and `JSR`, which get no probe — and
in `visitTableSwitchInsn` / `visitLookupSwitchInsn`. If it only advanced for probed jumps, the index
would drift out of step with the analysis pass after the first `GOTO`, and every subsequent target
line would belong to a different instruction. This is the one place this task can go silently wrong.

- [ ] **Step 5: Add the parameter to the six branch probes**

Each of `logBranch`, `logNullBranch`, `logCmpBranch`, `logRefCmpBranch`, `logTableSwitch` and
`logLookupSwitch` gains a trailing `int targetLine`, emits `.num(F_TARGET_LINE, targetLine)` in its
JSON form immediately after `taken` (or after `arm` for the switches), and leaves its text form
unchanged. Add `private static final String F_TARGET_LINE = "targetLine";` to the field-name block,
and update each `*_DESC` constant with a trailing `I`.

At each weave site, push `takeJumpTarget()` with `mv.visitIntInsn(Opcodes.SIPUSH, ...)` as the last
argument before the `INVOKESTATIC`.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `cd logging-agent && mvn -q test -Dtest=TraceIdentityTest`
Expected: PASS.

- [ ] **Step 7: Run the whole Java suite**

Run: `cd logging-agent && mvn -q test`
Expected: PASS. `SwitchInstrumentationTest` asserts complete branch-event JSON and **must** need
updating — every expected string gains `"targetLine":N`. If it does not break, the branch schema did
not actually change; investigate before proceeding.

- [ ] **Step 8: Verify the index alignment on a real class**

The `nextJump` drift described in Step 4 is invisible to a fixture with a single `if`. Run the agent
over a method containing a loop (which compiles to a `GOTO` plus a conditional jump) and confirm
each branch's `targetLine` names a plausible source line:

```bash
cd logging-agent && mvn -q -DskipTests package && cd ..
W=/private/tmp/claude-501/-home-dev-code-java-bytecode-tools/889b1243-0402-4f9a-ad50-2b870c61e202/scratchpad/target-line
mkdir -p "$W/demo"
cat > "$W/demo/Demo.java" <<'EOF'
package demo;
public class Demo {
  int run(int limit) {
    int total = 0;
    for (int i = 0; i < limit; i++) {
      if (i % 2 == 0) { total = total + i; }
    }
    return total;
  }
  public static void main(String[] a) { System.out.println(new Demo().run(5)); }
}
EOF
echo '{"class_patterns": ["demo\\.Demo"]}' > "$W/patterns.json"
javac -g -d "$W" "$W/demo/Demo.java"
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns="$W/patterns.json" \
     -Dlogging.agent.json=true -Dlogging.agent.branch=true -cp "$W" demo.Demo 2>&1 \
  | grep '"t":"branch"'
```

Expected, reading the source: the loop condition on line 5 targets line 8 (`return total;`) when
taken; the `if` on line 6 targets line 5 (the loop increment/condition) when taken. Both must be
real lines of `Demo.java`, not `0` and not a line outside the method. Record the observed output.

- [ ] **Step 9: Update the docs and commit**

Add `targetLine` to every branch-event example in `docs/tools/logging-agent.md` and the class
javadoc, documented as *the source line control reaches when the jump is taken; `0` when the target
carries no line information*. State that it is a static property of the instruction — only `taken`
varies between executions.

```bash
git add logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java \
        logging-agent/src/test/java/tools/bytecode/agent/TraceIdentityTest.java \
        logging-agent/src/test/java/tools/bytecode/agent/fixtures/HookFixture.java \
        logging-agent/src/test/java/tools/bytecode/agent/SwitchInstrumentationTest.java \
        docs/tools/logging-agent.md
git commit -m "feat(agent): emit each conditional jump's target line on branch events"
```

---

### Task 2: `trace-walk` preserves branch events

**Files:**
- Modify: `python/org/mojo/tools/trace_walk.py`
- Modify: `docs/tools/trace-walk.md`
- Test: `python/tests/test_trace_walk.py`

**Interfaces:**
- Produces: `EventKind.BRANCH` (value `"branch"`);
  `@dataclass(frozen=True) class Branch` with `line: int`, `taken: bool`, `target_line: int`;
  `Branch` joins `Step` and `CallSite` in `Invocation.body`; JSON form
  `{"what": "branch", "line": N, "taken": bool, "targetLine": N}`.

`Event` gains `taken: bool = False` and `target_line: int = 0`, read from the raw event's `taken`
and `targetLine` with concrete defaults.

- [ ] **Step 1: Write the failing test**

Append to `python/tests/test_trace_walk.py`:

```python
def _branch(line, taken, target_line, cls="com.example.C", m="work", depth=1):
    return {
        "t": "branch", "cls": cls, "m": m, "l": line, "op": "IFNE",
        "taken": taken, "targetLine": target_line, "depth": depth,
    }


class TestBranchEvents:
    def test_a_branch_becomes_a_body_item_between_the_steps_around_it(self):
        (inv,) = build_walk(
            read_events(
                _ndjson(_enter(), _step(14, 0), _branch(14, True, 20), _step(20, 1), _exit())
            )
        )
        assert inv.body == (Step(14, 0), Branch(14, True, 20), Step(20, 1))

    def test_the_outcome_and_target_are_both_kept(self):
        (inv,) = build_walk(
            read_events(_ndjson(_enter(), _branch(14, False, 20), _exit()))
        )
        (branch,) = inv.body
        assert (branch.taken, branch.target_line) == (False, 20)

    def test_a_branch_appears_in_the_json_body(self):
        events = read_events(_ndjson(_enter(), _branch(14, True, 20), _exit()))
        out = walk_to_json(build_walk(events), source_files(events))
        assert out["roots"][0]["body"] == [
            {"what": "branch", "line": 14, "taken": True, "targetLine": 20}
        ]
```

Add `Branch` to the import block.

- [ ] **Step 2: Run the test to verify it fails**

Run: `uv run --project python pytest python/tests/test_trace_walk.py -x`
Expected: FAIL at collection — `ImportError: cannot import name 'Branch'`.

- [ ] **Step 3: Implement**

Add `BRANCH = "branch"` to `EventKind`; add `taken: bool = False` and `target_line: int = 0` to
`Event`, populated in `_event_of` via `raw.get("taken", False)` and `raw.get("targetLine", 0)`. Add:

```python
@dataclass(frozen=True)
class Branch:
    line: int
    taken: bool
    target_line: int
```

Widen `Invocation.body` to `tuple[Step | CallSite | Branch, ...]`, append a `Branch` in `build_walk`
on `EventKind.BRANCH` when the stack is non-empty, and add the `Branch` case to `_item_json`:

```python
    if isinstance(item, Branch):
        return {
            "what": "branch",
            "line": item.line,
            "taken": item.taken,
            "targetLine": item.target_line,
        }
```

Order matters in `_item_json` — test `Branch` before the `CallSite` fallback.

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run --project python pytest python/tests/test_trace_walk.py`
Then: `uv run --project python pytest python/tests/`
Expected: PASS both.

- [ ] **Step 5: Document and commit**

Add the `branch` body item to the output schema in `docs/tools/trace-walk.md`, noting it appears only
when the trace was captured with `-Dlogging.agent.branch=true`.

```bash
git add python/org/mojo/tools/trace_walk.py python/tests/test_trace_walk.py \
        docs/tools/trace-walk.md
git commit -m "feat(trace-walk): preserve branch events in the invocation body"
```

---

### Task 3: Deterministic resolution, and `ambiguous` deleted

**Files:**
- Modify: `python/org/mojo/tools/trace_project.py`
- Modify: `docs/tools/trace-project.md`
- Modify: `docs/superpowers/specs/2026-08-08-trace-explanation-design.md`
- Test: `python/tests/test_trace_project.py`

**Interfaces:**
- Consumes: `Branch` body items from Task 2.
- Produces: `Decision` **without** `ambiguous`, gaining `undetermined: bool` — true only when a
  construct's outcome could not be settled *and* no branch data was present. `Cfg` gains
  `labelled: dict[str, dict[str, str]]` mapping block → edge label (`"T"`, `"F"`, `""`) → target.

- [ ] **Step 1: Write the failing test**

Append to `python/tests/test_trace_project.py`:

```python
class TestBranchResolution:
    def _cfg(self):
        # B0 cond@6, B1 then-arm@6 (same line, no call), B2 after@7.
        return {
            "class": "C",
            "method": "m",
            "blocks": [
                {"id": "B0", "stmts": [{"line": 6, "text": "n > 0"}]},
                {"id": "B1", "stmts": [{"line": 6, "text": "total = total + n;"}]},
                {"id": "B2", "stmts": [{"line": 7, "text": "return total;"}]},
            ],
            "edges": [
                {"fromBlock": "B0", "toBlock": "B1", "label": "T"},
                {"fromBlock": "B0", "toBlock": "B2", "label": "F"},
                {"fromBlock": "B1", "toBlock": "B2"},
            ],
            "structure": _construct(
                "method", 5, {}, [_construct("if", 6, {"then": "B1"})]
            ),
        }

    def _run(self, taken):
        walk = {
            "sources": {},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "(I)I"},
                    "exitKind": "normal",
                    "body": [
                        {"what": "step", "line": 6, "site": 0},
                        {"what": "branch", "line": 6, "taken": taken, "targetLine": 7},
                        {"what": "step", "line": 7, "site": 1},
                    ],
                }
            ],
        }
        return project_walk(walk, {("C", "m", "(I)I"): self._cfg()})["roots"][0]

    def test_a_not_taken_jump_enters_the_guarded_arm(self):
        # The jump targets line 7; not taking it means falling into the arm on line 6.
        root = self._run(taken=False)
        assert "B1" in root["visited"]
        assert root["decisions"][0]["taken"] == ["then"]

    def test_a_taken_jump_skips_the_guarded_arm(self):
        root = self._run(taken=True)
        assert "B1" not in root["visited"]
        assert root["decisions"][0]["taken"] == []
        assert root["decisions"][0]["undetermined"] is False

    def test_the_decision_carries_no_ambiguous_field_at_all(self):
        assert "ambiguous" not in self._run(taken=True)["decisions"][0]

    def test_without_branch_data_an_unresolvable_arm_is_reported_undetermined(self):
        walk = {
            "sources": {},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "(I)I"},
                    "exitKind": "normal",
                    "body": [
                        {"what": "step", "line": 6, "site": 0},
                        {"what": "step", "line": 7, "site": 1},
                    ],
                }
            ],
        }
        decision = project_walk(walk, {("C", "m", "(I)I"): self._cfg()})["roots"][0][
            "decisions"
        ][0]
        assert decision["undetermined"] is True
        assert decision["taken"] == []
```

Delete `TestAmbiguousArms` entirely, and remove `"ambiguous": []` from the expected dict in
`TestProjectWalk.test_an_invocation_gains_its_visited_blocks_and_decisions`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --project python pytest python/tests/test_trace_project.py -x`
Expected: FAIL — `undetermined` is not a key, and `ambiguous` still is.

- [ ] **Step 3: Implement**

Add labelled edges to `Cfg`:

```python
    labelled: dict[str, dict[str, str]] = field(default_factory=dict)
```

populated in `cfg_of` from each edge's `label` (defaulting to `""`).

In `resolve_body`, handle a `branch` item: the current block is the condition block. When
`taken` is true, control goes to the block containing `targetLine`; when false, it falls through to
the other successor. Resolve by choosing between the current block's successors — the one whose
lines contain `targetLine` for a taken jump, the one that does not for a fall-through — and move the
cursor there without appending to `visited` (the branch is not itself a visited block; the *next*
step or the successor it selects is what gets recorded). Append the selected successor to `visited`
so an arm with no line events of its own is still observed.

Delete `_is_ambiguous` and the `ambiguous` field. Replace with `undetermined`, set on a decision when
**every** role's entry block is absent from `visited` and no `Branch` item appeared in the
invocation's body. Thread that flag in from `_project_invocation`.

- [ ] **Step 4: Run the tests, then the whole suite**

Run: `uv run --project python pytest python/tests/test_trace_project.py`
Then: `uv run --project python pytest python/tests/`
Expected: PASS.

- [ ] **Step 5: Verify on the real trace that motivated this**

Rebuild the no-call one-line `if` fixture, capture **with** branch mode, and confirm the arm is now
resolved:

```bash
W=/private/tmp/claude-501/-home-dev-code-java-bytecode-tools/889b1243-0402-4f9a-ad50-2b870c61e202/scratchpad/nocall2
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
     -Dlogging.agent.json=true -Dlogging.agent.trace=true -Dlogging.agent.branch=true \
     -cp "$W" demo.Demo 2> "$W/t.ndjson"
uv run --project python trace-walk --input "$W/t.ndjson" --output "$W/walk.json"
uv run --project python trace-project --walk "$W/walk.json" --source-dir "$W" --output "$W/p.json"
python3 -c "
import json
p=json.load(open('$W/p.json'))
def w(i):
    if i['method']['method']=='run':
        print(json.dumps(i['decisions'], indent=1))
    for b in i['body']:
        if b.get('what')=='call':
            for c in b['callees']: w(c)
for r in p['roots']: w(r)
"
```

Required: the nested `if` reports `taken: ["then"]` and `undetermined: false`. This is the exact case
that previously reported `taken: []`. Anything else means the branch resolution is not working.

**Prove it discriminates:** re-run with `limit=1` (only `i = 0`, condition true every iteration) and
with a fixture whose condition is `i % 2 == 1` for `limit=1` (never true). The first must report
`taken: ["then"]`, the second `taken: []` with `undetermined: false`. A resolver that always reports
`then` passes the first test alone.

Record both outputs in the commit message.

- [ ] **Step 6: Update the docs and spec**

In `docs/tools/trace-project.md`, delete the "An unobserved arm is not the same as an untaken one"
section and everything about `ambiguous`. Replace with a short section stating that branch events
make every outcome determinate, that `-Dlogging.agent.branch=true` is required for constructs whose
arms share a source line, and that `undetermined` flags a *capture* gap naming the missing flag.

In the spec, replace the "Amendment: the projection must consume all three event streams" block with
a statement of the final position: the projection consumes `trace`, `call` and `branch`; the agent
emits `targetLine` so no polarity is assumed; there is no ambiguity, and any `undetermined` result
means branch capture was off.

- [ ] **Step 7: Commit**

```bash
git add python/org/mojo/tools/trace_project.py python/tests/test_trace_project.py \
        docs/tools/trace-project.md docs/superpowers/specs/2026-08-08-trace-explanation-design.md
git commit -m "feat(trace-project): resolve arms from branch events; delete ambiguous"
```
