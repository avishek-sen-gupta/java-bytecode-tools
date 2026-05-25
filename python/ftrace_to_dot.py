"""Render raw /ftrace API JSON as a Graphviz DOT graph.

Pipeline:
  curl .../ftrace ... > out.json
  ftrace-to-dot --input out.json --svg -o out.svg
  ftrace-to-dot --input out.json        # DOT to stdout
"""

import re

from ftrace_types import short_class


def short_label(node: dict) -> str:
    """Return 'ShortClass.method' label for a method node."""
    return short_class(node.get("class", "?")) + "." + node.get("method", "?")


def _escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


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
