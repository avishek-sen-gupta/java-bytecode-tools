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
import sys
from collections.abc import Iterable
from pathlib import Path

_log = logging.getLogger(__name__)

# Distinguishes "no argv given, read the command line" from "argv given and empty".
# `argv or None` conflates them, so main([]) parsed the host process's arguments.
NO_ARGS: list[str] = []

INDENT = "  "
CALL = "call"
LOOP_PREFIX = "loop:"
UNCONDITIONAL = ("try", "catch", "finally")
NORMAL_EXIT = "normal"
UNTERMINATED_EXIT = "unterminated"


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
    return " [threw]"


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


def _calls(body: list[dict], indices: Iterable[int]) -> list[dict]:
    return [body[i] for i in indices if body[i].get("what", "") == CALL]


def _call_lines(item: dict, depth: int) -> list[str]:
    callees = item.get("callees", [])
    if not callees:
        return [
            f"{_indent(depth)}{CALL} {_qualified(item.get('target', {}))} [uninstrumented]"
        ]
    return [line for callee in callees for line in _callee_lines(callee, depth)]


def _callee_lines(inv: dict, depth: int) -> list[str]:
    """A call names the invocation that answered it, not the static target it named.

    The runtime class is the one that ran, and folding is keyed on it; printing the call site's
    static type would put a different name on the line from the one the signature covers.
    """
    return [f"{_indent(depth)}{CALL} {_method_line(inv)}"] + _content_lines(
        inv, depth + 1
    )


def _run_lines(run: dict, body: list[dict], depth: int) -> list[str]:
    first, last = run.get("first", 0), run.get("last", 0)
    label = f"pass {first}" if first == last else f"passes {first}-{last}"
    inner = depth + 1
    return (
        [_indent(depth) + label]
        + [
            line
            for d in run.get("decisions", [])
            for line in _decision_lines(d, body, inner)
        ]
        + [
            line
            for item in _calls(body, run.get("items", []))
            for line in _call_lines(item, inner)
        ]
    )


def _loop_lines(decision: dict, body: list[dict], depth: int) -> list[str]:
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
        for line in _run_lines(run, body, depth + 1)
    ]


def _decision_lines(decision: dict, body: list[dict], depth: int) -> list[str]:
    if decision.get("kind", "").startswith(LOOP_PREFIX):
        return _loop_lines(decision, body, depth)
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
        for line in _decision_lines(child, body, depth + 1)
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
            lines[-len(block)] += " \u00d72"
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
    head, sep, tail = line.rpartition(" \u00d7")
    return head if sep and tail.isdigit() else line


def _bump(line: str) -> str:
    head, sep, tail = line.rpartition(" \u00d7")
    return f"{head} \u00d7{int(tail) + 1}" if sep and tail.isdigit() else line


def _content_lines(inv: dict, depth: int) -> list[str]:
    decisions = inv.get("decisions", [])
    body = inv.get("body", [])
    uncovered = [i for i in range(len(body)) if i not in _covered(decisions)]
    return [
        line for d in decisions for line in _decision_lines(d, body, depth)
    ] + _collapse([_call_lines(item, depth) for item in _calls(body, uncovered)])


def _invocation_lines(inv: dict, depth: int) -> list[str]:
    return [_indent(depth) + _method_line(inv)] + _content_lines(inv, depth + 1)


def narrate(folded: dict) -> str:
    """Render a folded walk as indented pseudocode, one line per thing that happened."""
    return "\n".join(
        _collapse([_invocation_lines(root, 0) for root in folded.get("roots", [])])
    )


def _read(path: str) -> str:
    """The named file, or stdin when no path was given, so the stages pipe."""
    return Path(path).read_text() if path else sys.stdin.read()


def main(argv: list[str] = NO_ARGS) -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")
    parser = argparse.ArgumentParser(
        description="Render a folded trace as indented pseudocode."
    )
    parser.add_argument(
        "--input", default="", help="trace-fold output JSON (reads stdin if omitted)"
    )
    parser.add_argument(
        "--output", default="", help="Write the rendering here (stdout if omitted)"
    )
    args = parser.parse_args(sys.argv[1:] if argv is NO_ARGS else argv)

    folded = json.loads(_read(args.input))
    rendered = narrate(folded)

    _log.info(
        "%d roots rendered as %d lines",
        len(folded.get("roots", [])),
        len(rendered.splitlines()),
    )

    if args.output:
        Path(args.output).write_text(rendered + "\n")
        _log.info("wrote %s", args.output)
    else:
        print(rendered)
