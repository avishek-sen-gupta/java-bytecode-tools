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
