"""Tests for trace_project: resolving trace steps onto source CFG blocks."""

import pytest

from org.mojo.tools.trace_project import (
    Cfg,
    Decision,
    Resolution,
    _decision_json,
    cfg_of,
    descriptor_params,
    decisions_of,
    project_walk,
    require_branch_capture,
    resolve_blocks,
)

# ── helpers ───────────────────────────────────────────────────────────────────


def _trace(blocks: dict[str, list[int]], edges: list[tuple[str, str]]) -> dict:
    return {
        "class": "C",
        "method": "m",
        "blocks": [
            {"id": bid, "stmts": [{"line": n, "text": f"s{n}"} for n in lines]}
            for bid, lines in blocks.items()
        ],
        "edges": [{"fromBlock": a, "toBlock": b} for a, b in edges],
        "structure": {"kind": "method", "line": 1, "parts": {}, "children": []},
    }


def _visits(blocks: tuple[str, ...]) -> tuple[Resolution, ...]:
    """Resolutions for a sequence of visited blocks, one body item each."""
    return tuple(Resolution(i, block, True) for i, block in enumerate(blocks))


# ── cfg_of ────────────────────────────────────────────────────────────────────


class TestCfgOf:
    def test_reads_blocks_edges_and_entry(self):
        cfg = cfg_of(_trace({"B0": [10, 11], "B1": [12]}, [("B0", "B1")]))
        assert cfg.entry == "B0"
        assert cfg.lines == {"B0": frozenset({10, 11}), "B1": frozenset({12})}
        assert cfg.successors == {"B0": ("B1",), "B1": ()}

    def test_the_entry_is_the_first_block_in_declaration_order(self):
        cfg = cfg_of(_trace({"B3": [10], "B0": [11]}, []))
        assert cfg.entry == "B3"

    def test_a_block_with_no_statements_has_no_lines(self):
        cfg = cfg_of(_trace({"B0": []}, []))
        assert cfg.lines == {"B0": frozenset()}


# ── resolve_blocks ────────────────────────────────────────────────────────────


class TestResolveBlocks:
    def test_consecutive_lines_in_one_block_stay_in_that_block(self):
        cfg = cfg_of(_trace({"B0": [10, 11, 12]}, []))
        assert resolve_blocks(cfg, (10, 11, 12)) == ("B0", "B0", "B0")

    def test_a_step_beyond_the_current_block_moves_to_the_matching_successor(self):
        cfg = cfg_of(
            _trace({"B0": [10], "B1": [11], "B2": [12]}, [("B0", "B1"), ("B0", "B2")])
        )
        assert resolve_blocks(cfg, (10, 12)) == ("B0", "B2")

    def test_a_line_shared_by_two_blocks_resolves_to_the_reachable_one(self):
        # B1 and B2 both report line 11 -- the short-circuit case. Only B2 is reachable from B0,
        # so a global line lookup could pick B1 and claim a block ran that never did.
        cfg = cfg_of(
            _trace({"B0": [10], "B1": [11], "B2": [11]}, [("B0", "B2"), ("B1", "B2")])
        )
        assert resolve_blocks(cfg, (10, 11)) == ("B0", "B2")

    def test_a_loop_revisits_its_header(self):
        # B0 header, B1 body, back to B0, then exit B2.
        cfg = cfg_of(
            _trace(
                {"B0": [10], "B1": [11], "B2": [12]},
                [("B0", "B1"), ("B1", "B0"), ("B0", "B2")],
            )
        )
        assert resolve_blocks(cfg, (10, 11, 10, 11, 10, 12)) == (
            "B0",
            "B1",
            "B0",
            "B1",
            "B0",
            "B2",
        )

    def test_the_nearest_matching_block_wins_when_several_are_reachable(self):
        # Both B1 and B3 report line 11; B1 is one hop away, B3 is two.
        cfg = cfg_of(
            _trace(
                {"B0": [10], "B1": [11], "B2": [99], "B3": [11]},
                [("B0", "B1"), ("B0", "B2"), ("B2", "B3")],
            )
        )
        assert resolve_blocks(cfg, (10, 11)) == ("B0", "B1")

    def test_an_unresolvable_line_yields_the_empty_block_and_does_not_stop_the_walk(
        self,
    ):
        cfg = cfg_of(_trace({"B0": [10], "B1": [11]}, [("B0", "B1")]))
        assert resolve_blocks(cfg, (10, 999, 11)) == ("B0", "", "B1")

    def test_an_unresolvable_line_does_not_move_the_cursor(self):
        # After the unknown line the walk must still be at B0, so 11 resolves normally.
        cfg = cfg_of(_trace({"B0": [10], "B1": [11]}, [("B0", "B1")]))
        assert resolve_blocks(cfg, (999, 10, 11)) == ("", "B0", "B1")

    def test_no_steps_resolves_to_nothing(self):
        assert resolve_blocks(cfg_of(_trace({"B0": [10]}, [])), ()) == ()


# ── decisions_of ──────────────────────────────────────────────────────────────


def _construct(kind, line, parts, children=()):
    return {
        "kind": kind,
        "line": line,
        "parts": parts,
        "children": [dict(c) for c in children],
    }


class TestDecisionsOf:
    def test_an_if_reports_the_arm_whose_entry_block_was_visited(self):
        structure = _construct(
            "method", 1, {}, [_construct("if", 3, {"then": "B3", "else": "B4"})]
        )
        (decision,) = decisions_of(structure, _visits(("B0", "B3", "B5")))
        assert (decision.kind, decision.line) == ("if", 3)
        assert decision.taken == ("then",)

    def test_an_if_taken_both_ways_across_the_invocation_reports_both(self):
        structure = _construct(
            "method", 1, {}, [_construct("if", 3, {"then": "B3", "else": "B4"})]
        )
        (decision,) = decisions_of(structure, _visits(("B3", "B4")))
        assert decision.taken == ("then", "else")

    def test_a_construct_never_entered_is_reported_with_nothing_taken(self):
        structure = _construct(
            "method", 1, {}, [_construct("if", 3, {"then": "B3", "else": "B4"})]
        )
        (decision,) = decisions_of(structure, _visits(("B0", "B9")))
        assert decision.taken == ()
        assert decision.iterations == 0

    def test_a_loop_counts_body_entries_as_iterations(self):
        # Three header evaluations, two body entries: the third evaluation is what ended the loop.
        structure = _construct(
            "method",
            1,
            {},
            [_construct("loop:while", 3, {"header": "B1", "body": "B2", "exit": "B7"})],
        )
        (decision,) = decisions_of(
            structure, _visits(("B0", "B1", "B2", "B1", "B2", "B1", "B7"))
        )
        assert decision.kind == "loop:while"
        assert decision.iterations == 2
        assert set(decision.taken) == {"header", "body", "exit"}

    def test_nesting_is_preserved(self):
        structure = _construct(
            "method",
            1,
            {},
            [
                _construct(
                    "loop:while",
                    3,
                    {"header": "B1", "body": "B2", "exit": "B7"},
                    [_construct("if", 4, {"then": "B3"})],
                )
            ],
        )
        (loop,) = decisions_of(structure, _visits(("B1", "B2", "B3", "B1", "B7")))
        assert loop.iterations == 1
        (inner,) = loop.children
        assert (inner.kind, inner.line, inner.taken) == ("if", 4, ("then",))

    def test_a_switch_reports_only_the_arms_that_ran(self):
        structure = _construct(
            "method",
            1,
            {},
            [_construct("switch", 3, {"arm:0": "B3", "arm:1": "B4", "default": "B5"})],
        )
        (decision,) = decisions_of(structure, _visits(("B0", "B4")))
        assert decision.taken == ("arm:1",)

    def test_role_order_follows_the_structure_not_the_visit_order(self):
        # parts are declared then/else; visiting else first must not reorder them, or two
        # invocations taking the same arms in different orders would look different.
        structure = _construct(
            "method", 1, {}, [_construct("if", 3, {"then": "B3", "else": "B4"})]
        )
        assert decisions_of(structure, _visits(("B4", "B3")))[0].taken == (
            "then",
            "else",
        )

    def test_unresolved_steps_do_not_inflate_a_non_loop_constructs_iterations(self):
        # An unresolved step contributes "" to visited. A construct with no header role must not
        # count those as iterations.
        structure = _construct(
            "method", 1, {}, [_construct("if", 3, {"then": "B3", "else": "B4"})]
        )
        (decision,) = decisions_of(structure, _visits(("B3", "", "", "")))
        assert decision.iterations == 0

    def test_iterations_counts_body_executions_not_header_evaluations(self):
        # A for loop evaluates its condition once more than it runs its body -- the last evaluation
        # is what ends the loop. Counting header visits reports one iteration too many.
        structure = _construct(
            "method",
            1,
            {},
            [_construct("loop:for", 3, {"header": "B1", "body": "B2", "exit": "B7"})],
        )
        visited = ("B1", "B2", "B1", "B2", "B1", "B2", "B1", "B7")

        (decision,) = decisions_of(structure, _visits(visited))

        assert decision.iterations == 3

    def test_a_loop_whose_body_never_ran_reports_zero_iterations(self):
        structure = _construct(
            "method",
            1,
            {},
            [_construct("loop:while", 3, {"header": "B1", "body": "B2", "exit": "B7"})],
        )

        (decision,) = decisions_of(structure, _visits(("B0", "B1", "B7")))

        assert decision.iterations == 0
        assert set(decision.taken) == {"header", "exit"}

    def test_the_method_root_itself_produces_no_decision(self):
        structure = _construct("method", 1, {}, [])
        assert decisions_of(structure, _visits(("B0",))) == ()


class TestPerIterationDecisions:
    def _loop_with_if(self):
        return _construct(
            "method",
            1,
            {},
            [
                _construct(
                    "loop:for",
                    3,
                    {"header": "B1", "body": "B2", "exit": "B9"},
                    [_construct("if", 4, {"then": "B3", "else": "B4"})],
                )
            ],
        )

    def test_each_pass_reports_only_the_arms_that_ran_in_it(self):
        # then, else, then -- the aggregate cannot say this, which is the whole point.
        visited = (
            "B1",
            "B2",
            "B3",
            "B1",
            "B2",
            "B4",
            "B1",
            "B2",
            "B3",
            "B1",
            "B9",
        )

        (loop,) = decisions_of(self._loop_with_if(), _visits(visited))

        assert loop.iterations == 3
        assert len(loop.passes) == 3
        assert [p.decisions[0].taken for p in loop.passes] == [
            ("then",),
            ("else",),
            ("then",),
        ]

    def test_the_aggregate_still_reports_both_arms(self):
        visited = ("B1", "B2", "B3", "B1", "B2", "B4", "B1", "B9")

        (loop,) = decisions_of(self._loop_with_if(), _visits(visited))

        assert loop.children[0].taken == ("then", "else")

    def test_the_final_header_evaluation_is_not_a_pass(self):
        # The condition is evaluated once more to end the loop; that evaluation ran no body.
        visited = ("B1", "B2", "B3", "B1", "B9")

        (loop,) = decisions_of(self._loop_with_if(), _visits(visited))

        assert len(loop.passes) == 1
        assert loop.passes[0].decisions[0].taken == ("then",)

    def test_a_pass_that_left_the_loop_does_not_claim_the_items_after_it(self):
        # A break leaves for the exit without a final header evaluation, and everything from there
        # on ran outside the loop.
        visited = ("B1", "B2", "B3", "B1", "B2", "B9", "B9")

        (loop,) = decisions_of(self._loop_with_if(), _visits(visited))

        assert [p.items for p in loop.passes] == [(1, 2), (4,)]

    def test_a_non_loop_construct_has_no_passes(self):
        structure = _construct(
            "method", 1, {}, [_construct("if", 3, {"then": "B3", "else": "B4"})]
        )

        (decision,) = decisions_of(structure, _visits(("B3",)))

        assert decision.passes == ()

    def test_a_loop_that_never_ran_its_body_has_no_passes(self):
        (loop,) = decisions_of(self._loop_with_if(), _visits(("B1", "B9")))

        assert loop.iterations == 0
        assert loop.passes == ()

    def test_a_nested_loop_segments_within_its_enclosing_pass(self):
        structure = _construct(
            "method",
            1,
            {},
            [
                _construct(
                    "loop:for",
                    3,
                    {"header": "B1", "body": "B2", "exit": "B9"},
                    [
                        _construct(
                            "loop:while",
                            4,
                            {"header": "B5", "body": "B6", "exit": "B8"},
                        )
                    ],
                )
            ],
        )
        # Outer pass 1 runs the inner body twice, outer pass 2 runs it once.
        visited = (
            "B1",
            "B2",
            "B5",
            "B6",
            "B5",
            "B6",
            "B5",
            "B8",
            "B1",
            "B2",
            "B5",
            "B6",
            "B5",
            "B8",
            "B1",
            "B9",
        )

        (outer,) = decisions_of(structure, _visits(visited))

        assert outer.iterations == 2
        assert [p.decisions[0].iterations for p in outer.passes] == [2, 1]

    def test_passes_appear_in_the_json(self):
        visited = ("B1", "B2", "B3", "B1", "B9")

        decision = _decision_json(
            decisions_of(self._loop_with_if(), _visits(visited))[0]
        )

        assert decision["passes"] == [
            {
                "decisions": [
                    {
                        "kind": "if",
                        "line": 4,
                        "text": "",
                        "taken": ["then"],
                        "iterations": 0,
                        "passes": [],
                        "children": [],
                    }
                ],
                "items": [1, 2],
            }
        ]


# ── project_walk ──────────────────────────────────────────────────────────────


class TestProjectWalk:
    def _walk(self, body):
        return {
            "sources": {"C": "C.java"},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "body": body,
                }
            ],
        }

    def _cfg_trace(self):
        trace = _trace(
            {"B0": [10], "B1": [11], "B2": [12]}, [("B0", "B1"), ("B0", "B2")]
        )
        trace["structure"] = _construct(
            "method", 9, {}, [_construct("if", 10, {"then": "B1", "else": "B2"})]
        )
        return trace

    def test_an_invocation_gains_its_visited_blocks_and_decisions(self):
        walk = self._walk(
            [
                {"what": "step", "line": 10, "site": 0},
                {"what": "step", "line": 12, "site": 1},
            ]
        )
        out = project_walk(walk, {("C", "m", "()V"): self._cfg_trace()})

        root = out["roots"][0]
        assert root["visited"] == ["B0", "B2"]
        assert root["decisions"] == [
            {
                "kind": "if",
                "line": 10,
                "text": "",
                "taken": ["else"],
                "iterations": 0,
                "passes": [],
                "children": [],
            }
        ]
        assert root["cfgMissing"] is False

    def test_a_method_with_no_cfg_is_marked_rather_than_dropped(self):
        walk = self._walk([{"what": "step", "line": 10, "site": 0}])
        out = project_walk(walk, {})

        root = out["roots"][0]
        assert root["cfgMissing"] is True
        assert root["visited"] == []
        assert root["decisions"] == []
        # The invocation itself survives -- a missing CFG must not delete evidence of execution.
        assert root["method"]["method"] == "m"

    def test_callees_are_projected_too(self):
        walk = self._walk(
            [
                {
                    "what": "call",
                    "line": 10,
                    "site": 0,
                    "target": {"cls": "C", "method": "m", "desc": "()V"},
                    "callees": [
                        {
                            "method": {"cls": "C", "method": "m", "desc": "()V"},
                            "exitKind": "normal",
                            "body": [{"what": "step", "line": 11, "site": 0}],
                        }
                    ],
                }
            ]
        )
        out = project_walk(walk, {("C", "m", "()V"): self._cfg_trace()})

        callee = out["roots"][0]["body"][0]["callees"][0]
        assert callee["visited"] == ["B1"]
        assert callee["decisions"][0]["taken"] == ["then"]


class TestCallsResolveBlocks:
    """Call events are evidence of block entry, not decoration.

    `if (c) { f(); }` on one line puts the condition and the arm on the same source line, so the
    line steps alone cannot separate them -- but the trace also carries a call event naming `f`,
    and only the arm's block invokes `f`. The trace settles it; reading half of it did not.
    """

    def _if_on_one_line(self):
        # B0 header@6, B2 condition@7, B4 then-arm@7 calling add, B5 exit@9.
        return {
            "class": "C",
            "method": "run",
            "blocks": [
                {"id": "B0", "stmts": [{"line": 6, "text": "i < limit"}]},
                {"id": "B2", "stmts": [{"line": 7, "text": "i % 2 == 0"}]},
                {"id": "B4", "stmts": [{"line": 7, "text": "add(i);"}]},
                {"id": "B5", "stmts": [{"line": 9, "text": "return;"}]},
            ],
            "edges": [
                {"fromBlock": "B0", "toBlock": "B2"},
                {"fromBlock": "B2", "toBlock": "B4", "label": "T"},
                {"fromBlock": "B2", "toBlock": "B0", "label": "F"},
                {"fromBlock": "B4", "toBlock": "B0"},
                {"fromBlock": "B0", "toBlock": "B5"},
            ],
            "structure": _construct(
                "method",
                5,
                {},
                [
                    _construct(
                        "loop:for",
                        6,
                        {"header": "B0", "body": "B2", "exit": "B5"},
                        [_construct("if", 7, {"then": "B4"})],
                    )
                ],
            ),
        }

    def _body(self, arm_ran: bool):
        items = [
            {"what": "step", "line": 6, "site": 0},
            {"what": "step", "line": 7, "site": 1},
        ]
        if arm_ran:
            items.append(
                {
                    "what": "call",
                    "line": 7,
                    "site": 2,
                    "target": {"cls": "C", "method": "add", "desc": "(I)V"},
                    "callees": [],
                }
            )
        return items

    def _decisions(self, arm_ran: bool):
        walk = {
            "sources": {},
            "roots": [
                {
                    "method": {"cls": "C", "method": "run", "desc": "(I)V"},
                    "exitKind": "normal",
                    "body": self._body(arm_ran),
                }
            ],
        }
        out = project_walk(walk, {("C", "run", "(I)V"): self._if_on_one_line()})
        return out["roots"][0]

    def test_a_call_proves_the_one_line_arm_ran(self):
        root = self._decisions(arm_ran=True)
        assert "B4" in root["visited"]
        if_decision = root["decisions"][0]["children"][0]
        assert if_decision["taken"] == ["then"]

    def test_without_the_call_the_arm_is_definitively_not_taken(self):
        root = self._decisions(arm_ran=False)
        assert "B4" not in root["visited"]
        if_decision = root["decisions"][0]["children"][0]
        assert if_decision["taken"] == []

    def test_a_call_in_the_current_block_does_not_advance_the_cursor(self):
        # `f();` alone emits a line step and a call event for the SAME statement. The block must
        # absorb both rather than treating the call as evidence of moving on.
        cfg = {
            "class": "C",
            "method": "m",
            "blocks": [
                {"id": "B0", "stmts": [{"line": 3, "text": "f();"}]},
                {"id": "B1", "stmts": [{"line": 4, "text": "g();"}]},
            ],
            "edges": [{"fromBlock": "B0", "toBlock": "B1"}],
            "structure": _construct("method", 2, {}, []),
        }
        walk = {
            "sources": {},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "body": [
                        {"what": "step", "line": 3, "site": 0},
                        {
                            "what": "call",
                            "line": 3,
                            "site": 1,
                            "target": {"cls": "C", "method": "f", "desc": "()V"},
                            "callees": [],
                        },
                    ],
                }
            ],
        }
        out = project_walk(walk, {("C", "m", "()V"): cfg})
        assert out["roots"][0]["visited"] == ["B0", "B0"]


class TestBranchResolution:
    """A branch event names where control went, so no polarity has to be assumed.

    `taken` means the jump reached `targetLine`; javac jumps away from an `if`'s body but into a
    `do-while`'s, so only the target line tells the two apart.
    """

    def _cfg(self):
        # B0 cond@6, B1 then-arm@6 (same line, no call), B2 after@7.
        return {
            "class": "C",
            "method": "m",
            "blocks": [
                {"id": "B0", "stmts": [{"line": 6, "text": "n > 0"}]},
                {"id": "B1", "stmts": [{"line": 6, "text": "total = total + n;"}]},
                {"id": "B2", "stmts": [{"line": 7, "text": "return total;"}]},
            ],
            "edges": [
                {"fromBlock": "B0", "toBlock": "B1", "label": "T"},
                {"fromBlock": "B0", "toBlock": "B2", "label": "F"},
                {"fromBlock": "B1", "toBlock": "B2"},
            ],
            "structure": _construct(
                "method", 5, {}, [_construct("if", 6, {"then": "B1"})]
            ),
        }

    def _run(self, taken):
        walk = {
            "sources": {},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "(I)I"},
                    "exitKind": "normal",
                    "body": [
                        {"what": "step", "line": 6, "site": 0},
                        {"what": "branch", "line": 6, "taken": taken, "targetLine": 7},
                        {"what": "step", "line": 7, "site": 1},
                    ],
                }
            ],
        }
        return project_walk(walk, {("C", "m", "(I)I"): self._cfg()})["roots"][0]

    def test_a_not_taken_jump_enters_the_guarded_arm(self):
        # The jump targets line 7; not taking it means falling into the arm on line 6.
        root = self._run(taken=False)
        assert "B1" in root["visited"]
        assert root["decisions"][0]["taken"] == ["then"]

    def test_a_taken_jump_skips_the_guarded_arm(self):
        root = self._run(taken=True)
        assert "B1" not in root["visited"]
        assert root["decisions"][0]["taken"] == []

    def test_the_decision_carries_no_undecidability_field_from_the_old_schema(self):
        assert "ambiguous" not in self._run(taken=True)["decisions"][0]

    def test_a_branch_item_is_not_turned_into_a_call(self):
        assert self._run(taken=True)["body"][1] == {
            "what": "branch",
            "line": 6,
            "taken": True,
            "targetLine": 7,
            "block": "B2",
        }

    def test_a_branch_records_its_destination_without_counting_it_as_a_visit(self):
        # The step on line 7 records B2; counting the jump there too would double it.
        root = self._run(taken=True)
        assert [item["block"] for item in root["body"]] == ["B0", "B2", "B2"]
        assert root["visited"] == ["B0", "B2"]


class TestBranchCaptureIsRequired:
    """Missing branch data is a bad input, not a value in the output.

    Where a construct's arms share a source line, only branch events settle which ran. If they were
    not captured the tool cannot answer, and the honest response is to reject the input naming the
    flag to re-run with -- not to emit a third state and let a consumer decide what it means.
    """

    def _walk(self, body):
        return {
            "sources": {},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "body": body,
                }
            ],
        }

    def test_a_walk_with_no_branch_events_is_rejected(self):
        walk = self._walk([{"what": "step", "line": 3, "site": 0}])

        with pytest.raises(ValueError) as excinfo:
            require_branch_capture(walk)

        assert "logging.agent.branch" in str(excinfo.value)

    def test_a_walk_containing_branch_events_is_accepted(self):
        walk = self._walk(
            [
                {"what": "step", "line": 3, "site": 0},
                {"what": "branch", "line": 3, "taken": True, "targetLine": 5},
            ]
        )
        require_branch_capture(walk)

    def test_branch_events_nested_in_a_callee_count(self):
        walk = self._walk(
            [
                {
                    "what": "call",
                    "line": 3,
                    "site": 0,
                    "target": {"cls": "C", "method": "n", "desc": "()V"},
                    "callees": [
                        {
                            "method": {"cls": "C", "method": "n", "desc": "()V"},
                            "exitKind": "normal",
                            "body": [
                                {
                                    "what": "branch",
                                    "line": 9,
                                    "taken": False,
                                    "targetLine": 11,
                                }
                            ],
                        }
                    ],
                }
            ]
        )
        require_branch_capture(walk)

    def test_no_decision_carries_an_undetermined_field(self):
        cfg = {
            "class": "C",
            "method": "m",
            "blocks": [{"id": "B0", "stmts": [{"line": 3, "text": "c"}]}],
            "edges": [],
            "structure": _construct(
                "method", 2, {}, [_construct("if", 3, {"then": "B1"})]
            ),
        }
        walk = self._walk([{"what": "step", "line": 3, "site": 0}])
        decision = project_walk(walk, {("C", "m", "()V"): cfg})["roots"][0][
            "decisions"
        ][0]
        assert "undetermined" not in decision


class TestBodyItemBlocks:
    def _cfg(self):
        return {
            "class": "C",
            "method": "m",
            "blocks": [
                {"id": "B0", "stmts": [{"line": 3, "text": "f();"}]},
                {"id": "B1", "stmts": [{"line": 4, "text": "g();"}]},
            ],
            "edges": [{"fromBlock": "B0", "toBlock": "B1"}],
            "structure": _construct("method", 2, {}, []),
        }

    def test_each_body_item_records_the_block_it_resolved_to(self):
        walk = {
            "sources": {},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "body": [
                        {"what": "step", "line": 3, "site": 0},
                        {"what": "step", "line": 4, "site": 1},
                    ],
                }
            ],
        }
        body = project_walk(walk, {("C", "m", "()V"): self._cfg()})["roots"][0]["body"]
        assert [item["block"] for item in body] == ["B0", "B1"]

    def test_the_blocks_agree_with_visited(self):
        walk = {
            "sources": {},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "body": [
                        {"what": "step", "line": 3, "site": 0},
                        {"what": "step", "line": 4, "site": 1},
                    ],
                }
            ],
        }
        root = project_walk(walk, {("C", "m", "()V"): self._cfg()})["roots"][0]
        assert [item["block"] for item in root["body"]] == root["visited"]

    def test_an_unresolved_item_records_the_empty_block(self):
        walk = {
            "sources": {},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "body": [{"what": "step", "line": 99, "site": 0}],
                }
            ],
        }
        body = project_walk(walk, {("C", "m", "()V"): self._cfg()})["roots"][0]["body"]
        assert body[0]["block"] == ""


class TestPassItems:
    def _cfg(self):
        # B0 header@3, B1 body@4 calling f, B2 exit@6.
        return {
            "class": "C",
            "method": "m",
            "blocks": [
                {"id": "B0", "stmts": [{"line": 3, "text": "i < n"}]},
                {"id": "B1", "stmts": [{"line": 4, "text": "f();"}]},
                {"id": "B2", "stmts": [{"line": 6, "text": "return;"}]},
            ],
            "edges": [
                {"fromBlock": "B0", "toBlock": "B1", "label": "T"},
                {"fromBlock": "B0", "toBlock": "B2", "label": "F"},
                {"fromBlock": "B1", "toBlock": "B0"},
            ],
            "structure": _construct(
                "method",
                2,
                {},
                [
                    _construct(
                        "loop:for", 3, {"header": "B0", "body": "B1", "exit": "B2"}
                    )
                ],
            ),
        }

    def _walk(self):
        def call():
            return {
                "what": "call",
                "line": 4,
                "site": 1,
                "target": {"cls": "C", "method": "f", "desc": "()V"},
                "callees": [
                    {
                        "method": {"cls": "C", "method": "f", "desc": "()V"},
                        "exitKind": "normal",
                        "body": [],
                    }
                ],
            }

        passes = [
            item
            for _ in range(2)
            for item in (
                {"what": "step", "line": 3, "site": 0},
                {"what": "step", "line": 4, "site": 1},
                call(),
            )
        ]
        body = passes + [
            {"what": "step", "line": 3, "site": 0},
            {"what": "step", "line": 6, "site": 2},
        ]
        return {
            "sources": {},
            "roots": [
                {
                    "method": {"cls": "C", "method": "m", "desc": "()V"},
                    "exitKind": "normal",
                    "body": body,
                }
            ],
        }

    def test_each_pass_names_the_body_items_that_ran_in_it(self):
        root = project_walk(self._walk(), {("C", "m", "()V"): self._cfg()})["roots"][0]
        loop = root["decisions"][0]

        assert loop["iterations"] == 2
        assert [p["items"] for p in loop["passes"]] == [[1, 2], [4, 5]]

    def test_the_indices_address_the_real_body_items(self):
        root = project_walk(self._walk(), {("C", "m", "()V"): self._cfg()})["roots"][0]
        loop = root["decisions"][0]
        body = root["body"]

        first = [body[i] for i in loop["passes"][0]["items"]]
        assert [item["what"] for item in first] == ["step", "call"]
        assert first[1]["target"]["method"] == "f"

    def test_passes_still_carry_their_decisions(self):
        root = project_walk(self._walk(), {("C", "m", "()V"): self._cfg()})["roots"][0]
        assert root["decisions"][0]["passes"][0]["decisions"] == []


class TestDescriptorParams:
    """Simple type names from a JVM descriptor, to match against a source declaration."""

    def test_object_parameters_reduce_to_their_simple_name(self):
        assert descriptor_params("(Ljava/lang/String;)Lorg/x/Y;") == ("String",)

    def test_several_parameters_keep_their_order(self):
        assert descriptor_params("(Ljava/util/Optional;Ljava/lang/String;)V") == (
            "Optional",
            "String",
        )

    def test_primitives_use_their_java_names(self):
        assert descriptor_params("(IJZD)V") == ("int", "long", "boolean", "double")

    def test_arrays_report_their_element_type(self):
        assert descriptor_params("([Ljava/lang/String;[I)V") == ("String", "int")

    def test_no_parameters_is_an_empty_tuple(self):
        assert descriptor_params("()V") == ()
