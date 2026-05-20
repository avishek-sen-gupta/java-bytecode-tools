"""Bulk-load calltree input data from DuckDB into the dicts fw_calltree expects."""

import duckdb
from collections import defaultdict


def load_callees(db: duckdb.DuckDBPyConnection) -> dict[str, list[str]]:
    """Return {caller_sig: [callee_sig, ...]} for every invocation in the DB."""
    rows = db.execute("SELECT method_sig, target_sig FROM invocation").fetchall()
    result: dict[str, list[str]] = defaultdict(list)
    for caller, callee in rows:
        result[caller].append(callee)
    return dict(result)


def load_callsites(db: duckdb.DuckDBPyConnection) -> dict[str, dict[str, int]]:
    """Return {caller_sig: {callee_sig: line}} using the call-site statement line."""
    rows = db.execute("""
        SELECT i.method_sig, i.target_sig, MIN(s.line) AS line
        FROM invocation i
        JOIN statement s ON i.stmt_id = s.stmt_id
        WHERE s.line > 0
        GROUP BY i.method_sig, i.target_sig
        """).fetchall()
    result: dict[str, dict[str, int]] = defaultdict(dict)
    for caller, callee, line in rows:
        result[caller][callee] = line
    return dict(result)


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
