"""Tests for trace_decide: outcomes from branch events and source constructs."""

from org.mojo.tools.trace_ast import constructs_of
from org.mojo.tools.trace_decide import decisions_for


def _branch(line, site, taken, target):
    return {
        "what": "branch",
        "line": line,
        "site": site,
        "taken": taken,
        "targetLine": target,
    }


def _switch(line, site, key, arm):
    return {"what": "branch", "line": line, "site": site, "key": key, "arm": arm}


SRC_IF = (
    "class C {\n"
    "  void m(int x) {\n"
    "    if (x > 0) {\n"
    "      a();\n"
    "    } else {\n"
    "      b();\n"
    "    }\n"
    "    c();\n"
    "  }\n"
    "}\n"
)


class TestIf:
    def _decide(self, events):
        return decisions_for(constructs_of(SRC_IF.encode(), "C", "m", ("int",)), events)

    def test_falling_through_reaches_the_first_arm(self):
        # The jump guards the then-arm, so not taking it means the then-arm ran.
        (d,) = self._decide([_branch(3, 0, False, 6)])
        assert (d["kind"], d["text"], d["taken"]) == ("if", "x > 0", ["then"])

    def test_taking_the_jump_reaches_the_else_arm(self):
        (d,) = self._decide([_branch(3, 0, True, 6)])
        assert d["taken"] == ["else"]

    def test_both_arms_across_two_evaluations(self):
        (d,) = self._decide([_branch(3, 0, False, 6), _branch(3, 0, True, 6)])
        assert d["taken"] == ["then", "else"]

    def test_a_construct_with_no_branch_event_never_ran(self):
        (d,) = self._decide([])
        assert d["taken"] == []
        assert d["ran"] is False

    def test_a_construct_with_a_branch_event_ran(self):
        (d,) = self._decide([_branch(3, 0, False, 6)])
        assert d["ran"] is True


class TestSameLine:
    SRC = (
        "class C {\n"
        "  void m(int k) {\n"
        "    if (k > 0) { if (k > 10) { a(); } }\n"
        "  }\n"
        "}\n"
    )

    def _decide(self, events):
        return decisions_for(
            constructs_of(self.SRC.encode(), "C", "m", ("int",)), events
        )

    def test_sites_separate_two_conditions_on_one_line(self):
        # Ascending sites match conditions left to right. Outer is site 1, inner site 2.
        (outer,) = self._decide([_branch(3, 1, False, 4), _branch(3, 2, True, 3)])
        assert (outer.get("text"), outer["taken"]) == ("k > 0", ["then"])
        (inner,) = outer["children"]
        assert (inner["text"], inner["taken"]) == ("k > 10", ["skip"])

    def test_the_inner_condition_can_run_more_often_than_it_is_reached(self):
        events = [
            _branch(3, 1, False, 4),
            _branch(3, 2, False, 3),
            _branch(3, 1, False, 4),
            _branch(3, 2, True, 3),
        ]
        (outer,) = self._decide(events)
        assert outer["taken"] == ["then"]
        assert outer["children"][0]["taken"] == ["then", "skip"]


class TestLoops:
    SRC = (
        "class C {\n"
        "  void m(int k) {\n"
        "    while (k > 0) {\n"
        "      a();\n"
        "    }\n"
        "  }\n"
        "}\n"
    )

    def _decide(self, events):
        return decisions_for(
            constructs_of(self.SRC.encode(), "C", "m", ("int",)), events
        )

    def test_body_entries_are_counted_not_condition_evaluations(self):
        # Three passes: the condition is evaluated four times, the last one ending the loop.
        events = [_branch(3, 0, False, 5)] * 3 + [_branch(3, 0, True, 5)]
        (d,) = self._decide(events)
        assert d["kind"] == "loop:while"
        assert d["iterations"] == 3
        assert d["evaluations"] == 4

    def test_a_loop_whose_body_never_ran(self):
        (d,) = self._decide([_branch(3, 0, True, 5)])
        assert d["iterations"] == 0
        assert d["ran"] is True


class TestDoWhile:
    SRC = (
        "class C {\n"
        "  void m(int k) {\n"
        "    do {\n"
        "      a();\n"
        "    } while (k > 0);\n"
        "  }\n"
        "}\n"
    )

    def test_the_body_runs_before_the_first_test(self):
        # A do-while body runs once more than its back-edge is taken.
        cs = constructs_of(self.SRC.encode(), "C", "m", ("int",))
        (d,) = decisions_for(cs, [_branch(5, 0, True, 4), _branch(5, 0, False, 4)])
        assert d["kind"] == "loop:do"
        assert d["iterations"] == 2


class TestSwitch:
    SRC = (
        "class C {\n"
        "  void m(int k) {\n"
        "    switch (k) {\n"
        "      case 1: a(); break;\n"
        "      case 2: b(); break;\n"
        "      default: c();\n"
        "    }\n"
        "  }\n"
        "}\n"
    )

    def _decide(self, events):
        return decisions_for(
            constructs_of(self.SRC.encode(), "C", "m", ("int",)), events
        )

    def test_the_key_names_the_case_that_ran(self):
        (d,) = self._decide([_switch(3, 0, 2, 1)])
        assert d["kind"] == "switch"
        assert d["taken"] == ["key:2"]

    def test_a_default_arm_is_named_as_such(self):
        (d,) = self._decide([_switch(3, 0, 7, -1)])
        assert d["taken"] == ["default"]


class TestPasses:
    SRC = (
        "class C {\n"
        "  void m(int k) {\n"
        "    for (int i = 0; i < k; i++) {\n"
        "      if (i > 1) {\n"
        "        a();\n"
        "      }\n"
        "    }\n"
        "  }\n"
        "}\n"
    )

    def _decide(self, events):
        return decisions_for(
            constructs_of(self.SRC.encode(), "C", "m", ("int",)), events
        )

    def test_each_pass_reports_only_what_happened_in_it(self):
        # Three passes; the inner if takes its arm only on the last one.
        events = [
            _branch(3, 0, False, 7),
            _branch(4, 1, True, 6),
            _branch(3, 0, False, 7),
            _branch(4, 1, True, 6),
            _branch(3, 0, False, 7),
            _branch(4, 1, False, 6),
            _branch(3, 0, True, 7),
        ]
        (loop,) = self._decide(events)
        assert loop["iterations"] == 3
        assert [p["decisions"][0]["taken"] for p in loop["passes"]] == [
            ["skip"],
            ["skip"],
            ["then"],
        ]

    def test_the_final_evaluation_that_ends_the_loop_is_not_a_pass(self):
        events = [
            _branch(3, 0, False, 7),
            _branch(4, 1, True, 6),
            _branch(3, 0, True, 7),
        ]
        (loop,) = self._decide(events)
        assert len(loop["passes"]) == 1

    def test_a_non_loop_construct_has_no_passes(self):
        events = [_branch(3, 0, True, 7)]
        (loop,) = self._decide(events)
        assert loop["passes"] == []
        assert loop["children"][0]["passes"] == []


class TestPassInvariants:
    """`iterations` and `passes` must agree: the fold divides one by the other."""

    DO = (
        "class C {\n"
        "  void m(int k) {\n"
        "    do {\n"
        "      a();\n"
        "    } while (k > 0);\n"
        "  }\n"
        "}\n"
    )

    WHILE = (
        "class C {\n"
        "  void m(int k) {\n"
        "    while (k > 0) {\n"
        "      a();\n"
        "    }\n"
        "  }\n"
        "}\n"
    )

    def test_a_do_while_reports_a_pass_for_the_body_that_ran_before_the_first_test(
        self,
    ):
        cs = constructs_of(self.DO.encode(), "C", "m", ("int",))
        (d,) = decisions_for(cs, [_branch(5, 0, True, 4), _branch(5, 0, False, 4)])
        assert d["iterations"] == 2
        assert len(d["passes"]) == 2

    def test_every_loop_has_one_pass_per_iteration(self):
        cs = constructs_of(self.WHILE.encode(), "C", "m", ("int",))
        events = [_branch(3, 0, False, 5)] * 3 + [_branch(3, 0, True, 5)]
        (d,) = decisions_for(cs, events)
        assert d["iterations"] == len(d["passes"]) == 3

    def test_each_pass_names_the_body_items_that_ran_in_it(self):
        cs = constructs_of(self.WHILE.encode(), "C", "m", ("int",))
        call = {"what": "call", "line": 4, "site": 9, "target": {"method": "a"}}
        events = [
            _branch(3, 0, False, 5),
            call,
            _branch(3, 0, False, 5),
            call,
            _branch(3, 0, True, 5),
        ]
        (d,) = decisions_for(cs, events)
        assert [p["items"] for p in d["passes"]] == [[1], [3]]


class TestTryCatch:
    SRC = (
        "class C {\n"
        "  void m(int k) {\n"
        "    try {\n"
        "      a();\n"
        "    } catch (ArithmeticException e) {\n"
        "      b();\n"
        "    }\n"
        "  }\n"
        "}\n"
    )

    def _decide(self, events):
        return decisions_for(
            constructs_of(self.SRC.encode(), "C", "m", ("int",)), events
        )

    def _step(self, line):
        return {"what": "step", "line": line, "site": 0}

    def test_a_catch_that_ran_is_reported_from_the_lines_that_ran(self):
        # Entering a handler is exception dispatch, not a jump: there is no branch event. The
        # catch body's own line events are what say it ran.
        (t,) = self._decide([self._step(4), self._step(5), self._step(6)])
        assert t["kind"] == "try"
        assert t["ran"] is True
        (catch,) = t["children"]
        assert (catch["kind"], catch["ran"]) == ("catch:ArithmeticException", True)

    def test_a_catch_that_did_not_run_says_so(self):
        (t,) = self._decide([self._step(4)])
        assert t["ran"] is True
        assert t["children"][0]["ran"] is False

    def test_a_try_that_was_never_reached_says_so(self):
        (t,) = self._decide([])
        assert t["ran"] is False
        assert t["children"][0]["ran"] is False


class TestShortCircuit:
    """`a || b` is one construct, two branch events, and ONE outcome per evaluation."""

    SRC = (
        "class C {\n"
        "  void m(String a, String b) {\n"
        "    if (a == null || b == null) {\n"
        "      x();\n"
        "    } else {\n"
        "      y();\n"
        "    }\n"
        "  }\n"
        "}\n"
    )

    def _decide(self, events):
        return decisions_for(
            constructs_of(self.SRC.encode(), "C", "m", ("String", "String")), events
        )

    def test_a_short_circuit_on_the_first_operand_reports_one_arm(self):
        # `a == null` true jumps straight to the then-arm; the second operand never runs.
        (d,) = self._decide([_branch(3, 0, True, 4)])
        assert d["taken"] == ["then"]
        assert d["evaluations"] == 1

    def test_both_operands_evaluated_still_reports_one_arm(self):
        # Neither jumps: control falls through into the then-arm.
        (d,) = self._decide([_branch(3, 0, False, 4), _branch(3, 1, False, 4)])
        assert d["taken"] == ["then"]
        assert d["evaluations"] == 1

    def test_the_second_operand_deciding_against_reports_the_else_arm(self):
        (d,) = self._decide([_branch(3, 0, False, 4), _branch(3, 1, True, 6)])
        assert d["taken"] == ["else"]
        assert d["evaluations"] == 1

    def test_two_invocations_are_two_evaluations(self):
        (d,) = self._decide(
            [
                _branch(3, 0, False, 4),
                _branch(3, 1, True, 6),
                _branch(3, 0, True, 4),
            ]
        )
        assert d["evaluations"] == 2
        assert d["taken"] == ["else", "then"]


class TestNoSubtreeDuplication:
    """A loop's children live in its passes, not alongside them.

    Emitting both doubles the decision tree at every nesting level. A converted legacy program
    nests else-if chains twenty deep, which turned 1682 trace events into 92MB of JSON.
    """

    SRC = (
        "class C {\n"
        "  void m(int k) {\n"
        "    for (int i = 0; i < k; i++) {\n"
        "      if (i > 1) {\n"
        "        a();\n"
        "      }\n"
        "    }\n"
        "  }\n"
        "}\n"
    )

    def _decide(self, events):
        return decisions_for(
            constructs_of(self.SRC.encode(), "C", "m", ("int",)), events
        )

    def test_a_loop_carries_its_nested_constructs_only_in_its_passes(self):
        events = [
            _branch(3, 0, False, 7),
            _branch(4, 1, True, 6),
            _branch(3, 0, True, 7),
        ]
        (loop,) = self._decide(events)

        assert loop["children"] == []
        assert [d["kind"] for d in loop["passes"][0]["decisions"]] == ["if"]

    def test_a_non_loop_construct_still_carries_its_children(self):
        src = (
            "class C {\n"
            "  void m(int k) {\n"
            "    if (k > 0) {\n"
            "      if (k > 5) { a(); }\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        (outer,) = decisions_for(constructs_of(src.encode(), "C", "m", ("int",)), [])
        assert [c["kind"] for c in outer["children"]] == ["if"]

    def test_the_tree_stays_linear_in_nesting_depth(self):
        # Twelve nested ifs inside a loop. With children duplicated per pass this is 2**12 nodes.
        body = "".join(f"{'  ' * (i + 3)}if (k > {i}) {{\n" for i in range(12))
        close = "".join(f"{'  ' * (14 - i)}}}\n" for i in range(12))
        src = (
            "class C {\n  void m(int k) {\n    for (int i = 0; i < k; i++) {\n"
            + body
            + close
            + "    }\n  }\n}\n"
        )
        (loop,) = decisions_for(constructs_of(src.encode(), "C", "m", ("int",)), [])

        def count(d):
            return (
                1
                + sum(count(c) for c in d["children"])
                + sum(count(x) for p in d["passes"] for x in p["decisions"])
            )

        assert count(loop) < 30
