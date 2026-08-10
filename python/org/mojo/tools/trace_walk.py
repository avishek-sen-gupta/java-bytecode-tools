"""Turn the logging-agent's NDJSON trace into an invocation tree.

The agent emits a flat, ordered event stream. This reconstructs the call structure that produced
it: one node per invocation, carrying its ordered body of line steps, call sites and branch
outcomes, with callee invocations attached at the call site that produced them.

Reading is deliberately tolerant of the stderr stream's framing -- the agent's own banner lines and
the "[J] " prefix it uses when events share stderr with the traced application.
"""

import argparse
import json
import logging
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum
from pathlib import Path

_log = logging.getLogger(__name__)

# Distinguishes "no argv given, read the command line" from "argv given and empty".
# `argv or None` conflates them, so main([]) parsed the host process's arguments.
NO_ARGS: list[str] = []

_JSON_PREFIX = "[J] "


class EventKind(Enum):
    CLASS = "class"
    ENTER = "enter"
    EXIT = "exit"
    THROW = "throw"
    TRACE = "trace"
    CALL = "call"
    BRANCH = "branch"
    OTHER = ""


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
        taken=raw.get("taken", False),
        target_line=raw.get("targetLine", 0),
        key=raw.get("key", 0),
        arm=raw.get("arm", NO_ARM),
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


@dataclass(frozen=True)
class Invocation:
    method: MethodId
    body: tuple[Step | CallSite | Branch, ...] = ()
    exit_kind: ExitKind = ExitKind.UNTERMINATED


@dataclass
class _Frame:
    """One open invocation. Mutable by design: the imperative shell of the walk."""

    method: MethodId
    body: list


def _close(frame: _Frame, exit_kind: ExitKind) -> Invocation:
    return Invocation(frame.method, tuple(frame.body), exit_kind)


def _attach(stack: list[_Frame], done: Invocation, roots: list[Invocation]) -> None:
    """Hang a finished invocation on its caller's most recent call site, or on the roots."""
    if not stack:
        roots.append(done)
        return
    caller = stack[-1]
    if (
        caller.body
        and isinstance(caller.body[-1], CallSite)
        and not caller.body[-1].callees
    ):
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
            stack.append(_Frame(event.method, []))
        elif event.kind is EventKind.TRACE and stack:
            stack[-1].body.append(Step(event.line, event.site))
        elif event.kind is EventKind.CALL and stack:
            stack[-1].body.append(CallSite(event.line, event.site, event.target, ()))
        elif event.kind is EventKind.BRANCH and stack:
            stack[-1].body.append(
                Branch(
                    event.line,
                    event.site,
                    event.taken,
                    event.target_line,
                    event.key,
                    event.arm,
                )
            )
        elif event.kind in (EventKind.EXIT, EventKind.THROW) and stack:
            kind = ExitKind.THREW if event.kind is EventKind.THROW else ExitKind.NORMAL
            _attach(stack[:-1], _close(stack.pop(), kind), roots)

    while stack:
        _attach(stack[:-1], _close(stack.pop(), ExitKind.UNTERMINATED), roots)

    return tuple(roots)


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


def main(argv: list[str] = NO_ARGS) -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")
    parser = argparse.ArgumentParser(
        description="Turn a logging-agent NDJSON trace into an invocation tree."
    )
    parser.add_argument(
        "--input", default="", help="Trace NDJSON (reads stdin if omitted)"
    )
    parser.add_argument(
        "--output", default="", help="Write JSON here (stdout if omitted)"
    )
    args = parser.parse_args(sys.argv[1:] if argv is NO_ARGS else argv)

    lines = (
        Path(args.input).read_text().splitlines()
        if args.input
        else sys.stdin.read().splitlines()
    )
    events = read_events(lines)
    payload = json.dumps(
        walk_to_json(build_walk(events), source_files(events)), indent=2
    )

    if args.output:
        Path(args.output).write_text(payload)
        _log.info("wrote %s", args.output)
    else:
        print(payload)
