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
        e["slot"]: e["to"]
        for e in edges.get(node["id"], [])
        if e["e"] == EdgeKind.CALL.value
    }
    return {
        "method": node["method"],
        "tid": node["tid"],
        **({"thread": node["thread"]} if "thread" in node else {}),
        "exitKind": node["exitKind"],
        "exception": node["exception"],
        "body": [
            _item(item, index, by_slot, nodes, edges)
            for index, item in enumerate(node["body"])
        ],
    }


def _item(item: dict, index: int, by_slot: dict, nodes: dict, edges: dict) -> dict:
    if item.get("what", "") != _CALL:
        return item
    callees = [_nest(nodes[by_slot[index]], nodes, edges)] if index in by_slot else []
    return {**item, "callees": callees}
