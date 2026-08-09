"""Tests for trace_narrate: rendering a folded trace as indented pseudocode.

Every assertion compares the whole rendered string. The layout is the deliverable, so a substring
check would pass on badly broken indentation.
"""

import json
from textwrap import dedent

from org.mojo.tools.trace_narrate import main, narrate

# ── helpers ───────────────────────────────────────────────────────────────────


def _inv(
    cls="demo.Demo",
    method="m",
    desc="()V",
    exit_kind="normal",
    decisions=(),
    body=(),
    cfg_missing=False,
):
    return {
        "method": {"cls": cls, "method": method, "desc": desc},
        "exitKind": exit_kind,
        "signature": "0123456789abcdef",
        "decisions": list(decisions),
        "body": list(body),
        "cfgMissing": cfg_missing,
    }


def _call(cls="demo/Demo", method="n", desc="()V", callees=()):
    return {
        "what": "call",
        "line": 8,
        "site": 0,
        "block": "B5",
        "target": {"cls": cls, "method": method, "desc": desc},
        "callees": list(callees),
    }


def _step(line=7):
    return {"what": "step", "line": line, "site": 0, "block": "B3"}


def _if(line=8, taken=("else",), children=()):
    return {
        "kind": "if",
        "line": line,
        "taken": list(taken),
        "iterations": 0,
        "children": list(children),
        "runs": [],
        "degraded": False,
        "distinctPasses": 0,
        "items": [],
    }


def _run(first, last, decisions=(), items=()):
    return {
        "first": first,
        "last": last,
        "signature": "abcdef0123456789",
        "decisions": list(decisions),
        "items": list(items),
    }


def _loop(
    line=7, iterations=100, runs=(), items=(), children=(), degraded=False, distinct=0
):
    return {
        "kind": "loop:for",
        "line": line,
        "taken": ["header", "body"],
        "iterations": iterations,
        "children": list(children),
        "runs": list(runs),
        "degraded": degraded,
        "distinctPasses": distinct,
        "items": list(items),
    }


def _demo():
    """The fixture the pipeline exists for: 100 passes, one of them different."""
    step = _inv(method="step", desc="(I)V", body=[_step(4)])
    hiccup = _inv(method="hiccup", desc="(I)V", body=[_step(5)])
    run = _inv(
        method="run",
        desc="(I)V",
        body=[
            _call(method="step", desc="(I)V", callees=[step]),
            _call(method="hiccup", desc="(I)V", callees=[hiccup]),
        ],
        decisions=[
            _loop(
                items=[0, 1],
                distinct=3,
                children=[_if(taken=["then", "else"])],
                runs=[
                    _run(1, 37, [_if(taken=["else"])], [0]),
                    _run(38, 38, [_if(taken=["then"])], [1]),
                    _run(39, 100, [_if(taken=["else"])], [0]),
                ],
            )
        ],
    )
    constructor = _inv(
        method="<init>",
        cfg_missing=True,
        body=[_step(2), _call(cls="java/lang/Object", method="<init>"), _step(3)],
    )
    return {
        "sources": {},
        "roots": [
            _inv(
                method="main",
                desc="([Ljava/lang/String;)V",
                body=[
                    _step(11),
                    _call(method="<init>", callees=[constructor]),
                    _call(method="run", desc="(I)V", callees=[run]),
                ],
            )
        ],
    }


# ── tests ─────────────────────────────────────────────────────────────────────


class TestNarrate:
    def test_the_whole_tree_renders_as_indented_pseudocode(self):
        expected = dedent("""\
            demo.Demo.main([Ljava/lang/String;)V
              call demo.Demo.<init>()V [no source]
                call java/lang/Object.<init>()V [uninstrumented]
              call demo.Demo.run(I)V
                loop:for @7 ×100
                  passes 1-37
                    if @8 → else
                    call demo.Demo.step(I)V
                  pass 38
                    if @8 → then
                    call demo.Demo.hiccup(I)V
                  passes 39-100
                    if @8 → else
                    call demo.Demo.step(I)V""")

        assert narrate(_demo()) == expected

    def test_a_call_inside_a_loop_is_not_repeated_at_the_method_level(self):
        # Both calls belong to the loop's passes; listing them again under the method would say
        # they happened twice.
        rendered = narrate(_demo())

        assert rendered.count("call demo.Demo.hiccup(I)V") == 1
        assert rendered.count("call demo.Demo.step(I)V") == 2

    def test_a_throwing_invocation_is_marked(self):
        folded = {"roots": [_inv(exit_kind="threw")]}

        assert narrate(folded) == "demo.Demo.m()V [threw]"

    def test_an_unterminated_invocation_is_marked(self):
        folded = {"roots": [_inv(exit_kind="unterminated")]}

        assert narrate(folded) == "demo.Demo.m()V [unterminated]"

    def test_an_uninstrumented_call_is_marked(self):
        folded = {
            "roots": [
                _inv(body=[_call(cls="java/io/PrintStream", method="println")]),
            ]
        }
        expected = dedent("""\
            demo.Demo.m()V
              call java/io/PrintStream.println()V [uninstrumented]""")

        assert narrate(folded) == expected

    def test_a_degraded_loop_prints_the_count_and_no_runs(self):
        loop = _loop(iterations=100, degraded=True, distinct=100, items=[0])
        folded = {"roots": [_inv(decisions=[loop], body=[_step(7)])]}
        expected = dedent("""\
            demo.Demo.m()V
              loop:for @7 ×100 (100 distinct passes — not folded)""")

        assert narrate(folded) == expected

    def test_a_method_with_no_constructs_still_prints_its_calls(self):
        callee = _inv(method="helper", cfg_missing=True)
        folded = {
            "roots": [
                _inv(
                    cfg_missing=True,
                    body=[_step(2), _call(method="helper", callees=[callee])],
                )
            ]
        }
        expected = dedent("""\
            demo.Demo.m()V [no source]
              call demo.Demo.helper()V [no source]""")

        assert narrate(folded) == expected

    def test_a_construct_with_no_resolved_arm_claims_nothing_about_it(self):
        # An empty `taken` cannot distinguish "ran and took no arm" from "no arm block could be
        # placed", so the line states the construct and stops there.
        folded = {"roots": [_inv(decisions=[_if(taken=[])])]}
        expected = dedent("""\
            demo.Demo.m()V
              if @8""")

        assert narrate(folded) == expected

    def test_a_nested_construct_is_indented_under_its_parent(self):
        folded = {
            "roots": [
                _inv(decisions=[_if(line=8, children=[_if(line=9, taken=["then"])])])
            ]
        }
        expected = dedent("""\
            demo.Demo.m()V
              if @8 → else
                if @9 → then""")

        assert narrate(folded) == expected


class TestCli:
    def test_it_writes_the_rendering_to_the_named_file(self, tmp_path):
        folded = tmp_path / "folded.json"
        folded.write_text(json.dumps(_demo()))
        output = tmp_path / "narrated.txt"

        main(["--folded", str(folded), "--output", str(output)])

        assert output.read_text().splitlines()[:2] == [
            "demo.Demo.main([Ljava/lang/String;)V",
            "  call demo.Demo.<init>()V [no source]",
        ]


class TestRepetitionCollapses:
    """Consecutive identical siblings print once with a count.

    A test driver calling the same method 9 times produced 9 identical blocks. Repeating them is
    a transcript, not an explanation -- the point of the tool is that the reader does not drown.
    """

    def _inv(self, name):
        return {
            "method": {"cls": "C", "method": name, "desc": "()V"},
            "exitKind": "normal",
            "decisions": [],
            "body": [],
            "signature": "s" + name,
        }

    def test_identical_consecutive_roots_collapse(self):
        folded = {"roots": [self._inv("m"), self._inv("m"), self._inv("m")]}
        assert narrate(folded) == "C.m()V ×3"

    def test_different_roots_are_kept_apart(self):
        folded = {"roots": [self._inv("m"), self._inv("n")]}
        assert narrate(folded) == "C.m()V\nC.n()V"

    def test_a_repeat_after_a_gap_is_not_merged_with_the_earlier_one(self):
        # Position is information: m,n,m is not "m x2 then n".
        folded = {"roots": [self._inv("m"), self._inv("n"), self._inv("m")]}
        assert narrate(folded) == "C.m()V\nC.n()V\nC.m()V"

    def test_identical_consecutive_calls_collapse(self):
        call = {
            "what": "call",
            "line": 3,
            "site": 0,
            "block": "B0",
            "target": {"cls": "C", "method": "f", "desc": "()V"},
            "callees": [],
        }
        root = {
            "method": {"cls": "C", "method": "m", "desc": "()V"},
            "exitKind": "normal",
            "decisions": [],
            "body": [call, call, call, call],
            "signature": "sm",
        }
        assert narrate({"roots": [root]}) == "C.m()V\n  call C.f()V [uninstrumented] ×4"

    def test_a_single_occurrence_carries_no_count(self):
        assert narrate({"roots": [self._inv("m")]}) == "C.m()V"


class TestConditionText:
    """A construct prints what it tested, not just where it was.

    "if @45 → not taken" tells a reader nothing about the program. "if (cls.isEmpty()) → not taken"
    tells them the thing they came to find out.
    """

    def _root(self, decision):
        return {
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "decisions": [decision],
                    "body": [],
                    "signature": "s",
                }
            ]
        }

    def _decision(self, kind="if", text="", taken=(), **kw):
        base = {
            "kind": kind,
            "line": 45,
            "text": text,
            "taken": list(taken),
            "iterations": 0,
            "passes": [],
            "runs": [],
            "degraded": False,
            "items": [],
            "children": [],
        }
        base.update(kw)
        return base

    def test_an_if_prints_its_condition(self):
        out = narrate(self._root(self._decision(text="cls.isEmpty()", taken=["then"])))
        assert out == "C.m()V\n  if (cls.isEmpty()) @45 → then"

    def test_a_condition_free_construct_omits_the_parentheses(self):
        out = narrate(self._root(self._decision(taken=["then"])))
        assert out == "C.m()V\n  if @45 → then"

    def test_a_loop_prints_its_condition(self):
        out = narrate(
            self._root(self._decision(kind="loop:for", text="i < limit", iterations=3))
        )
        assert out.splitlines()[1] == "  loop:for (i < limit) @45 ×3"


class TestUnclaimedArms:
    """With no arm resolved, the line states the construct and claims nothing about it.

    "-> (not taken)" is a finding: it says the branch ran and went the other way. When no arm block
    could be placed at all, printing it asserts something the data does not support.
    """

    def _root(self, taken):
        return {
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "decisions": [
                        {
                            "kind": "if",
                            "line": 52,
                            "text": "c",
                            "taken": list(taken),
                            "iterations": 0,
                            "passes": [],
                            "runs": [],
                            "degraded": False,
                            "items": [],
                            "children": [],
                        }
                    ],
                    "body": [],
                    "signature": "s",
                }
            ]
        }

    def test_a_resolved_arm_is_still_stated(self):
        assert narrate(self._root(["then"])) == "C.m()V\n  if (c) @52 → then"

    def test_no_resolved_arm_claims_nothing(self):
        assert narrate(self._root([])) == "C.m()V\n  if (c) @52"


class TestNeverRan:
    """`ran` is a fact from the trace: a construct with no branch event never executed."""

    def _root(self, ran, taken):
        return {
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "decisions": [
                        {
                            "kind": "if",
                            "line": 52,
                            "text": "c",
                            "ran": ran,
                            "taken": list(taken),
                            "iterations": 0,
                            "passes": [],
                            "runs": [],
                            "degraded": False,
                            "items": [],
                            "children": [],
                        }
                    ],
                    "body": [],
                    "signature": "s",
                }
            ]
        }

    def test_a_construct_that_never_ran_says_so(self):
        assert narrate(self._root(False, [])) == "C.m()V\n  if (c) @52 [never ran]"

    def test_a_construct_that_ran_states_its_arm(self):
        assert narrate(self._root(True, ["then"])) == "C.m()V\n  if (c) @52 → then"


class TestUnconditionalConstructs:
    """A try or catch has no arm to report, so the fact worth stating is whether it ran."""

    def _root(self, kind, ran):
        return {
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "decisions": [
                        {
                            "kind": kind,
                            "line": 48,
                            "text": "",
                            "ran": ran,
                            "taken": [],
                            "iterations": 0,
                            "passes": [],
                            "runs": [],
                            "degraded": False,
                            "items": [],
                            "children": [],
                        }
                    ],
                    "body": [],
                    "signature": "s",
                }
            ]
        }

    def test_a_catch_that_ran_says_so(self):
        assert narrate(self._root("catch:E", True)) == "C.m()V\n  catch:E @48 → ran"

    def test_a_catch_that_did_not_run_says_so(self):
        assert (
            narrate(self._root("catch:E", False)) == "C.m()V\n  catch:E @48 [never ran]"
        )
