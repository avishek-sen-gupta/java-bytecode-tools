#!/usr/bin/env python3
"""
calltree — forward and backward call graph traversal from a callgraph.json file.

Usage:
  Forward:       calltree -g PATH --from-class FQCN --from-method NAME [--pattern REGEX]...
  Backward:      calltree -g PATH --to-class FQCN --to-method NAME [--pattern REGEX]...
  Bidirectional: calltree -g PATH --from-class FQCN --from-method NAME \\
                          --to-class FQCN --to-method NAME [--pattern REGEX]...
"""

import argparse
import json
import re
import sys
from collections.abc import Mapping
from pathlib import Path

from org.mojo.tools.callsite_compat import first_line
from org.mojo.tools.node_types import NodeType


def extract_class(sig: str) -> str:
    m = re.match(r"<([^:]+):", sig)
    return m.group(1) if m else ""


def extract_method(sig: str) -> str:
    m = re.match(r"<[^:]+:[^)]+\b(\w+)\(", sig)
    return m.group(1) if m else ""


def _node_entry(sig: str, method_lines: dict[str, dict]) -> dict:
    cls = extract_class(sig)
    method = extract_method(sig)
    base: dict = {
        "node_type": NodeType.JAVA_METHOD,
        "class": cls,
        "method": method,
        "methodSignature": sig,
    }
    lines = method_lines.get(sig, {})
    if lines:
        line_start = lines.get("line_start", 0)
        line_end = lines.get("line_end", 0)
        base["lineStart"] = line_start
        base["lineEnd"] = line_end
    return base


def find_target_sig(cls: str, method: str, all_sigs: set[str]) -> str:
    """Return the first sig in all_sigs whose class matches cls and method name matches method."""
    entry_re = re.compile(rf"^<{re.escape(cls)}: .+\b{re.escape(method)}\(")
    return next((sig for sig in all_sigs if entry_re.match(sig)), "")


def build_graph(
    sig: str,
    cg: dict[str, list[str]],
    pat: re.Pattern,
    on_path: set[str],
    visited: set[str],
    nodes: dict[str, dict],
    calls: list[dict],
    callsites: Mapping[str, Mapping[str, int | list[int]]],
    method_lines: dict[str, dict],
    caller_sig: str,
    depth: int,
    stats: dict,
    max_depth: int = 0,
    scope_sigs: frozenset[str] = frozenset(),
) -> bool:
    """DFS from sig, populating nodes and calls in place.

    Returns True if sig (or any descendant) is in-scope.
    scope_sigs: if given, a node is in-scope only if it is in this set AND matches pat.
    """
    if max_depth > 0 and depth > max_depth:
        return False

    cls = extract_class(sig)
    in_scope = bool(cls and pat.search(cls))
    if in_scope and scope_sigs:
        in_scope = sig in scope_sigs

    if sig in on_path:
        callsite_line = (
            first_line(callsites.get(caller_sig, {}).get(sig, 0)) if caller_sig else 0
        )
        edge: dict = {"from": caller_sig, "to": sig, "cycle": True, "edge_info": {}}
        if callsite_line > 0:
            edge["callSiteLine"] = callsite_line
        calls.append(edge)
        print(f"[calltree] cycle detected at depth {depth}: {sig}", file=sys.stderr)
        return in_scope

    if not in_scope:
        if caller_sig:
            callsite_line = first_line(callsites.get(caller_sig, {}).get(sig, 0))
            edge = {"from": caller_sig, "to": sig, "filtered": True, "edge_info": {}}
            if callsite_line > 0:
                edge["callSiteLine"] = callsite_line
            calls.append(edge)
        return False

    if caller_sig:
        callsite_line = first_line(callsites.get(caller_sig, {}).get(sig, 0))
        edge = {"from": caller_sig, "to": sig, "edge_info": {}}
        if callsite_line > 0:
            edge["callSiteLine"] = callsite_line
        calls.append(edge)

    if sig in visited:
        return True

    visited.add(sig)
    nodes[sig] = _node_entry(sig, method_lines)

    stats["visited"] += 1
    if depth > stats["max_depth"]:
        stats["max_depth"] = depth
        print(
            f"[calltree] new max depth {depth} | visited {stats['visited']} | {sig}",
            file=sys.stderr,
        )
    elif stats["visited"] % 500 == 0:
        print(
            f"[calltree] visited {stats['visited']} nodes | max depth {stats['max_depth']}",
            file=sys.stderr,
        )

    on_path.add(sig)
    for callee in cg.get(sig, []):
        build_graph(
            callee,
            cg,
            pat,
            on_path,
            visited,
            nodes,
            calls,
            callsites,
            method_lines,
            sig,
            depth + 1,
            stats,
            max_depth,
            scope_sigs,
        )
    on_path.remove(sig)
    return True


def build_reverse_map(callees: dict[str, list[str]]) -> dict[str, list[str]]:
    """Invert callees → callers: {callee-sig: [caller-sig, ...]}."""
    result: dict[str, list[str]] = {}
    for caller, callee_list in callees.items():
        for callee in callee_list:
            result.setdefault(callee, []).append(caller)
    return result


def bfs_backward(
    target_sig: str,
    callers_map: dict[str, list[str]],
    max_depth: int,
    stop_at: str = "",
) -> set[str]:
    """BFS backward from target_sig up to max_depth hops.

    Returns reachable caller sigs (not including target_sig itself).
    If stop_at is given, that sig is included but its callers are not explored.
    """
    reachable: set[str] = set()
    frontier = {target_sig}
    for _ in range(max_depth):
        next_frontier: set[str] = set()
        for sig in frontier:
            for caller in callers_map.get(sig, []):
                if caller not in reachable and caller != target_sig:
                    reachable.add(caller)
                    if caller != stop_at:
                        next_frontier.add(caller)
        if not next_frontier:
            break
        frontier = next_frontier
    return reachable


def _dfs_chains(
    sig: str,
    target_sig: str,
    reachable: set[str],
    callees: dict[str, list[str]],
    path: list[str],
    results: list[list[str]],
    max_chains: int,
) -> None:
    if len(results) >= max_chains:
        return
    if sig == target_sig:
        results.append(list(path))
        return
    for callee in callees.get(sig, []):
        if callee == target_sig or callee in reachable:
            _dfs_chains(
                callee,
                target_sig,
                reachable,
                callees,
                path + [callee],
                results,
                max_chains,
            )
            if len(results) >= max_chains:
                return


def enumerate_chains(
    target_sig: str,
    reachable: set[str],
    callees: dict[str, list[str]],
    max_chains: int,
) -> list[list[str]]:
    """Enumerate distinct root→target chains. Roots = reachable sigs with no callers in reachable."""
    roots = [
        sig
        for sig in reachable
        if not any(sig in callees.get(other, []) for other in reachable)
    ]
    results: list[list[str]] = []
    for root in sorted(roots):
        if len(results) >= max_chains:
            break
        _dfs_chains(root, target_sig, reachable, callees, [root], results, max_chains)
    return results


def build_frames_graph(
    chains: list[list[str]],
    callsites: Mapping[str, Mapping[str, int | list[int]]],
    method_lines: dict[str, dict],
) -> tuple[dict[str, dict], list[dict]]:
    """Build flat nodes+calls from a list of [root, ..., target] sig chains."""
    all_sigs = {sig for chain in chains for sig in chain}
    nodes: dict[str, dict] = {sig: _node_entry(sig, method_lines) for sig in all_sigs}
    calls: list[dict] = []
    seen_edges: set[tuple[str, str]] = set()
    for chain in chains:
        for i in range(len(chain) - 1):
            caller = chain[i]
            callee = chain[i + 1]
            if (caller, callee) not in seen_edges:
                seen_edges.add((caller, callee))
                callsite_line = first_line(callsites.get(caller, {}).get(callee, 0))
                edge: dict = {"from": caller, "to": callee, "edge_info": {}}
                if callsite_line > 0:
                    edge["callSiteLine"] = callsite_line
                calls.append(edge)
    return nodes, calls


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--callgraph", "-g", type=Path, required=True, metavar="PATH")
    parser.add_argument("--from-class", dest="from_cls", metavar="FQCN")
    parser.add_argument("--from-method", dest="from_method", metavar="NAME")
    parser.add_argument("--to-class", dest="to_cls", metavar="FQCN")
    parser.add_argument("--to-method", dest="to_method", metavar="NAME")
    parser.add_argument(
        "--pattern",
        action="append",
        dest="patterns",
        metavar="REGEX",
        help="Regex to match in-scope class names (repeatable, ORed)",
    )
    parser.add_argument("--max-depth", type=int, default=0, metavar="N")
    parser.add_argument("--max-chains", type=int, default=50, metavar="N")
    parser.add_argument("--output", "-o", type=Path, metavar="PATH")
    args = parser.parse_args()

    forward = bool(args.from_cls and args.from_method)
    backward = bool(args.to_cls and args.to_method)

    if not forward and not backward:
        print(
            "ERROR: supply --from-class/--from-method (forward), "
            "--to-class/--to-method (backward), or both",
            file=sys.stderr,
        )
        sys.exit(1)
    if args.from_cls and not args.from_method:
        print("ERROR: --from-class requires --from-method", file=sys.stderr)
        sys.exit(1)
    if args.to_cls and not args.to_method:
        print("ERROR: --to-class requires --to-method", file=sys.stderr)
        sys.exit(1)

    with open(args.callgraph) as f:
        cg_data: dict = json.load(f)

    cg: dict[str, list[str]] = cg_data.get("callees", cg_data)
    callsites: dict[str, dict[str, int | list[int]]] = cg_data.get("callsites", {})
    method_lines: dict[str, dict] = cg_data.get("methodLines", {})
    callee_sigs = {sig for callee_list in cg.values() for sig in callee_list}
    all_sigs: set[str] = set(cg.keys()) | callee_sigs | set(method_lines.keys())

    pat = re.compile("|".join(args.patterns or [".*"]))

    if backward and not forward:
        # ── Backward-only ──────────────────────────────────────────────────────
        max_depth = args.max_depth if args.max_depth > 0 else 20
        target_sig = find_target_sig(args.to_cls, args.to_method, all_sigs)
        if not target_sig:
            print(
                f"ERROR: method '{args.to_method}' not found in '{args.to_cls}'",
                file=sys.stderr,
            )
            sys.exit(1)
        callers_map = build_reverse_map(cg)
        reachable = bfs_backward(target_sig, callers_map, max_depth)
        if not reachable:
            print(
                f"ERROR: no callers found for '{target_sig}' within depth {max_depth}",
                file=sys.stderr,
            )
            sys.exit(1)
        chains = enumerate_chains(target_sig, reachable, cg, args.max_chains)
        if not chains:
            print(
                f"ERROR: could not enumerate chains to '{target_sig}'", file=sys.stderr
            )
            sys.exit(1)
        nodes, calls = build_frames_graph(chains, callsites, method_lines)
        metadata: dict = {
            "tool": "calltree",
            "toClass": args.to_cls,
            "toMethod": args.to_method,
        }

    else:
        # ── Forward or bidirectional ───────────────────────────────────────────
        entry_sig = find_target_sig(args.from_cls, args.from_method, all_sigs)
        if not entry_sig:
            print(
                f"ERROR: method '{args.from_method}' not found in '{args.from_cls}'",
                file=sys.stderr,
            )
            sys.exit(1)

        scope_sigs: frozenset[str] = frozenset()
        if backward:
            # Bidirectional: pre-compute backward reachability from --to
            target_sig = find_target_sig(args.to_cls, args.to_method, all_sigs)
            if not target_sig:
                print(
                    f"ERROR: method '{args.to_method}' not found in '{args.to_cls}'",
                    file=sys.stderr,
                )
                sys.exit(1)
            bfs_depth = args.max_depth if args.max_depth > 0 else len(all_sigs)
            callers_map = build_reverse_map(cg)
            reachable = bfs_backward(target_sig, callers_map, bfs_depth)
            scope_sigs = frozenset(reachable | {target_sig, entry_sig})

        nodes_fwd: dict[str, dict] = {}
        calls_fwd: list[dict] = []
        stats: dict = {"visited": 0, "max_depth": 0}
        depth_msg = f" (max depth: {args.max_depth})" if args.max_depth else ""
        print(f"[calltree] starting DFS from {entry_sig}{depth_msg}", file=sys.stderr)
        sys.setrecursionlimit(10000)
        found = build_graph(
            entry_sig,
            cg,
            pat,
            set(),
            set(),
            nodes_fwd,
            calls_fwd,
            callsites,
            method_lines,
            "",
            0,
            stats,
            args.max_depth,
            scope_sigs,
        )
        print(
            f"[calltree] done | {len(nodes_fwd)} nodes | {len(calls_fwd)} edges"
            f" | max depth {stats['max_depth']}",
            file=sys.stderr,
        )
        if not found:
            print(
                f"ERROR: no methods matching '{' | '.join(args.patterns or ['.*'])}'"
                f" reachable from '{args.from_method}'",
                file=sys.stderr,
            )
            sys.exit(1)
        nodes, calls = nodes_fwd, calls_fwd

        if backward:
            metadata = {
                "tool": "calltree",
                "fromClass": args.from_cls,
                "fromMethod": args.from_method,
                "toClass": args.to_cls,
                "toMethod": args.to_method,
            }
        else:
            metadata = {
                "tool": "calltree",
                "entryClass": args.from_cls,
                "entryMethod": args.from_method,
                "root": entry_sig,
            }

    output = {"nodes": nodes, "calls": calls, "metadata": metadata}
    if args.output:
        args.output.write_text(json.dumps(output, indent=2) + "\n")
    else:
        json.dump(output, sys.stdout, indent=2)
        print()


if __name__ == "__main__":
    main()
