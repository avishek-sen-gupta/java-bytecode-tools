"""Tests for cfg_lookup.load_callgraph_index — the (class, method, line) -> callees index.

An absent line and an absent stmtId are ABSENT KEYS in buildcg's output, not the sentinels 0
and "". This index is keyed BY LINE, so a call site with no source line has nothing to be
indexed by: it must be skipped, not filed under line 0.
"""

import json
import re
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


class TestSeededGraphGuard:
    """cfg-ui is inherently a whole-program browser: any class, any method, any drilldown link.
    A root-seeded callgraph.json only holds what its seed root reached -- handed one, every
    method outside that reachable set would render with zero call candidates and zero drilldown
    links, silently. load_callgraph_index must refuse outright, the same way it already refuses
    a pre-schema file (_validate_shape above).
    """

    def _write_seeded(self, tmp_path: Path, seeded_from: list[str]) -> Path:
        p = tmp_path / "cg.json"
        p.write_text(
            json.dumps({"seededFrom": seeded_from, "callsites": {CALLER: {CALLEE: []}}})
        )
        return p

    def test_root_seeded_callgraph_is_refused(self, tmp_path: Path) -> None:
        path = self._write_seeded(tmp_path, [CALLER])
        with pytest.raises(ValueError, match="root-seeded"):
            load_callgraph_index(path)

    def test_refusal_names_the_seed_root(self, tmp_path: Path) -> None:
        path = self._write_seeded(tmp_path, [CALLER])
        with pytest.raises(ValueError, match=re.escape(CALLER)):
            load_callgraph_index(path)

    def test_whole_program_callgraph_is_accepted(self, tmp_path: Path) -> None:
        """No seededFrom => whole-program => guards must not break today's use."""
        path = _write(tmp_path, {CALLER: {CALLEE: [{"line": 15}]}})
        index = load_callgraph_index(path)
        assert index[("com.example.A", "foo", 15)] == [("com.example.B", "bar")]


class TestRefusesABackwardSlicedGraph:
    """cfg-ui is a whole-program browser: any class, any method, any drilldown link. A
    `seededTo` graph holds path edges only, to targets cfg-ui knows nothing about -- every
    method outside those paths would render with zero call candidates, silently. Refuse
    outright, the same way a `seededFrom` root-seeded graph is refused above.
    """

    def _write_backward_sliced(self, tmp_path: Path, seeded_to: list[str]) -> Path:
        p = tmp_path / "cg.json"
        p.write_text(
            json.dumps({"seededTo": seeded_to, "callsites": {CALLER: {CALLEE: []}}})
        )
        return p

    def test_backward_sliced_callgraph_is_refused(self, tmp_path: Path) -> None:
        path = self._write_backward_sliced(tmp_path, [CALLER])
        with pytest.raises(ValueError, match="backward-sliced"):
            load_callgraph_index(path)


class TestNestedClassSourceLookup:
    def test_nested_class_resolves_to_top_level_file(self, tmp_path):
        from pathlib import Path
        from cfg_lookup import find_source_file

        pkg = tmp_path / "com" / "example"
        pkg.mkdir(parents=True)
        (pkg / "Outer.java").write_text("package com.example; class Outer { static class Inner {} }")
        found = find_source_file(tmp_path, "com.example.Outer$Inner")
        assert found.name == "Outer.java"

    def test_plain_class_still_resolves(self, tmp_path):
        from pathlib import Path
        from cfg_lookup import find_source_file

        pkg = tmp_path / "com" / "example"
        pkg.mkdir(parents=True)
        (pkg / "Outer.java").write_text("package com.example; class Outer {}")
        assert find_source_file(tmp_path, "com.example.Outer").name == "Outer.java"


class TestOverloadLinesForwardsClass:
    def test_overload_picker_is_scoped_to_the_requested_class(self, tmp_path):
        from cfg_lookup import find_overload_lines

        f = tmp_path / "Outer.java"
        f.write_text("class Outer { Outer(){} static class Inner { Inner(){} } }")
        # Inner has exactly one constructor; the picker must not also list Outer's.
        assert len(find_overload_lines(f, "Outer.Inner", "<init>")) == 1
