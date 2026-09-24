"""Typed access to a src-xcfg graph: one MethodGraph per method with source."""

from dataclasses import dataclass, field
from enum import Enum
from typing import NotRequired, TypedDict


class NodeKind(Enum):
    ENTRY = "entry"
    EXIT = "exit"
    STMT = "stmt"
    COND = "cond"
    RETURN = "return"
    THROW = "throw"
    BREAK = "break"
    CONTINUE = "continue"
    YIELD = "yield"
    CATCH = "catch"
    FINALLY = "finally"
    OPAQUE = "opaque"


class EdgeCategory(Enum):
    SEQUENTIAL = "sequential"
    TRUE = "true"
    FALSE = "false"
    NEXT = "next"
    CASE = "case"
    DEFAULT = "default"
    EXCEPTION = "exception"
    THROW = "throw"
    CALL = "call"
    RETURN = "return"


class CallKind(Enum):
    INVOKE = "invoke"
    NEW = "new"
    IMPLICIT = "implicit"
    REFERENCE = "reference"
    UNRESOLVED = "unresolved"


class XcfgCall(TypedDict):
    kind: str
    static: str
    targets: list[str]
    deferredArg: bool


class XcfgNode(TypedDict):
    id: str
    kind: str
    method: str
    sourcePath: NotRequired[str]
    fileName: NotRequired[str]
    startLine: NotRequired[int]
    endLine: NotRequired[int]
    text: NotRequired[str]
    source: NotRequired[str]
    calls: NotRequired[list[XcfgCall]]
    raises: NotRequired[list[str]]


XcfgEdge = TypedDict(
    "XcfgEdge", {"from": str, "to": str, "kind": str, "category": str, "detail": str}
)


class XcfgGraph(TypedDict):
    root: str
    nodes: list[XcfgNode]
    edges: list[XcfgEdge]


EXECUTED_CALLS = frozenset({CallKind.INVOKE, CallKind.NEW, CallKind.IMPLICIT})
FLOW_KIND = "flow"


@dataclass(frozen=True)
class FlowEdge:
    target: str
    category: EdgeCategory
    detail: str


@dataclass(frozen=True)
class MethodGraph:
    """One method's nodes, in source order, with its flow edges split in two.

    ``normal`` holds every flow edge except exception edges (throw edges stay: they end the
    method like a return). ``exceptional`` holds the exception edges.
    """

    signature: str
    nodes: dict[str, XcfgNode]
    normal: dict[str, list[FlowEdge]] = field(default_factory=dict)
    exceptional: dict[str, list[FlowEdge]] = field(default_factory=dict)

    @property
    def entry(self) -> str:
        return next(
            i for i, n in self.nodes.items() if n["kind"] == NodeKind.ENTRY.value
        )

    @property
    def exit(self) -> str:
        return next(
            i for i, n in self.nodes.items() if n["kind"] == NodeKind.EXIT.value
        )

    def kind(self, node_id: str) -> NodeKind:
        return NodeKind(self.nodes[node_id]["kind"])


def call_targets(node: XcfgNode) -> list[str]:
    """Targets of the calls this node executes, in evaluation order (method references excluded)."""
    return [
        t
        for c in node.get("calls", [])
        if CallKind(c["kind"]) in EXECUTED_CALLS
        for t in c["targets"]
    ]


def _flow_edges(graph: XcfgGraph) -> list[XcfgEdge]:
    return [e for e in graph["edges"] if e["kind"] == FLOW_KIND]


def _split(
    edges: list[XcfgEdge], node_ids: list[str], exceptional: bool
) -> dict[str, list[FlowEdge]]:
    wanted = [
        e
        for e in edges
        if (EdgeCategory(e["category"]) == EdgeCategory.EXCEPTION) == exceptional
    ]
    return {
        n: [
            FlowEdge(e["to"], EdgeCategory(e["category"]), e["detail"])
            for e in wanted
            if e["from"] == n
        ]
        for n in node_ids
    }


def method_graphs(graph: XcfgGraph) -> dict[str, MethodGraph]:
    """Every method with source, in the graph's discovery order (the root first)."""
    source_nodes = [n for n in graph["nodes"] if NodeKind(n["kind"]) != NodeKind.OPAQUE]
    signatures = list(dict.fromkeys(n["method"] for n in source_nodes))
    flow = _flow_edges(graph)

    def build(signature: str) -> MethodGraph:
        nodes = {n["id"]: n for n in source_nodes if n["method"] == signature}
        ids = list(nodes)
        own = [e for e in flow if e["from"] in nodes]
        return MethodGraph(
            signature, nodes, _split(own, ids, False), _split(own, ids, True)
        )

    return {s: build(s) for s in signatures}
