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


def _node_label(block: dict) -> str:
    block_id = block["id"]
    rows = [
        f"<TR>"
        f'<TD ALIGN="RIGHT"><FONT COLOR="#888888">{stmt.get("line", "?")}</FONT></TD>'
        f'<TD ALIGN="LEFT">{html.escape(stmt.get("text", ""))}</TD>'
        f"</TR>"
        for stmt in block.get("stmts", [])
    ]
    header = f'<TR><TD COLSPAN="2"><B>{block_id}</B></TD></TR>'
    body = "\n    ".join(rows)
    return (
        f'<<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0">\n'
        f"    {header}\n"
        f"    {body}\n"
        f"  </TABLE>>"
    )


def _node_def(block: dict) -> str:
    """Full Graphviz node definition (no leading indent or trailing semicolon).

    Empty blocks (no stmts) render as a small filled dot to reduce visual clutter.
    Blocks with statements render as HTML table nodes.
    """
    bid = block["id"]
    if not block.get("stmts"):
        return f'{bid} [shape=point width=0.15 style=filled fillcolor="#888888"]'
    return f"{bid} [label={_node_label(block)}]"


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


def _cluster_lines(region: dict, idx: int, blocks_by_id: dict) -> list[str]:
    kind = region["kind"]
    block_ids = [bid for bid in region.get("blocks", []) if bid in blocks_by_id]
    if not block_ids:
        return []
    color = _region_color(kind)
    node_defs = [f"    {_node_def(blocks_by_id[bid])};" for bid in block_ids]
    return (
        [
            f"  subgraph cluster_{idx} {{",
            f'    label="{html.escape(kind)}";',
            "    style=dashed;",
            f"    color={color};",
            f"    fontcolor={color};",
        ]
        + node_defs
        + ["  }"]
    )


def render_dot(trace: dict) -> str:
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
    regions = trace.get("regions", [])
    clustered = {bid for r in regions for bid in r.get("blocks", [])}

    cluster_sections = [
        line
        for idx, region in enumerate(regions)
        for line in _cluster_lines(region, idx, blocks_by_id)
    ]

    top_level_nodes = [
        f"  {_node_def(blocks_by_id[bid])};"
        for bid in blocks_by_id
        if bid not in clustered
    ]

    edge_lines = [_edge_line(edge) for edge in trace.get("edges", [])]

    return "\n".join(
        header + cluster_sections + [""] + top_level_nodes + [""] + edge_lines + ["}"]
    )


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
