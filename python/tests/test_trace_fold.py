"""Tests for trace_fold: signing and folding a projected trace's node lines."""

import json

from org.mojo.tools.trace_fold import (
    DEFAULT_SPLIT_RATIO,
    _fold_into,
    _loop_counts,
    fold_lines,
    fold_node,
    runs_of,
    signature,
)
from org.mojo.tools.trace_stream import (
    EdgeKind,
    NodeKind,
    edge_line,
    is_node,
    node_line,
    read_records,
)

# ── helpers ───────────────────────────────────────────────────────────────────

METHOD = {"cls": "demo.C", "method": "m", "desc": "(I)V"}
CALLEE = {"cls": "demo.D", "method": "n", "desc": "()V"}
CALL_ITEM = {
    "what": "call",
    "line": 5,
    "site": 1,
    "target": {"cls": "demo/D", "method": "n", "desc": "()V"},
}


def _projected(node_id, method, body, depth=0, file="C.java", exit_kind="normal"):
    """One trace-project output line for an invocation."""
    return node_line(
        NodeKind.INVOCATION,
        node_id,
        {
            "depth": depth,
            "method": method,
            "file": file,
            "exitKind": exit_kind,
            "body": body,
            "decisions": [],
            "sourceMissing": False,
        },
    )


def _node(
    cls="demo.C", method="m", desc="()V", exit_kind="normal", decisions=(), body=()
):
    """A projected invocation record, parsed -- what signature and fold_node take."""
    return json.loads(
        node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "method": {"cls": cls, "method": method, "desc": desc},
                "file": "C.java",
                "exitKind": exit_kind,
                "body": list(body),
                "decisions": list(decisions),
                "sourceMissing": False,
            },
        )
    )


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
    return [{"what": "step", "line": 4, "site": i} for i in range(n)]


def _pass(decisions=(), items=()):
    return {"decisions": list(decisions), "items": list(items)}


def _call(target_method="n"):
    return {
        "what": "call",
        "line": 3,
        "site": 0,
        "target": {"cls": "demo.C", "method": target_method, "desc": "()V"},
    }


class TestSignature:
    def test_identical_invocations_share_a_signature(self):
        a = _node(decisions=[_decision(taken=["then"])])
        b = _node(decisions=[_decision(taken=["then"])])
        assert signature(a, {}) == signature(b, {})

    def test_a_different_arm_changes_the_signature(self):
        then = _node(decisions=[_decision(taken=["then"])])
        other = _node(decisions=[_decision(taken=["else"])])
        assert signature(then, {}) != signature(other, {})

    def test_the_runtime_class_is_part_of_the_signature(self):
        # ArrayList.add and LinkedList.add must never fold together.
        array = _node(cls="java.util.ArrayList", method="add")
        linked = _node(cls="java.util.LinkedList", method="add")
        assert signature(array, {}) != signature(linked, {})

    def test_returning_and_throwing_differ_even_on_the_same_path(self):
        returned = _node(decisions=[_decision(taken=["then"])])
        threw = _node(exit_kind="threw", decisions=[_decision(taken=["then"])])
        assert signature(returned, {}) != signature(threw, {})

    def test_trip_count_magnitude_does_not_change_the_signature(self):
        # process(10 items) and process(11 items) are the same shape. With counts in the
        # signature, no data-dependent loop would ever fold.
        ten = _node(decisions=[_decision(kind="loop:for", iterations=10)])
        eleven = _node(decisions=[_decision(kind="loop:for", iterations=11)])
        assert signature(ten, {}) == signature(eleven, {})

    def test_a_body_that_never_ran_differs_from_one_that_ran(self):
        never = _node(decisions=[_decision(kind="loop:for", iterations=0)])
        once = _node(decisions=[_decision(kind="loop:for", iterations=1)])
        assert signature(never, {}) != signature(once, {})

    def test_a_callee_that_behaved_differently_changes_the_callers_signature(self):
        # Deep by construction: the caller signs over its callee's signature, so a shallow
        # signature would call these identical.
        quiet = signature(
            _node(cls="demo.D", method="n", decisions=[_decision(taken=["then"])]), {}
        )
        loud = signature(
            _node(cls="demo.D", method="n", decisions=[_decision(taken=["else"])]), {}
        )
        caller = _node(body=[_call()])
        assert signature(caller, {0: quiet}) != signature(caller, {0: loud})

    def test_the_descriptor_is_part_of_the_signature(self):
        # Two overloads are two methods. Signing over the name alone folds `m(int)` into
        # `m(long)` and reports one shape where two ran.
        ints = _node(desc="(I)V")
        longs = _node(desc="(J)V")
        assert signature(ints, {}) != signature(longs, {})

    def test_a_nested_decisions_arm_changes_the_signature(self):
        # Nesting is part of the shape: an outer arm that matches says nothing about the inner
        # one, so a signature blind to children calls these two executions identical.
        then = _node(
            decisions=[_decision(children=[_decision(line=4, taken=["then"])])]
        )
        other = _node(
            decisions=[_decision(children=[_decision(line=4, taken=["else"])])]
        )
        assert signature(then, {}) != signature(other, {})

    def test_an_uninstrumented_callee_is_identified_by_its_target(self):
        one = _node(body=[_call(target_method="n")])
        two = _node(body=[_call(target_method="other")])
        assert signature(one, {}) != signature(two, {})

    def test_an_instrumented_call_is_not_signed_as_its_static_target(self):
        # The two arms of _call_shape must not collide: a call with a known callee signs over
        # that signature, never over the target triple it would have used without one.
        call = _node(body=[_call()])
        assert signature(call, {0: "aaaa000000000000"}) != signature(call, {})

    def test_the_order_of_calls_matters(self):
        forward = _node(body=[_call(target_method="a"), _call(target_method="b")])
        reverse = _node(body=[_call(target_method="b"), _call(target_method="a")])
        assert signature(forward, {}) != signature(reverse, {})

    def test_line_numbers_of_steps_do_not_affect_the_signature(self):
        # Steps are implied by the decisions; including them would split invocations that made
        # identical decisions merely because a step landed on a different line.
        a = _node(body=[{"what": "step", "line": 3, "site": 0}])
        b = _node(body=[{"what": "step", "line": 99, "site": 4}])
        assert signature(a, {}) == signature(b, {})

    def test_sql_and_hook_body_items_never_reach_a_signature(self):
        # They are leaf nodes of their own, signed nowhere: only `what == "call"` items
        # contribute, so a method that emitted SQL signs as the one that did not.
        plain = _node(body=[{"what": "step", "line": 4, "site": 0}])
        noisy = _node(
            body=[
                {"what": "step", "line": 4, "site": 0},
                {"what": "sql", "line": 30},
                {"what": "hook", "line": 12},
            ]
        )
        assert signature(plain, {}) == signature(noisy, {})

    def test_a_payload_item_before_a_call_does_not_shift_the_calls_slot(self):
        # by_slot is keyed on the body index the `call` edge names, not on the call's ordinal
        # among the calls. Counting call ordinals mislays every call after a sql or hook item.
        node = _node(body=[{"what": "sql", "line": 30}, _call()])
        assert signature(node, {1: "aaaa000000000000"}) != signature(node, {})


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
        runs = runs_of(self._loop([["then"]] * 1000), _steps(1000), {})
        assert [(r.first, r.last) for r in runs] == [(1, 1000)]

    def test_a_single_divergent_pass_is_broken_out_with_its_position(self):
        arms = [["then"]] * 36 + [["else"]] + [["then"]] * 963
        runs = runs_of(self._loop(arms), _steps(len(arms)), {})
        assert [(r.first, r.last) for r in runs] == [(1, 36), (37, 37), (38, 1000)]

    def test_runs_either_side_of_an_anomaly_share_a_signature(self):
        arms = [["then"]] * 3 + [["else"]] + [["then"]] * 3
        first, odd, last = runs_of(self._loop(arms), _steps(len(arms)), {})
        assert first.signature == last.signature
        assert odd.signature != first.signature

    def test_a_loop_that_never_ran_has_no_runs(self):
        assert runs_of(_decision(kind="loop:for", iterations=0), [], {}) == ()

    def test_alternating_passes_produce_a_run_each(self):
        arms = [["then"], ["else"], ["then"], ["else"]]
        runs = runs_of(self._loop(arms), _steps(len(arms)), {})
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
        node = _node(decisions=[self._accumulator(100)], body=_steps(100))
        loop = fold_node(node, {}, DEFAULT_SPLIT_RATIO)["decisions"][0]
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
        node = _node(decisions=[uniform], body=_steps(100))
        loop = fold_node(node, {}, DEFAULT_SPLIT_RATIO)["decisions"][0]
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
        node = _node(decisions=[loop], body=_steps(6))
        strict = fold_node(node, {}, 0.4)
        lax = fold_node(node, {}, 0.9)
        assert strict["decisions"][0]["degraded"] is True
        assert lax["decisions"][0]["degraded"] is False


class TestPassCalls:
    def _body(self, targets):
        return [
            {
                "what": "call",
                "line": 4,
                "site": 0,
                "target": {"cls": "demo.C", "method": t, "desc": "()V"},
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
        runs = runs_of(self._loop(targets), self._body(targets), {})

        assert [(r.first, r.last) for r in runs] == [(1, 3), (4, 4), (5, 7)]

    def test_passes_calling_the_same_method_fold(self):
        targets = ["step"] * 7
        runs = runs_of(self._loop(targets), self._body(targets), {})

        assert [(r.first, r.last) for r in runs] == [(1, 7)]

    def test_passes_whose_callees_behaved_differently_do_not_fold_together(self):
        # Same call site and same static target every pass; only the callee's *signature*
        # differs. A pass signature blind to by_slot folds all seven into one run and the
        # anomaly disappears -- the deep-signature failure, one level down.
        targets = ["step"] * 7
        by_slot = {i: "aaaa000000000000" for i in range(7)}
        by_slot[3] = "bbbb000000000000"
        runs = runs_of(self._loop(targets), self._body(targets), by_slot)

        assert [(r.first, r.last) for r in runs] == [(1, 3), (4, 4), (5, 7)]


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
        node = _node(decisions=[self._loop(arms)], body=_steps(len(arms)))
        return fold_node(node, {}, split_ratio)["decisions"][0]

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
        node = _node(decisions=[self._loop([["then"]])])
        loop = fold_node(node, {}, DEFAULT_SPLIT_RATIO)["decisions"][0]
        assert loop["degraded"] is False
        assert [(r["first"], r["last"]) for r in loop["runs"]] == [(1, 1)]

    def test_a_uniform_two_pass_loop_is_not_degraded(self):
        node = _node(decisions=[self._loop([["then"], ["then"]])])
        folded = fold_node(node, {}, DEFAULT_SPLIT_RATIO)
        assert folded["decisions"][0]["degraded"] is False

    def test_a_loop_whose_every_pass_differs_is_still_degraded(self):
        arms = [[f"arm:{i}"] for i in range(20)]
        node = _node(decisions=[self._loop(arms)])
        folded = fold_node(node, {}, DEFAULT_SPLIT_RATIO)
        assert folded["decisions"][0]["degraded"] is True


class TestFoldNode:
    def test_does_not_mutate_the_node_it_is_given(self):
        loop = _decision(
            kind="loop:for",
            iterations=3,
            passes=[_pass([_decision(line=4, taken=["then"])], [i]) for i in range(3)],
        )
        node = _node(decisions=[loop], body=_steps(3))
        before = json.loads(json.dumps(node))

        folded = fold_node(node, {}, DEFAULT_SPLIT_RATIO)

        assert node == before
        assert [(r["first"], r["last"]) for r in folded["decisions"][0]["runs"]] == [
            (1, 3)
        ]


def _nested_loops(arms):
    """A loop:while inside a loop:for -- the inner loop exists only in the outer's passes.

    trace_decide emits a loop's nested constructs under `passes`, never under `children`, so the
    inner loop is reachable in the folded record only through the outer loop's `runs`.
    """
    return _decision(
        kind="loop:for",
        line=3,
        iterations=len(arms),
        passes=[
            _pass(
                [
                    _decision(
                        kind="loop:while",
                        line=5,
                        iterations=1,
                        passes=[_pass([_decision(line=6, taken=[arm])], [i])],
                    )
                ],
                [i],
            )
            for i, arm in enumerate(arms)
        ],
    )


class TestLoopCounts:
    """The population the summary's loop counts are reported against."""

    def test_the_population_does_not_move_with_the_split_ratio(self):
        # Six passes in five runs: degraded at 0.5, folded at 0.9. Counting the inner loop
        # through `runs` reports six loops at 0.9 and one at 0.5 for this same input.
        node = _node(
            decisions=[_nested_loops(["a", "a", "b", "c", "d", "e"])], body=_steps(6)
        )

        strict = _loop_counts(fold_node(node, {}, 0.5))
        lax = _loop_counts(fold_node(node, {}, 0.9))

        assert (strict.loops, lax.loops) == (1, 1)
        assert (strict.degraded, strict.rolled) == (1, 0)
        assert (lax.degraded, lax.rolled) == (0, 1)

    def test_a_loop_inside_a_conditional_is_counted(self):
        # An `if` has no passes, so its nested loop sits in `children` and is reached whatever
        # the ratio -- the case that keeps the walk from being one level deep.
        inner = _decision(
            kind="loop:for",
            line=5,
            iterations=2,
            passes=[_pass([], [i]) for i in range(2)],
        )
        node = _node(
            decisions=[_decision(taken=["then"], children=[inner])], body=_steps(2)
        )

        counts = _loop_counts(fold_node(node, {}, DEFAULT_SPLIT_RATIO))

        assert (counts.loops, counts.rolled, counts.degraded) == (1, 1, 0)

    def test_only_loops_that_ran_are_counted(self):
        # A conditional is not a loop, and a loop whose body never ran has nothing to fold.
        ran = _decision(
            kind="loop:for",
            line=7,
            iterations=2,
            passes=[_pass([], [i]) for i in range(2)],
        )
        node = _node(
            decisions=[
                _decision(taken=["then"]),
                _decision(kind="loop:for", line=5, iterations=0),
                ran,
            ],
            body=_steps(2),
        )

        counts = _loop_counts(fold_node(node, {}, DEFAULT_SPLIT_RATIO))

        assert (counts.loops, counts.rolled, counts.degraded) == (1, 1, 0)


class TestFoldLines:
    def test_signs_a_caller_over_its_callees_signature(self):
        callee = _projected(1, CALLEE, [], depth=1, file="D.java")
        caller = _projected(2, METHOD, [CALL_ITEM])
        lines = [callee, edge_line(EdgeKind.CALL, 2, 1, 0), caller]
        out = [r for r in read_records(fold_lines(lines)) if is_node(r)]
        assert out[0]["signature"] == signature(json.loads(callee), {})
        assert out[1]["signature"] == signature(
            json.loads(caller), {0: out[0]["signature"]}
        )
        # Without this the assertion above holds for a signature that ignores by_slot entirely:
        # both sides would then be the empty-map value, and the test would confirm itself.
        assert out[1]["signature"] != signature(json.loads(caller), {})

    def test_two_callers_differing_only_in_a_callees_exit_kind_do_not_share_a_signature(
        self,
    ):
        # A threw-callee and a normal-callee must not fold together. This is the property the
        # signature-over-signature composition has to preserve: the values change, the
        # equivalence relation does not.
        lines = [
            _projected(1, CALLEE, [], depth=1, file="D.java"),
            edge_line(EdgeKind.CALL, 2, 1, 0),
            _projected(2, METHOD, [CALL_ITEM]),
            _projected(3, CALLEE, [], depth=1, file="D.java", exit_kind="threw"),
            edge_line(EdgeKind.CALL, 4, 3, 0),
            _projected(4, METHOD, [CALL_ITEM]),
        ]
        signed = {
            r["id"]: r["signature"]
            for r in read_records(fold_lines(lines))
            if is_node(r)
        }
        assert signed[1] != signed[3]
        assert signed[2] != signed[4]

    def test_an_uninstrumented_call_signs_over_its_static_target(self):
        node = json.loads(_projected(1, METHOD, [CALL_ITEM]))
        other = {
            **node,
            "body": [
                {**CALL_ITEM, "target": {"cls": "demo/E", "method": "z", "desc": "()V"}}
            ],
        }
        assert signature(node, {}) != signature(other, {})

    def test_a_callees_signature_is_dropped_once_its_caller_consumed_it(self):
        # The memory bound: the id->signature dict must hold only the open frames' children.
        signatures: dict[int, str] = {}
        lines = [
            _projected(1, CALLEE, [], depth=1, file="D.java"),
            edge_line(EdgeKind.CALL, 2, 1, 0),
            _projected(2, METHOD, [CALL_ITEM]),
        ]
        written = list(_fold_into(signatures, lines, DEFAULT_SPLIT_RATIO))
        assert len(written) == 3
        assert list(signatures) == [
            2
        ], "the callee's signature outlived its only consumer"

    def test_each_nodes_edges_are_written_immediately_before_it(self):
        lines = [
            _projected(1, CALLEE, [], depth=1, file="D.java"),
            edge_line(EdgeKind.CALL, 3, 1, 0),
            _projected(2, CALLEE, [], depth=1, file="D.java"),
            edge_line(EdgeKind.CALL, 3, 2, 1),
            _projected(3, METHOD, [CALL_ITEM, {**CALL_ITEM, "line": 6, "site": 2}]),
        ]
        out = [
            f"inv{r['id']}" if is_node(r) else f"{r['e']} {r['from']}->{r['to']}"
            for r in read_records(fold_lines(lines))
        ]
        assert out == ["inv1", "inv2", "call 3->1", "call 3->2", "inv3"]

    def test_a_callees_line_and_its_edge_still_precede_its_callers_line(self):
        # The one ordering property every consumer relies on. Edges move later in the file than
        # walk put them -- to immediately before their source node -- and that is still valid
        # post-order only because the source node is the caller.
        lines = [
            _projected(1, CALLEE, [], depth=1, file="D.java"),
            edge_line(EdgeKind.CALL, 2, 1, 0),
            _projected(2, METHOD, [CALL_ITEM]),
        ]
        records = list(read_records(fold_lines(lines)))
        positions = {
            (r["id"] if is_node(r) else ("edge", r["from"], r["to"])): i
            for i, r in enumerate(records)
        }
        assert positions[1] < positions[("edge", 2, 1)] < positions[2]

    def test_a_sql_node_and_its_edge_pass_through_unsigned(self):
        sql = node_line(
            NodeKind.SQL,
            1,
            {"line": 30, "method": "prepareStatement", "text": "select 1 from dual"},
        )
        caller = _projected(2, METHOD, [{"what": "sql", "line": 30}])
        lines = [sql, edge_line(EdgeKind.EMITS, 2, 1, 0), caller]
        out = list(read_records(fold_lines(lines)))
        assert [r.get("n", "") or r.get("e", "") for r in out] == [
            "sql",
            "emits",
            "inv",
        ]
        assert "signature" not in out[0]
        assert out[2]["signature"] == signature(json.loads(caller), {})

    def test_is_lazy(self):
        pulled = []

        def lines():
            for node_id in (1, 2):
                pulled.append(node_id)
                yield _projected(node_id, METHOD, [])

        stream = fold_lines(lines())
        next(stream)
        assert pulled == [1]
