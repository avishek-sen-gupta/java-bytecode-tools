"""Bulk-load calltree input data from DuckDB into the dicts fw_calltree expects."""

import duckdb
from collections import defaultdict

from org.mojo.tools.calltree import CallSite


def load_callees(db: duckdb.DuckDBPyConnection) -> dict[str, list[str]]:
    """Return {caller_sig: [callee_sig, ...]} -- DISTINCT, PROJECT-ONLY callees.

    This must mirror buildcg's `callees` map exactly, because it is the same input to the same
    `build_graph`. Two ways it did not:

    DISTINCT: `invocation` has one row per call SITE, so a callee invoked four times appears
    four times, while the JSON `callees` is deduplicated. `callees` drives TRAVERSAL (which
    methods to walk); `callsites` drives the EDGES. Leave the duplicates in and a callee is
    walked once per call site AND its per-call-site edges are emitted on each walk -- N*N edges.

    PROJECT-ONLY: buildcg keeps a callee only when `projectSigs.contains(target)` -- a target
    that is itself a project method WITH A BODY. `invocation` holds every target, including JDK
    methods, so the DuckDB backend walked into java.lang.String while the JSON backend did not.
    A method has a body iff it has statements, hence the EXISTS. `callsites` stays unfiltered:
    library targets belong there, and are what make `filtered` leaves possible downstream.
    """
    rows = db.execute("""
        SELECT DISTINCT i.method_sig, i.target_sig
        FROM invocation i
        WHERE EXISTS (SELECT 1 FROM statement s WHERE s.method_sig = i.target_sig)
        ORDER BY i.method_sig, i.target_sig
        """).fetchall()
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
