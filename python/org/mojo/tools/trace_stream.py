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
