"""Render raw /ftrace API JSON as a Graphviz DOT graph.

Pipeline:
  curl .../ftrace ... > out.json
  ftrace-to-dot --input out.json --svg -o out.svg
  ftrace-to-dot --input out.json        # DOT to stdout
"""

import re

from ftrace_types import short_class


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
_CALL_EDGE_STYLE: str = 'color="#e05050", style=bold, penwidth=1.5'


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
                f'[label="{label}", color="{color}", fontcolor="{color}"];'
            )
        return f"    {src} -> {dst};"

    return [_render_one(e) for e in edges]
