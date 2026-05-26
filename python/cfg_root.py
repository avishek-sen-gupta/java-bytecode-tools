"""cfg-root: promote a cfg-index flat JSON to the { trace, refIndex } envelope.

Takes the flat ``{ "refIndex": { "<sig>": MethodCFG, ... } }`` output of
``cfg-index`` and produces the ``{ "trace": ..., "refIndex": ... }`` envelope
that ``xtrace-slice`` already knows how to consume.

Usage:
    cfg-root --from FQCN --from-method NAME   [--input path] [--output path]
    cfg-root --from FQCN --from-line   N      [--input path] [--output path]
"""

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import cast

from ftrace_types import MethodCFG

log = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Pure functions
# ---------------------------------------------------------------------------


def _matches_method(entry: MethodCFG, from_class: str, from_method: str) -> bool:
    return (
        entry.get("class", "") == from_class and entry.get("method", "") == from_method
    )


def _matches_line(entry: MethodCFG, from_class: str, from_line: int) -> bool:
    return entry.get("class", "") == from_class and entry.get(
        "lineStart", 0
    ) <= from_line <= entry.get("lineEnd", 0)


def find_root_sig(
    ref_index: dict[str, MethodCFG],
    from_class: str,
    from_method: str,
    from_line: int,
) -> str:
    """Return the signature whose entry matches class + method/line, or '' if absent.

    Args:
        ref_index:    flat index from cfg-index output
        from_class:   FQCN of the root class
        from_method:  method name (non-empty triggers name match)
        from_line:    source line (>0 triggers line-range match)
    """
    predicate = (
        (lambda sig, entry: _matches_method(entry, from_class, from_method))
        if from_method
        else (lambda sig, entry: _matches_line(entry, from_class, from_line))
    )
    return next(
        (sig for sig, entry in ref_index.items() if predicate(sig, entry)),
        "",
    )


def _ref_children_in_index(
    entry: MethodCFG, ref_index: dict[str, MethodCFG]
) -> list[str]:
    """Return sigs of children that are ref=True and present in ref_index."""
    return [
        child.get("methodSignature", "")
        for child in entry.get("children", [])
        if child.get("ref", False) and child.get("methodSignature", "") in ref_index
    ]


def collect_reachable(root_sig: str, ref_index: dict[str, MethodCFG]) -> frozenset[str]:
    """BFS from root_sig through ref=True children present in ref_index.

    Returns frozenset of all visited signatures (including root).
    Stops at children not in ref_index (external methods).
    """

    def _bfs(queue: list[str], visited: frozenset[str]) -> frozenset[str]:
        if not queue:
            return visited
        head, *tail = queue
        if head in visited:
            return _bfs(tail, visited)
        entry = ref_index.get(head)
        if entry is None:
            return _bfs(tail, visited)
        new_visited = visited | {head}
        new_children = _ref_children_in_index(entry, ref_index)
        return _bfs(tail + new_children, new_visited)

    return _bfs([root_sig], frozenset())


def build_envelope(
    root_sig: str,
    ref_index: dict[str, MethodCFG],
    from_class: str,
    from_line: int,
) -> dict:
    """Build the { trace, refIndex } envelope from a flat cfg-index.

    Args:
        root_sig:   signature of the root method
        ref_index:  full flat index (not mutated)
        from_class: FQCN stored in trace.fromClass
        from_line:  source line stored in trace.fromLine (0 if not given)
    """
    reachable = collect_reachable(root_sig, ref_index)
    trace = cast(
        MethodCFG,
        {
            **ref_index[root_sig],
            "fromClass": from_class,
            "fromLine": from_line,
        },
    )
    scoped_ref_index: dict[str, MethodCFG] = {
        sig: ref_index[sig] for sig in reachable if sig != root_sig
    }
    return {"trace": trace, "refIndex": scoped_ref_index}


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument(
        "--input", type=Path, help="cfg-index JSON file (default: stdin)"
    )
    parser.add_argument("--output", type=Path, help="Output file (default: stdout)")
    parser.add_argument(
        "--from",
        dest="from_class",
        metavar="FQCN",
        required=True,
        help="Root class FQCN",
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--from-method",
        dest="from_method",
        metavar="NAME",
        help="Root method name",
    )
    group.add_argument(
        "--from-line",
        dest="from_line",
        type=int,
        metavar="N",
        help="Source line within root class",
    )
    args = parser.parse_args()

    raw = args.input.read_text() if args.input else sys.stdin.read()
    data = json.loads(raw)
    ref_index: dict[str, MethodCFG] = data.get("refIndex", {})

    from_method: str = args.from_method or ""
    from_line: int = args.from_line or 0

    root_sig = find_root_sig(ref_index, args.from_class, from_method, from_line)
    if not root_sig:
        qualifier = f"method={from_method}" if from_method else f"line={from_line}"
        print(
            f"Error: no method found for class={args.from_class} {qualifier}",
            file=sys.stderr,
        )
        sys.exit(1)

    envelope = build_envelope(root_sig, ref_index, args.from_class, from_line)
    text = json.dumps(envelope, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text)
        log.info("Wrote to %s", args.output)
    else:
        print(text)


if __name__ == "__main__":
    main()
