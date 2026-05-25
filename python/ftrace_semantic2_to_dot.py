"""Render FlatSemanticGraph JSON as Graphviz DOT.

Consumes the output of ftrace_semantic2.transform_flat — a flat single-level
graph with REF nodes and drilldown edges inline. No children recursion.
"""

import logging

from ftrace_semantic_to_dot import (
    BRANCH_COLORS,
    _render_exception_edge,
    _render_node,
    _render_trap_cluster,
    escape,
)
from ftrace_types import (
    BranchLabel,
    FlatSemanticGraph,
    SemanticEdge,
    SplineStyle,
)

_log = logging.getLogger(__name__)

_DRILLDOWN_STYLE = 'color="#e05050", style=bold, penwidth=1.5'


def _render_flow_edge(edge: SemanticEdge) -> str:
    """Render a control-flow semantic edge (non-drilldown, non-trap)."""
    src, dst = edge["from"], edge["to"]
    branch = edge.get("branch", "")
    if branch:
        color = BRANCH_COLORS.get(BranchLabel(branch), "black")
        return (
            f"  {src} -> {dst} "
            f'[label="{branch}", color="{color}", fontcolor="{color}"];'
        )
    return f"  {src} -> {dst};"


def _render_drilldown_edge(edge: SemanticEdge) -> str:
    """Render a drilldown edge (call-site node → REF node)."""
    return f"  {edge['from']} -> {edge['to']} [{_DRILLDOWN_STYLE}];"


def build_dot(graph: FlatSemanticGraph, label: str = "", splines: str = "") -> str:
    """Render a FlatSemanticGraph as a Graphviz DOT string.

    All nodes and edges are rendered at the same level — no subgraph per method.
    An optional outer cluster is added when `label` is provided.
    """
    nodes = graph.get("nodes", [])
    all_edges = graph.get("edges", [])
    clusters = graph.get("clusters", [])
    exception_edges = graph.get("exceptionEdges", [])

    flow_edges = [e for e in all_edges if e.get("kind") not in ("drilldown", "trap")]
    drilldown_edges = [e for e in all_edges if e.get("kind") == "drilldown"]

    node_lines = [_render_node(n["id"], n) for n in nodes]
    flow_edge_lines = [_render_flow_edge(e) for e in flow_edges]
    drilldown_edge_lines = [_render_drilldown_edge(e) for e in drilldown_edges]
    cluster_lines = [
        line for i, c in enumerate(clusters) for line in _render_trap_cluster(i, c, 0)
    ]
    exception_edge_lines = [
        _render_exception_edge(ee, clusters, 0) for ee in exception_edges
    ]

    body_lines: list[str]
    if label:
        body_lines = [
            "  subgraph cluster_method {",
            f'    label="{escape(label)}";',
            '    style="rounded,filled"; fillcolor="#f0f0f0"; color="#4a86c8";',
            "",
            *node_lines,
            *cluster_lines,
            "  }",
            "",
            *flow_edge_lines,
            *exception_edge_lines,
        ]
    else:
        body_lines = [
            *node_lines,
            *cluster_lines,
            *flow_edge_lines,
            *exception_edge_lines,
        ]

    header = [
        "digraph ftrace {",
        "  rankdir=TB;",
        "  compound=true;",
        *([f'  splines="{splines}";'] if splines else []),
        '  node [shape=box, style="filled,rounded", fillcolor=white, '
        'fontname="Helvetica", fontsize=10];',
        '  edge [fontname="Helvetica", fontsize=9];',
        "",
    ]
    footer = ["  // Drilldown edges", *drilldown_edge_lines, "}"]
    return "\n".join([*header, *body_lines, *footer])


def main() -> None:
    import argparse
    import json
    import subprocess
    import sys
    import time
    from pathlib import Path

    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")

    parser = argparse.ArgumentParser(
        description="Render FlatSemanticGraph JSON as Graphviz DOT or SVG/PNG."
    )
    parser.add_argument("--input", type=Path, help="Input JSON file (default: stdin)")
    parser.add_argument(
        "--output",
        type=Path,
        help="Output file (.dot, .svg, or .png). Default: stdout as DOT.",
    )
    parser.add_argument(
        "--splines",
        type=SplineStyle,
        choices=list(SplineStyle),
        default=None,
        help="Edge routing style (default: Graphviz default).",
    )
    args = parser.parse_args()

    t0 = time.monotonic()
    raw = Path(args.input).read_text() if args.input else sys.stdin.read()
    data = json.loads(raw)

    # Accept either a raw FlatSemanticGraph or a wrapped {"trace": ..., ...} dict
    graph: FlatSemanticGraph = data if "nodes" in data else data.get("trace", data)
    label = ""
    if "class" in data and "method" in data:
        from ftrace_types import short_class

        label = short_class(data["class"]) + "." + data["method"]

    _log.info(
        "Rendering flat semantic graph: %d nodes, %d edges (%.1fs)",
        len(graph.get("nodes", [])),
        len(graph.get("edges", [])),
        time.monotonic() - t0,
    )

    dot = build_dot(graph, label=label, splines=args.splines or "")
    _log.info("DOT: %d lines", dot.count("\n"))

    if args.output:
        ext = args.output.suffix.lower()
        if ext in (".svg", ".png"):
            fmt = ext.lstrip(".")
            args.output.parent.mkdir(parents=True, exist_ok=True)
            result = subprocess.run(
                ["dot", f"-T{fmt}", "-o", str(args.output)],
                input=dot,
                text=True,
                capture_output=True,
            )
            if result.returncode != 0:
                sys.stderr.write(result.stderr)
                sys.exit(result.returncode)
            _log.info("Wrote %s to %s", fmt.upper(), args.output)
        else:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(dot)
            _log.info("Wrote DOT to %s", args.output)
    else:
        print(dot)


if __name__ == "__main__":
    main()
