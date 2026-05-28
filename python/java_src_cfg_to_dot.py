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
    rows = []
    for stmt in block.get("stmts", []):
        line = stmt.get("line", "?")
        text = html.escape(stmt.get("text", ""))
        rows.append(
            f"<TR>"
            f'<TD ALIGN="RIGHT"><FONT COLOR="#888888">{line}</FONT></TD>'
            f'<TD ALIGN="LEFT">{text}</TD>'
            f"</TR>"
        )
    body = "\n    ".join(rows) if rows else "<TR><TD>(empty)</TD></TR>"
    header = f'<TR><TD COLSPAN="2"><B>{block_id}</B></TD></TR>'
    return (
        f'<<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0">\n'
        f"    {header}\n"
        f"    {body}\n"
        f"  </TABLE>>"
    )


def render_dot(trace: dict) -> str:
    class_name = html.escape(trace.get("class", ""))
    method_name = html.escape(trace.get("method", ""))
    title = f"{class_name}.{method_name}()"

    lines = [
        "digraph cfg {",
        f'  graph [fontname="Courier" label=<<B>{title}</B>> labelloc=t rankdir=TB];',
        '  node [fontname="Courier" shape=plain];',
        '  edge [fontname="Courier"];',
        "",
    ]

    for block in trace.get("blocks", []):
        bid = block["id"]
        label = _node_label(block)
        lines.append(f"  {bid} [label={label}];")

    lines.append("")

    for edge in trace.get("edges", []):
        src = edge["fromBlock"]
        tgt = edge["toBlock"]
        label = edge.get("label", "")
        if label:
            color = "blue" if label in ("T", "F") else "orange"
            attrs = f' [label="{html.escape(label)}" fontcolor={color} fontsize=10]'
        else:
            attrs = ""
        lines.append(f"  {src} -> {tgt}{attrs};")

    lines.append("}")
    return "\n".join(lines)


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
