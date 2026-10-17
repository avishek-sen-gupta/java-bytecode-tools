"""Render a folded trace as indented pseudocode -- the thing a person actually reads.

Pure formatting. Every number printed is read from the folded JSON: iteration counts, run bounds
and the body items each run covered are all decided upstream, so the rendering cannot disagree with
the fold about what happened.

Nesting depth is the only visual dimension, because nesting is the thing being shown: a call sits
under the pass it happened in, and a pass under the loop it belongs to.
"""

import argparse
import json
import logging
import os
import re
import shutil
import sys
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from org.mojo.tools.trace_stream import NodeKind

_log = logging.getLogger(__name__)

# Distinguishes "no argv given, read the command line" from "argv given and empty".
# `argv or None` conflates them, so main([]) would parse the host process's arguments.
NO_ARGS: list[str] = []

INDENT = "  "
CALL = "call"
LOOP_PREFIX = "loop:"
UNCONDITIONAL = ("try", "catch", "finally")
NORMAL_EXIT = "normal"
UNTERMINATED_EXIT = "unterminated"

_NODE_ID = re.compile(rb'^\{"n": "[a-z]+", "id": (\d+)')


@dataclass(frozen=True)
class Index:
    offsets: dict[int, int]
    children: dict[int, dict[int, int]]
    roots: tuple[int, ...]


def build_index(path: Path) -> Index:
    """Byte offsets of node lines, and the edges between them, in one pass without parsing.

    Node lines are matched by regex, not json.loads: on a multi-gigabyte folded stream, parsing
    every body twice is the cost this whole design exists to avoid.

    Handles all three edge kinds uniformly: the children map stores caller → slot → callee for
    all edges, and rendering dispatches on the fetched node's kind.
    """
    offsets: dict[int, int] = {}
    children: dict[int, dict[int, int]] = {}
    linked: set[int] = set()
    with path.open("rb") as handle:
        offset = handle.tell()
        for raw in handle:
            match = _NODE_ID.match(raw)
            if match:
                offsets[int(match.group(1))] = offset
            elif raw.startswith(b'{"e":'):
                edge = json.loads(raw)
                children.setdefault(edge["from"], {})[edge["slot"]] = edge["to"]
                linked.add(edge["to"])
            offset = handle.tell()
    return Index(offsets, children, tuple(i for i in offsets if i not in linked))


def _indent(depth: int) -> str:
    return INDENT * depth


def _qualified(method: dict) -> str:
    return f"{method.get('cls', '')}.{method.get('method', '')}{method.get('desc', '')}"


def _exit_marker(inv: dict) -> str:
    """How the invocation ended, when that is not the ordinary way.

    `unterminated` is called out separately from a throw: it means the trace ran out while the
    frame was still open, which is a fact about the capture, not about the program.
    """
    kind = inv.get("exitKind", NORMAL_EXIT)
    if kind == NORMAL_EXIT:
        return ""
    if kind == UNTERMINATED_EXIT:
        return f" [{UNTERMINATED_EXIT}]"
    return f" [threw {inv['exception']}]"


def _method_line(inv: dict) -> str:
    source = " [no source]" if inv.get("cfgMissing", False) else ""
    return _qualified(inv.get("method", {})) + _exit_marker(inv) + source


def _tested(decision: dict) -> str:
    """The construct's condition in parentheses, or nothing when it has none.

    A line number says where to look; the condition says what was being decided, which is what the
    reader actually wants.
    """
    text = decision.get("text", "")
    return f" ({text})" if text else ""


def _covered(decisions: Iterable[dict]) -> frozenset[int]:
    """Body indices already shown inside some construct.

    An item shown again at the method's own level would read as a second occurrence, so a loop's
    hundred calls appear only under the runs that account for them.
    """
    return frozenset(
        index
        for d in decisions
        for index in tuple(d.get("items", [])) + tuple(_covered(d.get("children", [])))
    )


def _sql_line(node: dict, depth: int) -> str:
    line = node.get("line", 0)
    method = node.get("method", "")
    text = node.get("text", "")
    return f"{_indent(depth)}sql @{line} {method} {text}"


def _hook_line(node: dict, depth: int) -> str:
    line = node.get("line", 0)
    target = node.get("target", "")
    payload = node.get("payload", {})
    payload_str = " ".join(f"{k}={v}" for k, v in payload.items())
    return f"{_indent(depth)}hook @{line} {target} {payload_str}".rstrip()


def _seek_and_render_child(
    child_id: int, depth: int, index: Index, handle: BinaryIO
) -> list[str]:
    if child_id not in index.offsets:
        return []
    handle.seek(index.offsets[child_id])
    node = json.loads(handle.readline())
    kind = node.get("n", "")
    if kind == NodeKind.INVOCATION.value:
        return [f"{_indent(depth)}{CALL}"] + _invocation_lines(
            node, depth + 1, index, handle
        )
    if kind == NodeKind.SQL.value:
        return [_sql_line(node, depth)]
    if kind == NodeKind.HOOK.value:
        return [_hook_line(node, depth)]
    return []


def _render_slot_items(
    node_id: int,
    body: list[dict],
    indices: Iterable[int],
    depth: int,
    index: Index,
    handle: BinaryIO,
) -> list[list[str]]:
    """Render body items at given slots, fetching children from the index."""
    slots = index.children.get(node_id, {})
    return [
        block
        for i in indices
        for block in (
            [_seek_and_render_child(slots[i], depth, index, handle)]
            if i in slots
            else (
                [
                    [
                        f"{_indent(depth)}{CALL} {_qualified(body[i].get('target', {}))} [uninstrumented]"
                    ]
                ]
                if body[i].get("what", "") == CALL
                else []
            )
        )
        if block
    ]


def _run_lines(
    node_id: int,
    run: dict,
    body: list[dict],
    depth: int,
    index: Index,
    handle: BinaryIO,
) -> list[str]:
    first, last = run.get("first", 0), run.get("last", 0)
    label = f"pass {first}" if first == last else f"passes {first}-{last}"
    inner = depth + 1
    return (
        [_indent(depth) + label]
        + [
            line
            for d in run.get("decisions", [])
            for line in _decision_lines(node_id, d, body, inner, index, handle)
        ]
        + [
            line
            for block in _render_slot_items(
                node_id, body, run.get("items", []), inner, index, handle
            )
            for line in block
        ]
    )


def _loop_lines(
    node_id: int,
    decision: dict,
    body: list[dict],
    depth: int,
    index: Index,
    handle: BinaryIO,
) -> list[str]:
    header = (
        f"{_indent(depth)}{decision.get('kind', '')}{_tested(decision)}"
        f" @{decision.get('line', 0)} ×{decision.get('iterations', 0)}"
    )
    if decision.get("degraded", False):
        distinct = decision.get("distinctPasses", 0)
        return [f"{header} ({distinct} distinct passes — not folded)"]
    return [header] + [
        line
        for run in decision.get("runs", [])
        for line in _run_lines(node_id, run, body, depth + 1, index, handle)
    ]


def _decision_lines(
    node_id: int,
    decision: dict,
    body: list[dict],
    depth: int,
    index: Index,
    handle: BinaryIO,
) -> list[str]:
    if decision.get("kind", "").startswith(LOOP_PREFIX):
        return _loop_lines(node_id, decision, body, depth, index, handle)
    taken = decision.get("taken", [])
    ran = decision.get("ran", True)
    # `ran` is observed: a construct with no branch event was never reached. A try or catch has no
    # arm to report, so whether it ran is the whole of what there is to say.
    if taken:
        outcome = f" → {', '.join(taken)}"
    elif not ran:
        outcome = " [never ran]"
    elif decision.get("kind", "").startswith(UNCONDITIONAL):
        outcome = " → ran"
    else:
        outcome = ""
    head = (
        f"{_indent(depth)}{decision.get('kind', '')}{_tested(decision)}"
        f" @{decision.get('line', 0)}{outcome}"
    )
    return [head] + [
        line
        for child in decision.get("children", [])
        for line in _decision_lines(node_id, child, body, depth + 1, index, handle)
    ]


def _collapse(blocks: list[list[str]]) -> list[str]:
    """Print consecutive identical blocks once, with a count.

    Only consecutive ones: m, n, m is three things that happened in that order, not "m twice then
    n". Comparing rendered text rather than signatures keeps this a formatting concern -- two
    blocks that read identically are identical to the reader.
    """
    lines: list[str] = []
    for block in blocks:
        if not block:
            continue
        if lines and lines[-len(block) :] == block:
            lines[-len(block)] += " ×2"
        elif lines and _repeat_of(lines, block):
            lines[-len(block)] = _bump(lines[-len(block)])
        else:
            lines.extend(block)
    return lines


def _repeat_of(lines: list[str], block: list[str]) -> bool:
    """Whether the tail of `lines` is `block` already carrying a count."""
    if len(lines) < len(block):
        return False
    tail = lines[-len(block) :]
    return _strip_count(tail[0]) == block[0] and tail[1:] == block[1:]


def _strip_count(line: str) -> str:
    head, sep, tail = line.rpartition(" ×")
    return head if sep and tail.isdigit() else line


def _bump(line: str) -> str:
    head, sep, tail = line.rpartition(" ×")
    return f"{head} ×{int(tail) + 1}" if sep and tail.isdigit() else line


def _content_lines(inv: dict, depth: int, index: Index, handle: BinaryIO) -> list[str]:
    decisions = inv.get("decisions", [])
    body = inv.get("body", [])
    node_id = inv.get("id", 0)
    uncovered = [i for i in range(len(body)) if i not in _covered(decisions)]
    decision_lines = [
        line
        for d in decisions
        for line in _decision_lines(node_id, d, body, depth, index, handle)
    ]
    uncovered_blocks = _render_slot_items(
        node_id, body, uncovered, depth, index, handle
    )
    return decision_lines + _collapse(uncovered_blocks)


def _invocation_lines(
    inv: dict, depth: int, index: Index, handle: BinaryIO
) -> list[str]:
    return [_indent(depth) + _method_line(inv)] + _content_lines(
        inv, depth + 1, index, handle
    )


def _thread_of(root: dict) -> tuple[int, str]:
    return root["thread"]["tid"], root["thread"]["name"]


def _load(handle: BinaryIO, index: Index, node_id: int) -> dict:
    handle.seek(index.offsets[node_id])
    return json.loads(handle.readline())


def _narrate(path: Path, index: Index) -> str:
    """Render roots by seeking, given a prebuilt index, grouped by thread when there are several.

    Roots are read twice -- once for their thread, once to render -- rather than held in memory,
    because a root's body is as large as the run it records.
    """
    with path.open("rb") as handle:
        threads = {
            root_id: _thread_of(_load(handle, index, root_id))
            for root_id in index.roots
        }
        order = tuple(dict.fromkeys(threads.values()))
        depth = 0 if len(order) <= 1 else 1
        groups = [
            ([] if depth == 0 else [f"Thread {name} ({tid})"])
            + _collapse(
                [
                    _invocation_lines(
                        _load(handle, index, root_id), depth, index, handle
                    )
                    for root_id in index.roots
                    if threads[root_id] == (tid, name)
                ]
            )
            for tid, name in order
        ]
        return "\n".join(line for group in groups for line in group)


def narrate_file(path: Path) -> str:
    """Render a post-order NDJSON folded trace by seeking.

    Narration is pre-order and the file is post-order, so pass one builds an index and pass two
    seeks to render each root and its descendants.
    """
    index = build_index(path)
    return _narrate(path, index)


def _spool_stdin() -> Path:
    """Spool stdin to a temp file for seeking. Rendering needs random access."""
    temp = tempfile.NamedTemporaryFile(mode="wb", delete=False, suffix=".jsonl")
    try:
        shutil.copyfileobj(sys.stdin.buffer, temp)
        temp.close()
        return Path(temp.name)
    except Exception:
        temp.close()
        os.unlink(temp.name)
        raise


def main(argv: list[str] = NO_ARGS) -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")
    parser = argparse.ArgumentParser(
        description="Render a folded trace as indented pseudocode."
    )
    parser.add_argument(
        "--input", default="", help="trace-fold output (reads stdin if omitted)"
    )
    parser.add_argument(
        "--output", default="", help="Write the rendering here (stdout if omitted)"
    )
    args = parser.parse_args(sys.argv[1:] if argv is NO_ARGS else argv)

    input_path = Path(args.input) if args.input else _spool_stdin()
    try:
        index = build_index(input_path)
        rendered = _narrate(input_path, index)
        root_count = len(index.roots)

        _log.info(
            "%d roots rendered as %d lines", root_count, len(rendered.splitlines())
        )

        if args.output:
            with open(args.output, "w") as f:
                f.write(rendered)
                if rendered:
                    f.write("\n")
            _log.info("wrote %s", args.output)
        else:
            print(rendered)
    finally:
        if not args.input and input_path.exists():
            os.unlink(input_path)


if __name__ == "__main__":
    main()
