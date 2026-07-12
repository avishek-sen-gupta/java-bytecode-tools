"""Visualiser for java-src-cfg JSON output.

Reads {trace: {blocks, edges}} and renders a Graphviz DOT file or SVG.
Source text is read from the 'text' field in each stmt (embedded by java-src-cfg).

Usage:
    java-src-cfg-to-dot --input /tmp/cfg.json --output /tmp/cfg.svg
    java-src-cfg-to-dot --input /tmp/cfg.json --output /tmp/cfg.dot
"""

import argparse
import html
import json
import subprocess
import sys
from pathlib import Path


def _node_label(block: dict, region_kind: str = "") -> str:
    block_id = block["id"]
    rows = [
        f"<TR>"
        f'<TD ALIGN="RIGHT"><FONT COLOR="#888888">{stmt.get("line", "?")}</FONT></TD>'
        f'<TD ALIGN="LEFT">{html.escape(stmt.get("text", ""))}</TD>'
        f"</TR>"
        for stmt in block.get("stmts", [])
    ]
    # The region has to be legible on the node itself -- see render_dot.
    tag = (
        f' <FONT COLOR="{_region_color(region_kind)}">'
        f"[{html.escape(region_kind)}]</FONT>"
        if region_kind
        else ""
    )
    header = f'<TR><TD COLSPAN="2"><B>{block_id}</B>{tag}</TD></TR>'
    table = (
        f'<TABLE BORDER="2" CELLBORDER="1" CELLSPACING="0" '
        f'COLOR="{_region_color(region_kind)}">'
        if region_kind
        else '<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0">'
    )
    body = "\n    ".join(rows)
    return f"<{table}\n" f"    {header}\n" f"    {body}\n" f"  </TABLE>>"


def _node_def(block: dict, region_kind: str = "") -> str:
    """Full Graphviz node definition (no leading indent or trailing semicolon).

    Empty blocks (no stmts) render as a small filled dot to reduce visual clutter.
    Blocks with statements render as HTML table nodes.
    """
    bid = block["id"]
    if not block.get("stmts"):
        color = _region_color(region_kind) if region_kind else "#888888"
        return f'{bid} [shape=point width=0.15 style=filled fillcolor="{color}"]'
    return f"{bid} [label={_node_label(block, region_kind)}]"


def _edge_line(edge: dict) -> str:
    src = edge["fromBlock"]
    tgt = edge["toBlock"]
    label = edge.get("label", "")
    if not label:
        return f"  {src} -> {tgt};"
    color = "blue" if label in ("T", "F") else "orange"
    return f'  {src} -> {tgt} [label="{html.escape(label)}" fontcolor={color} fontsize=10];'


_REGION_COLORS = {
    "try": "steelblue",
    "finally": "forestgreen",
}


def _region_color(kind: str) -> str:
    if kind.startswith("catch:"):
        return "darkorange"
    return _REGION_COLORS.get(kind, "gray")


def render_dot(trace: dict) -> str:
    """Render a java-src-cfg trace as Graphviz DOT.

    Regions ride on the nodes -- a coloured border plus a [try] / [catch:X] /
    [finally] tag -- rather than on subgraph clusters. dot collapses each cluster
    into one virtual node to assign ranks, so the region-level graph has to be
    acyclic; a loop spanning two try regions makes it cyclic and dot aborts the
    entire drawing with "trouble in init_rank". It fails other ways besides. A
    grouping box is not worth a renderer that can refuse to draw anything.
    """
    class_name = html.escape(trace.get("class", ""))
    method_name = html.escape(trace.get("method", ""))
    title = f"{class_name}.{method_name}()"

    header = [
        "digraph cfg {",
        f'  graph [fontname="Courier" label=<<B>{title}</B>> labelloc=t rankdir=TB];',
        '  node [fontname="Courier" shape=plain];',
        '  edge [fontname="Courier"];',
        "",
    ]

    blocks_by_id = {b["id"]: b for b in trace.get("blocks", [])}
    kind_of = {
        bid: r["kind"]
        for r in trace.get("regions", [])
        for bid in r.get("blocks", [])
        if r.get("kind")
    }

    node_defs = [
        f"  {_node_def(block, kind_of.get(bid, ''))};"
        for bid, block in blocks_by_id.items()
    ]

    edge_lines = [_edge_line(edge) for edge in trace.get("edges", [])]

    return "\n".join(header + node_defs + [""] + edge_lines + ["}"])


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Render java-src-cfg JSON as a DOT/SVG control-flow graph"
    )
    parser.add_argument(
        "--input", required=True, type=Path, help="java-src-cfg JSON file"
    )
    parser.add_argument(
        "--output", required=True, type=Path, help="Output .dot or .svg file"
    )
    args = parser.parse_args()

    data = json.loads(args.input.read_text())
    trace = data.get("trace", data)
    dot_src = render_dot(trace)

    if args.output.suffix == ".dot":
        args.output.write_text(dot_src)
        print(f"[java-src-cfg-to-dot] Written DOT to {args.output}", file=sys.stderr)
    else:
        fmt = args.output.suffix.lstrip(".") or "svg"
        result = subprocess.run(
            ["dot", f"-T{fmt}", "-o", str(args.output)],
            input=dot_src.encode(),
            capture_output=True,
        )
        if result.returncode != 0:
            print(result.stderr.decode(), file=sys.stderr)
            sys.exit(1)
        print(
            f"[java-src-cfg-to-dot] Written {fmt.upper()} to {args.output}",
            file=sys.stderr,
        )


if __name__ == "__main__":
    main()
