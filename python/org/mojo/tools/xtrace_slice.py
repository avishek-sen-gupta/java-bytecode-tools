"""Slice an xtrace CFG envelope: expand refs, inter-slice to a sink, intra-slice by lines.

Consolidates xtrace_inter_slice, xtrace_intra_slice, and xtrace_expand_refs into one command.

Usage:
    xtrace ... > trace.json
    xtrace_slice [--from SPEC] [--to SPEC] [--expand-refs]
                 [--input trace.json] [--output sliced.json]

SPEC names trace nodes, in one of four forms:
    com.example.Foo                   any node of the class, sliced from method entry
    com.example.Foo:42                a node of the class whose body spans line 42
    com.example.Foo#bar               a node for the method bar
    '<com.example.Foo: void bar()>'   a node for exactly that signature
The line of the C:42 form also bounds the intra-method slice.

Execution order (when applicable):
    1. Expand refs  (--expand-refs)
    2. Navigate to --from subtree
    3. Prune / intra-slice to --to
"""

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import cast

from org.mojo.tools.method_spec import (
    LINE_SEPARATOR,
    METHOD_SEPARATOR,
    SIGNATURE_PREFIX,
    MethodSpec,
    SpecForm,
    parse_method_spec,
)
from org.mojo.tools.xtrace_types import MethodCFG, RawBlock, RawBlockEdge, RawTrap

_log = logging.getLogger(__name__)

# Fields describing the call, not the callee: an expanded body takes them from the ref
# node at the call site, never from the callee's own entry in refIndex.
_CALL_SITE_FIELDS = frozenset({"callSiteLine", "callSiteStmtId"})
_REPLACED_BODY_FIELDS = frozenset({"ref", "children"}) | _CALL_SITE_FIELDS

# ---------------------------------------------------------------------------
# Ref-expansion  (from xtrace_expand_refs)
# ---------------------------------------------------------------------------


def expand_refs(
    node: MethodCFG, index: dict[str, MethodCFG], path: frozenset[str] = frozenset()
) -> MethodCFG:
    """Return a copy of node with ref nodes replaced by their full expansion."""
    if node.get("ref", False):
        return _expand_ref_node(node, index, path)
    sig = node.get("methodSignature", "")
    new_path = path | {sig} if sig else path
    if "children" not in node:
        return cast(MethodCFG, dict(node))
    return cast(
        MethodCFG,
        {
            **node,
            "children": [expand_refs(c, index, new_path) for c in node["children"]],
        },
    )


def _expand_ref_node(
    node: MethodCFG, index: dict[str, MethodCFG], path: frozenset[str]
) -> MethodCFG:
    sig = node.get("methodSignature", "")
    if not sig or sig not in index or sig in path:
        return cast(MethodCFG, dict(node))
    full = index[sig]
    return cast(
        MethodCFG,
        {
            **{k: v for k, v in full.items() if k not in _REPLACED_BODY_FIELDS},
            **(
                {"callSiteLine": node["callSiteLine"]} if "callSiteLine" in node else {}
            ),
            **(
                {"callSiteStmtId": node["callSiteStmtId"]}
                if "callSiteStmtId" in node
                else {}
            ),
            "children": [
                expand_refs(c, index, path | {sig}) for c in full.get("children", [])
            ],
        },
    )


# ---------------------------------------------------------------------------
# Inter-slice pure functions  (from xtrace_inter_slice)
# ---------------------------------------------------------------------------


def collect_ref_signatures(node: MethodCFG) -> frozenset[str]:
    """Walk a subtree and return all methodSignature values where ref is true."""
    sig = node.get("methodSignature", "")
    refs = frozenset({sig}) if node.get("ref", False) and sig else frozenset()
    return refs | frozenset(
        s for child in node.get("children", []) for s in collect_ref_signatures(child)
    )


def index_full_tree(
    node: MethodCFG, signatures: frozenset[str]
) -> dict[str, MethodCFG]:
    """Walk the full tree, return {sig -> node} for signatures in the given set."""
    acc: dict[str, MethodCFG] = {}
    _index_walk(node, signatures, acc)
    return acc


def _index_walk(
    node: MethodCFG, signatures: frozenset[str], acc: dict[str, MethodCFG]
) -> None:
    sig = node.get("methodSignature", "")
    if (
        sig
        and sig in signatures
        and sig not in acc
        and not node.get("ref", False)
        and not node.get("cycle", False)
        and not node.get("filtered", False)
    ):
        acc[sig] = node
    for child in node.get("children", []):
        _index_walk(child, signatures, acc)


_NO_SPEC = MethodSpec(form=SpecForm.CLASS_AND_LINE, text="")


def _is_bare_class(text: str) -> bool:
    return bool(text) and not (
        text.startswith(SIGNATURE_PREFIX)
        or METHOD_SEPARATOR in text
        or LINE_SEPARATOR in text
    )


def parse_node_spec(text: str) -> MethodSpec:
    """method_spec's three forms, plus a bare class. Unlike calltree, a slice has always been
    able to start or stop at any node of a class, from method entry: line 0."""
    if _is_bare_class(text):
        return MethodSpec(
            form=SpecForm.CLASS_AND_LINE, text=text, class_name=text, line=0
        )
    return parse_method_spec(text)


def _spans(node: MethodCFG, line: int) -> bool:
    return line == 0 or node.get("lineStart", 0) <= line <= node.get("lineEnd", 0)


def matches(node: MethodCFG, spec: MethodSpec) -> bool:
    if spec.form == SpecForm.SIGNATURE:
        return node.get("methodSignature", "") == spec.signature
    if node.get("class", "") != spec.class_name:
        return False
    if spec.form == SpecForm.CLASS_AND_METHOD:
        return node.get("method", "") == spec.method_name
    return _spans(node, spec.line)


def spec_class(spec: MethodSpec) -> str:
    if spec.form == SpecForm.SIGNATURE:
        return class_from_signature(spec.signature)
    return spec.class_name


def find_subtree(tree: MethodCFG, spec: MethodSpec) -> list[MethodCFG]:
    """DFS search for first node matching spec. Returns [node] or []."""
    if matches(tree, spec):
        return [tree]
    return next(
        (
            result
            for child in tree.get("children", [])
            for result in [find_subtree(child, spec)]
            if result
        ),
        [],
    )


def prune_to_target(node: MethodCFG, spec: MethodSpec) -> list[MethodCFG]:
    """Return [node_with_pruned_children] if target is reachable, [] otherwise."""
    if matches(node, spec):
        return [{**node, "children": []}]
    pruned_children = [
        pruned
        for child in node.get("children", [])
        for pruned in prune_to_target(child, spec)
    ]
    if not pruned_children:
        return []
    return [{**node, "children": pruned_children}]


# ---------------------------------------------------------------------------
# Intra-slice pure functions  (from xtrace_intra_slice)
# ---------------------------------------------------------------------------


def class_from_signature(method_sig: str) -> str:
    """Extract the owning class from a method signature like '<pkg.Class: RetType method(args)>'."""
    return method_sig.split(":")[0].lstrip("<").strip()


def blocks_containing_line(blocks: list[RawBlock], line: int) -> frozenset[str]:
    """Return block IDs whose stmts contain the given source line."""
    return frozenset(
        block["id"]
        for block in blocks
        if any(stmt["line"] == line for stmt in block.get("stmts", []))
    )


def forward_reachable(
    start_blocks: frozenset[str], edges: list[RawBlockEdge]
) -> frozenset[str]:
    """BFS forward from start_blocks through edges; return all reachable block IDs."""
    visited: set[str] = set(start_blocks)
    queue = list(start_blocks)
    while queue:
        current = queue.pop()
        for edge in edges:
            if edge["fromBlock"] == current and edge["toBlock"] not in visited:
                visited.add(edge["toBlock"])
                queue.append(edge["toBlock"])
    return frozenset(visited)


def backward_reachable(
    start_blocks: frozenset[str], edges: list[RawBlockEdge]
) -> frozenset[str]:
    """BFS backward from start_blocks through reversed edges; return all reaching block IDs."""
    visited: set[str] = set(start_blocks)
    queue = list(start_blocks)
    while queue:
        current = queue.pop()
        for edge in edges:
            if edge["toBlock"] == current and edge["fromBlock"] not in visited:
                visited.add(edge["fromBlock"])
                queue.append(edge["fromBlock"])
    return frozenset(visited)


def slice_blocks(blocks: list[RawBlock], kept: frozenset[str]) -> list[RawBlock]:
    """Return blocks whose id is in kept, preserving order."""
    return [block for block in blocks if block["id"] in kept]


def slice_edges(edges: list[RawBlockEdge], kept: frozenset[str]) -> list[RawBlockEdge]:
    """Return edges where both fromBlock and toBlock are in kept."""
    return [
        edge for edge in edges if edge["fromBlock"] in kept and edge["toBlock"] in kept
    ]


def pruned_conditional_edges(
    original_edges: list[RawBlockEdge], kept: frozenset[str]
) -> list[RawBlockEdge]:
    """Return T/F labeled edges whose source is kept but target was removed by slicing."""
    return [
        e
        for e in original_edges
        if e.get("label") in ("T", "F")
        and e["fromBlock"] in kept
        and e["toBlock"] not in kept
    ]


def slice_traps(traps: list[RawTrap], kept: frozenset[str]) -> list[RawTrap]:
    """Return traps with any block overlap with kept, trimming block lists to intersection."""
    result: list[RawTrap] = []
    for trap in traps:
        covered = [b for b in trap["coveredBlocks"] if b in kept]
        handler_blocks = [b for b in trap["handlerBlocks"] if b in kept]
        if covered or handler_blocks:
            result.append(
                {**trap, "coveredBlocks": covered, "handlerBlocks": handler_blocks}
            )
    return result


def lines_in_kept_blocks(
    blocks: list[RawBlock], kept: frozenset[str]
) -> frozenset[int]:
    """Collect all source line numbers from blocks whose id is in kept."""
    return frozenset(
        stmt["line"]
        for block in blocks
        if block["id"] in kept
        for stmt in block.get("stmts", [])
    )


def slice_children(
    children: list[MethodCFG], kept_lines: frozenset[int]
) -> list[MethodCFG]:
    """Return children whose callSiteLine is in kept_lines."""
    return [child for child in children if child.get("callSiteLine", -1) in kept_lines]


def intra_slice(cfg: MethodCFG, from_line: int, to_line: int) -> MethodCFG:
    """Slice a MethodCFG to blocks on paths between from_line and to_line."""
    blocks: list[RawBlock] = cfg.get("blocks", [])
    edges: list[RawBlockEdge] = [
        e for e in cfg.get("edges", []) if e.get("kind") != "drilldown"
    ]

    from_blocks = blocks_containing_line(blocks, from_line)
    to_blocks = blocks_containing_line(blocks, to_line)

    if not from_blocks:
        from_blocks = frozenset({blocks[0]["id"]}) if blocks else frozenset()
    if not to_blocks:
        to_blocks = frozenset({blocks[-1]["id"]}) if blocks else frozenset()

    kept = forward_reachable(from_blocks, edges) & backward_reachable(to_blocks, edges)
    if not kept:
        kept = from_blocks

    method_label = f"{cfg.get('class', '?')}.{cfg.get('method', '?')}"
    for e in pruned_conditional_edges(cfg.get("edges", []), kept):
        _log.warning(
            "[pruned_branch] %s:%s — %s edge to %s removed (not on slice path)",
            method_label,
            e["fromBlock"],
            e.get("label"),
            e["toBlock"],
        )

    sliced_blocks = slice_blocks(blocks, kept)
    sliced_edges = slice_edges(cfg.get("edges", []), kept)
    sliced_traps = slice_traps(cfg.get("traps", []), kept)
    kept_lines = lines_in_kept_blocks(blocks, kept)
    sliced_children = slice_children(cfg.get("children", []), kept_lines)

    return cast(
        MethodCFG,
        {
            **cfg,
            "blocks": sliced_blocks,
            "edges": sliced_edges,
            "traps": sliced_traps,
            "children": sliced_children,
        },
    )


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def main() -> None:
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr, format="%(message)s")
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--input", type=Path, help="xtrace JSON file (default: stdin)")
    parser.add_argument("--output", type=Path, help="Output file (default: stdout)")
    parser.add_argument(
        "--from", dest="from_spec", default="", metavar="SPEC", help="Start node"
    )
    parser.add_argument(
        "--to", dest="to_spec", default="", metavar="SPEC", help="Sink node"
    )
    parser.add_argument(
        "--expand-refs",
        dest="expand_refs",
        action="store_true",
        help="Expand ref nodes before slicing",
    )
    args = parser.parse_args()

    try:
        from_spec = parse_node_spec(args.from_spec) if args.from_spec else _NO_SPEC
        to_spec = parse_node_spec(args.to_spec) if args.to_spec else _NO_SPEC
    except ValueError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)

    raw = args.input.read_text() if args.input else sys.stdin.read()
    envelope = json.loads(raw)
    trace = cast(MethodCFG, envelope["trace"])
    ref_index: dict[str, MethodCFG] = envelope.get("refIndex", {})

    # Step 1: expand refs
    if args.expand_refs:
        trace = expand_refs(trace, ref_index)
        ref_index = {}

    # Step 2: navigate to --from subtree
    if from_spec.text:
        results = find_subtree(trace, from_spec)
        if not results:
            print(f"Error: --from {from_spec.text} not found in trace", file=sys.stderr)
            sys.exit(1)
        trace = results[0]

    # Step 3: prune/slice to --to
    if to_spec.text:
        if matches(trace, to_spec):
            trace = intra_slice(trace, from_spec.line, to_spec.line)
            if not trace.get("blocks"):
                print(
                    f"Error: no path between line {from_spec.line} and {to_spec.line}",
                    file=sys.stderr,
                )
                sys.exit(1)
        else:
            pruned = prune_to_target(trace, to_spec)
            if not pruned:
                print(
                    f"Error: no path from {trace.get('methodSignature', '')}"
                    f" to {to_spec.text}",
                    file=sys.stderr,
                )
                sys.exit(1)
            trace = pruned[0]

    # Rebuild scoped refIndex
    ref_sigs = collect_ref_signatures(trace)
    scoped_ref_index = {sig: ref_index[sig] for sig in ref_sigs if sig in ref_index}

    # Build sliceParams (only include supplied/non-zero fields)
    slice_params: dict[str, str | int] = {}
    if from_spec.text:
        slice_params["fromClass"] = spec_class(from_spec)
    if from_spec.line:
        slice_params["fromLine"] = from_spec.line
    if to_spec.text:
        slice_params["toClass"] = spec_class(to_spec)
    if to_spec.line:
        slice_params["toLine"] = to_spec.line

    out: dict = {"trace": trace, "refIndex": scoped_ref_index}
    if slice_params:
        out = {"sliceParams": slice_params, **out}

    text = json.dumps(out, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text)
        print(f"Wrote to {args.output}", file=sys.stderr)
    else:
        print(text)


if __name__ == "__main__":
    main()
