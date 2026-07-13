"""cfg-root: promote a cfg-index flat JSON to the { trace, refIndex } envelope.

Takes the flat ``{ "refIndex": { "<sig>": MethodCFG, ... } }`` output of
``cfg-index`` and produces the ``{ "trace": ..., "refIndex": ... }`` envelope
that ``xtrace-slice`` already knows how to consume.

Usage:
    cfg-root --from FQCN --from-method NAME   [--input path] [--output path]
    cfg-root --from FQCN --from-method NAME   [--db path]    [--output path]
    cfg-root --from FQCN --from-line   N      [--input path] [--output path]
    cfg-root --from FQCN --from-line   N      [--db path]    [--output path]

Exactly one of --input (cfg-index JSON) or --db (DuckDB program model) must be
provided, or stdin is used when neither is given. --input and --db are mutually
exclusive.
"""

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import cast

import duckdb

from org.mojo.tools.xtrace_types import (
    MethodCFG,
    RawBlock,
    RawBlockEdge,
    RawStmt,
    RawTrap,
)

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
        (lambda entry: _matches_method(entry, from_class, from_method))
        if from_method
        else (lambda entry: _matches_line(entry, from_class, from_line))
    )
    return next(
        (sig for sig, entry in ref_index.items() if predicate(entry)),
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
    Stops at children absent from ref_index (external methods).
    """
    visited: set[str] = set()
    queue = [root_sig]
    while queue:
        sig = queue.pop()
        if sig in visited:
            continue
        entry = ref_index.get(sig, {})
        if not entry:
            continue
        visited.add(sig)
        queue.extend(_ref_children_in_index(entry, ref_index))
    return frozenset(visited)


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
# DB reconstruction
# ---------------------------------------------------------------------------


def _bfs_blocks(
    start: str, adj: dict[str, list[str]], stop_at: frozenset[str]
) -> list[str]:
    """BFS from start following adjacency; do not recurse into stop_at nodes (except start)."""
    visited: set[str] = set()
    queue = [start]
    while queue:
        node = queue.pop(0)
        if node in visited:
            continue
        visited.add(node)
        if node != start and node in stop_at:
            continue
        queue.extend(adj.get(node, []))
    return list(visited)


def _blocks_for(con: duckdb.DuckDBPyConnection, sig: str) -> list[RawBlock]:
    stmt_rows = con.execute(
        "SELECT block_id, line FROM statement WHERE method_sig = ? ORDER BY block_id, ordinal",
        [sig],
    ).fetchall()

    blocks_map: dict[str, list[RawStmt]] = {}
    for block_id, line in stmt_rows:
        blocks_map.setdefault(block_id, []).append(cast(RawStmt, {"line": line}))

    return [
        cast(RawBlock, {"id": bid, "stmts": stmts}) for bid, stmts in blocks_map.items()
    ]


def _edges_for(con: duckdb.DuckDBPyConnection, sig: str) -> list[RawBlockEdge]:
    trap_rows = con.execute(
        "SELECT handler_block_id, exception_type FROM cfg_trap WHERE method_sig = ?",
        [sig],
    ).fetchall()
    handler_to_type: dict[str, str] = {h: t for h, t in trap_rows}

    edge_rows = con.execute(
        "SELECT from_block_id, to_block_id, kind, label FROM cfg_block_edge WHERE method_sig = ?",
        [sig],
    ).fetchall()

    edges = []
    for from_block, to_block, kind, label in edge_rows:
        edge: dict = {"fromBlock": from_block, "toBlock": to_block}
        if label:
            edge["label"] = label
        if kind == "trap":
            edge["kind"] = "trap"
            if to_block in handler_to_type:
                edge["trapType"] = handler_to_type[to_block]
        edges.append(cast(RawBlockEdge, edge))
    return edges


def _traps_for(con: duckdb.DuckDBPyConnection, sig: str) -> list[RawTrap]:
    trap_rows = con.execute(
        "SELECT handler_block_id, exception_type FROM cfg_trap WHERE method_sig = ?",
        [sig],
    ).fetchall()
    covers_rows = con.execute(
        "SELECT handler_block_id, covered_block_id FROM cfg_trap_covers WHERE method_sig = ?",
        [sig],
    ).fetchall()
    normal_edge_rows = con.execute(
        "SELECT from_block_id, to_block_id FROM cfg_block_edge "
        "WHERE method_sig = ? AND kind = 'normal'",
        [sig],
    ).fetchall()

    covered_by: dict[str, list[str]] = {}
    for handler, covered in covers_rows:
        covered_by.setdefault(handler, []).append(covered)

    adj: dict[str, list[str]] = {}
    for frm, to in normal_edge_rows:
        adj.setdefault(frm, []).append(to)

    all_handlers = frozenset(h for h, _ in trap_rows)

    return [
        cast(
            RawTrap,
            {
                "handler": handler_id,
                "type": exc_type,
                "coveredBlocks": covered_by.get(handler_id, []),
                "handlerBlocks": _bfs_blocks(handler_id, adj, all_handlers),
            },
        )
        for handler_id, exc_type in trap_rows
    ]


def _sig_class(sig: str) -> str:
    """Extract FQCN from a SootUp method signature: '<com.A: void m()>' → 'com.A'."""
    return sig[1 : sig.index(":")].strip()


def _sig_method(sig: str) -> str:
    """Extract method name: '<com.A: void processOrder(int)>' → 'processOrder'."""
    after_colon = sig[sig.index(":") + 1 :].strip()
    before_paren = after_colon[: after_colon.index("(")]
    return before_paren.strip().split()[-1]


def _resolve_interface_impls(
    con: duckdb.DuckDBPyConnection, target_sig: str, known_sigs: frozenset[str]
) -> list[str]:
    """CHA resolution: find concrete implementations of an interface method in known_sigs.

    The bytecode dispatch target for interface calls is the interface method (e.g.
    OrderRepository.findById), not the concrete implementation (JdbcOrderRepository.findById).
    This resolves the interface call to all implementors present in known_sigs.

    The method suffix (': retType name(params)>') is identical across interface and
    concrete class, so we swap the class portion and check membership in known_sigs.
    """
    iface_class = _sig_class(target_sig)
    method_suffix = target_sig[target_sig.index(":") :]  # ': retType name(params)>'
    impl_rows = con.execute(
        "SELECT class_name FROM class_interface WHERE interface_name = ?",
        [iface_class],
    ).fetchall()
    return [
        candidate
        for (impl_class,) in impl_rows
        if (candidate := f"<{impl_class}{method_suffix}") in known_sigs
    ]


def _callees_ordered(
    con: duckdb.DuckDBPyConnection, sig: str, known_sigs: frozenset[str]
) -> list[tuple[str, str]]:
    """Return one entry per in-scope call site, in invocation-ordinal order, as (target_sig, call_block_id).

    The `invocation` table is keyed (stmt_id, target_sig) -- one row per call site, not per
    distinct callee -- so a callee invoked from two statements in the same method yields two
    entries here, matching the JSON call-graph's per-call-site `callsites` map. Callees present
    directly in known_sigs are included as-is. For callees absent from known_sigs (e.g. interface
    dispatch targets), CHA resolution via class_interface is attempted, which may expand one call
    site into multiple resolved implementors. Library / out-of-scope callees that resolve to
    nothing are omitted.

    `invoke_kind = 'dynamic'` (invokedynamic, e.g. string-concatenation bootstrap calls to
    `sootup.dummy.InvokeDynamic`) is excluded: SootUp's CHA algorithm -- which produces the JSON
    call-graph's `callsites` map -- never treats these as calls, so including them here would
    invent call sites the JSON side has no counterpart for.
    """
    rows = con.execute(
        "SELECT i.target_sig, s.block_id FROM invocation i "
        "JOIN statement s ON s.stmt_id = i.stmt_id "
        "WHERE s.method_sig = ? AND i.invoke_kind != 'dynamic' ORDER BY s.ordinal",
        [sig],
    ).fetchall()
    result = []
    for target_sig, block_id in rows:
        candidates = (
            [target_sig]
            if target_sig in known_sigs
            else _resolve_interface_impls(con, target_sig, known_sigs)
        )
        for candidate in candidates:
            result.append((candidate, block_id))
    return result


def _method_cfg_from_db(
    con: duckdb.DuckDBPyConnection, sig: str, known_sigs: frozenset[str]
) -> MethodCFG:
    row = con.execute(
        "SELECT class_name, method_name FROM method WHERE method_sig = ?", [sig]
    ).fetchone()
    class_name, method_name = (row[0], row[1]) if row else ("", "")

    line_row = con.execute(
        "SELECT MIN(line), MAX(line) FROM statement WHERE method_sig = ? AND line > 0",
        [sig],
    ).fetchone()
    line_start = (line_row[0] or 0) if line_row else 0
    line_end = (line_row[1] or 0) if line_row else 0

    real_blocks = _blocks_for(con, sig)
    real_edges = _edges_for(con, sig)

    # One row per call site (the invocation table is keyed (stmt_id, target_sig)), in
    # invocation-ordinal order. For each call site: in-scope/CHA-resolvable targets become
    # ref=True children, out-of-scope targets become filtered=True. Every call site gets its
    # own child AND its own synthetic drilldown block + edge, mirroring ForwardTracer's
    # buildMethodCFG -- which adds a ref block for every call site regardless of
    # classification, not just resolved ones. No dedup: a callee invoked from two call sites
    # (even the same target) yields two children, two blocks, two edges.
    #
    # `invoke_kind = 'dynamic'` (invokedynamic bootstrap calls, e.g. string concatenation) is
    # excluded: SootUp's CHA algorithm, which produces the JSON call-graph's `callsites` map,
    # never treats these as calls, so including them here would invent call sites with no
    # counterpart on the JSON side. See `_callees_ordered` for the same exclusion.
    call_sites = con.execute(
        "SELECT i.target_sig, s.block_id FROM invocation i "
        "JOIN statement s ON s.stmt_id = i.stmt_id "
        "WHERE s.method_sig = ? AND i.invoke_kind != 'dynamic' ORDER BY s.ordinal",
        [sig],
    ).fetchall()

    children: list[MethodCFG] = []
    synth_blocks: list[RawBlock] = []
    synth_edges: list[RawBlockEdge] = []
    first_block_id = real_blocks[0]["id"] if real_blocks else ""
    ref_index = 0
    for target_sig, call_block_id in call_sites:
        resolved = (
            [target_sig]
            if target_sig in known_sigs
            else _resolve_interface_impls(con, target_sig, known_sigs)
        )
        entries = [(t, True) for t in resolved] if resolved else [(target_sig, False)]
        for callee_sig, is_ref in entries:
            children.append(
                cast(
                    MethodCFG,
                    {
                        "methodSignature": callee_sig,
                        ("ref" if is_ref else "filtered"): True,
                        "callSiteLine": 0,
                    },
                )
            )

            ref_block_id = f"R{ref_index}"
            ref_index += 1
            synth_blocks.append(
                cast(
                    RawBlock,
                    {
                        "id": ref_block_id,
                        "methodSignature": callee_sig,
                        "class": _sig_class(callee_sig),
                        "method": _sig_method(callee_sig),
                        "kind": "drilldown",
                        "stmts": [],
                    },
                )
            )
            synth_edges.append(
                cast(
                    RawBlockEdge,
                    {
                        "fromBlock": call_block_id or first_block_id,
                        "toBlock": ref_block_id,
                        "kind": "drilldown",
                    },
                )
            )

    return cast(
        MethodCFG,
        {
            "class": class_name,
            "method": method_name,
            "methodSignature": sig,
            "lineStart": line_start,
            "lineEnd": line_end,
            "blocks": real_blocks + synth_blocks,
            "edges": real_edges + synth_edges,
            "traps": _traps_for(con, sig),
            "children": children,
        },
    )


def load_ref_index_from_db(db_path: Path) -> dict[str, MethodCFG]:
    """Reconstruct a refIndex from a DuckDB program model index.

    Builds MethodCFG entries from the statement, cfg_block_edge, cfg_trap,
    cfg_trap_covers, method, and invocation tables.
    """
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        sigs = frozenset(
            row[0]
            for row in con.execute(
                "SELECT DISTINCT method_sig FROM statement"
            ).fetchall()
        )
        return {sig: _method_cfg_from_db(con, sig, sigs) for sig in sigs}
    finally:
        con.close()


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    source_group = parser.add_mutually_exclusive_group()
    source_group.add_argument(
        "--input", type=Path, help="cfg-index JSON file (default: stdin)"
    )
    source_group.add_argument(
        "--db", type=Path, help="DuckDB program model index (alternative to --input)"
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

    if args.db:
        ref_index: dict[str, MethodCFG] = load_ref_index_from_db(args.db)
    else:
        raw = args.input.read_text() if args.input else sys.stdin.read()
        data = json.loads(raw)
        ref_index = data.get("refIndex", {})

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
