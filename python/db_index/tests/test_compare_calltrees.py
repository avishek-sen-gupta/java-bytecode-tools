"""Tests for compare_calltrees — the JSON-vs-DuckDB divergence detector.

It compared edges as {(from, to)} sets. A call site is an invoke STATEMENT, so that key
cannot see a call site being dropped: lose three of a pair's four call sites and the set is
unchanged. The tool whose whole job is catching divergence was blind to this exact class of
it -- the same way the original verification gate reported 161,821 = 161,821 while 7,906
call sites were vanishing.
"""

from org.mojo.tools.db_index.compare_calltrees import edge_key, edge_keys

A = "<com.example.A: void foo()>"
B = "<com.example.B: void bar()>"


def _edge(stmt: str, line: int) -> dict:
    return {"from": A, "to": B, "callSiteStmtId": stmt, "callSiteLine": line}


class TestEdgeIdentityIsTheStatement:
    def test_edge_key_includes_the_call_site_statement(self) -> None:
        assert edge_key(_edge(f"{A}#s22", 1639)) == (A, B, f"{A}#s22")

    def test_two_invokes_of_one_callee_are_two_distinct_edges(self) -> None:
        keys = edge_keys([_edge(f"{A}#s22", 1639), _edge(f"{A}#s308", 1808)])
        assert len(keys) == 2

    def test_a_dropped_call_site_is_detected(self) -> None:
        """The regression this tool exists to catch, and previously could not."""
        full = edge_keys(
            [
                _edge(f"{A}#s22", 1639),
                _edge(f"{A}#s308", 1808),
                _edge(f"{A}#s127", 1849),
            ]
        )
        collapsed = edge_keys([_edge(f"{A}#s22", 1639)])
        assert full - collapsed == {(A, B, f"{A}#s308"), (A, B, f"{A}#s127")}

    def test_unreachable_call_site_has_no_stmt_id_and_still_keys(self) -> None:
        assert edge_key({"from": A, "to": B, "callSiteLine": 1066}) == (A, B, "")
