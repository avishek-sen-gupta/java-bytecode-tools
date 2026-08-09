"""Tests for trace_fold: signing and folding a projected trace."""

from org.mojo.tools.trace_fold import (
    DEFAULT_SPLIT_RATIO,
    Run,
    fold,
    runs_of,
    signature,
)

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
        "passes": [dict(p) for p in passes],
        "children": list(children),
    }


def _steps(n):
    """A body of n items, one per loop pass, none of them calls."""
    return [{"what": "step", "line": 4, "site": i, "block": "B1"} for i in range(n)]


def _pass(decisions=(), items=()):
    return {"decisions": list(decisions), "items": list(items)}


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


class TestRuns:
    def _loop(self, arms):
        return _decision(
            kind="loop:for",
            iterations=len(arms),
            passes=[
                _pass([_decision(line=4, taken=list(a))], [i])
                for i, a in enumerate(arms)
            ],
        )

    def test_uniform_passes_collapse_to_one_run(self):
        runs = runs_of(self._loop([["then"]] * 1000), _steps(1000))
        assert [(r.first, r.last) for r in runs] == [(1, 1000)]

    def test_a_single_divergent_pass_is_broken_out_with_its_position(self):
        arms = [["then"]] * 36 + [["else"]] + [["then"]] * 963
        runs = runs_of(self._loop(arms), _steps(len(arms)))
        assert [(r.first, r.last) for r in runs] == [(1, 36), (37, 37), (38, 1000)]

    def test_runs_either_side_of_an_anomaly_share_a_signature(self):
        arms = [["then"]] * 3 + [["else"]] + [["then"]] * 3
        first, odd, last = runs_of(self._loop(arms), _steps(len(arms)))
        assert first.signature == last.signature
        assert odd.signature != first.signature

    def test_a_loop_that_never_ran_has_no_runs(self):
        assert runs_of(_decision(kind="loop:for", iterations=0), []) == ()

    def test_alternating_passes_produce_a_run_each(self):
        arms = [["then"], ["else"], ["then"], ["else"]]
        runs = runs_of(self._loop(arms), _steps(len(arms)))
        assert [(r.first, r.last) for r in runs] == [(1, 1), (2, 2), (3, 3), (4, 4)]


class TestDegradation:
    def _accumulator(self, n):
        # Every pass differs from the last: the shape a stateful body produces.
        return _decision(
            kind="loop:for",
            iterations=n,
            passes=[
                _pass([_decision(line=4, taken=[f"arm:{i}"])], [i]) for i in range(n)
            ],
        )

    def test_a_loop_whose_passes_all_differ_is_reported_as_degraded(self):
        folded = fold(
            {"roots": [_inv(decisions=[self._accumulator(100)], body=_steps(100))]}
        )
        loop = folded["roots"][0]["decisions"][0]
        assert loop["degraded"] is True
        assert loop["distinctPasses"] == 100
        assert loop["runs"] == []

    def test_a_uniform_loop_is_not_degraded(self):
        uniform = _decision(
            kind="loop:for",
            iterations=100,
            passes=[
                _pass([_decision(line=4, taken=["then"])], [i]) for i in range(100)
            ],
        )
        folded = fold({"roots": [_inv(decisions=[uniform], body=_steps(100))]})
        loop = folded["roots"][0]["decisions"][0]
        assert loop["degraded"] is False
        assert len(loop["runs"]) == 1

    def test_the_split_ratio_is_a_knob(self):
        # Six passes in three runs: degraded at a strict threshold, not at a lax one.
        arms = [["a"], ["a"], ["b"], ["b"], ["c"], ["c"]]
        loop = _decision(
            kind="loop:for",
            iterations=6,
            passes=[
                _pass([_decision(line=4, taken=a)], [i]) for i, a in enumerate(arms)
            ],
        )
        strict = fold(
            {"roots": [_inv(decisions=[loop], body=_steps(6))]}, split_ratio=0.4
        )
        lax = fold({"roots": [_inv(decisions=[loop], body=_steps(6))]}, split_ratio=0.9)
        assert strict["roots"][0]["decisions"][0]["degraded"] is True
        assert lax["roots"][0]["decisions"][0]["degraded"] is False


class TestPassCalls:
    def _body(self, targets):
        return [
            {
                "what": "call",
                "line": 4,
                "site": 0,
                "block": "B1",
                "target": {"cls": "C", "method": t, "desc": "()V"},
                "callees": [],
            }
            for t in targets
        ]

    def _loop(self, targets):
        return _decision(
            kind="loop:for",
            iterations=len(targets),
            passes=[_pass([], [i]) for i in range(len(targets))],
        )

    def test_passes_calling_different_methods_do_not_fold_together(self):
        # Same arm every pass; only the callee differs. A decisions-only signature would report
        # one run and hide the anomaly entirely.
        targets = ["step"] * 3 + ["hiccup"] + ["step"] * 3
        runs = runs_of(self._loop(targets), self._body(targets))

        assert [(r.first, r.last) for r in runs] == [(1, 3), (4, 4), (5, 7)]

    def test_passes_calling_the_same_method_fold(self):
        targets = ["step"] * 7
        runs = runs_of(self._loop(targets), self._body(targets))

        assert [(r.first, r.last) for r in runs] == [(1, 7)]


class TestFoldedItems:
    """The body items a run and a loop cover survive the fold, for the renderer to read."""

    def _loop(self, arms):
        return _decision(
            kind="loop:for",
            iterations=len(arms),
            passes=[
                _pass([_decision(line=4, taken=list(a))], [i])
                for i, a in enumerate(arms)
            ],
        )

    def _folded_loop(self, arms, split_ratio=DEFAULT_SPLIT_RATIO):
        folded = fold(
            {"roots": [_inv(decisions=[self._loop(arms)], body=_steps(len(arms)))]},
            split_ratio=split_ratio,
        )
        return folded["roots"][0]["decisions"][0]

    def test_a_run_names_the_body_items_of_its_first_pass(self):
        loop = self._folded_loop([["then"], ["then"], ["then"], ["else"]])

        assert [(r["first"], r["last"], r["items"]) for r in loop["runs"]] == [
            (1, 3, [0]),
            (4, 4, [3]),
        ]

    def test_a_loop_names_every_item_its_passes_covered(self):
        loop = self._folded_loop([["then"], ["then"], ["then"], ["else"]])

        assert loop["items"] == [0, 1, 2, 3]

    def test_a_degraded_loop_still_names_its_items(self):
        # runs is empty here, so items is the only record that these body items ran inside the
        # loop rather than beside it.
        loop = self._folded_loop([["a"], ["b"], ["c"]], split_ratio=0.4)

        assert loop["degraded"] is True
        assert loop["items"] == [0, 1, 2]


class TestDegradationFloor:
    """One run is the most folded a loop can be, whatever the pass count."""

    def _loop(self, arms):
        return _decision(
            kind="loop:for",
            iterations=len(arms),
            passes=[
                {"decisions": [_decision(line=4, taken=list(a))], "items": []}
                for a in arms
            ],
        )

    def test_a_single_pass_loop_is_not_degraded(self):
        # len(runs) > ratio * len(passes) is 1 > 0.5 for one pass, which reported every
        # single-iteration loop as unfoldable.
        folded = fold({"roots": [_inv(decisions=[self._loop([["then"]])])]})
        loop = folded["roots"][0]["decisions"][0]
        assert loop["degraded"] is False
        assert [(r["first"], r["last"]) for r in loop["runs"]] == [(1, 1)]

    def test_a_uniform_two_pass_loop_is_not_degraded(self):
        folded = fold({"roots": [_inv(decisions=[self._loop([["then"], ["then"]])])]})
        assert folded["roots"][0]["decisions"][0]["degraded"] is False

    def test_a_loop_whose_every_pass_differs_is_still_degraded(self):
        arms = [[f"arm:{i}"] for i in range(20)]
        folded = fold({"roots": [_inv(decisions=[self._loop(arms)])]})
        assert folded["roots"][0]["decisions"][0]["degraded"] is True
