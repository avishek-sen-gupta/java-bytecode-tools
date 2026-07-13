"""Tests for cfg_lookup.load_callgraph_index — the (class, method, line) -> callees index.

An absent line and an absent stmtId are ABSENT KEYS in buildcg's output, not the sentinels 0
and "". This index is keyed BY LINE, so a call site with no source line has nothing to be
indexed by: it must be skipped, not filed under line 0.
"""

import json
import pytest
from pathlib import Path

from cfg_lookup import load_callgraph_index

CALLER = "<com.example.A: void foo()>"
CALLEE = "<com.example.B: void bar()>"


def _write(tmp_path: Path, callsites: dict) -> Path:
    p = tmp_path / "cg.json"
    p.write_text(json.dumps({"callsites": callsites}))
    return p


class TestAbsentFields:
    def test_indexes_a_call_site_that_has_a_line(self, tmp_path: Path) -> None:
        path = _write(
            tmp_path, {CALLER: {CALLEE: [{"stmtId": f"{CALLER}#s3", "line": 15}]}}
        )
        index = load_callgraph_index(path)
        assert index[("com.example.A", "foo", 15)] == [("com.example.B", "bar")]

    def test_line_less_call_site_is_skipped_not_filed_under_line_zero(
        self, tmp_path: Path
    ) -> None:
        """A synthetic/bridge statement has a real stmtId but NO line. On jdtcore there are
        1,142 of them. Line 0 is not a source line."""
        path = _write(tmp_path, {CALLER: {CALLEE: [{"stmtId": f"{CALLER}#s8"}]}})
        index = load_callgraph_index(path)
        assert index == {}

    def test_unreachable_call_site_has_no_stmt_id_but_is_still_indexed_by_its_line(
        self, tmp_path: Path
    ) -> None:
        """No stmtId, but it DOES have a real line -- the two are independent."""
        path = _write(tmp_path, {CALLER: {CALLEE: [{"line": 1066}]}})
        index = load_callgraph_index(path)
        assert index[("com.example.A", "foo", 1066)] == [("com.example.B", "bar")]

    def test_two_invokes_on_one_line_are_two_entries(self, tmp_path: Path) -> None:
        path = _write(
            tmp_path,
            {
                CALLER: {
                    CALLEE: [
                        {"stmtId": f"{CALLER}#s3", "line": 10},
                        {"stmtId": f"{CALLER}#s4", "line": 10},
                    ]
                }
            },
        )
        index = load_callgraph_index(path)
        assert index[("com.example.A", "foo", 10)] == [
            ("com.example.B", "bar"),
            ("com.example.B", "bar"),
        ]


class TestStaleFile:
    def test_pre_schema_callgraph_raises_a_clear_error(self, tmp_path: Path) -> None:
        """Java gives 'callgraph.json predates the per-call-site schema... Run buildcg again.'
        This used to give a bare TypeError: 'int' object is not subscriptable."""
        path = _write(tmp_path, {CALLER: {CALLEE: [10, 20]}})
        with pytest.raises(ValueError, match="predates the per-call-site schema"):
            load_callgraph_index(path)
