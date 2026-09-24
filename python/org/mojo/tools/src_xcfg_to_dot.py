"""Render src-xcfg's {root, nodes, edges} JSON as Graphviz DOT.

A dumb renderer: one cluster per method (nodes are grouped by their ``method`` field, which
src-xcfg emits contiguously), opaque callees outside every cluster, call and return edges styled
apart from intraprocedural flow.
"""

import argparse
import json
import sys
from enum import Enum
from itertools import groupby
from pathlib import Path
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


class EdgeKind(Enum):
    FLOW = "flow"
    CALL = "call"
    RETURN = "return"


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


class XcfgNode(TypedDict):
    id: str
    kind: str
    method: str
    startLine: NotRequired[int]
    text: NotRequired[str]


XcfgEdge = TypedDict(
    "XcfgEdge", {"from": str, "to": str, "kind": str, "category": str, "detail": str}
)


class XcfgGraph(TypedDict):
    root: str
    nodes: list[XcfgNode]
    edges: list[XcfgEdge]


SHAPES: dict[NodeKind, str] = {
    NodeKind.COND: "diamond",
    NodeKind.ENTRY: "oval",
    NodeKind.EXIT: "oval",
}
DEFAULT_SHAPE = "box"
OPAQUE_ATTRIBUTES = "shape=box, style=filled, fillcolor=lightgrey"
EDGE_STYLES: dict[EdgeKind, str] = {
    EdgeKind.CALL: "color=red, style=dashed",
    EdgeKind.RETURN: "color=grey, style=dotted",
}
EXCEPTIONAL = frozenset({EdgeCategory.EXCEPTION, EdgeCategory.THROW})
EXCEPTION_STYLE = "color=orange"
HEADER = ["digraph xcfg {", '  node [fontname="monospace", fontsize=10];']


def escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def node_statement(node: XcfgNode) -> str:
    kind = NodeKind(node["kind"])
    if kind == NodeKind.OPAQUE:
        return (
            f'  "{node["id"]}" [{OPAQUE_ATTRIBUTES}, label="{escape(node["method"])}"];'
        )
    shape = SHAPES.get(kind, DEFAULT_SHAPE)
    label = f'{node.get("startLine", 0)}: {node.get("text", "")}'
    return f'  "{node["id"]}" [shape={shape}, label="{escape(label)}"];'


def edge_label(category: EdgeCategory, detail: str) -> str:
    """The compact notation drawn on an edge: T, F, next, case <labels>, exc:<type>, ..."""
    match category:
        case EdgeCategory.TRUE:
            return "T"
        case EdgeCategory.FALSE:
            return "F"
        case EdgeCategory.NEXT | EdgeCategory.DEFAULT | EdgeCategory.THROW:
            return category.value
        case EdgeCategory.CASE:
            return f"case {detail}"
        case EdgeCategory.EXCEPTION:
            return f"exc:{detail}"
        case _:
            return ""


def edge_statement(edge: XcfgEdge) -> str:
    category = EdgeCategory(edge["category"])
    kind = EdgeKind(edge["kind"])
    label = edge_label(category, edge["detail"])
    attributes = [
        *([f'label="{escape(label)}"'] if label else []),
        *([EXCEPTION_STYLE] if category in EXCEPTIONAL else []),
        *([EDGE_STYLES[kind]] if kind in EDGE_STYLES else []),
    ]
    suffix = f' [{", ".join(attributes)}]' if attributes else ""
    return f'  "{edge["from"]}" -> "{edge["to"]}"{suffix};'


def cluster(index: int, method: str, nodes: list[XcfgNode]) -> list[str]:
    return [
        f"  subgraph cluster_{index} {{",
        f'    label="{escape(method)}";',
        *[f"  {node_statement(n)}" for n in nodes],
        "  }",
    ]


def render_dot(graph: XcfgGraph) -> str:
    source_nodes = [n for n in graph["nodes"] if NodeKind(n["kind"]) != NodeKind.OPAQUE]
    opaque_nodes = [n for n in graph["nodes"] if NodeKind(n["kind"]) == NodeKind.OPAQUE]
    by_method = [
        (method, list(nodes))
        for method, nodes in groupby(source_nodes, key=lambda n: n["method"])
    ]
    clusters = [
        line
        for i, (method, nodes) in enumerate(by_method)
        for line in cluster(i, method, nodes)
    ]
    lines = [
        *HEADER,
        *clusters,
        *[node_statement(n) for n in opaque_nodes],
        *[edge_statement(e) for e in graph["edges"]],
        "}",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Render src-xcfg JSON as Graphviz DOT")
    parser.add_argument("--input", type=Path, help="src-xcfg JSON (stdin if omitted)")
    parser.add_argument("--output", type=Path, help="DOT output (stdout if omitted)")
    args = parser.parse_args()
    text = args.input.read_text() if args.input else sys.stdin.read()
    dot = render_dot(json.loads(text))
    if args.output:
        args.output.write_text(dot)
        print(f"[src-xcfg-to-dot] Written to {args.output}", file=sys.stderr)
    else:
        print(dot, end="")


if __name__ == "__main__":
    main()
