"""Render a calltree or frames flat {nodes, calls} output as an ASCII tree.

Pipeline:
  calltree ... | calltree-print
  frames  ...  | calltree-print
  calltree-print --input tree.json
"""

MAX_SHOWN_CALL_SITES = 8


def _make_label(node: dict, callsite_lines: list[int] = []) -> str:
    """Label a callee with every line it is invoked from.

    A callee invoked from several statements is drawn once, so the label carries all of its
    call-site lines. Long runs are elided with an explicit "+N more" rather than silently
    truncated -- jdtcore's worst caller invokes one callee 243 times.
    """
    base = node.get("class", "?") + "." + node.get("method", "?")
    if not callsite_lines:
        return base
    shown = callsite_lines[:MAX_SHOWN_CALL_SITES]
    suffix = ",".join(str(line) for line in shown)
    hidden = len(callsite_lines) - len(shown)
    if hidden > 0:
        suffix = suffix + f" (+{hidden} more)"
    return base + ":" + suffix


def _build_adjacency(
    calls: list[dict],
) -> dict[str, list[tuple[str, list[int], bool]]]:
    """caller → [(callee_sig, callsite_lines, is_cycle)], ONE entry per distinct callee.

    calltree emits one edge per invoke STATEMENT, so a callee invoked four times arrives as
    four edges. They are grouped here into a single child carrying all four lines: rendering
    one subtree per edge would redraw the callee's whole subtree once per call site, and that
    compounds with depth (16x at depth 2; jdtcore's worst caller repeats a callee 243 times).
    """
    normal = [c for c in calls if not c.get("filtered", False)]
    callers = dict.fromkeys(c["from"] for c in normal)
    return {
        caller: [
            (
                callee,
                sorted(
                    c.get("callSiteLine", 0)
                    for c in normal
                    if c["from"] == caller and c["to"] == callee
                    if c.get("callSiteLine", 0) > 0
                ),
                any(
                    bool(c.get("cycle"))
                    for c in normal
                    if c["from"] == caller and c["to"] == callee
                ),
            )
            for callee in dict.fromkeys(c["to"] for c in normal if c["from"] == caller)
        ]
        for caller in callers
    }


def _find_roots(node_sigs: set[str], calls: list[dict]) -> list[str]:
    has_incoming = {
        c["to"]
        for c in calls
        if not c.get("filtered", False) and not c.get("cycle", False)
    }
    return sorted(node_sigs - has_incoming)


def _render_subtree(
    sig: str,
    adj: dict[str, list[tuple[str, list[int], bool]]],
    nodes: dict[str, dict],
    prefix: str,
    is_last: bool,
    visited: set[str],
    callsite_lines: list[int],
    is_cycle: bool,
) -> list[str]:
    connector = "└── " if is_last else "├── "
    node = nodes.get(sig, {"class": "?", "method": "?"})
    label = _make_label(node, callsite_lines)
    if is_cycle:
        label = label + " [↻]"
    own_line = prefix + connector + label
    if is_cycle or sig in visited:
        return [own_line]

    visited = visited | {sig}
    children = adj.get(sig, [])
    child_prefix = prefix + ("    " if is_last else "│   ")
    child_lines = [
        line
        for i, (child_sig, child_site_lines, child_cycle) in enumerate(children)
        for line in _render_subtree(
            child_sig,
            adj,
            nodes,
            child_prefix,
            i == len(children) - 1,
            visited,
            child_site_lines,
            child_cycle,
        )
    ]
    return [own_line, *child_lines]


def _render_root(
    root_sig: str,
    adj: dict[str, list[tuple[str, list[int], bool]]],
    nodes: dict[str, dict],
) -> list[str]:
    """Render a single root node and its entire subtree."""
    node = nodes.get(root_sig, {"class": "?", "method": "?"})
    children = adj.get(root_sig, [])
    return [_make_label(node)] + [
        line
        for i, (child_sig, child_site_lines, child_cycle) in enumerate(children)
        for line in _render_subtree(
            child_sig,
            adj,
            nodes,
            "",
            i == len(children) - 1,
            {root_sig},
            child_site_lines,
            child_cycle,
        )
    ]


def render_flat(nodes: dict[str, dict], calls: list[dict]) -> list[str]:
    adj = _build_adjacency(calls)
    roots = _find_roots(set(nodes.keys()), calls)
    return [line for root_sig in roots for line in _render_root(root_sig, adj, nodes)]


def main() -> None:
    import argparse
    import json
    import sys
    from pathlib import Path

    parser = argparse.ArgumentParser(
        description="Render a calltree/frames flat graph as an ASCII tree."
    )
    parser.add_argument("--input", type=Path, help="Input JSON (default: stdin)")
    args = parser.parse_args()

    data = (
        json.loads(Path(args.input).read_text()) if args.input else json.load(sys.stdin)
    )

    nodes: dict[str, dict] = data.get("nodes", {})
    calls: list[dict] = data.get("calls", [])
    for line in render_flat(nodes, calls):
        print(line)


if __name__ == "__main__":
    main()
