"""Tests for callsite_compat.first_line — the scalar/list/dict-list compatibility shim.

buildcg's `callsites` value changed from a single scalar line, to a sorted list of lines, to a
sorted list of {stmtId, line} call-site objects (a call site is an invoke STATEMENT, not a
(callee, line) pair). `db_index/calltree_loader.load_callsites` still returns scalars, so
`first_line` must keep handling all three shapes correctly.
"""

from org.mojo.tools.callsite_compat import first_line


def test_first_line_of_list_returns_lowest() -> None:
    assert first_line([10, 20, 30]) == 10


def test_first_line_of_empty_list_returns_zero() -> None:
    assert first_line([]) == 0


def test_first_line_of_scalar_returns_it() -> None:
    assert first_line(42) == 42


def test_first_line_of_zero_returns_zero() -> None:
    assert first_line(0) == 0


def test_first_line_of_dict_list_returns_first_entrys_line() -> None:
    assert (
        first_line(
            [
                {"stmtId": "<A: void a()>#s0", "line": 10},
                {"stmtId": "<A: void a()>#s1", "line": 20},
            ]
        )
        == 10
    )


def test_first_line_of_dict_list_with_missing_line_returns_zero() -> None:
    assert first_line([{"stmtId": "<A: void a()>#s0"}]) == 0
