# Streaming Trace Graph Format Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the trace pipeline's nested-JSON interchange with a post-order NDJSON stream of nodes and edges, so each stage's memory is bounded by the largest invocation rather than by the trace.

**Architecture:** One node or edge per line. A callee's node line, and the `call` edge naming it, both precede its caller's node line — `trace-walk` gets that ordering free, because a frame is complete exactly at its `exit`. Every stage becomes a generator of lines: `trace-project` a pure map, `trace-fold` a bottom-up reduce over an id→signature dict it prunes as it goes, `trace-narrate` an offset index plus seeks.

**Tech Stack:** Python 3.13+, stdlib only (`json`, `enum`, `functools.lru_cache`, `tempfile`), pytest, tree-sitter (already used by `trace_ast`), bash for E2E.

**Spec:** `docs/superpowers/specs/2026-08-12-streaming-trace-graph-format-design.md`

## Global Constraints

- Python 3.13+. Stdlib only — no new dependency in `python/pyproject.toml`.
- Functional style: comprehensions over mutating loops; mutable state only in the imperative shell (`main`, file writes, the id counter).
- **No `None`, no `Optional`, no `X | None`.** Null object pattern: `""`, `()`, `{}`, `False`, and `NO_ID = 0` / `NO_SLOT = -1` for integer identities.
- `Enum` for fixed value sets, converted to `.value` at the serialisation boundary. `StrEnum` is banned.
- `TypedDict` at API boundaries; `from`/`to` are Python keywords, so use the functional form: `TypedDict("Edge", {"e": str, "from": int, "to": int, "slot": int})`.
- Concrete assertions. No `assert x is not None`, no `assert isinstance(...)`.
- Formatting: Black. Pyright must be clean (`python/pyproject.toml` excludes `tests`).
- **Never `--no-verify`.** Pre-commit runs the full Java + Python + E2E suite.
- **Client confidentiality:** every fixture, test, doc and commit message uses `com.example.*` / `demo.*` names only. No identifier from any traced codebase, and describe findings generically ("a trace from an unrelated production codebase").

## Commit discipline — read before starting

There are exactly **two commits**.

**Commit 1** is Task 1 alone: a new module with new tests, changing no existing tool.

**Commit 2 is Tasks 2–9 together.** A cross-stage schema change cannot be split: the moment `trace-walk` emits NDJSON, `trace-project` reading nested JSON is broken, so `test_pipeline_io` and the E2E suite fail. Pre-commit runs that suite and must not be bypassed, so there is no valid intermediate commit — not even a `WIP:` one.

Therefore **Tasks 2–8 end without committing.** Each still ends with its own stage's unit tests green, so progress is verifiable at every step; only the cross-stage tests stay red until Task 9. Do not stash, do not branch mid-way.

## File Structure

| File | Responsibility |
|------|----------------|
| `python/org/mojo/tools/trace_stream.py` | **New.** The format itself: node/edge kinds, line writers, the grouping reader, the id counter. Knows nothing about traces, sources or signatures. |
| `python/tests/rehydrate.py` | **New test helper.** Reconstructs the nested document from lines, so losslessness is asserted rather than promised. Not shipped — it has no production caller. |
| `python/org/mojo/tools/trace_walk.py` | Emits node and edge lines as frames close. Loses `build_walk`, `walk_to_json`, `source_files`, `Invocation`, `CallSite`. |
| `python/org/mojo/tools/trace_project.py` | Pure map over invocation nodes. Loses `method_keys`, `constructs_for`, `project_walk`. |
| `python/org/mojo/tools/trace_fold.py` | Bottom-up reduce. `_call_shape` signs over a callee's signature instead of its shape. |
| `python/org/mojo/tools/trace_narrate.py` | Offset index, then pre-order rendering by seek. |
| `test-fixtures/src/com/example/app/TraceDemo.java` | **New.** Runnable fixture: a uniform loop with one anomalous pass, plus a SQL-ish call. |
| `test-fixtures/src/com/example/app/TraceMapHook.java` | **New.** `CallHookBinding` implementation so `hook` events exist to test. |
| `test-fixtures/tests/test_trace_pipeline.sh` | **New.** The pipeline's first end-to-end gate: agent → walk → project → fold → narrate. |
| `docs/tools/trace-{walk,project,fold,narrate}.md` | Schema, ordering guarantee, `sql`/`hook` nodes, new signature semantics. |

---

### Task 1: `trace_stream` — the format

**Files:**
- Create: `python/org/mojo/tools/trace_stream.py`
- Create: `python/tests/test_trace_stream.py`
- Create: `python/tests/rehydrate.py`
- Create: `python/tests/test_rehydrate.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `NodeKind` (`INVOCATION="inv"`, `SQL="sql"`, `HOOK="hook"`), `EdgeKind` (`CALL="call"`, `EMITS="emits"`, `HOOKS="hooks"`), `NO_ID = 0`, `node_line(kind: NodeKind, node_id: int, fields: dict) -> str`, `edge_line(kind: EdgeKind, src: int, dst: int, slot: int) -> str`, `is_node(record: dict) -> bool`, `read_records(lines: Iterable[str]) -> Iterator[dict]`, `read_nodes(lines: Iterable[str]) -> Iterator[tuple[dict, tuple[dict, ...]]]`, `Ids` with `.next() -> int`. Test-only: `rehydrate(lines: Iterable[str]) -> dict`.

- [ ] **Step 1: Write the failing tests for the reader and writers**

```python
"""Tests for trace_stream: the node/edge line format and its post-order reader."""

import json

from org.mojo.tools.trace_stream import (
    EdgeKind,
    Ids,
    NodeKind,
    edge_line,
    is_node,
    node_line,
    read_nodes,
    read_records,
)


def _inv(node_id, body=()):
    return node_line(
        NodeKind.INVOCATION,
        node_id,
        {
            "depth": 0,
            "method": {"cls": "demo.C", "method": "m", "desc": "()V"},
            "file": "C.java",
            "exitKind": "normal",
            "body": list(body),
        },
    )


class TestLines:
    def test_node_line_leads_with_its_discriminator_and_id(self):
        line = _inv(7)
        assert line.startswith('{"n": "inv", "id": 7')
        assert is_node(json.loads(line))

    def test_edge_line_leads_with_its_discriminator(self):
        line = edge_line(EdgeKind.CALL, 9, 7, 2)
        assert line.startswith('{"e": "call"')
        assert json.loads(line) == {"e": "call", "from": 9, "to": 7, "slot": 2}
        assert not is_node(json.loads(line))

    def test_ids_start_at_one_so_zero_means_no_node(self):
        ids = Ids()
        assert [ids.next(), ids.next(), ids.next()] == [1, 2, 3]


class TestReadNodes:
    def test_pairs_each_node_with_the_edges_leaving_it(self):
        lines = [
            _inv(1),
            edge_line(EdgeKind.CALL, 3, 1, 0),
            _inv(2),
            edge_line(EdgeKind.CALL, 3, 2, 1),
            _inv(3),
        ]
        paired = [(node["id"], [e["to"] for e in edges]) for node, edges in read_nodes(lines)]
        assert paired == [(1, []), (2, []), (3, [1, 2])]

    def test_drops_edges_once_their_source_node_arrives(self):
        lines = [_inv(1), edge_line(EdgeKind.CALL, 2, 1, 0), _inv(2), _inv(3)]
        assert [len(edges) for _, edges in read_nodes(lines)] == [0, 1, 0]

    def test_yields_a_payload_node_with_no_edges(self):
        lines = [
            node_line(NodeKind.SQL, 1, {"line": 30, "method": "prepareStatement", "text": "select 1"}),
            edge_line(EdgeKind.EMITS, 2, 1, 4),
            _inv(2),
        ]
        nodes = [(node["n"], node["id"]) for node, _ in read_nodes(lines)]
        assert nodes == [("sql", 1), ("inv", 2)]

    def test_skips_blank_lines(self):
        assert len(list(read_records([_inv(1), "", "  ", _inv(2)]))) == 2
```

- [ ] **Step 2: Run them and watch them fail**

Run: `cd python && uv run pytest tests/test_trace_stream.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'org.mojo.tools.trace_stream'`

- [ ] **Step 3: Implement `trace_stream`**

```python
"""One node or edge per line, in post-order: the pipeline's interchange format.

A callee's node line, and the edge naming it, both precede its caller's node line. trace-walk gets
that for free -- a frame is complete exactly at its exit, and its callees have all exited already --
and every consumer relies on it, so no consumer has to sort.

The discriminator is written first on every line, so a reader can tell a node from an edge without
parsing: `json.dumps` preserves insertion order, and both writers put `n` or `e` first.
"""

import json
from collections.abc import Iterable, Iterator
from enum import Enum
from typing import TypedDict

NO_ID = 0

_N = "n"
_E = "e"
_ID = "id"
_FROM = "from"
_TO = "to"
_SLOT = "slot"


class NodeKind(Enum):
    INVOCATION = "inv"
    SQL = "sql"
    HOOK = "hook"


class EdgeKind(Enum):
    CALL = "call"
    EMITS = "emits"
    HOOKS = "hooks"


Edge = TypedDict("Edge", {"e": str, "from": int, "to": int, "slot": int})


class Ids:
    """Monotonic node ids from 1, so 0 is a usable NO_ID.

    Mutable by design: the imperative shell of every writer.
    """

    def __init__(self) -> None:
        self._issued = 0

    def next(self) -> int:
        self._issued += 1
        return self._issued


def node_line(kind: NodeKind, node_id: int, fields: dict) -> str:
    return json.dumps({_N: kind.value, _ID: node_id, **fields})


def edge_line(kind: EdgeKind, src: int, dst: int, slot: int) -> str:
    return json.dumps({_E: kind.value, _FROM: src, _TO: dst, _SLOT: slot})


def is_node(record: dict) -> bool:
    return _N in record


def read_records(lines: Iterable[str]) -> Iterator[dict]:
    return (json.loads(line) for line in lines if line.strip())


def read_nodes(lines: Iterable[str]) -> Iterator[tuple[dict, tuple[dict, ...]]]:
    """Each node with the edges leaving it, in file order.

    Post-order is what makes this one pass in bounded memory: every edge whose `from` is this node
    was written when a callee exited, which precedes this node's own line. Pending edges are
    released as their source node arrives, so the dict holds only the currently-open frames' edges.
    """
    pending: dict[int, list[dict]] = {}
    for record in read_records(lines):
        if is_node(record):
            yield record, tuple(pending.pop(record[_ID], ()))
        else:
            pending.setdefault(record[_FROM], []).append(record)
```

- [ ] **Step 4: Run them and watch them pass**

Run: `cd python && uv run pytest tests/test_trace_stream.py -v`
Expected: PASS (7 tests)

- [ ] **Step 5: Write the failing test for `rehydrate`**

`rehydrate` is the executable form of the spec's losslessness claim; the existing walk tests will be converted to assert through it, so it has to be right before they depend on it.

```python
"""Tests for the rehydrate helper: lines back to the nested document, losslessly."""

from org.mojo.tools.trace_stream import EdgeKind, NodeKind, edge_line, node_line
from tests.rehydrate import rehydrate

METHOD = {"cls": "demo.C", "method": "m", "desc": "()V"}
CALLEE = {"cls": "demo.D", "method": "n", "desc": "()V"}
CALL_ITEM = {"what": "call", "line": 5, "site": 1, "target": {"cls": "demo/D", "method": "n", "desc": "()V"}}
STEP_ITEM = {"what": "step", "line": 4, "site": 0}


def _inv(node_id, method, body, depth=0, file="C.java"):
    return node_line(
        NodeKind.INVOCATION,
        node_id,
        {"depth": depth, "method": method, "file": file, "exitKind": "normal", "body": body},
    )


def test_nests_a_callee_at_the_call_item_its_edge_names():
    lines = [
        _inv(2, CALLEE, [], depth=1, file="D.java"),
        edge_line(EdgeKind.CALL, 1, 2, 1),
        _inv(1, METHOD, [STEP_ITEM, CALL_ITEM]),
    ]
    assert rehydrate(lines) == {
        "sources": {"demo.D": "D.java", "demo.C": "C.java"},
        "roots": [
            {
                "method": METHOD,
                "exitKind": "normal",
                "body": [
                    STEP_ITEM,
                    {**CALL_ITEM, "callees": [{"method": CALLEE, "exitKind": "normal", "body": []}]},
                ],
            }
        ],
    }


def test_an_unlinked_call_item_gets_an_empty_callees_list():
    lines = [_inv(1, METHOD, [CALL_ITEM])]
    body = rehydrate(lines)["roots"][0]["body"]
    assert body == [{**CALL_ITEM, "callees": []}]


def test_roots_are_every_node_no_call_edge_points_at_in_line_order():
    lines = [_inv(1, METHOD, []), _inv(2, CALLEE, [])]
    assert [r["method"] for r in rehydrate(lines)["roots"]] == [METHOD, CALLEE]
```

- [ ] **Step 6: Run it and watch it fail**

Run: `cd python && uv run pytest tests/test_rehydrate.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'tests.rehydrate'`

- [ ] **Step 7: Implement `rehydrate`**

```python
"""Reconstruct the nested walk document from streamed lines.

A test helper, not a tool: it holds the whole tree in memory, which is the very thing the streaming
format exists to avoid. Its job is to make "the structure is losslessly recoverable from the lines"
an assertion instead of a promise, so the walk tests can keep asserting on trees.
"""

from collections.abc import Iterable

from org.mojo.tools.trace_stream import EdgeKind, NodeKind, is_node, read_records

_CALL = "call"


def rehydrate(lines: Iterable[str]) -> dict:
    nodes: dict[int, dict] = {}
    edges: dict[int, list[dict]] = {}
    for record in read_records(lines):
        if is_node(record):
            nodes[record["id"]] = record
        else:
            edges.setdefault(record["from"], []).append(record)

    invocations = [n for n in nodes.values() if n["n"] == NodeKind.INVOCATION.value]
    linked = {e["to"] for group in edges.values() for e in group}
    return {
        "sources": {n["method"]["cls"]: n["file"] for n in invocations if n["file"]},
        "roots": [_nest(n, nodes, edges) for n in invocations if n["id"] not in linked],
    }


def _nest(node: dict, nodes: dict, edges: dict) -> dict:
    by_slot = {
        e["slot"]: e["to"] for e in edges.get(node["id"], []) if e["e"] == EdgeKind.CALL.value
    }
    return {
        "method": node["method"],
        "exitKind": node["exitKind"],
        "body": [
            _item(item, index, by_slot, nodes, edges) for index, item in enumerate(node["body"])
        ],
    }


def _item(item: dict, index: int, by_slot: dict, nodes: dict, edges: dict) -> dict:
    if item.get("what", "") != _CALL:
        return item
    callees = [_nest(nodes[by_slot[index]], nodes, edges)] if index in by_slot else []
    return {**item, "callees": callees}
```

- [ ] **Step 8: Run both new test files**

Run: `cd python && uv run pytest tests/test_trace_stream.py tests/test_rehydrate.py -v`
Expected: PASS (10 tests)

- [ ] **Step 9: Run the whole Python suite — nothing existing may change**

Run: `cd python && uv run pytest -q`
Expected: PASS. Task 1 adds a module and touches no tool.

- [ ] **Step 10: Commit (Commit 1 of 2)**

```bash
cd /home/dev/code/java-bytecode-tools
git add python/org/mojo/tools/trace_stream.py python/tests/test_trace_stream.py \
        python/tests/rehydrate.py python/tests/test_rehydrate.py
git diff --cached --name-only
git commit -m "feat(trace): node/edge line format and its post-order reader

The trace pipeline's nested-JSON interchange forbids processing anything
smaller than everything. This adds the format that replaces it: one node or
edge per line, the discriminator written first so a reader can tell them
apart without parsing, and a reader that pairs each node with the edges
leaving it -- which post-order makes a single bounded-memory pass.

No tool reads it yet. rehydrate is a test helper, not a tool: it holds the
whole tree, which is what the format exists to avoid, and exists so
losslessness is asserted rather than promised."
```

---

### Task 2: `trace-walk` emits lines

**Files:**
- Modify: `python/org/mojo/tools/trace_walk.py` — replace `build_walk`/`walk_to_json`/`source_files`/`_attach`/`_close`/`Invocation`/`CallSite`/`_invocation_json` with `walk_lines`; make `read_events` a generator
- Modify: `python/tests/test_trace_walk.py` — convert tree assertions to assert through `rehydrate`

**Interfaces:**
- Consumes: `trace_stream.NodeKind`, `EdgeKind`, `Ids`, `node_line`, `edge_line`; `tests.rehydrate.rehydrate`.
- Produces: `walk_lines(events: Iterable[Event]) -> Iterator[str]`, `NO_SLOT = -1`, `read_events(lines: Iterable[str]) -> Iterator[Event]`.

**Why ids are assigned at `enter`, not at `exit`:** a `sql` or `hook` node (Task 3) is emitted while its frame is still open, and its edge needs that frame's id. Assigning at `enter` makes the id available throughout the frame's life. Line *order* stays post-order regardless; only id numbering becomes entry-ordered.

**What `callees` was silently doing, and what replaces it:** `_attach` used "the last body item is a `CallSite` with empty `callees`" as the flag for *this call site has not been linked yet*. Nothing else carries that flag once `callees` is gone, so `_Frame` gains `open_call: int`, defaulting to `NO_SLOT`. Miss this and every callee links to a fresh synthetic call site, which reads as though the program made twice as many calls.

- [ ] **Step 1: Write the failing tests**

```python
# add to python/tests/test_trace_walk.py

from org.mojo.tools.trace_stream import EdgeKind, is_node, read_records
from org.mojo.tools.trace_walk import walk_lines
from tests.rehydrate import rehydrate


class TestWalkLines:
    def test_a_callee_line_and_its_edge_precede_the_caller_line(self):
        events = read_events(
            _ndjson(
                _enter(m="outer", depth=1),
                _call(line=5, site=1, m="outer", depth=1),
                _enter(cls="com.example.D", m="inner", depth=2),
                _exit(cls="com.example.D", m="inner", depth=2),
                _exit(m="outer", depth=1),
            )
        )
        records = list(read_records(walk_lines(events)))
        kinds = [r["n"] if is_node(r) else r["e"] for r in records]
        assert kinds == ["inv", "call", "inv"]
        assert records[0]["method"]["method"] == "inner"
        assert records[1] == {"e": "call", "from": 1, "to": 2, "slot": 0}
        assert records[2]["method"]["method"] == "outer"

    def test_one_callee_per_call_site_not_one_synthetic_site_each(self):
        events = read_events(
            _ndjson(
                _enter(m="outer", depth=1),
                _call(line=5, site=1, m="outer", depth=1),
                _enter(cls="com.example.D", m="inner", depth=2),
                _exit(cls="com.example.D", m="inner", depth=2),
                _call(line=6, site=2, m="outer", depth=1),
                _enter(cls="com.example.D", m="inner", depth=2),
                _exit(cls="com.example.D", m="inner", depth=2),
                _exit(m="outer", depth=1),
            )
        )
        body = rehydrate(walk_lines(events))["roots"][0]["body"]
        assert [item["line"] for item in body] == [5, 6]
        assert [len(item["callees"]) for item in body] == [1, 1]

    def test_a_callee_with_no_call_event_gets_a_synthetic_site(self):
        events = read_events(
            _ndjson(
                _enter(m="outer", depth=1),
                _enter(cls="com.example.D", m="inner", depth=2),
                _exit(cls="com.example.D", m="inner", depth=2),
                _exit(m="outer", depth=1),
            )
        )
        body = rehydrate(walk_lines(events))["roots"][0]["body"]
        assert body == [
            {
                "what": "call",
                "line": 0,
                "site": 0,
                "target": {"cls": "", "method": "", "desc": ""},
                "callees": [
                    {
                        "method": {"cls": "com.example.D", "method": "inner", "desc": "(I)V"},
                        "exitKind": "normal",
                        "body": [],
                    }
                ],
            }
        ]

    def test_the_class_event_becomes_the_records_file(self):
        events = read_events(
            _ndjson(
                {"t": "class", "cls": "com.example.C", "file": "C.java"},
                _enter(depth=1),
                _exit(depth=1),
            )
        )
        assert [r["file"] for r in read_records(walk_lines(events)) if is_node(r)] == ["C.java"]

    def test_depth_is_the_frames_own_nesting(self):
        events = read_events(
            _ndjson(
                _enter(m="outer", depth=1),
                _enter(cls="com.example.D", m="inner", depth=2),
                _exit(cls="com.example.D", m="inner", depth=2),
                _exit(m="outer", depth=1),
            )
        )
        nodes = [r for r in read_records(walk_lines(events)) if is_node(r)]
        assert [(n["method"]["method"], n["depth"]) for n in nodes] == [("inner", 1), ("outer", 0)]

    def test_frames_open_at_end_of_stream_are_emitted_innermost_first(self):
        events = read_events(
            _ndjson(_enter(m="outer", depth=1), _enter(cls="com.example.D", m="inner", depth=2))
        )
        nodes = [r for r in read_records(walk_lines(events)) if is_node(r)]
        assert [(n["method"]["method"], n["exitKind"]) for n in nodes] == [
            ("inner", "unterminated"),
            ("outer", "unterminated"),
        ]

    def test_read_events_is_lazy(self):
        pulled = []

        def lines():
            for event in (_enter(depth=1), _exit(depth=1)):
                pulled.append(event["t"])
                yield json.dumps(event)

        stream = read_events(lines())
        next(stream)
        assert pulled == ["enter"]
```

- [ ] **Step 2: Run them and watch them fail**

Run: `cd python && uv run pytest tests/test_trace_walk.py -k WalkLines -v`
Expected: FAIL — `ImportError: cannot import name 'walk_lines'`

- [ ] **Step 3: Implement `walk_lines` and delete what it replaces**

Delete `Invocation`, `CallSite.callees`, `_close`, `_attach`, `build_walk`, `source_files`, `_invocation_json`, `walk_to_json`. Keep `Step`, `Branch`, `Event`, `EventKind`, `MethodId`, `ExitKind`, `_item_json` (minus the `callees` key), `read_events` as a generator.

```python
NO_SLOT = -1


@dataclass
class _Frame:
    """One open invocation. Mutable by design: the imperative shell of the walk.

    `open_call` is the index of a call item not yet linked to a callee. It replaces what an empty
    `callees` tuple used to signal; without it every callee links to a fresh synthetic call site and
    the walk reports twice as many calls as the program made.
    """

    id: int
    method: MethodId
    body: list
    open_call: int = NO_SLOT


def read_events(lines: Iterable[str]) -> Iterator[Event]:
    """Parse NDJSON trace lines lazily, skipping banner text and blank lines."""
    payloads = (_payload(line) for line in lines)
    objects = (p for p in payloads if p.startswith("{"))
    return (_event_of(json.loads(p)) for p in objects)


def walk_lines(events: Iterable[Event]) -> Iterator[str]:
    """The invocation graph as node and edge lines, post-order.

    Frames left open at end of stream are emitted as UNTERMINATED rather than dropped: a hard kill
    loses the trace's buffered tail, and discarding those frames would hide the very execution being
    investigated.
    """
    ids = Ids()
    stack: list[_Frame] = []
    files: dict[str, str] = {}

    for event in events:
        if event.kind is EventKind.CLASS and event.file:
            files[event.method.cls] = event.file
        elif event.kind is EventKind.ENTER:
            stack.append(_Frame(ids.next(), event.method, []))
        elif event.kind is EventKind.TRACE and stack:
            stack[-1].body.append(_item_json(Step(event.line, event.site)))
        elif event.kind is EventKind.CALL and stack:
            _open_call(stack[-1], event)
        elif event.kind is EventKind.BRANCH and stack:
            stack[-1].body.append(_item_json(_branch_of(event)))
        elif event.kind in (EventKind.EXIT, EventKind.THROW) and stack:
            kind = ExitKind.THREW if event.kind is EventKind.THROW else ExitKind.NORMAL
            yield from _emit(stack, kind, files)

    while stack:
        yield from _emit(stack, ExitKind.UNTERMINATED, files)


def _open_call(frame: _Frame, event: Event) -> None:
    frame.body.append(
        _item_json(CallSite(event.line, event.site, event.target))
    )
    frame.open_call = len(frame.body) - 1


def _emit(stack: list[_Frame], exit_kind: ExitKind, files: dict[str, str]) -> Iterator[str]:
    frame = stack.pop()
    yield node_line(
        NodeKind.INVOCATION,
        frame.id,
        {
            "depth": len(stack),
            "method": _method_json(frame.method),
            "file": files.get(frame.method.cls, ""),
            "exitKind": exit_kind.value,
            "body": frame.body,
        },
    )
    if not stack:
        return
    yield edge_line(EdgeKind.CALL, stack[-1].id, frame.id, _link_slot(stack[-1]))


def _link_slot(caller: _Frame) -> int:
    """The body index the callee hangs from, appending a synthetic call site when none is open."""
    if caller.open_call != NO_SLOT:
        slot = caller.open_call
        caller.open_call = NO_SLOT
        return slot
    caller.body.append(_item_json(CallSite(0, 0, NO_METHOD)))
    return len(caller.body) - 1
```

`main` becomes a line writer:

```python
    lines = Path(args.input).open() if args.input else sys.stdin
    out = Path(args.output).open("w") if args.output else sys.stdout
    written = 0
    for line in walk_lines(read_events(lines)):
        out.write(line + "\n")
        written += 1
    _log.info("wrote %d records", written)
```

- [ ] **Step 4: Convert the existing walk tests**

Every assertion currently written against `build_walk(...)` becomes one against `rehydrate(walk_lines(...))`, keeping the assertion itself unchanged wherever possible. Delete only the tests of deleted API (`source_files`, `walk_to_json`) — reassert `source_files`' behaviour as `test_the_class_event_becomes_the_records_file` above, which already exists.

Run: `cd python && uv run pytest tests/test_trace_walk.py -v`
Expected: PASS — all converted tests plus the seven new ones.

- [ ] **Step 5: Confirm the rest of the pipeline is now red, and that this is expected**

Run: `cd python && uv run pytest -q`
Expected: FAIL in `test_trace_project.py`, `test_trace_fold.py`, `test_trace_narrate.py`, `test_pipeline_io.py`. **Do not commit.** Tasks 4–6 fix each in turn.

---

### Task 3: `sql` and `hook` nodes

**Files:**
- Modify: `python/org/mojo/tools/trace_walk.py`
- Modify: `python/tests/test_trace_walk.py`

**Interfaces:**
- Consumes: `walk_lines` from Task 2, `NodeKind.SQL`, `NodeKind.HOOK`, `EdgeKind.EMITS`, `EdgeKind.HOOKS`.
- Produces: `EventKind.SQL`, `EventKind.HOOK`; `Event.sql: str`, `Event.payload: dict`, `Event.target_name: str`; body items `{"what": "sql", "line": int}` and `{"what": "hook", "line": int}`.

Both event kinds are discarded today: `EventKind` has no member, so `_event_of` maps them to `OTHER` and the walk ignores them. Agent shapes, from `LoggingAgent.java:132` and `:165`:

```
{"t":"sql","cls":"...","m":"prepareStatement","l":2430,"method":"prepareStatement","sql":"select ..."}
{"t":"hook","cls":"...","m":"input","l":430,"depth":7,"target":"com/example/Base.process","h":{"map":"Screen001"}}
```

`sql` carries no `depth`, so attribution is to the innermost open frame — which is also what `build_walk` already does for `trace`, `branch` and `call`, since it uses `stack[-1]` and ignores the event's `depth` entirely.

- [ ] **Step 1: Write the failing tests**

```python
class TestPayloadNodes:
    def test_a_sql_event_becomes_a_node_an_emits_edge_and_a_body_item(self):
        events = read_events(
            _ndjson(
                _enter(depth=1),
                _step(4, 0),
                {
                    "t": "sql",
                    "cls": "com.example.C",
                    "m": "work",
                    "l": 30,
                    "method": "prepareStatement",
                    "sql": "select 1 from dual",
                },
                _exit(depth=1),
            )
        )
        records = list(read_records(walk_lines(events)))
        assert records[0] == {
            "n": "sql",
            "id": 2,
            "line": 30,
            "method": "prepareStatement",
            "text": "select 1 from dual",
        }
        assert records[1] == {"e": "emits", "from": 1, "to": 2, "slot": 1}
        assert records[2]["body"] == [
            {"what": "step", "line": 4, "site": 0},
            {"what": "sql", "line": 30},
        ]

    def test_a_hook_event_becomes_a_node_carrying_its_payload(self):
        events = read_events(
            _ndjson(
                _enter(depth=1),
                {
                    "t": "hook",
                    "cls": "com.example.C",
                    "m": "work",
                    "l": 12,
                    "depth": 1,
                    "target": "com/example/Base.process",
                    "h": {"map": "Screen001"},
                },
                _exit(depth=1),
            )
        )
        records = list(read_records(walk_lines(events)))
        assert records[0] == {
            "n": "hook",
            "id": 2,
            "line": 12,
            "target": "com/example/Base.process",
            "payload": {"map": "Screen001"},
        }
        assert records[1] == {"e": "hooks", "from": 1, "to": 2, "slot": 0}
        assert records[2]["body"] == [{"what": "hook", "line": 12}]

    def test_a_payload_event_outside_any_frame_is_dropped(self):
        events = read_events(_ndjson({"t": "sql", "l": 30, "method": "q", "sql": "select 1"}))
        assert list(walk_lines(events)) == []
```

- [ ] **Step 2: Run them and watch them fail**

Run: `cd python && uv run pytest tests/test_trace_walk.py -k PayloadNodes -v`
Expected: FAIL — records are the invocation node alone; the `sql` node is absent.

- [ ] **Step 3: Implement**

Add to `EventKind`: `SQL = "sql"`, `HOOK = "hook"`. Add to `Event`: `sql: str = ""`, `payload: dict = field(default_factory=dict)`, `target_name: str = ""` — and read them in `_event_of` from `sql`, `h`, `target`. Then in `walk_lines`:

```python
        elif event.kind is EventKind.SQL and stack:
            yield from _payload_node(
                stack[-1],
                ids.next(),
                NodeKind.SQL,
                EdgeKind.EMITS,
                {"line": event.line, "method": event.method.method, "text": event.sql},
                {"what": "sql", "line": event.line},
            )
        elif event.kind is EventKind.HOOK and stack:
            yield from _payload_node(
                stack[-1],
                ids.next(),
                NodeKind.HOOK,
                EdgeKind.HOOKS,
                {"line": event.line, "target": event.target_name, "payload": event.payload},
                {"what": "hook", "line": event.line},
            )
```

```python
def _payload_node(
    frame: _Frame,
    node_id: int,
    node_kind: NodeKind,
    edge_kind: EdgeKind,
    fields: dict,
    item: dict,
) -> Iterator[str]:
    """A leaf node emitted while its frame is still open.

    Its lines precede the frame's own, which is what post-order requires. The payload lives on the
    node and not in the body because SQL text runs to kilobytes and the body is indexed per loop
    pass.
    """
    frame.body.append(item)
    yield node_line(node_kind, node_id, fields)
    yield edge_line(edge_kind, frame.id, node_id, len(frame.body) - 1)
```

Note `_event_of` reads the SQL event's method name from `m`, which `_method_of` already populates.

- [ ] **Step 4: Run them and watch them pass**

Run: `cd python && uv run pytest tests/test_trace_walk.py -v`
Expected: PASS. **Do not commit.**

---

### Task 4: `trace-project` becomes a map

**Files:**
- Modify: `python/org/mojo/tools/trace_project.py` — delete `method_keys`, `_keys_of_invocation`, `constructs_for`, `_project_invocation`, `_project_call`, `project_walk`
- Modify: `python/tests/test_trace_project.py`

**Interfaces:**
- Consumes: `trace_stream.read_records`, `is_node`, `NodeKind`.
- Produces: `project_lines(lines: Iterable[str], source_dirs: tuple[Path, ...]) -> Iterator[str]`, `constructs_for_method(key: tuple[str, str, str], file: str, source_dirs: tuple[Path, ...]) -> tuple[bool, tuple]`, `project_node(node: dict, source_dirs: tuple[Path, ...]) -> dict`.

**`sourceMissing` cannot be an empty-tuple check.** `constructs_for` kept branch-free methods with an empty construct tuple *on purpose* — a method with no control flow has nothing to report, which is not the same as unreadable source, and conflating them once made every straight-line method report `sourceMissing`. So `constructs_for_method` returns `(found, constructs)` and the decision travels as data rather than being re-derived from emptiness.

`lru_cache` replaces the old up-front `constructs_for` table, so no pre-pass over the stream is needed to collect method keys.

- [ ] **Step 1: Write the failing tests**

```python
class TestProjectLines:
    def test_projects_an_invocation_node_and_leaves_edges_alone(self, source_dir):
        lines = [
            node_line(NodeKind.INVOCATION, 2, {"depth": 1, "method": METHOD, "file": "C.java",
                                               "exitKind": "normal", "body": [BRANCH_ITEM]}),
            edge_line(EdgeKind.CALL, 1, 2, 0),
        ]
        out = list(read_records(project_lines(lines, (Path(source_dir),))))
        assert out[0]["decisions"][0]["taken"] == ["then"]
        assert out[0]["sourceMissing"] is False
        assert out[1] == {"e": "call", "from": 1, "to": 2, "slot": 0}

    def test_a_branch_free_method_is_not_source_missing(self, source_dir):
        lines = [node_line(NodeKind.INVOCATION, 1, {"depth": 0, "method": PLAIN_METHOD,
                                                    "file": "C.java", "exitKind": "normal",
                                                    "body": [{"what": "step", "line": 8, "site": 0}]})]
        out = list(read_records(project_lines(lines, (Path(source_dir),))))
        assert (out[0]["sourceMissing"], out[0]["decisions"]) == (False, [])

    def test_an_unreadable_source_is_source_missing(self, tmp_path):
        lines = [node_line(NodeKind.INVOCATION, 1, {"depth": 0, "method": {"cls": "demo.Absent",
                                                    "method": "m", "desc": "()V"}, "file": "",
                                                    "exitKind": "normal", "body": []})]
        out = list(read_records(project_lines(lines, (tmp_path,))))
        assert out[0]["sourceMissing"] is True

    def test_a_payload_node_passes_through_untouched(self, source_dir):
        sql = node_line(NodeKind.SQL, 1, {"line": 30, "method": "q", "text": "select 1"})
        assert list(project_lines([sql], (Path(source_dir),))) == [sql]

    def test_is_lazy(self, source_dir):
        pulled = []

        def lines():
            for node_id in (1, 2):
                pulled.append(node_id)
                yield node_line(NodeKind.INVOCATION, node_id, {"depth": 0, "method": METHOD,
                                                               "file": "C.java",
                                                               "exitKind": "normal", "body": []})

        stream = project_lines(lines(), (Path(source_dir),))
        next(stream)
        assert pulled == [1]
```

- [ ] **Step 2: Run them and watch them fail**

Run: `cd python && uv run pytest tests/test_trace_project.py -k ProjectLines -v`
Expected: FAIL — `ImportError: cannot import name 'project_lines'`

- [ ] **Step 3: Implement**

```python
@lru_cache(maxsize=None)
def constructs_for_method(
    key: tuple[str, str, str], file: str, source_dirs: tuple[Path, ...]
) -> tuple[bool, tuple]:
    """This method's source constructs, and whether its source was readable at all.

    The two are returned together because emptiness does not distinguish them: a branch-free method
    has no constructs and is not missing, and collapsing the two made every straight-line method
    report sourceMissing.
    """
    cls, name, desc = key
    path = source_path(cls, {cls: file}, source_dirs)
    if not path.name:
        return (False, ())
    return (True, constructs_of(path.read_bytes(), cls, name, descriptor_params(desc)))


def project_node(node: dict, source_dirs: tuple[Path, ...]) -> dict:
    found, constructs = constructs_for_method(
        method_key(node.get("method", {})), node.get("file", ""), source_dirs
    )
    return {
        **node,
        "decisions": decisions_for(constructs, node.get("body", [])),
        "sourceMissing": not found,
    }


def project_lines(lines: Iterable[str], source_dirs: tuple[Path, ...]) -> Iterator[str]:
    for record in read_records(lines):
        if is_node(record) and record["n"] == NodeKind.INVOCATION.value:
            yield json.dumps(project_node(record, source_dirs))
        else:
            yield json.dumps(record)
```

`main` counts found and missing as it goes and logs the same summary it logs today, with the population size next to it.

- [ ] **Step 4: Convert the existing project tests and run the file**

Run: `cd python && uv run pytest tests/test_trace_project.py -v`
Expected: PASS. **Do not commit.**

---

### Task 5: `trace-fold` becomes a bottom-up reduce

**Files:**
- Modify: `python/org/mojo/tools/trace_fold.py` — `_call_shape`, `_invocation_shape`, `_pass_signature`, `signature`, `_fold_invocation` take a slot→signature map; delete `fold`, `_fold_item`, `_folded_invocations`, `_summary`'s tree walk
- Modify: `python/tests/test_trace_fold.py`

**Interfaces:**
- Consumes: `trace_stream.read_nodes`, `EdgeKind`, `NodeKind`.
- Produces: `fold_lines(lines: Iterable[str], split_ratio: float = DEFAULT_SPLIT_RATIO) -> Iterator[str]`, `_fold_into(signatures: dict[int, str], lines: Iterable[str], split_ratio: float) -> Iterator[str]`, `signature(node: dict, by_slot: dict[int, str]) -> str`, `fold_node(node: dict, by_slot: dict[int, str], split_ratio: float) -> dict`.

`_fold_into` exists so the pruning of the id→signature dict is observable. That dict *is* the memory bound of the whole stage; a claim about it that no test can watch fail is not a claim.

**The semantic change, approved in the spec:** `_call_shape` signed a parent over its callees' full shape tuples. It now signs over their **signature strings**. Two parents still match iff their callees matched, so the equivalence relation is identical — but every signature *value* changes, so fixtures and `docs/tools/trace-fold.md` are updated, not worked around. Expect to rewrite the expected hex in the fold tests; a test you have to weaken instead is a finding, not a chore.

**Edges move.** `read_nodes` hands a node its edges together, so `fold_lines` writes each node's edges immediately before it. Post-order still holds — a callee's node line and its edge both precede the caller's node line — but edge positions in the file are normalised. The invariant test in Task 9 must pass on fold's output too, not only walk's.

- [ ] **Step 1: Write the failing tests**

```python
METHOD = {"cls": "demo.C", "method": "m", "desc": "(I)V"}
CALLEE = {"cls": "demo.D", "method": "n", "desc": "()V"}
CALL_ITEM = {
    "what": "call",
    "line": 5,
    "site": 1,
    "target": {"cls": "demo/D", "method": "n", "desc": "()V"},
}


def _projected(node_id, method, body, depth=0, file="C.java", exit_kind="normal"):
    return node_line(
        NodeKind.INVOCATION,
        node_id,
        {
            "depth": depth,
            "method": method,
            "file": file,
            "exitKind": exit_kind,
            "body": body,
            "decisions": [],
            "sourceMissing": False,
        },
    )


class TestFoldLines:
    def test_signs_a_caller_over_its_callees_signature(self):
        callee = _projected(1, CALLEE, [], depth=1, file="D.java")
        caller = _projected(2, METHOD, [CALL_ITEM])
        lines = [callee, edge_line(EdgeKind.CALL, 2, 1, 0), caller]
        out = [r for r in read_records(fold_lines(lines)) if is_node(r)]
        assert out[0]["signature"] == signature(json.loads(callee), {})
        assert out[1]["signature"] == signature(json.loads(caller), {0: out[0]["signature"]})

    def test_two_callers_differing_only_in_a_callees_exit_kind_do_not_share_a_signature(self):
        # A threw-callee and a normal-callee must not fold together. This is the property the
        # signature-over-signature composition has to preserve: the values change, the
        # equivalence relation does not.
        lines = [
            _projected(1, CALLEE, [], depth=1, file="D.java"),
            edge_line(EdgeKind.CALL, 2, 1, 0),
            _projected(2, METHOD, [CALL_ITEM]),
            _projected(3, CALLEE, [], depth=1, file="D.java", exit_kind="threw"),
            edge_line(EdgeKind.CALL, 4, 3, 0),
            _projected(4, METHOD, [CALL_ITEM]),
        ]
        signed = {r["id"]: r["signature"] for r in read_records(fold_lines(lines)) if is_node(r)}
        assert signed[1] != signed[3]
        assert signed[2] != signed[4]

    def test_an_uninstrumented_call_signs_over_its_static_target(self):
        node = json.loads(_projected(1, METHOD, [CALL_ITEM]))
        other = {
            **node,
            "body": [{**CALL_ITEM, "target": {"cls": "demo/E", "method": "z", "desc": "()V"}}],
        }
        assert signature(node, {}) != signature(other, {})

    def test_a_callees_signature_is_dropped_once_its_caller_consumed_it(self):
        # The memory bound: the id->signature dict must hold only the open frames' children.
        signatures: dict[int, str] = {}
        lines = [
            _projected(1, CALLEE, [], depth=1, file="D.java"),
            edge_line(EdgeKind.CALL, 2, 1, 0),
            _projected(2, METHOD, [CALL_ITEM]),
        ]
        written = list(_fold_into(signatures, lines, DEFAULT_SPLIT_RATIO))
        assert len(written) == 3
        assert list(signatures) == [2], "the callee's signature outlived its only consumer"

    def test_each_nodes_edges_are_written_immediately_before_it(self):
        lines = [
            _projected(1, CALLEE, [], depth=1, file="D.java"),
            edge_line(EdgeKind.CALL, 3, 1, 0),
            _projected(2, CALLEE, [], depth=1, file="D.java"),
            edge_line(EdgeKind.CALL, 3, 2, 1),
            _projected(3, METHOD, [CALL_ITEM, {**CALL_ITEM, "line": 6, "site": 2}]),
        ]
        out = [
            f"inv{r['id']}" if is_node(r) else f"{r['e']} {r['from']}->{r['to']}"
            for r in read_records(fold_lines(lines))
        ]
        assert out == ["inv1", "inv2", "call 3->1", "call 3->2", "inv3"]

    def test_is_lazy(self):
        pulled = []

        def lines():
            for node_id in (1, 2):
                pulled.append(node_id)
                yield _projected(node_id, METHOD, [])

        stream = fold_lines(lines())
        next(stream)
        assert pulled == [1]
```

- [ ] **Step 2: Run them and watch them fail**

Run: `cd python && uv run pytest tests/test_trace_fold.py -k FoldLines -v`
Expected: FAIL — `ImportError: cannot import name 'fold_lines'`

- [ ] **Step 3: Implement**

```python
def _call_shape(item: dict, slot: int, by_slot: dict[int, str]) -> tuple:
    """A call's contribution to a signature: its callee's signature, or its static target.

    Signing over the callee's signature rather than its shape is what lets the fold stream: a parent
    never holds a descendant's shape. The equivalence relation is unchanged -- two parents match iff
    their callees' signatures matched -- but the values differ from the pre-streaming fold's.
    """
    if slot in by_slot:
        return ("callee", by_slot[slot])
    target = item.get("target", {})
    return (
        "opaque",
        target.get("cls", ""),
        target.get("method", ""),
        target.get("desc", ""),
    )


def _call_shapes(body: list[dict], by_slot: dict[int, str]) -> tuple:
    return tuple(
        _call_shape(item, slot, by_slot)
        for slot, item in enumerate(body)
        if item.get("what", "") == _CALL
    )


def fold_lines(lines: Iterable[str], split_ratio: float = DEFAULT_SPLIT_RATIO) -> Iterator[str]:
    return _fold_into({}, lines, split_ratio)


def _fold_into(
    signatures: dict[int, str], lines: Iterable[str], split_ratio: float
) -> Iterator[str]:
    """The reduce, with its accumulator passed in so a test can watch it be pruned."""
    for node, edges in read_nodes(lines):
        for edge in edges:
            yield json.dumps(edge)
        if node["n"] != NodeKind.INVOCATION.value:
            yield json.dumps(node)
            continue
        by_slot = {
            e["slot"]: signatures.pop(e["to"])
            for e in edges
            if e["e"] == EdgeKind.CALL.value
        }
        folded = fold_node(node, by_slot, split_ratio)
        signatures[node["id"]] = folded["signature"]
        yield json.dumps(folded)
```

`signatures.pop` is the memory bound: a callee's signature has exactly one consumer, its caller, so it is dropped the moment that caller is written. Without the `pop` the dict grows to one entry per invocation in the trace.

`_pass_signature(entry, body, by_slot)` takes the same map and uses `_call_shape` per named item index. `sql` and `hook` body items are not `what == "call"`, so they never reach a signature — the spec's deliberate exclusion needs no extra code, and `docs/tools/trace-fold.md` must say so.

- [ ] **Step 4: Update the fold fixtures' expected signatures and run the file**

Run: `cd python && uv run pytest tests/test_trace_fold.py -v`
Expected: PASS. **Do not commit.**

---

### Task 6: `trace-narrate` renders by seek

**Files:**
- Modify: `python/org/mojo/tools/trace_narrate.py`
- Modify: `python/tests/test_trace_narrate.py`

**Interfaces:**
- Consumes: `trace_stream.EdgeKind`, `NodeKind`.
- Produces: `narrate_file(path: Path) -> str`, `build_index(path: Path) -> Index`, and frozen `Index` with `offsets: dict[int, int]`, `children: dict[int, dict[int, int]]` (caller id → slot → callee id), `roots: tuple[int, ...]`.

New rendered forms, one line each at the body item's position:

```
sql @30 prepareStatement select 1 from dual
hook @12 com/example/Base.process map=Screen001
```

Narration is pre-order and the file is post-order, so it needs random access. Pass one scans bytes and does **not** parse node lines — the id is lifted with a compiled regex, which is why `node_line` writes `n` and `id` first. Pass two seeks.

Stdin is spooled to a temp file: rendering needs seeks, and a pipe has none.

- [ ] **Step 1: Write the failing tests**

```python
METHOD = {"cls": "demo.C", "method": "m", "desc": "(I)V"}
CALLEE = {"cls": "demo.D", "method": "n", "desc": "()V"}
CALL_ITEM = {
    "what": "call",
    "line": 5,
    "site": 1,
    "target": {"cls": "demo/D", "method": "n", "desc": "()V"},
}


def _folded(node_id, method, body, sig, depth=0, file="C.java"):
    return node_line(
        NodeKind.INVOCATION,
        node_id,
        {
            "depth": depth,
            "method": method,
            "file": file,
            "exitKind": "normal",
            "body": body,
            "decisions": [],
            "sourceMissing": False,
            "signature": sig,
        },
    )


CALLEE_NODE = _folded(1, CALLEE, [], "bbbb000000000000", depth=1, file="D.java")
CALLER_NODE = _folded(2, METHOD, [CALL_ITEM], "aaaa000000000000")
CALL_EDGE = edge_line(EdgeKind.CALL, 2, 1, 0)


def _write(tmp_path, *lines):
    folded = tmp_path / "folded.jsonl"
    folded.write_text("\n".join(lines) + "\n")
    return folded


class TestNarrateFile:
    def test_renders_a_callee_under_its_caller(self, tmp_path):
        out = narrate_file(_write(tmp_path, CALLEE_NODE, CALL_EDGE, CALLER_NODE)).splitlines()
        assert out[0].startswith("demo.C.m")
        assert out[1].strip().startswith("call")
        assert out[2].startswith("  ")
        assert "demo.D.n" in out[2]

    def test_roots_are_nodes_no_call_edge_points_at(self, tmp_path):
        index = build_index(_write(tmp_path, CALLEE_NODE, CALL_EDGE, CALLER_NODE))
        assert index.roots == (2,)
        assert index.children == {2: {0: 1}}
        assert sorted(index.offsets) == [1, 2]

    def test_a_sql_node_is_rendered_at_its_body_position(self, tmp_path):
        caller = _folded(
            1,
            METHOD,
            [{"what": "step", "line": 4, "site": 0}, {"what": "sql", "line": 30}],
            "aaaa000000000000",
        )
        sql = node_line(
            NodeKind.SQL,
            2,
            {"line": 30, "method": "prepareStatement", "text": "select 1 from dual"},
        )
        rendered = narrate_file(
            _write(tmp_path, sql, edge_line(EdgeKind.EMITS, 1, 2, 1), caller)
        )
        assert "sql @30 prepareStatement select 1 from dual" in rendered

    def test_a_hook_node_renders_its_payload(self, tmp_path):
        caller = _folded(1, METHOD, [{"what": "hook", "line": 12}], "aaaa000000000000")
        hook = node_line(
            NodeKind.HOOK,
            2,
            {"line": 12, "target": "com/example/Base.process", "payload": {"map": "Screen001"}},
        )
        rendered = narrate_file(
            _write(tmp_path, hook, edge_line(EdgeKind.HOOKS, 1, 2, 0), caller)
        )
        assert "hook @12 com/example/Base.process map=Screen001" in rendered

    def test_the_index_does_not_parse_node_bodies(self, tmp_path):
        # A node line whose body is deliberately unparseable still indexes, which proves pass one
        # reads bytes rather than JSON -- the property that keeps indexing cheap on a 2.7GB file.
        folded = tmp_path / "folded.jsonl"
        folded.write_text('{"n": "inv", "id": 7, "body": [not json at all}\n')
        assert list(build_index(folded).offsets) == [7]
```

- [ ] **Step 2: Run them and watch them fail**

Run: `cd python && uv run pytest tests/test_trace_narrate.py -k NarrateFile -v`
Expected: FAIL — `ImportError: cannot import name 'narrate_file'`

- [ ] **Step 3: Implement the index and rewire rendering**

```python
_NODE_ID = re.compile(rb'^\{"n": "[a-z]+", "id": (\d+)')


@dataclass(frozen=True)
class Index:
    offsets: dict[int, int]
    children: dict[int, dict[int, int]]
    roots: tuple[int, ...]


def build_index(path: Path) -> Index:
    """Byte offsets of node lines, and the call edges between them, in one pass without parsing.

    Node lines are matched by regex, not json.loads: on a multi-gigabyte folded stream, parsing
    every body twice is the cost this whole design exists to avoid.
    """
    offsets: dict[int, int] = {}
    children: dict[int, dict[int, int]] = {}
    linked: set[int] = set()
    with path.open("rb") as handle:
        offset = handle.tell()
        for raw in handle:
            match = _NODE_ID.match(raw)
            if match:
                offsets[int(match.group(1))] = offset
            elif raw.startswith(b'{"e": "call"'):
                edge = json.loads(raw)
                children.setdefault(edge["from"], {})[edge["slot"]] = edge["to"]
                linked.add(edge["to"])
            offset = handle.tell()
    return Index(offsets, children, tuple(i for i in offsets if i not in linked))
```

`_callee_lines` takes the index and the open handle, seeks to `offsets[child_id]`, parses that one line, and recurses. Existing rendering functions keep their signatures apart from threading the index and handle. `_collapse` is unchanged — it compares rendered text, which is a formatting concern.

- [ ] **Step 4: Convert the existing narrate tests and run the file**

Run: `cd python && uv run pytest tests/test_trace_narrate.py -v`
Expected: PASS. **Do not commit.**

---

### Task 7: cross-stage piping

**Files:**
- Modify: `python/tests/test_pipeline_io.py`

**Interfaces:**
- Consumes: all four stages' `main`.
- Produces: nothing.

- [ ] **Step 1: Rewrite the fixture as lines and keep every assertion**

```python
WALK_LINES = "\n".join([
    node_line(NodeKind.INVOCATION, 1, {"depth": 0,
                                       "method": {"cls": "demo.C", "method": "m", "desc": "(I)V"},
                                       "file": "C.java", "exitKind": "normal",
                                       "body": [{"what": "branch", "line": 4, "site": 0,
                                                 "taken": False, "targetLine": 6}]}),
]) + "\n"
```

The four existing tests keep their shape: feed stdin, run the stage, assert. `test_project_reads_stdin_and_writes_stdout` now asserts on the projected line's `decisions[0]["taken"] == ["then"]`; the narrate test still asserts `"if (x > 0) @4 → then"` appears, because narration is unchanged in substance.

- [ ] **Step 2: Run the whole Python suite green**

Run: `cd python && uv run pytest -q`
Expected: PASS. Everything except the E2E gate is now consistent. **Do not commit.**

---

### Task 8: documentation

**Files:**
- Modify: `docs/tools/trace-walk.md`, `docs/tools/trace-project.md`, `docs/tools/trace-fold.md`, `docs/tools/trace-narrate.md`

- [ ] **Step 1: Rewrite the four Output Schema sections**

`trace-walk.md`: the node/edge lines, the post-order guarantee and why walk gets it free, `file` replacing the `sources` map, `sql`/`hook` nodes, and — keep this, it is still true and still a trap — the existing section on `target.cls` being the static owner while a callee's `method.cls` is the runtime class.

`trace-project.md`: unchanged semantics, new record shape; `sourceMissing` still distinguishes unreadable source from a branch-free method.

`trace-fold.md`: signatures now compose over callee signatures, so **every hex value in the worked example changes** — regenerate them by running the demo fixture rather than inventing them. Add that `sql` and `hook` are excluded from signatures, and why.

`trace-narrate.md`: input is the folded stream; `--input` is preferred because rendering seeks, and stdin is spooled to a temp file.

- [ ] **Step 2: Check the invocation lines in every doc still run**

Run each `uv run --project python trace-*` command quoted in the four docs against the demo fixture. A doc command that no longer runs is a broken doc.

---

### Task 9: end-to-end gate, and the real trace

**Files:**
- Create: `test-fixtures/src/com/example/app/TraceDemo.java`
- Create: `test-fixtures/src/com/example/app/TraceMapHook.java`
- Create: `test-fixtures/tests/test_trace_pipeline.sh`

The pipeline has **no** end-to-end coverage today — `run-e2e.sh` exercises none of the four tools — so unit tests over hand-written fixtures are all that stands behind the change. A fixture agrees with whatever shape was written into it; this task is what makes the format meet a real agent.

- [ ] **Step 1: Write the fixture that produces every node kind**

```java
package com.example.app;

/** Runnable fixture for the trace pipeline: a uniform loop with one anomalous pass. */
public class TraceDemo {
  int total = 0;

  void step(int n) { total = total + n; }

  void hiccup(int n) { total = total - n; }

  String prepareStatement(String sql) { return sql; }

  void run(int limit) {
    for (int i = 0; i < limit; i++) {
      if (i == 37) { hiccup(i); } else { step(i); }
    }
    prepareStatement("select 1 from dual");
  }

  public static void main(String[] args) { new TraceDemo().run(100); }
}
```

```java
package com.example.app;

import java.util.Map;
import tools.bytecode.agent.CallHookBinding;

/** Emits a hook event per step call, so the pipeline has hook nodes to carry. */
public class TraceMapHook implements CallHookBinding {
  @Override
  public boolean interestedIn(String owner, String name, String descriptor) {
    return name.equals("hiccup");
  }

  @Override
  public Map<String, String> onCall(String owner, String name, String descriptor, Object[] args) {
    return Map.of("map", "Screen" + args[0]);
  }
}
```

- [ ] **Step 2: Write the E2E test script**

`TraceMapHook` needs the agent jar on the compile classpath, so it is compiled inside this script rather than by `lib-test.sh`'s `setup`, which compiles the fixture tree without it.

```bash
#!/usr/bin/env bash
# Test: the trace pipeline end to end -- agent NDJSON through walk, project, fold, narrate.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"

echo "trace_pipeline"

AGENT="$REPO_ROOT/logging-agent/target/logging-agent-1.0.jar"
SRC="$FIXTURE/src/com/example/app"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

javac --release 21 -g -cp "$AGENT" -d "$WORK/classes" \
    "$SRC/TraceDemo.java" "$SRC/TraceMapHook.java"

cat > "$WORK/patterns.json" <<'JSON'
{
  "class_patterns": ["com\\.example\\.app\\.TraceDemo"],
  "opaque_call_patterns": ["java\\..*"],
  "method_patterns": ["prepareStatement"]
}
JSON

java -javaagent:"$AGENT"=class_patterns="$WORK/patterns.json" \
     -Xbootclasspath/a:"$AGENT" \
     -Dlogging.agent.json=true -Dlogging.agent.trace=true \
     -Dlogging.agent.branch=true \
     -Dlogging.agent.hook=com.example.app.TraceMapHook \
     -cp "$WORK/classes" com.example.app.TraceDemo 2> "$WORK/trace.ndjson"

$UV trace-walk    --input "$WORK/trace.ndjson" --output "$WORK/walk.jsonl"
$UV trace-project --input "$WORK/walk.jsonl" --source-dir "$FIXTURE/src" --output "$WORK/proj.jsonl"
$UV trace-fold    --input "$WORK/proj.jsonl" --output "$WORK/fold.jsonl"
$UV trace-narrate --input "$WORK/fold.jsonl" --output "$WORK/narrated.txt"

# Post-order: every call edge's target line precedes its source's line. Checked on the folded
# stream as well as the walk, because trace-fold rewrites edge positions.
for stage in walk fold; do
    violations=$(jq -rc 'if has("e") then "e \(.from) \(.to)" else "n \(.id)" end' \
        "$WORK/$stage.jsonl" | awk '
        $1=="n"{seen[$2]=1}
        $1=="e"{if(!($3 in seen)) bad++}
        END{print bad+0}')
    total=$(grep -c '"e": "call"' "$WORK/$stage.jsonl" || true)
    assert_file_contains <(echo "$violations / $total") "0 / " \
        "$stage: every call edge's target precedes its source ($total edges checked)"
done

assert_json_field <(jq -sc '[.[] | select(.n=="inv") | select(.method.method=="run")] | .[0]' "$WORK/fold.jsonl") \
    '.decisions[0].iterations' "100" "the loop ran 100 iterations"
assert_json_field <(jq -sc '[.[] | select(.n=="inv") | select(.method.method=="run")] | .[0]' "$WORK/fold.jsonl") \
    '.decisions[0].distinctPasses' "3" "the loop folds to three distinct runs"
assert_json_field <(jq -sc '[.[] | select(.n=="inv") | select(.method.method=="run")] | .[0]' "$WORK/fold.jsonl") \
    '[.decisions[0].runs[] | "\(.first)-\(.last)"] | join(",")' "1-37,38-38,39-100" \
    "the anomaly is the 38th pass, not the 37th"

assert_json_field <(jq -sc '[.[] | select(.n=="sql")] | .[0]' "$WORK/fold.jsonl") \
    '.text' "select 1 from dual" "the sql node carries its statement"
assert_json_field <(jq -sc '[.[] | select(.n=="hook")] | .[0]' "$WORK/fold.jsonl") \
    '.payload.map' "Screen37" "the hook node carries its payload"

assert_file_contains "$WORK/narrated.txt" "loop:for" "narration shows the loop"

report
```

- [ ] **Step 3: Run it and watch it pass**

Run: `bash test-fixtures/tests/test_trace_pipeline.sh`
Expected: all assertions pass.

If `sql` never appears, check `docs/tools/logging-agent.md:38`: `method_patterns` probes are woven at *call sites*, and the owner may also have to satisfy `opaque_call_patterns`. Move `prepareStatement` onto a class outside `class_patterns` and widen `opaque_call_patterns` to match it. Do not delete the assertion — a silently absent node kind is the failure this test is for.

- [ ] **Step 4: Prove the post-order gate can fail**

A gate never observed failing is an unvalidated gate, and this one reports a count of zero.

```bash
# Reverse the file so callers precede callees, and confirm the check reports non-zero.
tac "$WORK/walk.jsonl" > "$WORK/reversed.jsonl"   # gtac on macOS, or: tail -r
```
Run the same `jq | awk` pipeline against `reversed.jsonl` and confirm it prints a non-zero count against the same total. Record the observed number in the commit message.

- [ ] **Step 5: Run the full suite**

Run: `bash run-all-tests.sh`
Expected: PASS — Java tests, Python tests, and E2E including the new case.

- [ ] **Step 6: Run the real trace end to end**

Every tool must meet real upstream output, not only fixtures. Use the 275MB trace in the scratchpad — **its outputs stay there, never in the repo tree.**

```bash
cd /private/tmp/tdm-traces
S=~/code/legacy-app-scan
/usr/bin/time -l uv run --project ~/code/java-bytecode-tools/python trace-walk \
    --input tdm-01-hook.jsonl --output walk.jsonl
/usr/bin/time -l uv run --project ~/code/java-bytecode-tools/python trace-project \
    --input walk.jsonl --output proj.jsonl \
    $(for d in base commons module-instantiation-tests webapp webservice app \
               tools dcl framework7; do echo --source-dir $S/$d/src/main/java; done) \
    --source-dir $S/module-instantiation-tests/src/test/java
/usr/bin/time -l uv run --project ~/code/java-bytecode-tools/python trace-fold \
    --input proj.jsonl --output fold.jsonl
/usr/bin/time -l uv run --project ~/code/java-bytecode-tools/python trace-narrate \
    --input fold.jsonl --output narrated.txt
```

Record each stage's `maximum resident set size`. The claim under test is that no stage exceeds a few hundred MB; the spec's measured peak is 250,124 body items. If any stage exceeds ~2GB, something is still buffering — find it before committing rather than relaxing the claim.

- [ ] **Step 7: Commit (Commit 2 of 2)**

Read the staged list before committing; formatters and `git add -A` sweep in files you never intended to touch. `build.sh` has a pre-existing local modification that is **not** part of this work.

```bash
cd /home/dev/code/java-bytecode-tools
git add python/org/mojo/tools/trace_walk.py python/org/mojo/tools/trace_project.py \
        python/org/mojo/tools/trace_fold.py python/org/mojo/tools/trace_narrate.py \
        python/tests/test_trace_walk.py python/tests/test_trace_project.py \
        python/tests/test_trace_fold.py python/tests/test_trace_narrate.py \
        python/tests/test_pipeline_io.py \
        docs/tools/trace-walk.md docs/tools/trace-project.md \
        docs/tools/trace-fold.md docs/tools/trace-narrate.md \
        test-fixtures/src/com/example/app/TraceDemo.java \
        test-fixtures/src/com/example/app/TraceMapHook.java \
        test-fixtures/tests/test_trace_pipeline.sh
git diff --cached --name-only
git commit -m "feat(trace)!: stream the pipeline as post-order node/edge lines

Every stage loaded a whole nested JSON document and dumped a whole copy of
it. On a 2.17M-event trace from an unrelated production codebase that meant
a 2.67GB intermediate document and a trace-project that died in swap.

One node or edge per line, post-order: a callee's node line and the call
edge naming it both precede the caller's. trace-walk emits at each exit, so
it gets the ordering free. trace-project becomes a map, trace-fold a reduce
over an id->signature dict it prunes as each caller consumes its callees,
trace-narrate an offset index plus seeks.

Two behaviour changes, both deliberate. Signatures compose over a callee's
signature rather than its full shape, which keeps the equivalence relation
and changes every value. sql and hook events, previously dropped because
EventKind had no member for them, become nodes; they stay out of signatures,
since a signature is a control-flow identity.

Adds the pipeline's first end-to-end gate -- run-e2e.sh covered none of the
four tools -- and validates its post-order check by reversing the stream."
```

- [ ] **Step 8: Push**

```bash
git push
```

## Self-review notes

- **Spec coverage.** Format → Task 1. Post-order guarantee → Tasks 1, 2, 9. Per-record `file` → Task 2. `sql`/`hook` nodes → Task 3. Streaming project with lazily-cached constructs → Task 4. Signature-over-signature and the pruned dict → Task 5. Offset index → Task 6. Losslessness via `rehydrate` → Task 1, used in Task 2. Streaming gates → the `is_lazy` tests in Tasks 2, 4, 5. E2E and the real trace → Task 9. Blast radius → the file table above; `test_trace_decide` and `test_trace_ast` are deliberately untouched.
- **Placeholder scan:** the fold and narrate test blocks were first written with elided bodies; they are now written out in full, since a task may be implemented by someone who never reads its neighbours.
- **Naming consistency:** `walk_lines`, `project_lines`, `fold_lines` are generators of `str`; `narrate_file` takes a `Path` because it seeks. `by_slot` means slot→signature in `trace_fold`; `children` means caller→slot→callee id in `trace_narrate`.
