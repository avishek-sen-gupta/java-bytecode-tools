"""Tests for frames_print with flat {nodes, calls, metadata} schema."""

SIG_MAIN = "<com.example.App: void main(String[])>"
SIG_SVC = "<com.example.Svc: void handle()>"
SIG_DAO = "<com.example.Dao: void save()>"


def _node(sig: str, cls: str, method: str, line_start: int, line_end: int) -> dict:
    return {
        "class": cls,
        "method": method,
        "methodSignature": sig,
        "lineStart": line_start,
        "lineEnd": line_end,
    }


NODES = {
    SIG_MAIN: _node(SIG_MAIN, "com.example.App", "main", 5, 15),
    SIG_SVC: _node(SIG_SVC, "com.example.Svc", "handle", 20, 40),
    SIG_DAO: _node(SIG_DAO, "com.example.Dao", "save", 50, 70),
}

CALLS = [
    {"from": SIG_MAIN, "to": SIG_SVC, "callSiteLine": 10},
    {"from": SIG_SVC, "to": SIG_DAO, "callSiteLine": 35},
]


class TestFindRoots:
    def test_node_with_no_incoming_is_root(self):
        from org.mojo.tools.frames_print import find_roots

        roots = find_roots(set(NODES.keys()), CALLS)
        assert SIG_MAIN in roots

    def test_non_root_excluded(self):
        from org.mojo.tools.frames_print import find_roots

        roots = find_roots(set(NODES.keys()), CALLS)
        assert SIG_SVC not in roots
        assert SIG_DAO not in roots


class TestCollectPaths:
    def test_single_chain_collected(self):
        from org.mojo.tools.frames_print import collect_paths

        paths = collect_paths({SIG_MAIN}, SIG_DAO, CALLS)
        assert [SIG_MAIN, SIG_SVC, SIG_DAO] in paths

    def test_no_path_returns_empty(self):
        from org.mojo.tools.frames_print import collect_paths

        paths = collect_paths({SIG_MAIN}, SIG_MAIN, CALLS)
        assert paths == []


class TestFormatFrame:
    def test_format_shows_class_method_lines(self):
        from org.mojo.tools.frames_print import format_frame

        result = format_frame(NODES[SIG_DAO])
        assert "com.example.Dao.save" in result
        assert "L50-70" in result
        assert "21 lines" in result


class TestFormatPath:
    def test_single_frame_no_callsite(self):
        from org.mojo.tools.frames_print import format_path

        result = format_path([SIG_MAIN], NODES, CALLS, 0)
        assert "Chain 1:" in result
        assert "@L" not in result

    def test_second_frame_shows_callsite(self):
        from org.mojo.tools.frames_print import format_path

        result = format_path([SIG_MAIN, SIG_SVC, SIG_DAO], NODES, CALLS, 0)
        assert "@L10" in result
        assert "@L35" in result

    def test_chain_index_in_header(self):
        from org.mojo.tools.frames_print import format_path

        result = format_path([SIG_MAIN], NODES, CALLS, 2)
        assert "Chain 3:" in result


class TestFormatFrames:
    def test_header_shows_target(self):
        from org.mojo.tools.frames_print import format_frames

        data = {
            "nodes": NODES,
            "calls": CALLS,
            "metadata": {"tool": "frames", "toClass": "com.example.Dao", "toLine": 55},
        }
        result = format_frames(data)
        assert "com.example.Dao" in result
        assert "55" in result

    def test_shows_chain_count(self):
        from org.mojo.tools.frames_print import format_frames

        data = {
            "nodes": NODES,
            "calls": CALLS,
            "metadata": {"tool": "frames", "toClass": "com.example.Dao", "toLine": 55},
        }
        result = format_frames(data)
        assert "1 chain" in result

    def test_no_paths_message(self):
        from org.mojo.tools.frames_print import format_frames

        data = {
            "nodes": {},
            "calls": [],
            "metadata": {"tool": "frames", "toClass": "com.example.Dao", "toLine": 55},
        }
        result = format_frames(data)
        assert "no paths" in result

    def test_from_class_shown_when_present(self):
        from org.mojo.tools.frames_print import format_frames

        data = {
            "nodes": NODES,
            "calls": CALLS,
            "metadata": {
                "tool": "frames",
                "toClass": "com.example.Dao",
                "toLine": 55,
                "fromClass": "com.example.App",
                "fromLine": 5,
            },
        }
        result = format_frames(data)
        assert "com.example.App" in result

    def test_backward_slice_note_is_rendered_when_a_node_carries_it(self):
        """`calltree.build_frames_graph` stamps a `note` on every node of a backward-sliced
        graph (`seededTo` present). frames-print is the only human renderer of this payload,
        so if it does not surface that note in its OUTPUT, a user sees a chain presented as
        fully expanded -- exactly the trap the marker exists to prevent. Assert on the
        rendered string, not on the dict key, since that key already existed unrendered.
        """
        from org.mojo.tools.calltree import BACKWARD_SLICE_NOTE
        from org.mojo.tools.frames_print import format_frames

        annotated_nodes = {
            sig: {**node, "note": BACKWARD_SLICE_NOTE} for sig, node in NODES.items()
        }
        data = {
            "nodes": annotated_nodes,
            "calls": CALLS,
            "metadata": {
                "tool": "calltree",
                "toClass": "com.example.Dao",
                "toLine": 55,
            },
        }
        result = format_frames(data)
        assert BACKWARD_SLICE_NOTE in result

    def test_no_backward_slice_note_when_no_node_carries_it(self):
        from org.mojo.tools.frames_print import format_frames

        data = {
            "nodes": NODES,
            "calls": CALLS,
            "metadata": {"tool": "frames", "toClass": "com.example.Dao", "toLine": 55},
        }
        result = format_frames(data)
        assert "backward slice" not in result


class TestRepeatedCallSitesInAChain:
    """calltree emits one edge per invoke STATEMENT, so a caller that invokes a callee four
    times yields four A->B edges. `_callsite_for` used to return the FIRST match, so every
    chain through that hop printed the same arbitrary line as though it were the only one.

    The hop is annotated with every call-site line instead of enumerating one path per site:
    a chain of 3 such hops would otherwise be 4x4x4 = 64 chains.
    """

    def test_hop_shows_every_call_site_line_not_just_the_first(self) -> None:
        from org.mojo.tools.frames_print import _callsite_lines

        a, b = "<com.example.A: void foo()>", "<com.example.B: void bar()>"
        calls = [
            {"from": a, "to": b, "callSiteLine": 1849, "callSiteStmtId": f"{a}#s127"},
            {"from": a, "to": b, "callSiteLine": 1639, "callSiteStmtId": f"{a}#s22"},
            {"from": a, "to": b, "callSiteLine": 1881, "callSiteStmtId": f"{a}#s173"},
        ]
        assert _callsite_lines(a, b, calls) == [1639, 1849, 1881]

    def test_chain_renders_all_call_site_lines_for_a_repeated_hop(self) -> None:
        from org.mojo.tools.frames_print import format_path

        a, b = "<com.example.A: void foo()>", "<com.example.B: void bar()>"
        nodes = {
            a: {
                "class": "com.example.A",
                "method": "foo",
                "lineStart": 1,
                "lineEnd": 9,
            },
            b: {
                "class": "com.example.B",
                "method": "bar",
                "lineStart": 1,
                "lineEnd": 9,
            },
        }
        calls = [
            {"from": a, "to": b, "callSiteLine": 1639, "callSiteStmtId": f"{a}#s22"},
            {"from": a, "to": b, "callSiteLine": 1808, "callSiteStmtId": f"{a}#s308"},
        ]
        out = format_path([a, b], nodes, calls, 0)
        assert "@L1639,1808" in out
