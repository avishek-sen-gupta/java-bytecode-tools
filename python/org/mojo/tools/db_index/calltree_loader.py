"""Bulk-load calltree input data from DuckDB into the dicts fw_calltree expects."""

import duckdb
from collections import defaultdict

from org.mojo.tools.calltree import CallSite


def load_callees(db: duckdb.DuckDBPyConnection) -> dict[str, list[str]]:
    """Return {caller_sig: [callee_sig, ...]} -- DISTINCT callees, one entry each.

    `invocation` has one row per call SITE, so a callee invoked four times appears four
    times. The JSON `callees` map is deduplicated and this must match it: callees drives
    traversal (which methods to walk), while `callsites` drives the edges. Leave the
    duplicates in and a callee is walked once per call site, and its per-call-site edges
    are emitted on each walk -- N*N edges.
    """
    rows = db.execute(
        "SELECT DISTINCT method_sig, target_sig FROM invocation "
        "ORDER BY method_sig, target_sig"
    ).fetchall()
    result: dict[str, list[str]] = defaultdict(list)
    for caller, callee in rows:
        result[caller].append(callee)
    return dict(result)


def load_callsites(
    db: duckdb.DuckDBPyConnection,
) -> dict[str, dict[str, list[CallSite]]]:
    """Return {caller_sig: {callee_sig: [{stmtId, line}, ...]}} -- ONE ENTRY PER STATEMENT.

    A call site is an invoke statement, and the `invocation` table is already keyed on
    `stmt_id`. This used to be `MIN(s.line) GROUP BY (method_sig, target_sig)`, which
    collapsed every call site of a pair into a single line and dropped `stmt_id` entirely --
    the same collapse the JSON path carried, even though the DB had the right key all along.

    LEFT JOIN, not JOIN: a statement with no source line (synthetic or bridge) is still a
    real call site. `WHERE s.line > 0` dropped those outright. Line and stmtId are
    independent; either may be absent, and an absent one is an absent key.
    """
    rows = db.execute("""
        SELECT i.method_sig, i.target_sig, i.stmt_id, COALESCE(s.line, 0) AS line
        FROM invocation i
        LEFT JOIN statement s ON i.stmt_id = s.stmt_id
        ORDER BY i.method_sig, i.target_sig, i.stmt_id
        """).fetchall()
    result: dict[str, dict[str, list[CallSite]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for caller, callee, stmt_id, line in rows:
        site: CallSite = {}
        if stmt_id:
            site["stmtId"] = stmt_id
        if line > 0:
            site["line"] = line
        result[caller][callee].append(site)
    return {caller: dict(targets) for caller, targets in result.items()}


def load_method_lines(db: duckdb.DuckDBPyConnection) -> dict[str, dict[str, int]]:
    """Return {method_sig: {lineStart, lineEnd}} derived from statement line ranges."""
    rows = db.execute("""
        SELECT method_sig, MIN(line) AS line_start, MAX(line) AS line_end
        FROM statement
        WHERE line > 0
        GROUP BY method_sig
        """).fetchall()
    return {
        sig: {"lineStart": line_start, "lineEnd": line_end}
        for sig, line_start, line_end in rows
    }
