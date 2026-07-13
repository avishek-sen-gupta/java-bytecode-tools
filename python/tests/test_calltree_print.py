"""Tests for calltree_print — the ASCII call tree.

calltree emits ONE EDGE PER INVOKE STATEMENT, so a caller that invokes the same callee four
times produces four edges. The renderer must draw that callee's subtree ONCE, annotated with
its call-site lines -- not once per edge. Rendering per edge compounds with depth (16x at
depth 2), and jdtcore's worst pair has 243 call sites.
"""

from org.mojo.tools.calltree_print import _build_adjacency, render_flat

SIG_A = "<com.example.A: void foo()>"
SIG_B = "<com.example.B: void bar()>"
SIG_C = "<com.example.C: void baz()>"

NODES = {
    SIG_A: {"class": "com.example.A", "method": "foo"},
    SIG_B: {"class": "com.example.B", "method": "bar"},
    SIG_C: {"class": "com.example.C", "method": "baz"},
}


def _edge(frm: str, to: str, line: int, stmt: str) -> dict:
    return {"from": frm, "to": to, "callSiteLine": line, "callSiteStmtId": stmt}


FOUR_SITES = [
    _edge(SIG_A, SIG_B, 1639, f"{SIG_A}#s22"),
    _edge(SIG_A, SIG_B, 1808, f"{SIG_A}#s308"),
    _edge(SIG_A, SIG_B, 1849, f"{SIG_A}#s127"),
    _edge(SIG_A, SIG_B, 1881, f"{SIG_A}#s173"),
    _edge(SIG_B, SIG_C, 12, f"{SIG_B}#s1"),
]


class TestRepeatedCalleeIsRenderedOnce:
    def test_adjacency_groups_call_sites_by_callee(self) -> None:
        adj = _build_adjacency(FOUR_SITES)
        assert adj[SIG_A] == [(SIG_B, [1639, 1808, 1849, 1881], False)]

    def test_callee_subtree_is_rendered_once_not_once_per_call_site(self) -> None:
        out = "\n".join(render_flat(NODES, FOUR_SITES))
        assert out.count("com.example.B.bar") == 1
        assert out.count("com.example.C.baz") == 1

    def test_every_call_site_line_is_shown(self) -> None:
        out = "\n".join(render_flat(NODES, FOUR_SITES))
        assert all(str(line) in out for line in (1639, 1808, 1849, 1881))

    def test_single_call_site_still_renders_a_bare_line(self) -> None:
        out = "\n".join(render_flat(NODES, [_edge(SIG_A, SIG_B, 15, f"{SIG_A}#s3")]))
        assert "com.example.B.bar:15" in out


class TestLongCallSiteRunsAreElided:
    def test_run_longer_than_the_cap_is_elided_with_an_explicit_count(self) -> None:
        """jdtcore's worst caller invokes one callee 243 times. Elide, but say so --
        a silently truncated list reads as 'that's all of them'."""
        edges = [_edge(SIG_A, SIG_B, 100 + i, f"{SIG_A}#s{i}") for i in range(243)]
        out = "\n".join(render_flat(NODES, edges))
        assert out.count("com.example.B.bar") == 1
        assert "(+235 more)" in out
        assert "100" in out and "107" in out
