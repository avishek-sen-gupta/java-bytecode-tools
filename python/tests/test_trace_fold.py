"""Tests for trace_fold: signing and folding a projected trace."""

from org.mojo.tools.trace_fold import signature

# ── helpers ───────────────────────────────────────────────────────────────────


def _inv(cls="C", method="m", desc="()V", exit_kind="normal", decisions=(), body=()):
    return {
        "method": {"cls": cls, "method": method, "desc": desc},
        "exitKind": exit_kind,
        "decisions": list(decisions),
        "body": list(body),
    }


def _decision(kind="if", line=3, taken=(), iterations=0, passes=(), children=()):
    return {
        "kind": kind,
        "line": line,
        "taken": list(taken),
        "iterations": iterations,
        "passes": [list(p) for p in passes],
        "children": list(children),
    }


def _call(target_method="n", callees=()):
    return {
        "what": "call",
        "line": 3,
        "site": 0,
        "block": "B0",
        "target": {"cls": "C", "method": target_method, "desc": "()V"},
        "callees": list(callees),
    }


class TestSignature:
    def test_identical_invocations_share_a_signature(self):
        a = _inv(decisions=[_decision(taken=["then"])])
        b = _inv(decisions=[_decision(taken=["then"])])
        assert signature(a) == signature(b)

    def test_a_different_arm_changes_the_signature(self):
        then = _inv(decisions=[_decision(taken=["then"])])
        other = _inv(decisions=[_decision(taken=["else"])])
        assert signature(then) != signature(other)

    def test_the_runtime_class_is_part_of_the_signature(self):
        # ArrayList.add and LinkedList.add must never fold together.
        array = _inv(cls="java.util.ArrayList", method="add")
        linked = _inv(cls="java.util.LinkedList", method="add")
        assert signature(array) != signature(linked)

    def test_returning_and_throwing_differ_even_on_the_same_path(self):
        returned = _inv(decisions=[_decision(taken=["then"])])
        threw = _inv(exit_kind="threw", decisions=[_decision(taken=["then"])])
        assert signature(returned) != signature(threw)

    def test_trip_count_magnitude_does_not_change_the_signature(self):
        # process(10 items) and process(11 items) are the same shape. With counts in the
        # signature, no data-dependent loop would ever fold.
        ten = _inv(decisions=[_decision(kind="loop:for", iterations=10)])
        eleven = _inv(decisions=[_decision(kind="loop:for", iterations=11)])
        assert signature(ten) == signature(eleven)

    def test_a_body_that_never_ran_differs_from_one_that_ran(self):
        never = _inv(decisions=[_decision(kind="loop:for", iterations=0)])
        once = _inv(decisions=[_decision(kind="loop:for", iterations=1)])
        assert signature(never) != signature(once)

    def test_a_callee_that_behaved_differently_changes_the_callers_signature(self):
        # Deep by construction: a shallow signature would call these identical.
        quiet = _inv(
            body=[
                _call(callees=[_inv(method="n", decisions=[_decision(taken=["then"])])])
            ]
        )
        loud = _inv(
            body=[
                _call(callees=[_inv(method="n", decisions=[_decision(taken=["else"])])])
            ]
        )
        assert signature(quiet) != signature(loud)

    def test_an_uninstrumented_callee_is_identified_by_its_target(self):
        one = _inv(body=[_call(target_method="n")])
        two = _inv(body=[_call(target_method="other")])
        assert signature(one) != signature(two)

    def test_the_order_of_calls_matters(self):
        forward = _inv(body=[_call(target_method="a"), _call(target_method="b")])
        reverse = _inv(body=[_call(target_method="b"), _call(target_method="a")])
        assert signature(forward) != signature(reverse)

    def test_line_numbers_of_steps_do_not_affect_the_signature(self):
        # Steps are implied by the decisions; including them would split invocations that made
        # identical decisions merely because a step landed on a different line.
        a = _inv(body=[{"what": "step", "line": 3, "site": 0, "block": "B0"}])
        b = _inv(body=[{"what": "step", "line": 99, "site": 4, "block": "B0"}])
        assert signature(a) == signature(b)
