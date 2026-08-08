# Trace Walk Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Turn the agent's NDJSON trace into an invocation tree — one node per method invocation,
each carrying its ordered body of line steps and call sites, with callee invocations attached at the
call site that produced them.

**Architecture:** Stage 1 of unit 3 in the trace-explanation design. A single pass over the NDJSON
with a frame stack. This plan delivers the walk and nothing else: no region projection, no
signatures, no folding. Those are separate plans consuming this output.

**Tech Stack:** Python 3.13, pytest, uv. No new dependencies — the trace is NDJSON, read with the
standard library `json`.

**Spec:** `docs/superpowers/specs/2026-08-08-trace-explanation-design.md` (section "3. The fold",
subsection "Build the walk", plus "Failure modes")

## Global Constraints

- Run Python commands as `uv run --project python <cmd>`; tests as
  `uv run --project python pytest python/tests/test_trace_walk.py`.
- The trace is produced by `logging-agent` with `-Dlogging.agent.json=true
  -Dlogging.agent.trace=true`. Its events carry the fields added in the identity-and-linkage work:
  `desc` on `enter`/`exit`/`throw`, `site` on `trace` and `call`, a `class` event with `file`, and
  `call` events with `targetOwner` / `targetName` / `targetDesc`.
- Project style (`CLAUDE.md`): functional core, imperative shell. **No `None`, no `Optional`, no
  `X | None`.** Null objects only: `()`, `""`, `{}`, `False`. **No defensive `.get()` with implicit
  `None`** — always a concrete default. `Enum` for fixed value sets; **`StrEnum` is banned**. Frozen
  dataclasses for all model types.
- **The frame stack is the one piece of mutable state** and lives in the imperative shell. Everything
  it produces is frozen.
- Black formatting, enforced by the pre-commit hook. Never `git commit --no-verify`.
- Assert behaviour, not shape. `assert isinstance(x, Invocation)` is not a test.

## Output schema

```json
{
  "sources": {"com.example.C": "C.java"},
  "root": {
    "method": {"cls": "com.example.C", "method": "work", "desc": "(I)V"},
    "exitKind": "normal",
    "body": [
      {"what": "step", "line": 14, "site": 0},
      {"what": "call", "line": 15, "site": 1,
       "target": {"cls": "com/example/B", "method": "record", "desc": "(I)V"},
       "callees": [ { "…nested invocation…" } ]}
    ]
  }
}
```

`callees` is empty when the target was not instrumented — there is no `enter` for it, so nothing to
attach. `target.cls` is the call site's slash-separated *static* owner; a callee invocation's own
`method.cls` is the dotted *runtime* class, and the two legitimately differ under virtual dispatch.

## File Structure

- `python/org/mojo/tools/trace_walk.py` — **create.** Model types, the NDJSON reader, the frame-stack
  walker, JSON serialisation, and `main()`.
- `python/tests/test_trace_walk.py` — **create.**
- `python/pyproject.toml` — **modify** in Task 4, to register the entry point.
- `docs/tools/trace-walk.md` — **create** in Task 4.

---

### Task 1: Event model and NDJSON reading

**Files:**
- Create: `python/org/mojo/tools/trace_walk.py`
- Test: `python/tests/test_trace_walk.py`

**Interfaces:**
- Consumes: nothing.
- Produces:
  `class EventKind(Enum)` with members `CLASS`, `ENTER`, `EXIT`, `THROW`, `TRACE`, `CALL`, `OTHER`
  and values `"class"`, `"enter"`, `"exit"`, `"throw"`, `"trace"`, `"call"`, `""`;
  `@dataclass(frozen=True) class MethodId` with `cls: str`, `method: str`, `desc: str`;
  `@dataclass(frozen=True) class Event` with `kind: EventKind`, `method: MethodId`, `line: int`,
  `site: int`, `depth: int`, `target: MethodId`, `file: str`;
  `read_events(lines: Iterable[str]) -> tuple[Event, ...]`.

- [ ] **Step 1: Write the failing test**

Create `python/tests/test_trace_walk.py`:

```python
"""Tests for trace_walk: NDJSON runtime trace to invocation tree."""

import json

from org.mojo.tools.trace_walk import (
    Event,
    EventKind,
    MethodId,
    read_events,
)

# ── helpers ───────────────────────────────────────────────────────────────────

NO_METHOD = MethodId("", "", "")


def _ndjson(*events: dict) -> list[str]:
    return [json.dumps(e) for e in events]


def _enter(cls="com.example.C", m="work", desc="(I)V", depth=1):
    return {"t": "enter", "cls": cls, "m": m, "desc": desc, "depth": depth}


def _exit(cls="com.example.C", m="work", desc="(I)V", depth=1):
    return {"t": "exit", "cls": cls, "m": m, "desc": desc, "depth": depth}


def _step(line, site, cls="com.example.C", m="work", depth=1):
    return {"t": "trace", "cls": cls, "m": m, "l": line, "site": site, "depth": depth}


def _call(line, site, owner="com/example/B", name="record", desc="(I)V",
          cls="com.example.C", m="work", depth=1):
    return {
        "t": "call", "cls": cls, "m": m, "l": line, "site": site,
        "targetOwner": owner, "targetName": name, "targetDesc": desc, "depth": depth,
    }


# ── read_events ───────────────────────────────────────────────────────────────


class TestReadEvents:
    def test_reads_an_enter_with_its_full_identity(self):
        events = read_events(_ndjson(_enter()))
        assert events == (
            Event(
                kind=EventKind.ENTER,
                method=MethodId("com.example.C", "work", "(I)V"),
                line=0,
                site=0,
                depth=1,
                target=NO_METHOD,
                file="",
            ),
        )

    def test_reads_a_call_target_as_a_separate_identity(self):
        (event,) = read_events(_ndjson(_call(15, 2)))
        assert event.kind == EventKind.CALL
        assert event.method == MethodId("com.example.C", "work", "")
        assert event.target == MethodId("com/example/B", "record", "(I)V")
        assert (event.line, event.site) == (15, 2)

    def test_reads_a_class_event_as_a_file_binding(self):
        (event,) = read_events(_ndjson({"t": "class", "cls": "com.example.C", "file": "C.java"}))
        assert event.kind == EventKind.CLASS
        assert event.method == MethodId("com.example.C", "", "")
        assert event.file == "C.java"

    def test_unknown_event_types_become_other_rather_than_failing(self):
        (event,) = read_events(_ndjson({"t": "branch", "cls": "com.example.C", "m": "work"}))
        assert event.kind == EventKind.OTHER

    def test_blank_lines_and_stderr_framing_are_skipped(self):
        lines = ["", "[LoggingAgent] loaded", "   ", json.dumps(_enter())]
        assert tuple(e.kind for e in read_events(lines)) == (EventKind.ENTER,)

    def test_the_stderr_j_prefix_is_stripped(self):
        assert tuple(e.kind for e in read_events(["[J] " + json.dumps(_enter())])) == (
            EventKind.ENTER,
        )

    def test_events_keep_their_order(self):
        events = read_events(_ndjson(_enter(), _step(14, 0), _call(15, 1), _exit()))
        assert tuple(e.kind for e in events) == (
            EventKind.ENTER,
            EventKind.TRACE,
            EventKind.CALL,
            EventKind.EXIT,
        )
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --project python pytest python/tests/test_trace_walk.py -x`
Expected: FAIL at collection — `ModuleNotFoundError: No module named 'org.mojo.tools.trace_walk'`.

- [ ] **Step 3: Write the module**

Create `python/org/mojo/tools/trace_walk.py`:

```python
"""Turn the logging-agent's NDJSON trace into an invocation tree.

The agent emits a flat, ordered event stream. This reconstructs the call structure that produced
it: one node per invocation, carrying its ordered body of line steps and call sites, with callee
invocations attached at the call site that produced them.

Reading is deliberately tolerant of the stderr stream's framing -- the agent's own banner lines and
the "[J] " prefix it uses when events share stderr with the traced application.
"""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum

_JSON_PREFIX = "[J] "


class EventKind(Enum):
    CLASS = "class"
    ENTER = "enter"
    EXIT = "exit"
    THROW = "throw"
    TRACE = "trace"
    CALL = "call"
    OTHER = ""


_BY_VALUE = {k.value: k for k in EventKind if k is not EventKind.OTHER}


@dataclass(frozen=True)
class MethodId:
    cls: str
    method: str
    desc: str


NO_METHOD = MethodId("", "", "")


@dataclass(frozen=True)
class Event:
    kind: EventKind
    method: MethodId
    line: int
    site: int
    depth: int
    target: MethodId
    file: str


def _method_of(raw: dict) -> MethodId:
    return MethodId(raw.get("cls", ""), raw.get("m", ""), raw.get("desc", ""))


def _target_of(raw: dict) -> MethodId:
    if "targetOwner" not in raw:
        return NO_METHOD
    return MethodId(
        raw.get("targetOwner", ""), raw.get("targetName", ""), raw.get("targetDesc", "")
    )


def _event_of(raw: dict) -> Event:
    return Event(
        kind=_BY_VALUE.get(raw.get("t", ""), EventKind.OTHER),
        method=_method_of(raw),
        line=raw.get("l", 0),
        site=raw.get("site", 0),
        depth=raw.get("depth", 0),
        target=_target_of(raw),
        file=raw.get("file", ""),
    )


def _payload(line: str) -> str:
    stripped = line.strip()
    if stripped.startswith(_JSON_PREFIX):
        return stripped[len(_JSON_PREFIX) :].strip()
    return stripped


def read_events(lines: Iterable[str]) -> tuple[Event, ...]:
    """Parse NDJSON trace lines, skipping banner text and blank lines."""
    payloads = (_payload(line) for line in lines)
    objects = (p for p in payloads if p.startswith("{"))
    return tuple(_event_of(json.loads(p)) for p in objects)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --project python pytest python/tests/test_trace_walk.py -x`
Expected: PASS, 7 tests.

- [ ] **Step 5: Commit**

```bash
git add python/org/mojo/tools/trace_walk.py python/tests/test_trace_walk.py
git commit -m "feat(trace-walk): read the agent's NDJSON trace into typed events"
```

---

### Task 2: The invocation tree

**Files:**
- Modify: `python/org/mojo/tools/trace_walk.py`
- Test: `python/tests/test_trace_walk.py`

**Interfaces:**
- Consumes: `Event`, `EventKind`, `MethodId`, `read_events` from Task 1.
- Produces:
  `class ExitKind(Enum)` with members `NORMAL`, `THREW`, `UNTERMINATED` and values `"normal"`,
  `"threw"`, `"unterminated"`;
  `@dataclass(frozen=True) class Step` with `line: int`, `site: int`;
  `@dataclass(frozen=True) class CallSite` with `line: int`, `site: int`, `target: MethodId`,
  `callees: tuple["Invocation", ...]`;
  `@dataclass(frozen=True) class Invocation` with `method: MethodId`,
  `body: tuple[Step | CallSite, ...]`, `exit_kind: ExitKind`;
  `build_walk(events: Iterable[Event]) -> tuple[Invocation, ...]`.

`build_walk` returns the top-level invocations in order — a trace can contain several, and a single
`root` is a presentation concern, not a fact about the stream. `callees` is a tuple holding zero or
one invocation: zero when the target was not instrumented. It is a tuple rather than an optional
value because this project forbids `None`.

- [ ] **Step 1: Write the failing test**

Append to `python/tests/test_trace_walk.py`:

```python
# ── build_walk ────────────────────────────────────────────────────────────────


class TestBuildWalk:
    def _walk(self, *raw: dict):
        return build_walk(read_events(_ndjson(*raw)))

    def test_a_single_invocation_keeps_its_steps_in_order(self):
        (inv,) = self._walk(_enter(), _step(14, 0), _step(15, 1), _exit())
        assert inv.method == MethodId("com.example.C", "work", "(I)V")
        assert inv.exit_kind == ExitKind.NORMAL
        assert inv.body == (Step(14, 0), Step(15, 1))

    def test_a_call_to_an_instrumented_method_nests_the_callee_at_its_call_site(self):
        (inv,) = self._walk(
            _enter(),
            _step(14, 0),
            _call(15, 1),
            _enter(cls="com.example.B", m="record", depth=2),
            _step(20, 0, cls="com.example.B", m="record", depth=2),
            _exit(cls="com.example.B", m="record", depth=2),
            _exit(),
        )
        assert [type(item).__name__ for item in inv.body] == ["Step", "CallSite"]
        call = inv.body[1]
        assert (call.line, call.site) == (15, 1)
        assert call.target == MethodId("com/example/B", "record", "(I)V")

        (callee,) = call.callees
        assert callee.method == MethodId("com.example.B", "record", "(I)V")
        assert callee.body == (Step(20, 0),)

    def test_a_call_to_an_uninstrumented_method_has_no_callee(self):
        (inv,) = self._walk(
            _enter(),
            _call(15, 1, owner="java/io/PrintStream", name="println"),
            _exit(),
        )
        call = inv.body[0]
        assert call.target == MethodId("java/io/PrintStream", "println", "(I)V")
        assert call.callees == ()

    def test_the_runtime_class_of_a_callee_may_differ_from_the_call_sites_owner(self):
        # Virtual dispatch: the call site names the static type, the callee its runtime class.
        (inv,) = self._walk(
            _enter(),
            _call(15, 1, owner="java/util/List", name="add", desc="(Ljava/lang/Object;)Z"),
            _enter(cls="java.util.ArrayList", m="add", desc="(Ljava/lang/Object;)Z", depth=2),
            _exit(cls="java.util.ArrayList", m="add", desc="(Ljava/lang/Object;)Z", depth=2),
            _exit(),
        )
        call = inv.body[0]
        assert call.target.cls == "java/util/List"
        assert call.callees[0].method.cls == "java.util.ArrayList"

    def test_a_throwing_invocation_is_marked_as_such(self):
        (inv,) = self._walk(
            _enter(),
            _step(14, 0),
            {"t": "throw", "cls": "com.example.C", "m": "work", "desc": "(I)V",
             "l": 14, "depth": 1},
        )
        assert inv.exit_kind == ExitKind.THREW
        assert inv.body == (Step(14, 0),)

    def test_a_frame_still_open_at_end_of_stream_is_kept_and_marked_unterminated(self):
        # A hard kill loses the buffered tail. Dropping the frame would under-report exactly the
        # crash being investigated.
        (inv,) = self._walk(_enter(), _step(14, 0))
        assert inv.exit_kind == ExitKind.UNTERMINATED
        assert inv.body == (Step(14, 0),)

    def test_an_unterminated_callee_stays_nested_under_its_caller(self):
        (inv,) = self._walk(
            _enter(),
            _call(15, 1),
            _enter(cls="com.example.B", m="record", depth=2),
            _step(20, 0, cls="com.example.B", m="record", depth=2),
        )
        assert inv.exit_kind == ExitKind.UNTERMINATED
        (callee,) = inv.body[0].callees
        assert callee.exit_kind == ExitKind.UNTERMINATED
        assert callee.body == (Step(20, 0),)

    def test_repeated_calls_at_one_site_each_get_their_own_entry(self):
        (inv,) = self._walk(
            _enter(),
            _call(15, 1),
            _enter(cls="com.example.B", m="record", depth=2),
            _exit(cls="com.example.B", m="record", depth=2),
            _call(15, 1),
            _enter(cls="com.example.B", m="record", depth=2),
            _exit(cls="com.example.B", m="record", depth=2),
            _exit(),
        )
        assert len(inv.body) == 2
        assert all(c.site == 1 for c in inv.body)
        assert all(len(c.callees) == 1 for c in inv.body)

    def test_several_top_level_invocations_are_all_returned(self):
        walk = self._walk(_enter(), _exit(), _enter(m="other"), _exit(m="other"))
        assert [i.method.method for i in walk] == ["work", "other"]

    def test_an_enter_with_no_preceding_call_still_nests_by_depth(self):
        # Mode 1/7 probes and the first frame produce enters with no call event before them.
        (inv,) = self._walk(
            _enter(),
            _enter(cls="com.example.B", m="record", depth=2),
            _exit(cls="com.example.B", m="record", depth=2),
            _exit(),
        )
        (call,) = inv.body
        assert call.target == MethodId("", "", "")
        assert call.callees[0].method.method == "record"
```

Add `Step`, `CallSite`, `Invocation`, `ExitKind` and `build_walk` to the test file's import block.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --project python pytest python/tests/test_trace_walk.py -x`
Expected: FAIL at collection — `ImportError: cannot import name 'ExitKind'`.

- [ ] **Step 3: Add the model types**

Append to `trace_walk.py`, after `Event`:

```python
class ExitKind(Enum):
    NORMAL = "normal"
    THREW = "threw"
    UNTERMINATED = "unterminated"


@dataclass(frozen=True)
class Step:
    line: int
    site: int


@dataclass(frozen=True)
class CallSite:
    line: int
    site: int
    target: MethodId
    callees: tuple["Invocation", ...] = ()


@dataclass(frozen=True)
class Invocation:
    method: MethodId
    body: tuple[Step | CallSite, ...] = ()
    exit_kind: ExitKind = ExitKind.UNTERMINATED
```

- [ ] **Step 4: Write the walker**

Append to `trace_walk.py`:

```python
@dataclass
class _Frame:
    """One open invocation. Mutable by design: the imperative shell of the walk."""

    method: MethodId
    body: list
    pending: MethodId


def _close(frame: _Frame, exit_kind: ExitKind) -> Invocation:
    return Invocation(frame.method, tuple(frame.body), exit_kind)


def _attach(stack: list[_Frame], done: Invocation, roots: list[Invocation]) -> None:
    """Hang a finished invocation on its caller's most recent call site, or on the roots."""
    if not stack:
        roots.append(done)
        return
    caller = stack[-1]
    if caller.body and isinstance(caller.body[-1], CallSite) and not caller.body[-1].callees:
        site = caller.body[-1]
        caller.body[-1] = CallSite(site.line, site.site, site.target, (done,))
        return
    caller.body.append(CallSite(0, 0, NO_METHOD, (done,)))


def build_walk(events: Iterable[Event]) -> tuple[Invocation, ...]:
    """Reconstruct the invocation tree from an ordered event stream.

    Frames left open at end of stream become UNTERMINATED rather than being dropped: a hard kill
    loses the trace's buffered tail, and discarding those frames would hide the very execution
    being investigated.
    """
    stack: list[_Frame] = []
    roots: list[Invocation] = []

    for event in events:
        if event.kind is EventKind.ENTER:
            stack.append(_Frame(event.method, [], NO_METHOD))
        elif event.kind is EventKind.TRACE and stack:
            stack[-1].body.append(Step(event.line, event.site))
        elif event.kind is EventKind.CALL and stack:
            stack[-1].body.append(CallSite(event.line, event.site, event.target, ()))
        elif event.kind in (EventKind.EXIT, EventKind.THROW) and stack:
            kind = ExitKind.THREW if event.kind is EventKind.THROW else ExitKind.NORMAL
            _attach(stack[:-1], _close(stack.pop(), kind), roots)

    while stack:
        _attach(stack[:-1], _close(stack.pop(), ExitKind.UNTERMINATED), roots)

    return tuple(roots)
```

Note `_attach(stack[:-1], ...)` — the frame being closed is popped first, so the caller is the new
top of the stack. Passing the full stack would attach a frame to itself.

The `while stack` loop unwinds innermost-first, so an unterminated callee is attached to its
unterminated caller before that caller is itself closed.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run --project python pytest python/tests/test_trace_walk.py -x`
Expected: PASS, 17 tests.

If `test_an_unterminated_callee_stays_nested_under_its_caller` fails with the callee appearing as a
root rather than nested, the unwind loop is closing outermost-first. Fix the loop order, not the
test.

- [ ] **Step 6: Commit**

```bash
git add python/org/mojo/tools/trace_walk.py python/tests/test_trace_walk.py
git commit -m "feat(trace-walk): build the invocation tree from the event stream"
```

---

### Task 3: Source-file bindings and JSON output

**Files:**
- Modify: `python/org/mojo/tools/trace_walk.py`
- Test: `python/tests/test_trace_walk.py`

**Interfaces:**
- Consumes: everything from Tasks 1-2.
- Produces: `source_files(events: Iterable[Event]) -> dict[str, str]`;
  `walk_to_json(roots: tuple[Invocation, ...], sources: dict[str, str]) -> dict`.

- [ ] **Step 1: Write the failing test**

Append to `python/tests/test_trace_walk.py`:

```python
# ── output ────────────────────────────────────────────────────────────────────


class TestOutput:
    def test_class_events_become_a_class_to_file_mapping(self):
        events = read_events(
            _ndjson(
                {"t": "class", "cls": "com.example.C", "file": "C.java"},
                {"t": "class", "cls": "com.example.B", "file": "B.java"},
                _enter(),
            )
        )
        assert source_files(events) == {"com.example.C": "C.java", "com.example.B": "B.java"}

    def test_a_trace_with_no_class_events_yields_an_empty_mapping(self):
        assert source_files(read_events(_ndjson(_enter(), _exit()))) == {}

    def test_json_round_trips_the_whole_shape(self):
        events = read_events(
            _ndjson(
                {"t": "class", "cls": "com.example.C", "file": "C.java"},
                _enter(),
                _step(14, 0),
                _call(15, 1),
                _enter(cls="com.example.B", m="record", depth=2),
                _exit(cls="com.example.B", m="record", depth=2),
                _exit(),
            )
        )
        out = walk_to_json(build_walk(events), source_files(events))

        assert out == {
            "sources": {"com.example.C": "C.java"},
            "roots": [
                {
                    "method": {"cls": "com.example.C", "method": "work", "desc": "(I)V"},
                    "exitKind": "normal",
                    "body": [
                        {"what": "step", "line": 14, "site": 0},
                        {
                            "what": "call",
                            "line": 15,
                            "site": 1,
                            "target": {
                                "cls": "com/example/B",
                                "method": "record",
                                "desc": "(I)V",
                            },
                            "callees": [
                                {
                                    "method": {
                                        "cls": "com.example.B",
                                        "method": "record",
                                        "desc": "(I)V",
                                    },
                                    "exitKind": "normal",
                                    "body": [],
                                }
                            ],
                        },
                    ],
                }
            ],
        }

    def test_the_output_is_json_serialisable(self):
        events = read_events(_ndjson(_enter(), _step(14, 0), _exit()))
        text = json.dumps(walk_to_json(build_walk(events), source_files(events)))
        assert json.loads(text)["roots"][0]["exitKind"] == "normal"
```

Add `source_files` and `walk_to_json` to the import block.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --project python pytest python/tests/test_trace_walk.py -x`
Expected: FAIL at collection — `ImportError: cannot import name 'source_files'`.

- [ ] **Step 3: Implement**

Append to `trace_walk.py`:

```python
def source_files(events: Iterable[Event]) -> dict[str, str]:
    """Class name to source file name, from the agent's class events."""
    return {
        e.method.cls: e.file for e in events if e.kind is EventKind.CLASS and e.file
    }


def _method_json(m: MethodId) -> dict:
    return {"cls": m.cls, "method": m.method, "desc": m.desc}


def _item_json(item) -> dict:
    if isinstance(item, Step):
        return {"what": "step", "line": item.line, "site": item.site}
    return {
        "what": "call",
        "line": item.line,
        "site": item.site,
        "target": _method_json(item.target),
        "callees": [_invocation_json(c) for c in item.callees],
    }


def _invocation_json(inv: Invocation) -> dict:
    return {
        "method": _method_json(inv.method),
        "exitKind": inv.exit_kind.value,
        "body": [_item_json(item) for item in inv.body],
    }


def walk_to_json(roots: tuple[Invocation, ...], sources: dict[str, str]) -> dict:
    return {"sources": sources, "roots": [_invocation_json(r) for r in roots]}
```

`source_files` consumes `events` twice in the caller's usage (once here, once for `build_walk`), so
`read_events` returning a tuple rather than a generator matters. Do not change it to lazy.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run --project python pytest python/tests/test_trace_walk.py -x`
Expected: PASS, 21 tests.

- [ ] **Step 5: Commit**

```bash
git add python/org/mojo/tools/trace_walk.py python/tests/test_trace_walk.py
git commit -m "feat(trace-walk): source-file bindings and JSON output"
```

---

### Task 4: CLI, real-trace verification, and docs

**Files:**
- Modify: `python/org/mojo/tools/trace_walk.py`
- Modify: `python/pyproject.toml`
- Create: `docs/tools/trace-walk.md`
- Test: `python/tests/test_trace_walk.py`

**Interfaces:**
- Consumes: everything from Tasks 1-3.
- Produces: `main() -> None`, registered as the `trace-walk` console script.

- [ ] **Step 1: Write the failing test**

Append to `python/tests/test_trace_walk.py`:

```python
class TestCli:
    def test_reads_a_trace_file_and_writes_the_walk(self, tmp_path, capsys):
        trace = tmp_path / "trace.ndjson"
        trace.write_text(
            "\n".join(
                ["[LoggingAgent] loaded"]
                + ["[J] " + line for line in _ndjson(_enter(), _step(14, 0), _exit())]
            )
        )

        main(["--input", str(trace)])

        out = json.loads(capsys.readouterr().out)
        assert out["roots"][0]["method"]["method"] == "work"
        assert out["roots"][0]["body"] == [{"what": "step", "line": 14, "site": 0}]

    def test_writes_to_a_file_when_output_is_given(self, tmp_path):
        trace = tmp_path / "trace.ndjson"
        trace.write_text("\n".join(_ndjson(_enter(), _exit())))
        out_path = tmp_path / "walk.json"

        main(["--input", str(trace), "--output", str(out_path)])

        assert json.loads(out_path.read_text())["roots"][0]["exitKind"] == "normal"
```

Add `main` to the import block. `main` takes an optional argv list so it is testable without
patching `sys.argv`; give it the signature `def main(argv: list[str] = []) -> None:` and pass
`argv or None` to `parse_args`, so a real CLI run still reads `sys.argv`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run --project python pytest python/tests/test_trace_walk.py::TestCli -x`
Expected: FAIL at collection — `ImportError: cannot import name 'main'`.

- [ ] **Step 3: Write the CLI**

Read another tool's `main()` first — `python/org/mojo/tools/xtrace_source_enrich.py` is a close match
for the stdin/stdout plus `--input`/`--output` shape — and follow its argument conventions and its
use of `logging` over `print`. Then append to `trace_walk.py`:

```python
def main(argv: list[str] = []) -> None:
    parser = argparse.ArgumentParser(
        description="Turn a logging-agent NDJSON trace into an invocation tree."
    )
    parser.add_argument("--input", default="", help="Trace NDJSON (reads stdin if omitted)")
    parser.add_argument("--output", default="", help="Write JSON here (stdout if omitted)")
    args = parser.parse_args(argv or None)

    lines = (
        Path(args.input).read_text().splitlines()
        if args.input
        else sys.stdin.read().splitlines()
    )
    events = read_events(lines)
    payload = json.dumps(walk_to_json(build_walk(events), source_files(events)), indent=2)

    if args.output:
        Path(args.output).write_text(payload)
    else:
        print(payload)
```

Add `argparse`, `sys` and `from pathlib import Path` to the imports. `print` is permitted here — this
is a CLI entry point, the one place `CLAUDE.md` exempts.

- [ ] **Step 4: Register the entry point**

In `python/pyproject.toml`, under `[project.scripts]`, alongside the existing entries:

```toml
trace-walk = "org.mojo.tools.trace_walk:main"
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run --project python pytest python/tests/test_trace_walk.py`
Expected: PASS, 23 tests.

- [ ] **Step 6: Verify on a real agent trace, end to end**

Everything so far runs on hand-written NDJSON, which agrees with whatever shape was written into it.
Produce a real trace from the real agent and walk it. Work in the scratchpad
`/private/tmp/claude-501/-home-dev-code-java-bytecode-tools/889b1243-0402-4f9a-ad50-2b870c61e202/scratchpad`.

```bash
cd logging-agent && mvn -q -DskipTests package && cd ..

WORK=/private/tmp/claude-501/-home-dev-code-java-bytecode-tools/889b1243-0402-4f9a-ad50-2b870c61e202/scratchpad/walk
mkdir -p "$WORK/demo"

cat > "$WORK/demo/Demo.java" <<'EOF'
package demo;
public class Demo {
  int total = 0;
  void add(int n) { total += n; }
  void run(int limit) {
    for (int i = 0; i < limit; i++) {
      if (i % 2 == 0) { add(i); }
    }
  }
  public static void main(String[] args) {
    Demo d = new Demo();
    d.run(5);
    System.out.println(d.total);
  }
}
EOF

cat > "$WORK/patterns.json" <<'EOF'
{"class_patterns": ["demo\\.Demo"]}
EOF

javac -g -d "$WORK" "$WORK"/demo/Demo.java

java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns="$WORK/patterns.json" \
     -Dlogging.agent.json=true -Dlogging.agent.trace=true \
     -cp "$WORK" demo.Demo 2> "$WORK/trace.ndjson"

uv run --project python trace-walk --input "$WORK/trace.ndjson" --output "$WORK/walk.json"
python3 -c "
import json
w = json.load(open('$WORK/walk.json'))
print('sources:', w['sources'])
def show(inv, d=0):
    print('  '*d + inv['method']['method'] + inv['method']['desc'], inv['exitKind'])
    for item in inv['body']:
        if item['what'] == 'call':
            print('  '*(d+1) + 'call@%d/%d -> %s.%s' % (item['line'], item['site'],
                  item['target']['cls'], item['target']['method']))
            for c in item['callees']:
                show(c, d+2)
for r in w['roots']:
    show(r)
"
```

Confirm against what `Demo` actually does:
- `sources` maps `demo.Demo` to `Demo.java`
- `main` is a root, `exitKind` `normal`
- `run` is nested under `main`'s call site
- **`add` appears nested under `run` exactly three times** — `i` is 0, 2, 4 for `limit=5`. Not five,
  not once. If the count is wrong, the walk is losing or duplicating invocations.
- `System.out.println` appears as a call with `callees: []` — it is outside the instrumented prefix.

**Prove the walk can fail.** Truncate the trace and confirm the unterminated frame survives:

```bash
head -n 12 "$WORK/trace.ndjson" > "$WORK/truncated.ndjson"
uv run --project python trace-walk --input "$WORK/truncated.ndjson" \
  | python3 -c "import json,sys; w=json.load(sys.stdin); print([r['exitKind'] for r in w['roots']])"
```

This must report `unterminated`, not `normal`, and must not be empty. A walker that silently dropped
open frames would print `[]` here and look perfectly healthy on the full trace.

Record both observed outputs in the commit message.

- [ ] **Step 7: Write the tool doc**

Create `docs/tools/trace-walk.md` following the structure of the neighbouring tool docs
(`docs/tools/xtrace-source-enrich.md` is a good short template): a one-line summary, the invocation
line, an options table, the input requirements (the agent flags needed to produce a usable trace),
the output schema from this plan, and a worked example using the `Demo` class above with its real
output.

State explicitly that `target.cls` is the call site's slash-separated static owner while a callee's
`method.cls` is the dotted runtime class, and that the two differ under virtual dispatch — a reader
comparing them naively will think the walk is broken.

Add a row for `trace-walk` to the tool table in `README.md` if one exists there.

- [ ] **Step 8: Run the full Python suite**

Run: `uv run --project python pytest python/tests/`
Expected: PASS.

- [ ] **Step 9: Commit**

```bash
git add python/org/mojo/tools/trace_walk.py python/tests/test_trace_walk.py \
        python/pyproject.toml docs/tools/trace-walk.md README.md
git commit -m "feat(trace-walk): CLI entry point and tool documentation"
```
