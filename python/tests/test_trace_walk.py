"""Tests for trace_walk: NDJSON runtime trace to invocation tree."""

import json

from org.mojo.tools.trace_walk import (
    Branch,
    CallSite,
    Event,
    EventKind,
    ExitKind,
    Invocation,
    MethodId,
    Step,
    build_walk,
    main,
    NO_ARM as _NO_ARM,
    read_events,
    source_files,
    walk_to_json,
)

# ── helpers ───────────────────────────────────────────────────────────────────

NO_METHOD = MethodId("", "", "")


def _ndjson(*events: dict) -> list[str]:
    return [json.dumps(e) for e in events]


def _enter(cls="com.example.C", m="work", desc="(I)V", depth=1):
    return {"t": "enter", "cls": cls, "m": m, "desc": desc, "depth": depth}


def _exit(cls="com.example.C", m="work", desc="(I)V", depth=1):
    return {"t": "exit", "cls": cls, "m": m, "desc": desc, "depth": depth}


def _step(line, site, cls="com.example.C", m="work", depth=1):
    return {"t": "trace", "cls": cls, "m": m, "l": line, "site": site, "depth": depth}


def _call(
    line,
    site,
    owner="com/example/B",
    name="record",
    desc="(I)V",
    cls="com.example.C",
    m="work",
    depth=1,
):
    return {
        "t": "call",
        "cls": cls,
        "m": m,
        "l": line,
        "site": site,
        "targetOwner": owner,
        "targetName": name,
        "targetDesc": desc,
        "depth": depth,
    }


# ── read_events ───────────────────────────────────────────────────────────────


class TestReadEvents:
    def test_reads_an_enter_with_its_full_identity(self):
        events = read_events(_ndjson(_enter()))
        assert events == (
            Event(
                kind=EventKind.ENTER,
                method=MethodId("com.example.C", "work", "(I)V"),
                line=0,
                site=0,
                depth=1,
                target=NO_METHOD,
                file="",
            ),
        )

    def test_reads_a_call_target_as_a_separate_identity(self):
        (event,) = read_events(_ndjson(_call(15, 2)))
        assert event.kind == EventKind.CALL
        assert event.method == MethodId("com.example.C", "work", "")
        assert event.target == MethodId("com/example/B", "record", "(I)V")
        assert (event.line, event.site) == (15, 2)

    def test_reads_a_class_event_as_a_file_binding(self):
        (event,) = read_events(
            _ndjson({"t": "class", "cls": "com.example.C", "file": "C.java"})
        )
        assert event.kind == EventKind.CLASS
        assert event.method == MethodId("com.example.C", "", "")
        assert event.file == "C.java"

    def test_unknown_event_types_become_other_rather_than_failing(self):
        (event,) = read_events(
            _ndjson({"t": "unheard-of", "cls": "com.example.C", "m": "work"})
        )
        assert event.kind == EventKind.OTHER

    def test_blank_lines_and_stderr_framing_are_skipped(self):
        lines = ["", "[LoggingAgent] loaded", "   ", json.dumps(_enter())]
        assert tuple(e.kind for e in read_events(lines)) == (EventKind.ENTER,)

    def test_the_stderr_j_prefix_is_stripped(self):
        assert tuple(e.kind for e in read_events(["[J] " + json.dumps(_enter())])) == (
            EventKind.ENTER,
        )

    def test_events_keep_their_order(self):
        events = read_events(_ndjson(_enter(), _step(14, 0), _call(15, 1), _exit()))
        assert tuple(e.kind for e in events) == (
            EventKind.ENTER,
            EventKind.TRACE,
            EventKind.CALL,
            EventKind.EXIT,
        )


# ── build_walk ────────────────────────────────────────────────────────────────


class TestBuildWalk:
    def _walk(self, *raw: dict):
        return build_walk(read_events(_ndjson(*raw)))

    def test_a_single_invocation_keeps_its_steps_in_order(self):
        (inv,) = self._walk(_enter(), _step(14, 0), _step(15, 1), _exit())
        assert inv.method == MethodId("com.example.C", "work", "(I)V")
        assert inv.exit_kind == ExitKind.NORMAL
        assert inv.body == (Step(14, 0), Step(15, 1))

    def test_a_call_to_an_instrumented_method_nests_the_callee_at_its_call_site(self):
        (inv,) = self._walk(
            _enter(),
            _step(14, 0),
            _call(15, 1),
            _enter(cls="com.example.B", m="record", depth=2),
            _step(20, 0, cls="com.example.B", m="record", depth=2),
            _exit(cls="com.example.B", m="record", depth=2),
            _exit(),
        )
        assert [type(item).__name__ for item in inv.body] == ["Step", "CallSite"]
        call = inv.body[1]
        assert (call.line, call.site) == (15, 1)
        assert call.target == MethodId("com/example/B", "record", "(I)V")

        (callee,) = call.callees
        assert callee.method == MethodId("com.example.B", "record", "(I)V")
        assert callee.body == (Step(20, 0),)

    def test_a_call_to_an_uninstrumented_method_has_no_callee(self):
        (inv,) = self._walk(
            _enter(),
            _call(15, 1, owner="java/io/PrintStream", name="println"),
            _exit(),
        )
        call = inv.body[0]
        assert call.target == MethodId("java/io/PrintStream", "println", "(I)V")
        assert call.callees == ()

    def test_the_runtime_class_of_a_callee_may_differ_from_the_call_sites_owner(self):
        # Virtual dispatch: the call site names the static type, the callee its runtime class.
        (inv,) = self._walk(
            _enter(),
            _call(
                15, 1, owner="java/util/List", name="add", desc="(Ljava/lang/Object;)Z"
            ),
            _enter(
                cls="java.util.ArrayList",
                m="add",
                desc="(Ljava/lang/Object;)Z",
                depth=2,
            ),
            _exit(
                cls="java.util.ArrayList",
                m="add",
                desc="(Ljava/lang/Object;)Z",
                depth=2,
            ),
            _exit(),
        )
        call = inv.body[0]
        assert call.target.cls == "java/util/List"
        assert call.callees[0].method.cls == "java.util.ArrayList"

    def test_a_throwing_invocation_is_marked_as_such(self):
        (inv,) = self._walk(
            _enter(),
            _step(14, 0),
            {
                "t": "throw",
                "cls": "com.example.C",
                "m": "work",
                "desc": "(I)V",
                "l": 14,
                "depth": 1,
            },
        )
        assert inv.exit_kind == ExitKind.THREW
        assert inv.body == (Step(14, 0),)

    def test_a_frame_still_open_at_end_of_stream_is_kept_and_marked_unterminated(self):
        # A hard kill loses the buffered tail. Dropping the frame would under-report exactly the
        # crash being investigated.
        (inv,) = self._walk(_enter(), _step(14, 0))
        assert inv.exit_kind == ExitKind.UNTERMINATED
        assert inv.body == (Step(14, 0),)

    def test_an_unterminated_callee_stays_nested_under_its_caller(self):
        (inv,) = self._walk(
            _enter(),
            _call(15, 1),
            _enter(cls="com.example.B", m="record", depth=2),
            _step(20, 0, cls="com.example.B", m="record", depth=2),
        )
        assert inv.exit_kind == ExitKind.UNTERMINATED
        (callee,) = inv.body[0].callees
        assert callee.exit_kind == ExitKind.UNTERMINATED
        assert callee.body == (Step(20, 0),)

    def test_repeated_calls_at_one_site_each_get_their_own_entry(self):
        (inv,) = self._walk(
            _enter(),
            _call(15, 1),
            _enter(cls="com.example.B", m="record", depth=2),
            _exit(cls="com.example.B", m="record", depth=2),
            _call(15, 1),
            _enter(cls="com.example.B", m="record", depth=2),
            _exit(cls="com.example.B", m="record", depth=2),
            _exit(),
        )
        assert len(inv.body) == 2
        assert all(c.site == 1 for c in inv.body)
        assert all(len(c.callees) == 1 for c in inv.body)

    def test_several_top_level_invocations_are_all_returned(self):
        walk = self._walk(_enter(), _exit(), _enter(m="other"), _exit(m="other"))
        assert [i.method.method for i in walk] == ["work", "other"]

    def test_an_enter_with_no_preceding_call_still_nests_by_depth(self):
        # Mode 1/7 probes and the first frame produce enters with no call event before them.
        (inv,) = self._walk(
            _enter(),
            _enter(cls="com.example.B", m="record", depth=2),
            _exit(cls="com.example.B", m="record", depth=2),
            _exit(),
        )
        (call,) = inv.body
        assert call.target == MethodId("", "", "")
        assert call.callees[0].method.method == "record"


# ── output ────────────────────────────────────────────────────────────────────


class TestOutput:
    def test_class_events_become_a_class_to_file_mapping(self):
        events = read_events(
            _ndjson(
                {"t": "class", "cls": "com.example.C", "file": "C.java"},
                {"t": "class", "cls": "com.example.B", "file": "B.java"},
                _enter(),
            )
        )
        assert source_files(events) == {
            "com.example.C": "C.java",
            "com.example.B": "B.java",
        }

    def test_a_trace_with_no_class_events_yields_an_empty_mapping(self):
        assert source_files(read_events(_ndjson(_enter(), _exit()))) == {}

    def test_json_round_trips_the_whole_shape(self):
        events = read_events(
            _ndjson(
                {"t": "class", "cls": "com.example.C", "file": "C.java"},
                _enter(),
                _step(14, 0),
                _call(15, 1),
                _enter(cls="com.example.B", m="record", depth=2),
                _exit(cls="com.example.B", m="record", depth=2),
                _exit(),
            )
        )
        out = walk_to_json(build_walk(events), source_files(events))

        assert out == {
            "sources": {"com.example.C": "C.java"},
            "roots": [
                {
                    "method": {
                        "cls": "com.example.C",
                        "method": "work",
                        "desc": "(I)V",
                    },
                    "exitKind": "normal",
                    "body": [
                        {"what": "step", "line": 14, "site": 0},
                        {
                            "what": "call",
                            "line": 15,
                            "site": 1,
                            "target": {
                                "cls": "com/example/B",
                                "method": "record",
                                "desc": "(I)V",
                            },
                            "callees": [
                                {
                                    "method": {
                                        "cls": "com.example.B",
                                        "method": "record",
                                        "desc": "(I)V",
                                    },
                                    "exitKind": "normal",
                                    "body": [],
                                }
                            ],
                        },
                    ],
                }
            ],
        }

    def test_the_output_is_json_serialisable(self):
        events = read_events(_ndjson(_enter(), _step(14, 0), _exit()))
        text = json.dumps(walk_to_json(build_walk(events), source_files(events)))
        assert json.loads(text)["roots"][0]["exitKind"] == "normal"


# ── cli ───────────────────────────────────────────────────────────────────────


class TestCli:
    def test_reads_a_trace_file_and_writes_the_walk(self, tmp_path, capsys):
        trace = tmp_path / "trace.ndjson"
        trace.write_text(
            "\n".join(
                ["[LoggingAgent] loaded"]
                + ["[J] " + line for line in _ndjson(_enter(), _step(14, 0), _exit())]
            )
        )

        main(["--input", str(trace)])

        out = json.loads(capsys.readouterr().out)
        assert out["roots"][0]["method"]["method"] == "work"
        assert out["roots"][0]["body"] == [{"what": "step", "line": 14, "site": 0}]

    def test_writes_to_a_file_when_output_is_given(self, tmp_path):
        trace = tmp_path / "trace.ndjson"
        trace.write_text("\n".join(_ndjson(_enter(), _exit())))
        out_path = tmp_path / "walk.json"

        main(["--input", str(trace), "--output", str(out_path)])

        assert json.loads(out_path.read_text())["roots"][0]["exitKind"] == "normal"


# ── branch events ─────────────────────────────────────────────────────────────


def _branch(line, taken, target_line, cls="com.example.C", m="work", depth=1):
    return {
        "t": "branch",
        "cls": cls,
        "m": m,
        "l": line,
        "op": "IFNE",
        "taken": taken,
        "targetLine": target_line,
        "depth": depth,
    }


class TestBranchEvents:
    def test_a_branch_becomes_a_body_item_between_the_steps_around_it(self):
        (inv,) = build_walk(
            read_events(
                _ndjson(
                    _enter(), _step(14, 0), _branch(14, True, 20), _step(20, 1), _exit()
                )
            )
        )
        assert inv.body == (Step(14, 0), Branch(14, 0, True, 20), Step(20, 1))

    def test_the_outcome_and_target_are_both_kept(self):
        (inv,) = build_walk(
            read_events(_ndjson(_enter(), _branch(14, False, 20), _exit()))
        )
        (branch,) = inv.body
        assert (branch.taken, branch.target_line) == (False, 20)

    def test_a_branch_appears_in_the_json_body(self):
        events = read_events(_ndjson(_enter(), _branch(14, True, 20), _exit()))
        out = walk_to_json(build_walk(events), source_files(events))
        assert out["roots"][0]["body"] == [
            {"what": "branch", "line": 14, "site": 0, "taken": True, "targetLine": 20}
        ]


class TestBranchSite:
    def test_a_branch_keeps_its_site(self):
        # The site is what attributes a branch to one of several conditions on a line; dropping it
        # here makes every downstream construct claim every branch.
        raw = {
            "t": "branch",
            "cls": "com.example.C",
            "m": "work",
            "l": 14,
            "site": 3,
            "op": "IFNE",
            "taken": True,
            "targetLine": 20,
            "depth": 1,
        }
        (inv,) = build_walk(read_events(_ndjson(_enter(), raw, _exit())))
        (branch,) = inv.body
        assert branch.site == 3

    def test_the_site_survives_into_the_json(self):
        raw = {
            "t": "branch",
            "cls": "com.example.C",
            "m": "work",
            "l": 14,
            "site": 3,
            "op": "IFNE",
            "taken": True,
            "targetLine": 20,
            "depth": 1,
        }
        events = read_events(_ndjson(_enter(), raw, _exit()))
        out = walk_to_json(build_walk(events), source_files(events))
        assert out["roots"][0]["body"] == [
            {"what": "branch", "line": 14, "site": 3, "taken": True, "targetLine": 20}
        ]


class TestSwitchBranch:
    def test_a_switch_branch_keeps_its_key_and_arm(self):
        # The key names the source case; without it every switch reads as taking the default.
        raw = {
            "t": "branch",
            "cls": "com.example.C",
            "m": "work",
            "l": 14,
            "site": 2,
            "op": "LOOKUPSWITCH",
            "key": 5,
            "arm": 1,
            "targetLine": 20,
            "depth": 1,
        }
        events = read_events(_ndjson(_enter(), raw, _exit()))
        out = walk_to_json(build_walk(events), source_files(events))
        assert out["roots"][0]["body"] == [
            {
                "what": "branch",
                "line": 14,
                "site": 2,
                "taken": False,
                "targetLine": 20,
                "key": 5,
                "arm": 1,
            }
        ]

    def test_a_conditional_branch_reports_no_arm(self):
        # -1 would mean "default taken"; a plain conditional has no arm at all.
        raw = {
            "t": "branch",
            "cls": "com.example.C",
            "m": "work",
            "l": 14,
            "site": 0,
            "op": "IFNE",
            "taken": True,
            "targetLine": 20,
            "depth": 1,
        }
        (inv,) = build_walk(read_events(_ndjson(_enter(), raw, _exit())))
        assert inv.body[0].arm == _NO_ARM
