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
from typing import TypedDict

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
        "node_type": NodeType.JAVA_METHOD.value,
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


class CallSite(TypedDict, total=False):
    """One invoke statement. `line` and `stmtId` are independent -- either may be absent:
    an unreachable statement has no id, a synthetic/bridge statement has no line."""

    stmtId: str
    line: int


CallSites = Mapping[str, Mapping[str, list[CallSite]]]


def call_sites_of(callsites: CallSites, caller: str, callee: str) -> list[CallSite]:
    """The invoke statements by which `caller` calls `callee` -- one entry per call site.

    A callee with no recorded call site still yields ONE (empty) site, so it still gets an
    edge: this fixes edges, not reachability.
    """
    sites = callsites.get(caller, {}).get(callee, [])
    if not isinstance(sites, list) or (sites and not isinstance(sites[0], dict)):
        raise ValueError(
            "callgraph.json predates the per-call-site schema (callsites must map each "
            "callee to a LIST of {stmtId, line} objects, one per invoke statement). "
            "Run buildcg again to rebuild it."
        )
    return list(sites) if sites else [{}]


def _call_edge(caller_sig: str, sig: str, site: CallSite, **extra: bool) -> dict:
    """One edge for one invoke statement. Line and stmtId are independent: either can be
    absent (an unreachable statement has no id; a synthetic one has no line)."""
    edge: dict = {"from": caller_sig, "to": sig, **extra, "edge_info": {}}
    line = site.get("line", 0)
    if line > 0:
        edge["callSiteLine"] = line
    stmt_id = site.get("stmtId", "")
    if stmt_id:
        edge["callSiteStmtId"] = stmt_id
    return edge


def method_universe(cg_data: Mapping[str, object]) -> frozenset[str]:
    """Every method signature this call graph knows about — NOT just the ones that call something.

    `callees` is keyed by CALLER, so a method that calls nothing is absent from its keys. Any
    consumer that looks a method up by scanning those keys therefore cannot see a leaf method at
    all, and property getters are overwhelmingly leaves: `return this.field` has no invoke in it.
    That failure is silent and looks exactly like "no such method", which is the one thing it is
    not.

    So the universe is the union of four sources, each contributing something the others miss:
    `callees` keys (callers), the callee lists (leaves that someone calls), `methodLines` (every
    method whose body was scanned, leaf or not, called or not), and `seededFrom` (the CHA roots,
    which on a root-seeded graph is the authoritative statement of what was in scope).
    """
    universe: set[str] = set()
    # A pre-schema callgraph.json IS the callees map, with no wrapper keys at all — the same
    # fallback `cg_data.get("callees", cg_data)` makes everywhere else.
    callees = cg_data.get("callees")
    if callees is None and not ({"methodLines", "seededFrom"} & set(cg_data)):
        callees = cg_data
    if isinstance(callees, Mapping):
        universe.update(callees.keys())
        for targets in callees.values():
            if isinstance(targets, list):
                universe.update(targets)
    method_lines = cg_data.get("methodLines")
    if isinstance(method_lines, Mapping):
        universe.update(method_lines.keys())
    universe.update(seeded_from(cg_data))
    return frozenset(universe)


def seeded_from(cg_data: Mapping[str, object]) -> list[str]:
    """The roots this call graph's CHA was seeded from. EMPTY means whole-program.

    Absent key = whole-program, so every pre-existing callgraph.json stays valid.
    """
    roots = cg_data.get("seededFrom", [])
    return list(roots) if isinstance(roots, list) else []


def seeded_to(cg_data: Mapping[str, object]) -> list[str]:
    """The targets a backward slice was built for. Empty means the graph is not backward-sliced.

    `seededFrom` and `seededTo` are mutually exclusive -- a graph carries at most one of them.
    A `seededTo` graph holds PATH EDGES ONLY: edges that lie on some path to a target, not a
    method's full callee set.
    """
    targets = cg_data.get("seededTo", [])
    return list(targets) if isinstance(targets, list) else []


def assert_can_answer(cg_data: Mapping[str, object], root_sig: str) -> None:
    """Refuse a query this call graph cannot answer.

    A root-seeded graph holds only what its seed roots reach. Asking it about any other root
    returns well-formed, plausible, SILENTLY TRUNCATED output. Refuse loudly instead.

    The rule is membership in `seededFrom`, NOT reachability: a method CHA explored but which
    has no callees is absent from `callees`, and so is a method CHA never explored -- the two
    are indistinguishable in the output, so a reachability check silently passes the second.
    """
    targets = seeded_to(cg_data)
    if targets:
        raise ValueError(
            "this call graph is backward-sliced (seededTo) to\n  "
            + "\n  ".join(targets)
            + "\nIt holds path edges only, not full callee sets, so a forward query rooted at\n"
            f"  {root_sig}\n"
            "would silently omit real callees. Use calltree --to for a backward query, or "
            "re-run buildcg for a forward-capable graph."
        )

    roots = seeded_from(cg_data)
    if not roots or root_sig in roots:
        return
    raise ValueError(
        "this call graph is root-seeded from\n  "
        + "\n  ".join(roots)
        + f"\nIt cannot answer a query rooted at\n  {root_sig}\n"
        "Re-run buildcg with --from for that root, or without --from for a whole-program graph."
    )


def assert_not_backward_on_seeded(
    cg_data: Mapping[str, object], wants_backward: bool
) -> None:
    """Backward queries need a whole-program graph OR a `seededTo` backward slice: a
    `seededFrom`-rooted one only sees the callers its seed root reached, so `who calls X`
    would return a truncated, plausible answer.

    A `seededTo` graph is COMPLETE for any backward query rooted at a method it knows about:
    if M is in the slice, M reaches a target, so every caller of M also reaches that target and
    is in the slice too. A backward slice is exactly what a backward query wants, so it returns
    early rather than refusing.
    """
    if not wants_backward:
        return
    if seeded_to(cg_data):
        return
    roots = seeded_from(cg_data)
    if not roots:
        return
    raise SystemExit(
        "backward queries (--to-class/--to-method) need a whole-program call graph; "
        "this one is root-seeded from " + ", ".join(roots) + ". "
        "Re-run buildcg without --from."
    )


def build_graph(
    sig: str,
    cg: dict[str, list[str]],
    pat: re.Pattern,
    on_path: set[str],
    visited: set[str],
    nodes: dict[str, dict],
    calls: list[dict],
    callsites: CallSites,
    method_lines: dict[str, dict],
    caller_sig: str,
    depth: int,
    stats: dict,
    max_depth: int = 0,
    scope_sigs: frozenset[str] = frozenset(),
    call_site: CallSite = {},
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
        calls.append(_call_edge(caller_sig, sig, call_site, cycle=True))
        print(f"[calltree] cycle detected at depth {depth}: {sig}", file=sys.stderr)
        return in_scope

    if not in_scope:
        if caller_sig:
            calls.append(_call_edge(caller_sig, sig, call_site, filtered=True))
        return False

    if caller_sig:
        calls.append(_call_edge(caller_sig, sig, call_site))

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
        for site in call_sites_of(callsites, sig, callee):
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
                site,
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


BACKWARD_SLICE_NOTE = "backward slice — non-path calls omitted"


def _with_backward_slice_note(node: dict, backward_sliced: bool) -> dict:
    if not backward_sliced:
        return node
    return {**node, "note": BACKWARD_SLICE_NOTE}


def build_frames_graph(
    chains: list[list[str]],
    callsites: CallSites,
    method_lines: dict[str, dict],
    backward_sliced: bool = False,
) -> tuple[dict[str, dict], list[dict]]:
    """Build flat nodes+calls from a list of [root, ..., target] sig chains.

    One edge per invoke STATEMENT, so the dedup key is (caller, callee, stmtId): a chain
    that passes through a caller which invokes the callee four times yields four edges.

    `backward_sliced` announces, on every node, that only path edges to the target are
    present -- a node here can have real callees this graph omits, and a consumer rendering
    "children" must not present it as fully expanded.
    """
    all_sigs = {sig for chain in chains for sig in chain}
    nodes: dict[str, dict] = {
        sig: _with_backward_slice_note(_node_entry(sig, method_lines), backward_sliced)
        for sig in all_sigs
    }
    calls: list[dict] = []
    seen_edges: set[tuple[str, str, str]] = set()
    for chain in chains:
        for caller, callee in zip(chain, chain[1:]):
            for site in call_sites_of(callsites, caller, callee):
                key = (caller, callee, site.get("stmtId", ""))
                if key in seen_edges:
                    continue
                seen_edges.add(key)
                calls.append(_call_edge(caller, callee, site))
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
    callsites: CallSites = cg_data.get("callsites", {})
    method_lines: dict[str, dict] = cg_data.get("methodLines", {})
    callee_sigs = {sig for callee_list in cg.values() for sig in callee_list}
    all_sigs: set[str] = set(cg.keys()) | callee_sigs | set(method_lines.keys())

    pat = re.compile("|".join(args.patterns or [".*"]))

    try:
        output = _run_query(
            args, cg_data, cg, callsites, method_lines, all_sigs, pat, forward, backward
        )
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    if args.output:
        args.output.write_text(json.dumps(output, indent=2) + "\n")
    else:
        json.dump(output, sys.stdout, indent=2)
        print()


def _not_found_message(cls: str, method: str, cg_data: Mapping[str, object]) -> str:
    """The plain 'not found' message, unless the graph is root-seeded or backward-sliced -- in
    which case the common misuse is asking the graph a question its shape cannot answer, not a
    typo'd class/method. The method genuinely exists; the GRAPH doesn't have it. Say so, or the
    user hunts for a typo that isn't there.

    A `--from` root missing from a `seededTo` graph's `callees` keys is the COMMON case -- that
    graph holds path edges to its targets only, not a full forward index -- and `find_target_sig`
    fails before `assert_can_answer` ever runs, so this is the only place that failure is caught.
    """
    plain = f"ERROR: method '{method}' not found in '{cls}'"
    targets = seeded_to(cg_data)
    if targets:
        return (
            f"{plain} in this call graph.\n"
            "This call graph is backward-sliced (seededTo) to\n  "
            + "\n  ".join(targets)
            + "\nIt holds path edges only, not a full forward index, so it may not include "
            "your entry point. Re-run buildcg for a forward-capable graph."
        )
    roots = seeded_from(cg_data)
    if not roots:
        return plain
    return (
        f"{plain} in this call graph.\n"
        "This call graph is root-seeded from\n  "
        + "\n  ".join(roots)
        + "\nIt may not include your target method. Re-run buildcg with --from for that "
        "root, or without --from for a whole-program graph."
    )


def _run_query(
    args: argparse.Namespace,
    cg_data: Mapping[str, object],
    cg: dict[str, list[str]],
    callsites: CallSites,
    method_lines: dict[str, dict],
    all_sigs: set[str],
    pat: re.Pattern,
    forward: bool,
    backward: bool,
) -> dict:
    """Run the forward, backward, or bidirectional query and return the flat output graph.

    Raises ValueError for a seeded-graph refusal (assert_can_answer); exits directly (via
    sys.exit) for a not-found target, matching every other calltree CLI error.
    """
    assert_not_backward_on_seeded(
        cg_data, wants_backward=bool(args.to_cls or args.to_method)
    )

    if backward and not forward:
        # ── Backward-only ──────────────────────────────────────────────────────
        max_depth = args.max_depth if args.max_depth > 0 else 20
        target_sig = find_target_sig(args.to_cls, args.to_method, all_sigs)
        if not target_sig:
            print(
                _not_found_message(args.to_cls, args.to_method, cg_data),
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
        nodes, calls = build_frames_graph(
            chains, callsites, method_lines, backward_sliced=bool(seeded_to(cg_data))
        )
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
                _not_found_message(args.from_cls, args.from_method, cg_data),
                file=sys.stderr,
            )
            sys.exit(1)
        assert_can_answer(cg_data, entry_sig)

        scope_sigs: frozenset[str] = frozenset()
        if backward:
            # Bidirectional: pre-compute backward reachability from --to
            target_sig = find_target_sig(args.to_cls, args.to_method, all_sigs)
            if not target_sig:
                print(
                    _not_found_message(args.to_cls, args.to_method, cg_data),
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

    return {"nodes": nodes, "calls": calls, "metadata": metadata}


if __name__ == "__main__":
    main()
