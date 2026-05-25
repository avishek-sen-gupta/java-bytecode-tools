"""Render raw /ftrace API JSON as a Graphviz DOT graph.

Pipeline:
  curl .../ftrace ... > out.json
  ftrace-to-dot --input out.json --svg -o out.svg
  ftrace-to-dot --input out.json        # DOT to stdout
"""

import logging
import re

from ftrace_types import short_class

_log = logging.getLogger(__name__)


def _escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def short_label(node: dict) -> str:
    """Return 'ShortClass.method' label for a method node."""
    return short_class(node.get("class", "?")) + "." + node.get("method", "?")


def block_label(block: dict) -> str:
    """Formatted label for a block: up to 5 stmt lines + branch condition."""
    stmts = block.get("stmts", [])[:5]
    lines = [f'{s.get("line", "?")}: {_escape(s.get("text", ""))}' for s in stmts]
    if branch := block.get("branchCondition", ""):
        lines.append(f"[{_escape(branch)}]")
    return r"\n".join(lines) or block.get("id", "?")


def find_block_for_line(blocks: list[dict], line: int) -> str:
    """Return the ID of the first block whose stmts contain `line`, or ''."""
    return next(
        (
            block["id"]
            for block in blocks
            if any(s.get("line") == line for s in block.get("stmts", []))
        ),
        "",
    )


_BRANCH_COLORS: dict[str, str] = {"T": "#28a745", "F": "#dc3545"}
_CALL_EDGE_STYLE: str = 'color="#7952b3", style=bold, penwidth=1.5'
_REF_CALL_EDGE_STYLE: str = 'color="#7952b3", style=dashed, penwidth=1.5'


def _sanitize_id(s: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "_", s)


def _node_id(counter: int, block_id: str) -> str:
    return f"b_{counter}_{_sanitize_id(block_id)}"


def _render_block(block: dict, counter: int) -> str:
    nid = _node_id(counter, block.get("id", ""))
    label = block_label(block)
    if block.get("branchCondition", ""):
        attrs = f'label="{label}", shape=diamond, fillcolor="#cce5ff", style="filled"'
    else:
        attrs = f'label="{label}", shape=box, fillcolor="white", style="filled,rounded"'
    return f"    {nid} [{attrs}];"


def _render_cf_edges(edges: list[dict], counter: int) -> list[str]:
    def _render_one(e: dict) -> str:
        src = _node_id(counter, e["fromBlock"])
        dst = _node_id(counter, e["toBlock"])
        label = e.get("label", "")
        if label in _BRANCH_COLORS:
            color = _BRANCH_COLORS[label]
            return (
                f"    {src} -> {dst} "
                f'[label="{label}", color="{color}", fontcolor="{color}", penwidth=3.0];'
            )
        return f"    {src} -> {dst};"

    return [_render_one(e) for e in edges if e.get("kind") != "drilldown"]


def _render_ref_leaf(node: dict, counter: int) -> tuple[list[str], str, int]:
    """Render a ref leaf node as a grey dashed box.

    Returns: (dot_lines, node_id, next_counter)
    """
    sig = node.get("methodSignature", "") or (
        node.get("class", "") + "_" + node.get("method", str(counter))
    )
    nid = f"ref_{counter}_{_sanitize_id(sig)}"
    label = _escape(short_label(node)) + r"\n(ref)"
    line = (
        f'  {nid} [label="{label}", shape=box, fillcolor="#e8e8e8", '
        f'style="filled,rounded,dashed", color="#999999"];'
    )
    return [line], nid, counter + 1


def render_method(node: dict, counter: int) -> tuple[list[str], list[str], str, int]:
    """Recursively render a method node.

    Returns: (dot_lines, cross_edges, entry_node_id, next_counter)
    """
    if node.get("ref"):
        leaf_lines, leaf_nid, next_counter = _render_ref_leaf(node, counter)
        return leaf_lines, [], leaf_nid, next_counter

    blocks = node.get("blocks", [])
    cf_edges = node.get("edges", [])
    children = node.get("children", [])
    cls_short = short_class(node.get("class", "?"))
    method_name = node.get("method", "?")
    line_start = node.get("lineStart", "?")
    line_end = node.get("lineEnd", "?")

    cluster_id = f"cluster_{counter}"
    entry_block_nid = (
        _node_id(counter, blocks[0]["id"]) if blocks else f"b_{counter}_empty"
    )

    subgraph_lines = [
        f"  subgraph {cluster_id} {{",
        f'    label="{_escape(cls_short)}.{_escape(method_name)} [{line_start}-{line_end}]";',
        '    style="rounded,filled"; fillcolor="#f0f0f0"; color="#4a86c8";',
        "",
        *[_render_block(b, counter) for b in blocks],
        *_render_cf_edges(cf_edges, counter),
        "  }",
        "",
    ]

    all_child_lines: list[str] = []
    all_cross_edges: list[str] = []
    next_counter = counter + 1

    for child in children:
        child_counter = next_counter
        child_lines, child_cross, child_entry_nid, next_counter = render_method(
            child, child_counter
        )
        all_child_lines.extend(child_lines)
        all_cross_edges.extend(child_cross)

        call_site_line = child.get("callSiteLine", -1)
        src_block_id = (
            find_block_for_line(blocks, call_site_line) if call_site_line > 0 else ""
        )
        src_nid = _node_id(counter, src_block_id) if src_block_id else entry_block_nid

        if child.get("ref"):
            all_cross_edges.append(
                f"  {src_nid} -> {child_entry_nid} [{_REF_CALL_EDGE_STYLE}];"
            )
        else:
            child_cluster_id = f"cluster_{child_counter}"
            all_cross_edges.append(
                f"  {src_nid} -> {child_entry_nid} "
                f'[{_CALL_EDGE_STYLE}, ltail="{cluster_id}", lhead="{child_cluster_id}"];'
            )

    return (
        [*subgraph_lines, *all_child_lines],
        all_cross_edges,
        entry_block_nid,
        next_counter,
    )


def build_dot(root: dict) -> str:
    """Build a complete DOT string from a raw /ftrace trace root node."""
    header = [
        "digraph ftrace {",
        "  rankdir=TB;",
        "  compound=true;",
        '  node [fontname="Helvetica", fontsize=10];',
        '  edge [fontname="Helvetica", fontsize=9];',
        "",
    ]
    lines, cross_edges, _, _ = render_method(root, 0)
    footer = ["  // call edges", *cross_edges, "}"]
    return "\n".join([*header, *lines, *footer])


def main() -> None:
    import argparse
    import json
    import subprocess
    import sys
    from pathlib import Path

    parser = argparse.ArgumentParser(
        description="Render raw /ftrace API JSON as Graphviz DOT or SVG/PNG."
    )
    parser.add_argument("--input", type=Path, help="Input JSON file (default: stdin)")
    parser.add_argument(
        "-o", "--output", type=Path, help="Output file (default: stdout as DOT)"
    )
    fmt = parser.add_mutually_exclusive_group()
    fmt.add_argument("--svg", action="store_true", help="Render to SVG via dot -Tsvg")
    fmt.add_argument("--png", action="store_true", help="Render to PNG via dot -Tpng")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")

    src = args.input or "stdin"
    _log.info("Reading trace from %s", src)
    raw = Path(args.input).read_text() if args.input else sys.stdin.read()
    data = json.loads(raw)
    trace = data.get("trace", {})
    if not trace:
        _log.error("input JSON has no 'trace' field")
        sys.exit(1)

    _log.info(
        "Building DOT for %s.%s (%d block(s), %d child(ren))",
        trace.get("class", "?"),
        trace.get("method", "?"),
        len(trace.get("blocks", [])),
        len(trace.get("children", [])),
    )
    dot = build_dot(trace)
    _log.info("DOT graph: %d line(s)", dot.count("\n"))

    use_svg = args.svg
    use_png = args.png
    if args.output and not use_svg and not use_png:
        ext = args.output.suffix.lower()
        use_svg = ext == ".svg"
        use_png = ext == ".png"

    if not use_svg and not use_png:
        if args.output:
            args.output.write_text(dot)
            _log.info("Wrote DOT to %s", args.output)
        else:
            print(dot, end="")
        return

    fmt_flag = "-Tsvg" if use_svg else "-Tpng"
    fmt_name = "SVG" if use_svg else "PNG"
    cmd = ["dot", fmt_flag]
    if args.output:
        cmd += ["-o", str(args.output)]
    _log.info("Rendering %s via dot", fmt_name)
    result = subprocess.run(
        cmd,
        input=dot,
        capture_output=True,
        text=(fmt_flag == "-Tsvg"),
    )
    if result.returncode != 0:
        stderr_text = (
            result.stderr if isinstance(result.stderr, str) else result.stderr.decode()
        )
        sys.stderr.write(stderr_text)
        sys.exit(result.returncode)
    if args.output:
        _log.info("Wrote %s to %s", fmt_name, args.output)
    elif fmt_flag == "-Tsvg":
        print(result.stdout, end="")
    else:
        sys.stdout.buffer.write(result.stdout)


if __name__ == "__main__":
    main()
