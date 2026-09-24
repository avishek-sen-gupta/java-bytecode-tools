"""Small hand-built src-xcfg graphs for flow-explain tests."""

from org.mojo.tools.flow_explain.graph import XcfgEdge, XcfgGraph, XcfgNode

SOURCE_KINDS = {
    "entry",
    "exit",
    "stmt",
    "cond",
    "return",
    "throw",
    "break",
    "continue",
    "yield",
    "catch",
    "finally",
}


def node(
    node_id: str,
    kind: str,
    method: str,
    text: str = "",
    line: int = 1,
    calls: list[str] | None = None,
) -> XcfgNode:
    return {
        "id": node_id,
        "kind": kind,
        "method": method,
        "sourcePath": "src/demo/A.java",
        "fileName": "A.java",
        "startLine": line,
        "endLine": line,
        "text": text or kind,
        "source": text or kind,
        "calls": [
            {"kind": "invoke", "static": t, "targets": [t], "deferredArg": False}
            for t in (calls or [])
        ],
        "raises": [],
    }


def edge(
    source: str,
    target: str,
    category: str = "sequential",
    detail: str = "",
    kind: str = "flow",
) -> XcfgEdge:
    return {
        "from": source,
        "to": target,
        "kind": kind,
        "category": category,
        "detail": detail,
    }


def method(
    prefix: str, signature: str, spec: list[tuple], flows: list[tuple]
) -> tuple[list[XcfgNode], list[XcfgEdge]]:
    """spec: (local, kind, text[, calls]); flows: (from, to[, category[, detail]]). n0 entry and n1 exit are implicit."""
    nodes = [
        node(f"{prefix}:n0", "entry", signature, "entry"),
        node(f"{prefix}:n1", "exit", signature, "EXIT"),
    ] + [
        node(
            f"{prefix}:{s[0]}",
            s[1],
            signature,
            s[2],
            line=int(s[0][1:]) + 1,
            calls=s[3] if len(s) > 3 else None,
        )
        for s in spec
    ]
    edges = [edge(f"{prefix}:{f[0]}", f"{prefix}:{f[1]}", *f[2:]) for f in flows]
    return nodes, edges


def graph(
    root: str,
    *methods: tuple[list[XcfgNode], list[XcfgEdge]],
    extra_edges: list[XcfgEdge] | None = None,
    opaque: list[str] | None = None,
) -> XcfgGraph:
    nodes = [n for ns, _ in methods for n in ns] + [
        {"id": f"o{i}", "kind": "opaque", "method": sig}
        for i, sig in enumerate(opaque or [])
    ]
    edges = [e for _, es in methods for e in es] + (extra_edges or [])
    return {"root": root, "nodes": nodes, "edges": edges}
