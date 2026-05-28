"""Standalone visualiser for src-cfg JSON output.

Reads {trace: {blocks, edges}, ...} from src-cfg and renders a Graphviz DOT
file (or SVG) directly, without going through the ftrace-semantic pipeline.
Source text is looked up from the original .java file.

Usage:
    src-cfg-to-dot --input /tmp/src-cfg.json --source-root ~/code/myproject --output /tmp/out.svg
"""

import argparse
import html
import json
import subprocess
import sys
from pathlib import Path

_SOURCE_LINE_LIMIT = 80


def _find_source_file(class_name: str, source_root: Path) -> Path:
    """Locate the .java file for a FQCN by searching source_root recursively."""
    relative = Path(*class_name.split(".")).with_suffix(".java")
    for candidate in source_root.rglob(relative.name):
        if str(candidate).endswith(str(relative)):
            return candidate
    # Fallback: any file with the right name
    simple = relative.name
    candidates = list(source_root.rglob(simple))
    if candidates:
        return candidates[0]
    return Path("")


def _load_source_lines(java_file: Path) -> list[str]:
    if not java_file.is_file():
        return []
    return java_file.read_text(encoding="utf-8", errors="replace").splitlines()


def _source_for_line(lines: list[str], line_number: int) -> str:
    if not lines or line_number < 1 or line_number > len(lines):
        return ""
    raw = lines[line_number - 1].strip()
    if len(raw) > _SOURCE_LINE_LIMIT:
        raw = raw[:_SOURCE_LINE_LIMIT] + "…"
    return raw


def _node_label(block_id: str, stmts: list[dict], source_lines: list[str]) -> str:
    """Build an HTML-like DOT label for one block."""
    rows = []
    for stmt in stmts:
        line = stmt.get("line", -1)
        src = _source_for_line(source_lines, line)
        line_cell = f'<TD ALIGN="RIGHT"><FONT COLOR="#888888">{line}</FONT></TD>'
        src_cell = f'<TD ALIGN="LEFT">{html.escape(src)}</TD>' if src else "<TD></TD>"
        rows.append(f"<TR>{line_cell}{src_cell}</TR>")
    body = "\n        ".join(rows) if rows else "<TR><TD>(empty)</TD></TR>"
    header = f'<TR><TD COLSPAN="2"><B>{block_id}</B></TD></TR>'
    return f'<<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0">\n        {header}\n        {body}\n      </TABLE>>'


def render_dot(trace: dict, source_lines: list[str]) -> str:
    class_name = trace.get("class", "")
    method_name = trace.get("method", "")
    title = html.escape(f"{class_name}.{method_name}()")

    lines = [
        "digraph cfg {",
        '  graph [fontname="Courier" label=<<B>'
        + title
        + "</B>> labelloc=t rankdir=TB];",
        '  node [fontname="Courier" shape=plain];',
        '  edge [fontname="Courier"];',
        "",
    ]

    for block in trace.get("blocks", []):
        bid = block["id"]
        stmts = block.get("stmts", [])
        label = _node_label(bid, stmts, source_lines)
        lines.append(f"  {bid} [label={label}];")

    lines.append("")

    for edge in trace.get("edges", []):
        src = edge["fromBlock"]
        tgt = edge["toBlock"]
        label = edge.get("label", "")
        attrs = f' [label="{label}" fontcolor=blue fontsize=10]' if label else ""
        lines.append(f"  {src} -> {tgt}{attrs};")

    lines.append("}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Visualise src-cfg JSON as a DOT/SVG graph"
    )
    parser.add_argument("--input", required=True, type=Path, help="src-cfg JSON file")
    parser.add_argument(
        "--source-root",
        type=Path,
        default=None,
        help="Root of Java source tree for line lookup",
    )
    parser.add_argument(
        "--output", required=True, type=Path, help="Output file (.dot or .svg)"
    )
    args = parser.parse_args()

    data = json.loads(args.input.read_text())
    trace = data.get("trace", data)

    source_lines: list[str] = []
    if args.source_root:
        java_file = _find_source_file(trace.get("class", ""), args.source_root)
        if java_file.is_file():
            source_lines = _load_source_lines(java_file)
            print(f"[src-cfg-to-dot] Source file: {java_file}", file=sys.stderr)
        else:
            print(
                f"[src-cfg-to-dot] WARNING: source file not found for {trace.get('class')}",
                file=sys.stderr,
            )

    dot_src = render_dot(trace, source_lines)

    output = args.output
    if output.suffix == ".dot":
        output.write_text(dot_src)
        print(f"[src-cfg-to-dot] Written DOT to {output}", file=sys.stderr)
    else:
        fmt = output.suffix.lstrip(".") or "svg"
        result = subprocess.run(
            ["dot", f"-T{fmt}", "-o", str(output)],
            input=dot_src.encode(),
            capture_output=True,
        )
        if result.returncode != 0:
            print(result.stderr.decode(), file=sys.stderr)
            sys.exit(1)
        print(f"[src-cfg-to-dot] Written {fmt.upper()} to {output}", file=sys.stderr)


if __name__ == "__main__":
    main()
