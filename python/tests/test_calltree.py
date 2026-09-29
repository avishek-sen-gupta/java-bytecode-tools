"""Tests for calltree.py — merged forward/backward call graph traversal."""

import json
import re

SIG_A = "<com.example.A: void foo()>"
SIG_B = "<com.example.B: void bar()>"
SIG_C = "<com.example.C: void baz()>"
SIG_D = "<com.example.D: void qux()>"

# NOTE: keys are snake_case — this is what Jackson SNAKE_CASE strategy produces.
METHOD_LINES = {
    SIG_A: {"line_start": 10, "line_end": 20},
    SIG_B: {"line_start": 30, "line_end": 40},
    SIG_C: {"line_start": 50, "line_end": 60},
    SIG_D: {"line_start": 70, "line_end": 80},
}


def _cg(edges: list[tuple[str, list[str]]]) -> dict[str, list[str]]:
    return dict(edges)


def _pat(pattern: str) -> re.Pattern:
    return re.compile(pattern)


class TestExtractClass:
    def test_extracts_class_from_sig(self):
        from org.mojo.tools.calltree import extract_class

        assert extract_class("<com.example.Foo: void bar()>") == "com.example.Foo"

    def test_returns_empty_for_invalid_sig(self):
        from org.mojo.tools.calltree import extract_class

        assert extract_class("not-a-sig") == ""


class TestExtractMethod:
    def test_extracts_method_name(self):
        from org.mojo.tools.calltree import extract_method

        assert extract_method("<com.example.Foo: void bar()>") == "bar"

    def test_extracts_method_from_complex_sig(self):
        from org.mojo.tools.calltree import extract_method

        assert (
            extract_method("<com.example.Foo: java.lang.String processOrder(int)>")
            == "processOrder"
        )

    def test_keeps_the_dollar_signs_of_synthetic_method_names(self):
        from org.mojo.tools.calltree import extract_method

        assert extract_method("<com.example.Foo: void lambda$bar$0()>") == (
            "lambda$bar$0"
        )
        assert extract_method("<com.example.Foo: int access$000(Foo)>") == "access$000"
        assert extract_method("<com.example.Foo: void <init>(int)>") == "init"

    def test_returns_empty_for_invalid_sig(self):
        from org.mojo.tools.calltree import extract_method

        assert extract_method("not-a-sig") == ""


class TestNodeEntry:
    def test_reads_snake_case_line_keys_from_method_lines(self):
        """_node_entry reads line_start/line_end (snake_case) from the JSON dict."""
        from org.mojo.tools.calltree import _node_entry

        node = _node_entry(SIG_A, METHOD_LINES)
        assert node["lineStart"] == 10
        assert node["lineEnd"] == 20

    def test_no_line_fields_when_sig_absent(self):
        from org.mojo.tools.calltree import _node_entry

        node = _node_entry(SIG_A, {})
        assert "lineStart" not in node
        assert "lineEnd" not in node

    def test_node_type_is_java_method(self):
        from org.mojo.tools.calltree import _node_entry

        node = _node_entry(SIG_A, {})
        assert node["node_type"] == "java_method"

    def test_class_and_method_fields(self):
        from org.mojo.tools.calltree import _node_entry

        node = _node_entry(SIG_A, {})
        assert node["class"] == "com.example.A"
        assert node["method"] == "foo"
        assert node["methodSignature"] == SIG_A

    def test_does_not_mutate_input(self):
        from org.mojo.tools.calltree import _node_entry

        method_lines = {SIG_A: {"line_start": 10, "line_end": 20}}
        original = {SIG_A: {"line_start": 10, "line_end": 20}}
        _node_entry(SIG_A, method_lines)
        assert method_lines == original


class TestMainResolvesAMethodSpec:
    """--from/--to take one self-contained spec, the same three forms as buildcg's --from."""

    OVERLOAD = "<com.example.A: int foo(int)>"
    LAMBDA = "<com.example.A: void lambda$foo$0()>"

    def _run(self, tmp_path, monkeypatch, capsys, *flags: str) -> dict:
        cg = tmp_path / "callgraph.json"
        cg.write_text(
            json.dumps(
                {
                    "callees": {SIG_A: [SIG_B], SIG_B: [SIG_C], self.LAMBDA: [SIG_D]},
                    "callsites": {},
                    "methodLines": {
                        **METHOD_LINES,
                        self.LAMBDA: {"line_start": 14, "line_end": 16},
                    },
                }
            )
        )
        monkeypatch.setattr("sys.argv", ["calltree", "--callgraph", str(cg), *flags])
        from org.mojo.tools.calltree import main

        main()
        return json.loads(capsys.readouterr().out)

    def _fails(self, tmp_path, monkeypatch, capsys, *flags: str) -> str:
        import pytest

        with pytest.raises(SystemExit) as exc_info:
            self._run(tmp_path, monkeypatch, capsys, *flags)
        assert exc_info.value.code != 0
        return capsys.readouterr().err

    def test_forward_from_class_and_method(self, tmp_path, monkeypatch, capsys):
        out = self._run(tmp_path, monkeypatch, capsys, "--from", "com.example.A#foo")
        assert out["metadata"] == {
            "tool": "calltree",
            "entryClass": "com.example.A",
            "entryMethod": "foo",
            "root": SIG_A,
        }
        assert set(out["nodes"]) == {SIG_A, SIG_B, SIG_C}

    def test_forward_from_exact_signature(self, tmp_path, monkeypatch, capsys):
        out = self._run(tmp_path, monkeypatch, capsys, "--from", SIG_B)
        assert out["metadata"]["root"] == SIG_B
        assert set(out["nodes"]) == {SIG_B, SIG_C}

    def test_forward_from_a_line_picks_the_innermost_body(
        self, tmp_path, monkeypatch, capsys
    ):
        enclosing = self._run(
            tmp_path, monkeypatch, capsys, "--from", "com.example.A:12"
        )
        assert enclosing["metadata"]["root"] == SIG_A
        in_lambda = self._run(
            tmp_path, monkeypatch, capsys, "--from", "com.example.A:15"
        )
        assert in_lambda["metadata"]["root"] == self.LAMBDA
        assert in_lambda["metadata"]["entryMethod"] == "lambda$foo$0"

    def test_backward_to_a_line(self, tmp_path, monkeypatch, capsys):
        out = self._run(tmp_path, monkeypatch, capsys, "--to", "com.example.C:55")
        assert out["metadata"] == {
            "tool": "calltree",
            "toClass": "com.example.C",
            "toMethod": "baz",
        }
        assert set(out["nodes"]) == {SIG_A, SIG_B, SIG_C}

    def test_bidirectional_metadata_is_derived_from_the_resolved_signatures(
        self, tmp_path, monkeypatch, capsys
    ):
        out = self._run(
            tmp_path, monkeypatch, capsys, "--from", SIG_A, "--to", "com.example.C#baz"
        )
        assert out["metadata"] == {
            "tool": "calltree",
            "fromClass": "com.example.A",
            "fromMethod": "foo",
            "toClass": "com.example.C",
            "toMethod": "baz",
        }

    def test_overloaded_name_fails_listing_the_candidates(
        self, tmp_path, monkeypatch, capsys
    ):
        cg = tmp_path / "callgraph.json"
        cg.write_text(
            json.dumps({"callees": {SIG_A: [], self.OVERLOAD: []}, "callsites": {}})
        )
        import pytest
        from org.mojo.tools.calltree import main

        monkeypatch.setattr(
            "sys.argv", ["calltree", "-g", str(cg), "--from", "com.example.A#foo"]
        )
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code != 0
        err = capsys.readouterr().err
        assert "ambiguous" in err and SIG_A in err and self.OVERLOAD in err

    def test_malformed_spec_fails_naming_the_forms(self, tmp_path, monkeypatch, capsys):
        err = self._fails(tmp_path, monkeypatch, capsys, "--from", "com.example.A")
        assert "'com.example.A' names no method" in err
        assert "Traceback" not in err

    def test_line_outside_every_body_is_not_found(self, tmp_path, monkeypatch, capsys):
        err = self._fails(tmp_path, monkeypatch, capsys, "--to", "com.example.A:99")
        assert "'com.example.A:99' not found" in err

    def test_neither_direction_fails_naming_both_flags(
        self, tmp_path, monkeypatch, capsys
    ):
        err = self._fails(tmp_path, monkeypatch, capsys)
        assert "--from" in err and "--to" in err

    def test_the_split_class_and_method_flags_are_gone(
        self, tmp_path, monkeypatch, capsys
    ):
        err = self._fails(
            tmp_path,
            monkeypatch,
            capsys,
            "--from-class",
            "com.example.A",
            "--from-method",
            "foo",
        )
        assert "unrecognized arguments" in err


class TestBuildGraph:
    def test_single_root_no_children_emits_node(self):
        from org.mojo.tools.calltree import build_graph

        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {},
            METHOD_LINES,
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )
        assert SIG_A in nodes
        assert nodes[SIG_A]["class"] == "com.example.A"
        assert nodes[SIG_A]["method"] == "foo"
        assert nodes[SIG_A]["lineStart"] == 10
        assert nodes[SIG_A]["lineEnd"] == 20

    def test_normal_call_edge_emitted(self):
        from org.mojo.tools.calltree import build_graph

        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B]), (SIG_B, [])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {SIG_A: {SIG_B: [{"stmtId": f"{SIG_A}#s3", "line": 15}]}},
            METHOD_LINES,
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )
        assert any(c["from"] == SIG_A and c["to"] == SIG_B for c in calls)

    def test_callsite_line_on_edge(self):
        from org.mojo.tools.calltree import build_graph

        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B]), (SIG_B, [])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {SIG_A: {SIG_B: [{"stmtId": f"{SIG_A}#s3", "line": 15}]}},
            METHOD_LINES,
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )
        edge = next(c for c in calls if c["from"] == SIG_A and c["to"] == SIG_B)
        assert edge["callSiteLine"] == 15

    def test_cycle_edge_flagged(self):
        from org.mojo.tools.calltree import build_graph

        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B]), (SIG_B, [SIG_A])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {},
            METHOD_LINES,
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )
        assert any(c.get("cycle") is True and c["to"] == SIG_A for c in calls)

    def test_out_of_scope_callee_emits_filtered_edge(self):
        from org.mojo.tools.calltree import build_graph

        sig_other = "<other.pkg.X: void run()>"
        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [sig_other])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {},
            {},
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )
        assert any(c.get("filtered") is True and c["to"] == sig_other for c in calls)
        assert sig_other not in nodes

    def test_deduplicated_nodes_via_visited(self):
        from org.mojo.tools.calltree import build_graph

        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B, SIG_C]), (SIG_B, [SIG_C]), (SIG_C, [])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {},
            METHOD_LINES,
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )
        assert list(nodes.keys()).count(SIG_C) == 1

    def test_no_linestart_when_method_lines_missing(self):
        from org.mojo.tools.calltree import build_graph

        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {},
            {},
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )
        assert "lineStart" not in nodes[SIG_A]

    def test_does_not_mutate_inputs(self):
        from org.mojo.tools.calltree import build_graph

        callsites_in = {SIG_A: {SIG_B: [{"stmtId": f"{SIG_A}#s3", "line": 15}]}}
        orig_callsites = {SIG_A: {SIG_B: [{"stmtId": f"{SIG_A}#s3", "line": 15}]}}
        method_lines_in = {SIG_A: {"line_start": 10, "line_end": 20}}
        orig_method_lines = {SIG_A: {"line_start": 10, "line_end": 20}}
        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B]), (SIG_B, [])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            callsites_in,
            method_lines_in,
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )
        assert callsites_in == orig_callsites
        assert method_lines_in == orig_method_lines

    def test_normal_edge_has_edge_info(self):
        from org.mojo.tools.calltree import build_graph

        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B]), (SIG_B, [])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {},
            METHOD_LINES,
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )
        edge = next(c for c in calls if c["from"] == SIG_A and c["to"] == SIG_B)
        assert edge["edge_info"] == {}

    def test_cycle_edge_has_edge_info(self):
        from org.mojo.tools.calltree import build_graph

        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B]), (SIG_B, [SIG_A])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {},
            METHOD_LINES,
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )
        cycle_edge = next(c for c in calls if c.get("cycle") is True)
        assert cycle_edge["edge_info"] == {}

    def test_filtered_edge_has_edge_info(self):
        from org.mojo.tools.calltree import build_graph

        sig_other = "<other.pkg.X: void run()>"
        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [sig_other])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {},
            {},
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )
        filtered_edge = next(c for c in calls if c.get("filtered") is True)
        assert filtered_edge["edge_info"] == {}


SIG_MAIN = "<com.example.App: void main(String[])>"
SIG_SVC = "<com.example.Svc: void handle()>"
SIG_DAO = "<com.example.Dao: void save()>"
SIG_UTIL = "<com.example.Util: int compute()>"

# NOTE: backward mode functions read method_lines — keys are snake_case
METHOD_LINES_BACK = {
    SIG_MAIN: {"line_start": 5, "line_end": 15},
    SIG_SVC: {"line_start": 20, "line_end": 40},
    SIG_DAO: {"line_start": 50, "line_end": 70},
    SIG_UTIL: {"line_start": 80, "line_end": 90},
}

CALLEES = {
    SIG_MAIN: [SIG_SVC, SIG_UTIL],
    SIG_SVC: [SIG_DAO],
}

CALLSITES = {
    SIG_MAIN: {
        SIG_SVC: [{"stmtId": f"{SIG_MAIN}#s2", "line": 10}],
        SIG_UTIL: [{"stmtId": f"{SIG_MAIN}#s7", "line": 12}],
    },
    SIG_SVC: {SIG_DAO: [{"stmtId": f"{SIG_SVC}#s4", "line": 35}]},
}


class TestBuildReverseMap:
    def test_inverts_callees(self):
        from org.mojo.tools.calltree import build_reverse_map

        callers = build_reverse_map(CALLEES)
        assert SIG_MAIN in callers.get(SIG_SVC, [])
        assert SIG_MAIN in callers.get(SIG_UTIL, [])
        assert SIG_SVC in callers.get(SIG_DAO, [])

    def test_root_has_no_entry(self):
        from org.mojo.tools.calltree import build_reverse_map

        callers = build_reverse_map(CALLEES)
        assert SIG_MAIN not in callers

    def test_does_not_mutate_input(self):
        from org.mojo.tools.calltree import build_reverse_map

        original = {SIG_MAIN: [SIG_SVC]}
        build_reverse_map(original)
        assert original == {SIG_MAIN: [SIG_SVC]}

    def test_empty_input(self):
        from org.mojo.tools.calltree import build_reverse_map

        assert build_reverse_map({}) == {}


class TestBfsBackward:
    def test_finds_reachable_callers(self):
        from org.mojo.tools.calltree import bfs_backward

        callers_map = {SIG_SVC: [SIG_MAIN], SIG_DAO: [SIG_SVC]}
        reachable = bfs_backward(SIG_DAO, callers_map, max_depth=10)
        assert SIG_SVC in reachable
        assert SIG_MAIN in reachable

    def test_stops_at_max_depth(self):
        from org.mojo.tools.calltree import bfs_backward

        callers_map = {SIG_SVC: [SIG_MAIN], SIG_DAO: [SIG_SVC]}
        reachable = bfs_backward(SIG_DAO, callers_map, max_depth=1)
        assert SIG_SVC in reachable
        assert SIG_MAIN not in reachable

    def test_stops_at_from_sig(self):
        """stop_at halts traversal at that node but includes it in the reachable set."""
        from org.mojo.tools.calltree import bfs_backward

        callers_map = {SIG_SVC: [SIG_MAIN], SIG_DAO: [SIG_SVC]}
        reachable = bfs_backward(SIG_DAO, callers_map, max_depth=10, stop_at=SIG_SVC)
        assert SIG_SVC in reachable
        assert SIG_MAIN not in reachable

    def test_target_not_in_reachable(self):
        from org.mojo.tools.calltree import bfs_backward

        callers_map = {SIG_DAO: [SIG_SVC]}
        reachable = bfs_backward(SIG_DAO, callers_map, max_depth=10)
        assert SIG_DAO not in reachable

    def test_finds_direct_caller(self):
        from org.mojo.tools.calltree import bfs_backward

        callers_map = {SIG_DAO: [SIG_SVC]}
        result = bfs_backward(SIG_DAO, callers_map, max_depth=20)
        assert SIG_SVC in result


class TestEnumerateChains:
    def test_single_chain(self):
        from org.mojo.tools.calltree import enumerate_chains

        reachable = {SIG_MAIN, SIG_SVC}
        chains = enumerate_chains(SIG_DAO, reachable, CALLEES, max_chains=10)
        assert len(chains) == 1
        assert chains[0] == [SIG_MAIN, SIG_SVC, SIG_DAO]

    def test_multiple_entry_points(self):
        from org.mojo.tools.calltree import enumerate_chains

        callees = {SIG_MAIN: [SIG_SVC], SIG_SVC: [SIG_DAO], SIG_UTIL: [SIG_DAO]}
        reachable = {SIG_MAIN, SIG_SVC, SIG_UTIL}
        chains = enumerate_chains(SIG_DAO, reachable, callees, max_chains=10)
        assert len(chains) == 2

    def test_respects_max_chains(self):
        from org.mojo.tools.calltree import enumerate_chains

        callees = {SIG_MAIN: [SIG_SVC], SIG_SVC: [SIG_DAO], SIG_UTIL: [SIG_DAO]}
        reachable = {SIG_MAIN, SIG_SVC, SIG_UTIL}
        chains = enumerate_chains(SIG_DAO, reachable, callees, max_chains=1)
        assert len(chains) == 1

    def test_unreachable_node_excluded(self):
        from org.mojo.tools.calltree import enumerate_chains

        # reachable set does not include SIG_DAO, so chains should not contain it
        reachable = {SIG_MAIN, SIG_SVC}
        callees = {SIG_MAIN: [SIG_SVC], SIG_SVC: [SIG_DAO]}
        chains = enumerate_chains(SIG_SVC, reachable, callees, max_chains=50)
        all_sigs = {sig for chain in chains for sig in chain}
        assert SIG_DAO not in all_sigs


class TestBuildFramesGraph:
    def test_nodes_include_all_sigs_in_chains(self):
        from org.mojo.tools.calltree import build_frames_graph

        nodes, calls = build_frames_graph(
            [[SIG_MAIN, SIG_SVC, SIG_DAO]], CALLSITES, METHOD_LINES_BACK
        )
        assert SIG_MAIN in nodes
        assert SIG_SVC in nodes
        assert SIG_DAO in nodes

    def test_calls_include_edges_with_callsite_lines(self):
        from org.mojo.tools.calltree import build_frames_graph

        nodes, calls = build_frames_graph(
            [[SIG_MAIN, SIG_SVC, SIG_DAO]], CALLSITES, METHOD_LINES_BACK
        )
        svc_edge = next(
            c for c in calls if c["from"] == SIG_MAIN and c["to"] == SIG_SVC
        )
        assert svc_edge["callSiteLine"] == 10
        dao_edge = next(c for c in calls if c["from"] == SIG_SVC and c["to"] == SIG_DAO)
        assert dao_edge["callSiteLine"] == 35

    def test_node_has_line_metadata(self):
        from org.mojo.tools.calltree import build_frames_graph

        nodes, calls = build_frames_graph(
            [[SIG_MAIN, SIG_SVC, SIG_DAO]], CALLSITES, METHOD_LINES_BACK
        )
        assert nodes[SIG_DAO]["lineStart"] == 50
        assert nodes[SIG_DAO]["lineEnd"] == 70

    def test_no_duplicate_nodes(self):
        from org.mojo.tools.calltree import build_frames_graph

        chains = [[SIG_MAIN, SIG_SVC, SIG_DAO], [SIG_UTIL, SIG_SVC, SIG_DAO]]
        nodes, calls = build_frames_graph(chains, CALLSITES, METHOD_LINES_BACK)
        assert list(nodes.keys()).count(SIG_SVC) == 1

    def test_node_type_is_java_method(self):
        from org.mojo.tools.calltree import build_frames_graph

        nodes, calls = build_frames_graph(
            [[SIG_MAIN, SIG_SVC, SIG_DAO]], CALLSITES, METHOD_LINES_BACK
        )
        assert nodes[SIG_MAIN]["node_type"] == "java_method"

    def test_edge_has_edge_info(self):
        from org.mojo.tools.calltree import build_frames_graph

        nodes, calls = build_frames_graph(
            [[SIG_MAIN, SIG_SVC, SIG_DAO]], CALLSITES, METHOD_LINES_BACK
        )
        for edge in calls:
            assert edge["edge_info"] == {}

    def test_empty_chains_returns_empty(self):
        from org.mojo.tools.calltree import build_frames_graph

        nodes, calls = build_frames_graph([], {}, {})
        assert nodes == {}
        assert calls == []

    def test_does_not_mutate_inputs(self):
        from org.mojo.tools.calltree import build_frames_graph

        chains = [[SIG_MAIN, SIG_SVC, SIG_DAO]]
        callsites_copy = dict(CALLSITES)
        method_lines_copy = dict(METHOD_LINES_BACK)
        build_frames_graph(chains, callsites_copy, method_lines_copy)
        assert callsites_copy == dict(CALLSITES)
        assert method_lines_copy == dict(METHOD_LINES_BACK)


class TestBuildGraphScopeFilter:
    def test_scope_sigs_excludes_nodes_outside_set(self):
        from org.mojo.tools.calltree import build_graph

        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B, SIG_D]), (SIG_B, [SIG_C]), (SIG_C, []), (SIG_D, [])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {},
            METHOD_LINES,
            "",
            0,
            {"visited": 0, "max_depth": 0},
            scope_sigs=frozenset({SIG_A, SIG_B, SIG_C}),
        )
        assert SIG_A in nodes
        assert SIG_B in nodes
        assert SIG_C in nodes
        assert SIG_D not in nodes

    def test_scope_sigs_emits_filtered_edge_for_excluded_node(self):
        from org.mojo.tools.calltree import build_graph

        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_D]), (SIG_D, [])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {},
            METHOD_LINES,
            "",
            0,
            {"visited": 0, "max_depth": 0},
            scope_sigs=frozenset({SIG_A}),
        )
        assert any(c.get("filtered") and c["to"] == SIG_D for c in calls)

    def test_empty_scope_sigs_includes_all_pattern_matching_nodes(self):
        from org.mojo.tools.calltree import build_graph

        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B, SIG_C]), (SIG_B, []), (SIG_C, [])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {},
            METHOD_LINES,
            "",
            0,
            {"visited": 0, "max_depth": 0},
            scope_sigs=frozenset(),
        )
        assert SIG_A in nodes
        assert SIG_B in nodes
        assert SIG_C in nodes


def _site(sig: str, n: int, line: int) -> dict:
    return {"stmtId": f"{sig}#s{n}", "line": line}


class TestPerCallSiteEdges:
    """A call site is an invoke STATEMENT. Four invokes of one callee are four edges.

    calltree used to iterate `callees` -- a list deduplicated to one entry per
    (caller, callee) pair -- so it could not emit more than one edge per pair no matter
    what the line said. The call sites were in `callsites` the whole time; it iterated
    the wrong map. Measured on jdtcore: 96,095 pairs vs 169,928 real call sites.
    """

    def test_four_invokes_of_one_callee_yield_four_edges(self):
        from org.mojo.tools.calltree import build_graph

        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B]), (SIG_B, [])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {
                SIG_A: {
                    SIG_B: [
                        _site(SIG_A, 22, 1639),
                        _site(SIG_A, 308, 1808),
                        _site(SIG_A, 127, 1849),
                        _site(SIG_A, 173, 1881),
                    ]
                }
            },
            METHOD_LINES,
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )
        edges = [c for c in calls if c["from"] == SIG_A and c["to"] == SIG_B]
        assert len(edges) == 4
        assert sorted(e["callSiteLine"] for e in edges) == [1639, 1808, 1849, 1881]
        assert len({e["callSiteStmtId"] for e in edges}) == 4

    def test_each_edge_carries_its_own_statements_line_not_the_minimum(self):
        """The assertion the collapsed model could not make."""
        from org.mojo.tools.calltree import build_graph

        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B]), (SIG_B, [])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {SIG_A: {SIG_B: [_site(SIG_A, 22, 1639), _site(SIG_A, 308, 1808)]}},
            METHOD_LINES,
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )
        by_stmt = {
            c["callSiteStmtId"]: c["callSiteLine"] for c in calls if c["to"] == SIG_B
        }
        assert by_stmt == {f"{SIG_A}#s22": 1639, f"{SIG_A}#s308": 1808}

    def test_repeated_callee_does_not_walk_its_subtree_more_than_once(self):
        """Four edges must NOT mean four subtree walks. jdtcore's worst pair has 243
        call sites; walking the subtree 243 times, compounding with depth, is a hang."""
        from org.mojo.tools.calltree import build_graph

        nodes, calls, stats = {}, [], {"visited": 0, "max_depth": 0}
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B]), (SIG_B, [SIG_C]), (SIG_C, [])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {SIG_A: {SIG_B: [_site(SIG_A, i, 100 + i) for i in range(4)]}},
            METHOD_LINES,
            "",
            0,
            stats,
        )
        assert len([c for c in calls if c["to"] == SIG_B]) == 4
        # B->C walked exactly once, not four times
        assert len([c for c in calls if c["to"] == SIG_C]) == 1
        assert stats["visited"] == 3

    def test_callee_with_no_recorded_call_site_still_yields_one_edge(self):
        """Reachability must not change. This fixes edges, not the call graph."""
        from org.mojo.tools.calltree import build_graph

        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B]), (SIG_B, [])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {},
            METHOD_LINES,
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )
        assert len([c for c in calls if c["to"] == SIG_B]) == 1
        assert SIG_B in nodes

    def test_unreachable_call_site_omits_stmt_id_but_still_emits_an_edge(self):
        from org.mojo.tools.calltree import build_graph

        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B]), (SIG_B, [])]),
            _pat("com.example"),
            set(),
            set(),
            nodes,
            calls,
            {SIG_A: {SIG_B: [{"line": 1066}]}},
            METHOD_LINES,
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )
        edge = next(c for c in calls if c["to"] == SIG_B)
        assert edge["callSiteLine"] == 1066
        assert "callSiteStmtId" not in edge


class TestSeededGraphGuard:
    """A root-seeded callgraph.json has the SAME schema as a whole-program one but answers
    FEWER questions. Fed a query it cannot answer, it would return well-formed, plausible,
    SILENTLY TRUNCATED output -- the exact trap that got the optional --call-graph fallback
    deleted (33a95a7). It must fail loudly instead.

    The rule is 'root must appear VERBATIM in seededFrom', not 'root must be reachable'.
    A method CHA explored but which has no callees is absent from `callees` -- and so is a
    method CHA never explored. The two are indistinguishable in the output, so a reachability
    check would silently pass the second case.
    """

    def test_absent_seeded_from_means_whole_program(self) -> None:
        from org.mojo.tools.calltree import seeded_from

        assert seeded_from({"callees": {}}) == []

    def test_seeded_from_is_read(self) -> None:
        from org.mojo.tools.calltree import seeded_from

        assert seeded_from({"seededFrom": [SIG_A], "callees": {}}) == [SIG_A]

    def test_whole_program_graph_answers_any_root(self) -> None:
        from org.mojo.tools.calltree import assert_can_answer

        assert_can_answer({"callees": {}}, SIG_B)  # must not raise

    def test_seeded_graph_answers_its_own_root(self) -> None:
        from org.mojo.tools.calltree import assert_can_answer

        assert_can_answer(
            {"seededFrom": [SIG_A], "callees": {}}, SIG_A
        )  # must not raise

    def test_seeded_graph_REFUSES_a_different_root(self) -> None:
        import pytest
        from org.mojo.tools.calltree import assert_can_answer

        with pytest.raises(ValueError, match="root-seeded"):
            assert_can_answer({"seededFrom": [SIG_A], "callees": {}}, SIG_B)

    def test_refusal_names_both_roots_and_the_fix(self) -> None:
        import pytest
        from org.mojo.tools.calltree import assert_can_answer

        with pytest.raises(ValueError) as e:
            assert_can_answer({"seededFrom": [SIG_A], "callees": {}}, SIG_B)
        msg = str(e.value)
        assert SIG_A in msg and SIG_B in msg and "buildcg" in msg

    def test_a_root_that_is_merely_REACHABLE_is_still_refused(self) -> None:
        """The unsound rule this guard deliberately rejects. SIG_B is reachable from SIG_A,
        but the graph was not seeded from SIG_B, so it cannot be trusted to hold SIG_B's
        full callee set."""
        import pytest
        from org.mojo.tools.calltree import assert_can_answer

        cg = {"seededFrom": [SIG_A], "callees": {SIG_A: [SIG_B]}}
        with pytest.raises(ValueError, match="root-seeded"):
            assert_can_answer(cg, SIG_B)


class TestBackwardQueriesOnARootSeededGraph:
    """`calltree --to` on a root-seeded graph answers within the graph's scope: the callers
    among what the seed roots reach. That scope is recorded in the output's metadata and
    announced on stderr, so the answer is never mistaken for a whole-program one."""

    SEEDED = {"seededFrom": [SIG_A], "callees": {SIG_A: [SIG_B]}, "callsites": {}}

    def _run(self, tmp_path, monkeypatch, capsys, cg_data: dict, *query: str):
        from org.mojo.tools.calltree import main

        cg = tmp_path / "callgraph.json"
        cg.write_text(json.dumps(cg_data))
        monkeypatch.setattr("sys.argv", ["calltree", "--callgraph", str(cg), *query])
        main()
        captured = capsys.readouterr()
        return json.loads(captured.out), captured.err

    def test_backward_query_answers_with_the_callers_the_seeds_reach(
        self, tmp_path, monkeypatch, capsys
    ) -> None:
        out, err = self._run(
            tmp_path, monkeypatch, capsys, self.SEEDED, "--to", "com.example.B#bar"
        )
        assert set(out["nodes"]) == {SIG_A, SIG_B}
        assert [(c["from"], c["to"]) for c in out["calls"]] == [(SIG_A, SIG_B)]
        assert out["metadata"]["seededFrom"] == [SIG_A]
        assert "root-seeded" in err and SIG_A in err

    def test_bidirectional_query_from_a_seed_root_is_complete_and_unannotated(
        self, tmp_path, monkeypatch, capsys
    ) -> None:
        """Every path from a seed root lies inside the seeded graph, so nothing is missing."""
        out, err = self._run(
            tmp_path,
            monkeypatch,
            capsys,
            self.SEEDED,
            "--from",
            "com.example.A#foo",
            "--to",
            "com.example.B#bar",
        )
        assert set(out["nodes"]) == {SIG_A, SIG_B}
        assert "seededFrom" not in out["metadata"]
        assert "root-seeded" not in err

    def test_backward_query_on_a_whole_program_graph_is_unannotated(
        self, tmp_path, monkeypatch, capsys
    ) -> None:
        whole = {"callees": {SIG_A: [SIG_B]}, "callsites": {}}
        out, err = self._run(
            tmp_path, monkeypatch, capsys, whole, "--to", "com.example.B#bar"
        )
        assert set(out["nodes"]) == {SIG_A, SIG_B}
        assert "seededFrom" not in out["metadata"]
        assert "root-seeded" not in err


class TestMainWiresTheSeededGraphGuard:
    """Every guard test above calls assert_can_answer DIRECTLY.
    Nothing here exercises calltree.main() itself -- so deleting the call site in main() would
    leave every one of those tests green. These tests invoke main() (via monkeypatched argv) and
    prove the CLI actually refuses, closing that gap.
    """

    def _write_cg(self, tmp_path, cg_data: dict):
        path = tmp_path / "callgraph.json"
        path.write_text(json.dumps(cg_data))
        return path

    def test_main_forward_refuses_a_seeded_graph_for_the_wrong_root(
        self, tmp_path, monkeypatch, capsys
    ) -> None:
        """SIG_B is present in the graph (as a callee of SIG_A) but the graph was seeded from
        SIG_A, not SIG_B -- the rare 'reachable but not seeded' case assert_can_answer exists for.
        """
        import pytest
        from org.mojo.tools.calltree import main

        cg = self._write_cg(
            tmp_path,
            {"seededFrom": [SIG_A], "callees": {SIG_A: [SIG_B]}, "callsites": {}},
        )
        monkeypatch.setattr(
            "sys.argv",
            [
                "calltree",
                "--callgraph",
                str(cg),
                "--from",
                "com.example.B#bar",
            ],
        )
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code != 0
        err = capsys.readouterr().err
        assert "root-seeded" in err
        assert SIG_A in err and SIG_B in err

    def test_main_forward_accepts_a_seeded_graph_for_its_own_root(
        self, tmp_path, monkeypatch, capsys
    ) -> None:
        """Guards must not break today's use: querying the seed root itself still works."""
        from org.mojo.tools.calltree import main

        cg = self._write_cg(
            tmp_path,
            {"seededFrom": [SIG_A], "callees": {SIG_A: [SIG_B]}, "callsites": {}},
        )
        monkeypatch.setattr(
            "sys.argv",
            [
                "calltree",
                "--callgraph",
                str(cg),
                "--from",
                "com.example.A#foo",
            ],
        )
        main()
        out = json.loads(capsys.readouterr().out)
        assert SIG_A in out["nodes"]


class TestNotFoundMisdiagnosisOnASeededGraph:
    """A query for a root NOT IN THE GRAPH AT ALL, on a root-seeded graph, used to give
    'method not found' -- as if the method didn't exist -- when the real reason is that a
    root-seeded graph never held it in the first place. The method genuinely exists; the GRAPH
    doesn't have it. This must name the seeded-graph cause, not just claim absence.
    """

    def test_main_forward_not_found_on_seeded_graph_mentions_seeding(
        self, tmp_path, monkeypatch, capsys
    ) -> None:
        import pytest
        from org.mojo.tools.calltree import main

        cg = tmp_path / "callgraph.json"
        cg.write_text(
            json.dumps({"seededFrom": [SIG_A], "callees": {SIG_A: []}, "callsites": {}})
        )
        monkeypatch.setattr(
            "sys.argv",
            [
                "calltree",
                "--callgraph",
                str(cg),
                "--from",
                "com.example.NeverSeeded#handleException",
            ],
        )
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code != 0
        err = capsys.readouterr().err
        assert "root-seeded" in err, (
            "on a seeded graph, a not-found root should be diagnosed as possibly "
            f"outside the seed, not merely 'not found': {err}"
        )
        assert SIG_A in err

    def test_main_forward_not_found_on_whole_program_graph_stays_plain(
        self, tmp_path, monkeypatch, capsys
    ) -> None:
        """No seededFrom => whole-program => a not-found root really doesn't exist. Keep the
        plain 'not found' message; do not invent a seeding explanation that isn't true.
        """
        import pytest
        from org.mojo.tools.calltree import main

        cg = tmp_path / "callgraph.json"
        cg.write_text(json.dumps({"callees": {SIG_A: []}, "callsites": {}}))
        monkeypatch.setattr(
            "sys.argv",
            [
                "calltree",
                "--callgraph",
                str(cg),
                "--from",
                "com.example.NeverSeeded#handleException",
            ],
        )
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code != 0
        err = capsys.readouterr().err
        assert "not found" in err
        assert "root-seeded" not in err

    def test_main_forward_not_found_on_backward_sliced_graph_mentions_the_slice(
        self, tmp_path, monkeypatch, capsys
    ) -> None:
        """A `--from` root outside a `seededTo` graph's `callees` keys is the COMMON case --
        the graph only holds path edges to its targets. Resolving the spec fails and `main()`
        exits before `assert_can_answer` ever runs, so without this the user is told the
        method was 'not found', as if it were a typo, when the graph is simply the wrong
        shape for a forward query."""
        import pytest
        from org.mojo.tools.calltree import main

        cg = tmp_path / "callgraph.json"
        cg.write_text(
            json.dumps(
                {"seededTo": [SIG_B], "callees": {SIG_A: [SIG_B]}, "callsites": {}}
            )
        )
        monkeypatch.setattr(
            "sys.argv",
            [
                "calltree",
                "--callgraph",
                str(cg),
                "--from",
                "com.example.NeverSeeded#handleException",
            ],
        )
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code != 0
        err = capsys.readouterr().err
        assert "backward-sliced" in err, (
            "on a seededTo graph, a not-found --from root should be diagnosed as the graph "
            f"being backward-only, not merely 'not found': {err}"
        )
        assert SIG_B in err


class TestMainReportsAStaleSchemaConsistently:
    """call_sites_of raises a bare ValueError on a pre-per-call-site-schema callgraph.json.
    Before main() wrapped the whole query in try/except ValueError, this reached the user as a
    raw Python traceback -- unlike every other calltree CLI error, which prints 'ERROR: ...' and
    exits 1."""

    def test_stale_schema_prints_error_and_exits_nonzero_not_a_traceback(
        self, tmp_path, monkeypatch, capsys
    ) -> None:
        import pytest
        from org.mojo.tools.calltree import main

        cg = tmp_path / "callgraph.json"
        cg.write_text(
            json.dumps(
                {
                    "callees": {SIG_A: [SIG_B]},
                    # OLD schema: bare ints, not {stmtId, line} objects.
                    "callsites": {SIG_A: {SIG_B: [10, 20]}},
                }
            )
        )
        monkeypatch.setattr(
            "sys.argv",
            [
                "calltree",
                "--callgraph",
                str(cg),
                "--from",
                "com.example.A#foo",
            ],
        )
        with pytest.raises(SystemExit) as exc_info:
            main()
        assert exc_info.value.code != 0
        err = capsys.readouterr().err
        assert "ERROR: " in err
        assert "predates the per-call-site schema" in err
        assert "Traceback" not in err


class TestSeededTo:
    """`seededTo` marks a backward slice: path edges only, to the named targets. It is the
    third state alongside whole-program (neither marker) and forward-seeded (`seededFrom`).
    """

    def test_seeded_to_is_an_empty_list_when_absent(self) -> None:
        from org.mojo.tools.calltree import seeded_to

        assert seeded_to({"callees": {}}) == []

    def test_seeded_to_is_read(self) -> None:
        from org.mojo.tools.calltree import seeded_to

        assert seeded_to({"seededTo": [SIG_B], "callees": {}}) == [SIG_B]


class TestBackwardQueryAllowedOnSeededTo:
    """A `seededTo` graph is COMPLETE for any backward query rooted at a method the graph
    knows about: if M is in the slice, M reaches a target, so every caller of M also reaches
    that target and is in the slice too. The guard is therefore presence in `callees`, not
    presence in `seededTo` itself."""

    def test_backward_query_on_seeded_to_answers_without_the_seeded_from_note(
        self, tmp_path, monkeypatch, capsys
    ) -> None:
        from org.mojo.tools.calltree import main

        cg = tmp_path / "callgraph.json"
        cg.write_text(
            json.dumps(
                {"seededTo": [SIG_B], "callees": {SIG_A: [SIG_B]}, "callsites": {}}
            )
        )
        monkeypatch.setattr(
            "sys.argv",
            ["calltree", "--callgraph", str(cg), "--to", "com.example.B#bar"],
        )
        main()
        captured = capsys.readouterr()
        out = json.loads(captured.out)
        assert set(out["nodes"]) == {SIG_A, SIG_B}
        assert "seededFrom" not in out["metadata"]
        assert "root-seeded" not in captured.err

    def test_forward_query_is_refused_on_a_backward_sliced_graph(self) -> None:
        import pytest
        from org.mojo.tools import calltree

        cg_data = {
            "seededTo": [
                "<com.example.app.BwSink: java.lang.String record(java.lang.String)>"
            ],
            "callees": {"<A: void a()>": ["<B: void b()>"]},
        }
        with pytest.raises(ValueError, match="backward-sliced"):
            calltree.assert_can_answer(cg_data, "<A: void a()>")

    def test_forward_refusal_names_the_fix(self) -> None:
        import pytest
        from org.mojo.tools import calltree

        cg_data = {"seededTo": [SIG_B], "callees": {SIG_A: [SIG_B]}}
        with pytest.raises(ValueError) as e:
            calltree.assert_can_answer(cg_data, SIG_A)
        msg = str(e.value)
        assert "backward-sliced" in msg
        assert SIG_B in msg
        assert "--to" in msg


class TestBuildFramesGraphAnnotatesBackwardSlice:
    """A `seededTo` graph's callees are path edges only, not a method's full callee set -- a
    node rendered without annotation would look fully expanded when it is not. Every node
    build_frames_graph emits for a backward-sliced graph must say so."""

    def test_nodes_carry_the_backward_slice_note_when_flagged(self) -> None:
        from org.mojo.tools.calltree import build_frames_graph

        nodes, _ = build_frames_graph(
            [[SIG_A, SIG_B]], {}, METHOD_LINES, backward_sliced=True
        )

        assert nodes[SIG_A]["note"] == "backward slice — non-path calls omitted"
        assert nodes[SIG_B]["note"] == "backward slice — non-path calls omitted"

    def test_nodes_carry_no_note_by_default(self) -> None:
        from org.mojo.tools.calltree import build_frames_graph

        nodes, _ = build_frames_graph([[SIG_A, SIG_B]], {}, METHOD_LINES)

        assert "note" not in nodes[SIG_A]
        assert "note" not in nodes[SIG_B]


class TestBuildFramesGraphNodesReflectFullReachability:
    """max_chains bounds how many EXAMPLE chains are enumerated for display, not which
    nodes are correctly reachable (bfs_backward already computed that completely). A
    node whose only enumerated chain got cut off by the cap must still appear in the
    output -- silently dropping it is indistinguishable from 'not reachable', which is
    wrong and unsafe for anything consuming this as a reachability answer."""

    def test_reachable_node_appears_even_when_its_chain_is_capped(self) -> None:
        from org.mojo.tools.calltree import build_frames_graph, enumerate_chains

        callees = {SIG_MAIN: [SIG_DAO], SIG_UTIL: [SIG_DAO]}
        reachable = {SIG_MAIN, SIG_UTIL}
        # max_chains=1 caps enumeration to SIG_MAIN's chain (sorts first); SIG_UTIL's
        # chain to SIG_DAO is never produced, even though SIG_UTIL is reachable.
        chains = enumerate_chains(SIG_DAO, reachable, callees, max_chains=1)
        assert len(chains) == 1
        assert SIG_UTIL not in {sig for chain in chains for sig in chain}

        nodes, _ = build_frames_graph(
            chains, {}, METHOD_LINES_BACK, reachable=reachable
        )

        assert SIG_MAIN in nodes
        assert SIG_UTIL in nodes

    def test_capped_node_carries_a_note_explaining_why_it_has_no_chain(self) -> None:
        from org.mojo.tools.calltree import build_frames_graph, enumerate_chains

        callees = {SIG_MAIN: [SIG_DAO], SIG_UTIL: [SIG_DAO]}
        reachable = {SIG_MAIN, SIG_UTIL}
        chains = enumerate_chains(SIG_DAO, reachable, callees, max_chains=1)

        nodes, _ = build_frames_graph(
            chains, {}, METHOD_LINES_BACK, reachable=reachable
        )

        assert "note" in nodes[SIG_UTIL]
        assert (
            "max-chains" in nodes[SIG_UTIL]["note"]
            or "chain" in nodes[SIG_UTIL]["note"]
        )
        assert "note" not in nodes[SIG_MAIN]

    def test_no_reachable_param_keeps_previous_behaviour(self) -> None:
        """Without `reachable`, output is unchanged from before this fix."""
        from org.mojo.tools.calltree import build_frames_graph

        nodes, _ = build_frames_graph([[SIG_MAIN, SIG_DAO]], {}, METHOD_LINES_BACK)
        assert set(nodes) == {SIG_MAIN, SIG_DAO}
