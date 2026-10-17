"""Turn the logging-agent's NDJSON trace into invocation node and edge lines.

The agent emits a flat, ordered event stream. This reconstructs the call structure that produced
it: one node per invocation, carrying its ordered body of line steps, call sites, branch outcomes
and throws, plus a `call` edge from each caller to each callee naming the body slot it hangs from.
A throw marks where an exception was raised and does not end the invocation; its `exit` does, and
records whether the invocation returned or was left by an exception, and which one.

Events are grouped into one call stack per `tid`, so interleaved threads build separate trees.

Reading is deliberately tolerant of the stderr stream's framing -- the agent's own banner lines and
the "[J] " prefix it uses when events share stderr with the traced application.
"""

import argparse
import json
import logging
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from org.mojo.tools.trace_stream import EdgeKind, Ids, NodeKind, edge_line, node_line

_log = logging.getLogger(__name__)

# Distinguishes "no argv given, read the command line" from "argv given and empty".
# `argv or None` conflates them, so main([]) parsed the host process's arguments.
NO_ARGS: list[str] = []

_JSON_PREFIX = "[J] "


class EventKind(Enum):
    THREAD = "thread"
    CLASS = "class"
    ENTER = "enter"
    EXIT = "exit"
    THROW = "throw"
    TRACE = "trace"
    CALL = "call"
    BRANCH = "branch"
    SQL = "sql"
    HOOK = "hook"
    OTHER = ""


class Outcome(Enum):
    RETURN = "return"
    THROW = "throw"
    NONE = ""


_BY_VALUE = {k.value: k for k in EventKind if k is not EventKind.OTHER}


@dataclass(frozen=True)
class MethodId:
    cls: str
    method: str
    desc: str


NO_METHOD = MethodId("", "", "")
NO_ARM = -2  # a switch uses -1 for its default; a conditional has no arm at all


@dataclass(frozen=True)
class Event:
    kind: EventKind
    method: MethodId
    line: int
    site: int
    depth: int
    target: MethodId
    file: str
    key: int = 0
    arm: int = NO_ARM
    taken: bool = False
    target_line: int = 0
    sql: str = ""
    payload: dict = field(default_factory=dict)
    target_name: str = ""
    outcome: Outcome = Outcome.NONE
    exception: str = ""
    tid: int = 0
    name: str = ""


def _method_of(raw: dict) -> MethodId:
    return MethodId(raw.get("cls", ""), raw.get("m", ""), raw.get("desc", ""))


def _target_of(raw: dict) -> MethodId:
    if "targetOwner" not in raw:
        return NO_METHOD
    return MethodId(
        raw.get("targetOwner", ""), raw.get("targetName", ""), raw.get("targetDesc", "")
    )


def _outcome_of(raw: dict) -> Outcome:
    if raw.get("t", "") != EventKind.EXIT.value:
        return Outcome.NONE
    return Outcome(raw["outcome"])


def _tid_of(raw: dict) -> int:
    if raw.get("t", "") not in _BY_VALUE:
        return 0
    return raw["tid"]


def _event_of(raw: dict) -> Event:
    return Event(
        kind=_BY_VALUE.get(raw.get("t", ""), EventKind.OTHER),
        method=_method_of(raw),
        line=raw.get("l", 0),
        site=raw.get("site", 0),
        depth=raw.get("depth", 0),
        target=_target_of(raw),
        file=raw.get("file", ""),
        taken=raw.get("taken", False),
        target_line=raw.get("targetLine", 0),
        key=raw.get("key", 0),
        arm=raw.get("arm", NO_ARM),
        sql=raw.get("sql", ""),
        payload=raw.get("h", {}),
        target_name=raw.get("target", ""),
        outcome=_outcome_of(raw),
        exception=raw.get("exc", ""),
        tid=_tid_of(raw),
        name=raw.get("name", ""),
    )


def _payload(line: str) -> str:
    stripped = line.strip()
    if stripped.startswith(_JSON_PREFIX):
        return stripped[len(_JSON_PREFIX) :].strip()
    return stripped


def read_events(lines: Iterable[str]) -> Iterator[Event]:
    """Parse NDJSON trace lines lazily, skipping banner text and blank lines."""
    payloads = (_payload(line) for line in lines)
    objects = (p for p in payloads if p.startswith("{"))
    return (_event_of(json.loads(p)) for p in objects)


class ExitKind(Enum):
    NORMAL = "normal"
    THREW = "threw"
    UNTERMINATED = "unterminated"


_EXIT_KIND = {Outcome.RETURN: ExitKind.NORMAL, Outcome.THROW: ExitKind.THREW}


@dataclass(frozen=True)
class Step:
    line: int
    site: int


@dataclass(frozen=True)
class CallSite:
    line: int
    site: int
    target: MethodId


@dataclass(frozen=True)
class Branch:
    """A conditional jump or a switch dispatch.

    A switch reports `key` (the value dispatched on, which names the source case) and `arm`; a
    plain conditional reports NO_ARM, which is distinct from the -1 a switch uses for its default.
    """

    line: int
    site: int
    taken: bool
    target_line: int
    key: int = 0
    arm: int = NO_ARM


NO_SLOT = -1


@dataclass
class _Frame:
    """One open invocation. Mutable by design: the imperative shell of the walk.

    `open_call` is the index of a call item eligible to link to the next callee. A call is eligible
    only if it is still the last body item. It replaces what an empty `callees` tuple used to
    signal; without it every callee links to a fresh synthetic call site and the walk reports twice
    as many calls as the program made.
    """

    id: int
    tid: int
    method: MethodId
    body: list
    open_call: int = NO_SLOT


def _branch_of(event: Event) -> Branch:
    return Branch(
        event.line,
        event.site,
        event.taken,
        event.target_line,
        event.key,
        event.arm,
    )


def _method_json(m: MethodId) -> dict:
    return {"cls": m.cls, "method": m.method, "desc": m.desc}


def _item_json(item) -> dict:
    if isinstance(item, Step):
        return {"what": "step", "line": item.line, "site": item.site}
    if isinstance(item, Branch):
        return {
            "what": "branch",
            "line": item.line,
            "site": item.site,
            "taken": item.taken,
            "targetLine": item.target_line,
            **({} if item.arm == NO_ARM else {"key": item.key, "arm": item.arm}),
        }
    return {
        "what": "call",
        "line": item.line,
        "site": item.site,
        "target": _method_json(item.target),
    }


def walk_lines(events: Iterable[Event]) -> Iterator[str]:
    """The invocation graph as node and edge lines, post-order.

    Frames left open at end of stream are emitted as UNTERMINATED rather than dropped: a hard kill
    loses the trace's buffered tail, and discarding those frames would hide the very execution being
    investigated.
    """
    ids = Ids()
    stacks: dict[int, list[_Frame]] = {}
    names: dict[int, str] = {}
    files: dict[str, str] = {}

    for event in events:
        stack = stacks.setdefault(event.tid, [])
        if event.kind is EventKind.THREAD:
            names[event.tid] = event.name
        elif event.kind is EventKind.CLASS and event.file:
            files[event.method.cls] = event.file
        elif event.kind is EventKind.ENTER:
            stack.append(_Frame(ids.next(), event.tid, event.method, []))
        elif event.kind is EventKind.TRACE and stack:
            stack[-1].body.append(_item_json(Step(event.line, event.site)))
        elif event.kind is EventKind.CALL and stack:
            _open_call(stack[-1], event)
        elif event.kind is EventKind.BRANCH and stack:
            stack[-1].body.append(_item_json(_branch_of(event)))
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
                {
                    "line": event.line,
                    "target": event.target_name,
                    "payload": event.payload,
                },
                {"what": "hook", "line": event.line},
            )
        elif event.kind is EventKind.THROW and stack:
            stack[-1].body.append({"what": "throw", "line": event.line})
        elif event.kind is EventKind.EXIT and stack:
            yield from _emit(
                stack, _EXIT_KIND[event.outcome], event.exception, files, names
            )

    for stack in stacks.values():
        while stack:
            yield from _emit(stack, ExitKind.UNTERMINATED, "", files, names)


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


def _open_call(frame: _Frame, event: Event) -> None:
    frame.body.append(_item_json(CallSite(event.line, event.site, event.target)))
    frame.open_call = len(frame.body) - 1


def _emit(
    stack: list[_Frame],
    exit_kind: ExitKind,
    exception: str,
    files: dict[str, str],
    names: dict[int, str],
) -> Iterator[str]:
    frame = stack.pop()
    thread = (
        {}
        if stack
        else {"thread": {"tid": frame.tid, "name": names.get(frame.tid, "")}}
    )
    yield node_line(
        NodeKind.INVOCATION,
        frame.id,
        {
            "depth": len(stack),
            "tid": frame.tid,
            **thread,
            "method": _method_json(frame.method),
            "file": files.get(frame.method.cls, ""),
            "exitKind": exit_kind.value,
            "exception": exception,
            "body": frame.body,
        },
    )
    if not stack:
        return
    yield edge_line(EdgeKind.CALL, stack[-1].id, frame.id, _link_slot(stack[-1]))


def _link_slot(caller: _Frame) -> int:
    """The body index the callee hangs from, appending a synthetic call site when none is open.

    The pending call must still be the *last* body item. A callee belongs to the call event
    immediately before it; anything appended since -- a step, a branch -- means that call had no
    instrumented callee, and this entry (a lambda body, a mode 1/7 probe) belongs at its own
    position instead. Drop the adjacency check and such an entry is attributed to whatever opaque
    call last happened on the frame, at that call's line.
    """
    if caller.open_call != NO_SLOT and caller.open_call == len(caller.body) - 1:
        slot = caller.open_call
        caller.open_call = NO_SLOT
        return slot
    caller.body.append(_item_json(CallSite(0, 0, NO_METHOD)))
    return len(caller.body) - 1


def main(argv: list[str] = NO_ARGS) -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")
    parser = argparse.ArgumentParser(
        description="Turn a logging-agent NDJSON trace into invocation node and edge lines."
    )
    parser.add_argument(
        "--input", default="", help="Trace NDJSON (reads stdin if omitted)"
    )
    parser.add_argument(
        "--output", default="", help="Write records here (stdout if omitted)"
    )
    args = parser.parse_args(sys.argv[1:] if argv is NO_ARGS else argv)

    lines = Path(args.input).open() if args.input else sys.stdin
    out = Path(args.output).open("w") if args.output else sys.stdout
    written = 0
    for line in walk_lines(read_events(lines)):
        out.write(line + "\n")
        written += 1
    out.flush()
    _log.info("wrote %d records", written)
