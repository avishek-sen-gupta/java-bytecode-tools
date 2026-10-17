"""Tests for trace_walk: NDJSON runtime trace to invocation node and edge lines."""

import json

import pytest

from org.mojo.tools.trace_stream import is_node, read_records
from org.mojo.tools.trace_walk import (
    Event,
    EventKind,
    MethodId,
    main,
    read_events,
    walk_lines,
)
from tests.rehydrate import rehydrate

# ── helpers ───────────────────────────────────────────────────────────────────

NO_METHOD = MethodId("", "", "")


def _ndjson(*events: dict) -> list[str]:
    return [json.dumps(e) for e in events]


def _enter(cls="com.example.C", m="work", desc="(I)V", depth=1, tid=1):
    return {"t": "enter", "tid": tid, "cls": cls, "m": m, "desc": desc, "depth": depth}


def _exit(cls="com.example.C", m="work", desc="(I)V", depth=1, tid=1):
    return {
        "t": "exit",
        "tid": tid,
        "cls": cls,
        "m": m,
        "desc": desc,
        "depth": depth,
        "outcome": "return",
    }


def _unwind(exc, cls="com.example.C", m="work", desc="(I)V", depth=1, tid=1):
    return {**_exit(cls, m, desc, depth, tid), "outcome": "throw", "exc": exc}


def _throw(line, cls="com.example.C", m="work", desc="(I)V", depth=1, tid=1):
    return {
        "t": "throw",
        "tid": tid,
        "cls": cls,
        "m": m,
        "desc": desc,
        "l": line,
        "depth": depth,
    }


def _step(line, site, cls="com.example.C", m="work", depth=1, tid=1):
    return {
        "t": "trace",
        "tid": tid,
        "cls": cls,
        "m": m,
        "l": line,
        "site": site,
        "depth": depth,
    }


def _call(
    line,
    site,
    owner="com/example/B",
    name="record",
    desc="(I)V",
    cls="com.example.C",
    m="work",
    depth=1,
    tid=1,
):
    return {
        "t": "call",
        "tid": tid,
        "cls": cls,
        "m": m,
        "l": line,
        "site": site,
        "targetOwner": owner,
        "targetName": name,
        "targetDesc": desc,
        "depth": depth,
    }


def _thread(tid, name):
    return {"t": "thread", "tid": tid, "name": name}


def _walk(*raw: dict) -> dict:
    return rehydrate(walk_lines(read_events(_ndjson(*raw))))


# ── read_events ───────────────────────────────────────────────────────────────


class TestReadEvents:
    def test_reads_an_enter_with_its_full_identity(self):
        events = tuple(read_events(_ndjson(_enter())))
        assert events == (
            Event(
                kind=EventKind.ENTER,
                method=MethodId("com.example.C", "work", "(I)V"),
                line=0,
                site=0,
                depth=1,
                target=NO_METHOD,
                file="",
                tid=1,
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
            _ndjson({"t": "class", "tid": 1, "cls": "com.example.C", "file": "C.java"})
        )
        assert event.kind == EventKind.CLASS
        assert event.method == MethodId("com.example.C", "", "")
        assert event.file == "C.java"

    def test_unknown_event_types_become_other_rather_than_failing(self):
        (event,) = read_events(
            _ndjson({"t": "unheard-of", "cls": "com.example.C", "m": "work"})
        )
        assert event.kind == EventKind.OTHER

    def test_a_foreign_json_line_between_agent_events_becomes_other(self):
        lines = _ndjson(_enter(), {"level": "INFO", "msg": "x"}, _exit())
        events = tuple(read_events(lines))
        assert tuple((e.kind, e.tid) for e in events) == (
            (EventKind.ENTER, 1),
            (EventKind.OTHER, 0),
            (EventKind.EXIT, 1),
        )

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


# ── the walk, asserted through rehydrate ──────────────────────────────────────


class TestWalk:
    def test_a_single_invocation_keeps_its_steps_in_order(self):
        (inv,) = _walk(_enter(), _step(14, 0), _step(15, 1), _exit())["roots"]
        assert inv["method"] == {
            "cls": "com.example.C",
            "method": "work",
            "desc": "(I)V",
        }
        assert inv["exitKind"] == "normal"
        assert inv["body"] == [
            {"what": "step", "line": 14, "site": 0},
            {"what": "step", "line": 15, "site": 1},
        ]

    def test_a_call_to_an_instrumented_method_nests_the_callee_at_its_call_site(self):
        (inv,) = _walk(
            _enter(),
            _step(14, 0),
            _call(15, 1),
            _enter(cls="com.example.B", m="record", depth=2),
            _step(20, 0, cls="com.example.B", m="record", depth=2),
            _exit(cls="com.example.B", m="record", depth=2),
            _exit(),
        )["roots"]
        assert [item["what"] for item in inv["body"]] == ["step", "call"]
        call = inv["body"][1]
        assert (call["line"], call["site"]) == (15, 1)
        assert call["target"] == {
            "cls": "com/example/B",
            "method": "record",
            "desc": "(I)V",
        }

        (callee,) = call["callees"]
        assert callee["method"] == {
            "cls": "com.example.B",
            "method": "record",
            "desc": "(I)V",
        }
        assert callee["body"] == [{"what": "step", "line": 20, "site": 0}]

    def test_a_call_to_an_uninstrumented_method_has_no_callee(self):
        (inv,) = _walk(
            _enter(),
            _call(15, 1, owner="java/io/PrintStream", name="println"),
            _exit(),
        )["roots"]
        call = inv["body"][0]
        assert call["target"] == {
            "cls": "java/io/PrintStream",
            "method": "println",
            "desc": "(I)V",
        }
        assert call["callees"] == []

    def test_the_runtime_class_of_a_callee_may_differ_from_the_call_sites_owner(self):
        # Virtual dispatch: the call site names the static type, the callee its runtime class.
        (inv,) = _walk(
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
        )["roots"]
        call = inv["body"][0]
        assert call["target"]["cls"] == "java/util/List"
        assert call["callees"][0]["method"]["cls"] == "java.util.ArrayList"

    def test_a_throw_is_a_body_item_and_does_not_close_the_frame(self):
        (inv,) = _walk(_enter(), _step(14, 0), _throw(15), _step(16, 1), _exit())[
            "roots"
        ]
        assert inv["exitKind"] == "normal"
        assert inv["exception"] == ""
        assert inv["body"] == [
            {"what": "step", "line": 14, "site": 0},
            {"what": "throw", "line": 15},
            {"what": "step", "line": 16, "site": 1},
        ]

    def test_an_unwinding_exit_marks_the_frame_threw_and_names_the_exception(self):
        (inv,) = _walk(
            _enter(),
            _call(15, 1),
            _enter(cls="com.example.B", m="record", depth=2),
            _throw(20, cls="com.example.B", m="record", depth=2),
            _unwind(
                "java.lang.IllegalStateException",
                cls="com.example.B",
                m="record",
                depth=2,
            ),
            _exit(),
        )["roots"]
        assert (inv["exitKind"], inv["exception"]) == ("normal", "")
        (callee,) = inv["body"][0]["callees"]
        assert callee == {
            "method": {"cls": "com.example.B", "method": "record", "desc": "(I)V"},
            "tid": 1,
            "exitKind": "threw",
            "exception": "java.lang.IllegalStateException",
            "body": [{"what": "throw", "line": 20}],
        }

    def test_an_exit_without_an_outcome_is_not_accepted(self):
        bare = {"t": "exit", "tid": 1, "cls": "com.example.C", "m": "work", "depth": 1}
        with pytest.raises(KeyError):
            tuple(read_events(_ndjson(_enter(), bare)))

    def test_a_frame_still_open_at_end_of_stream_is_kept_and_marked_unterminated(self):
        # A hard kill loses the buffered tail. Dropping the frame would under-report exactly the
        # crash being investigated.
        (inv,) = _walk(_enter(), _step(14, 0))["roots"]
        assert inv["exitKind"] == "unterminated"
        assert inv["body"] == [{"what": "step", "line": 14, "site": 0}]

    def test_an_unterminated_callee_stays_nested_under_its_caller(self):
        (inv,) = _walk(
            _enter(),
            _call(15, 1),
            _enter(cls="com.example.B", m="record", depth=2),
            _step(20, 0, cls="com.example.B", m="record", depth=2),
        )["roots"]
        assert inv["exitKind"] == "unterminated"
        (callee,) = inv["body"][0]["callees"]
        assert callee["exitKind"] == "unterminated"
        assert callee["body"] == [{"what": "step", "line": 20, "site": 0}]

    def test_repeated_calls_at_one_site_each_get_their_own_entry(self):
        (inv,) = _walk(
            _enter(),
            _call(15, 1),
            _enter(cls="com.example.B", m="record", depth=2),
            _exit(cls="com.example.B", m="record", depth=2),
            _call(15, 1),
            _enter(cls="com.example.B", m="record", depth=2),
            _exit(cls="com.example.B", m="record", depth=2),
            _exit(),
        )["roots"]
        assert len(inv["body"]) == 2
        assert all(c["site"] == 1 for c in inv["body"])
        assert all(len(c["callees"]) == 1 for c in inv["body"])

    def test_several_top_level_invocations_are_all_returned(self):
        roots = _walk(_enter(), _exit(), _enter(m="other"), _exit(m="other"))["roots"]
        assert [i["method"]["method"] for i in roots] == ["work", "other"]

    def test_an_enter_with_no_preceding_call_still_nests_by_depth(self):
        # Mode 1/7 probes and the first frame produce enters with no call event before them.
        (inv,) = _walk(
            _enter(),
            _enter(cls="com.example.B", m="record", depth=2),
            _exit(cls="com.example.B", m="record", depth=2),
            _exit(),
        )["roots"]
        (call,) = inv["body"]
        assert call["target"] == {"cls": "", "method": "", "desc": ""}
        assert call["callees"][0]["method"]["method"] == "record"


# ── lines ─────────────────────────────────────────────────────────────────────


class TestWalkLines:
    def test_a_callee_line_and_its_edge_precede_the_caller_line(self):
        events = read_events(
            _ndjson(
                _enter(m="outer", depth=1),
                _call(line=5, site=1, m="outer", depth=1),
                _enter(cls="com.example.D", m="inner", depth=2),
                _exit(cls="com.example.D", m="inner", depth=2),
                _exit(m="outer", depth=1),
            )
        )
        records = list(read_records(walk_lines(events)))
        kinds = [r["n"] if is_node(r) else r["e"] for r in records]
        assert kinds == ["inv", "call", "inv"]
        assert records[0]["method"]["method"] == "inner"
        assert records[1] == {"e": "call", "from": 1, "to": 2, "slot": 0}
        assert records[2]["method"]["method"] == "outer"

    def test_one_callee_per_call_site_not_one_synthetic_site_each(self):
        events = read_events(
            _ndjson(
                _enter(m="outer", depth=1),
                _call(line=5, site=1, m="outer", depth=1),
                _enter(cls="com.example.D", m="inner", depth=2),
                _exit(cls="com.example.D", m="inner", depth=2),
                _call(line=6, site=2, m="outer", depth=1),
                _enter(cls="com.example.D", m="inner", depth=2),
                _exit(cls="com.example.D", m="inner", depth=2),
                _exit(m="outer", depth=1),
            )
        )
        body = rehydrate(walk_lines(events))["roots"][0]["body"]
        assert [item["line"] for item in body] == [5, 6]
        assert [len(item["callees"]) for item in body] == [1, 1]

    def test_a_callee_with_no_call_event_gets_a_synthetic_site(self):
        events = read_events(
            _ndjson(
                _enter(m="outer", depth=1),
                _enter(cls="com.example.D", m="inner", depth=2),
                _exit(cls="com.example.D", m="inner", depth=2),
                _exit(m="outer", depth=1),
            )
        )
        body = rehydrate(walk_lines(events))["roots"][0]["body"]
        assert body == [
            {
                "what": "call",
                "line": 0,
                "site": 0,
                "target": {"cls": "", "method": "", "desc": ""},
                "callees": [
                    {
                        "method": {
                            "cls": "com.example.D",
                            "method": "inner",
                            "desc": "(I)V",
                        },
                        "tid": 1,
                        "exitKind": "normal",
                        "exception": "",
                        "body": [],
                    }
                ],
            }
        ]

    def test_a_second_callee_after_one_call_event_gets_its_own_slot(self):
        # One call event, two entries. The first consumes the call site; the second must not reuse
        # it, because a slot holds one edge -- the first callee would be silently overwritten.
        lines = list(
            walk_lines(
                read_events(
                    _ndjson(
                        _enter(m="outer", depth=1),
                        _call(line=5, site=1, m="outer", depth=1),
                        _enter(cls="com.example.D", m="first", depth=2),
                        _exit(cls="com.example.D", m="first", depth=2),
                        _enter(cls="com.example.D", m="second", depth=2),
                        _exit(cls="com.example.D", m="second", depth=2),
                        _exit(m="outer", depth=1),
                    )
                )
            )
        )
        edges = [r for r in read_records(lines) if not is_node(r)]
        assert [(e["to"], e["slot"]) for e in edges] == [(2, 0), (3, 1)]
        body = rehydrate(lines)["roots"][0]["body"]
        assert [item["callees"][0]["method"]["method"] for item in body] == [
            "first",
            "second",
        ]

    def test_a_callee_is_not_attributed_to_an_opaque_call_it_does_not_follow(self):
        # Real agent output: an opaque call, then a step, then an entry with no call event of its
        # own. The entry belongs at its own position, not on the opaque call's site.
        events = read_events(
            _ndjson(
                _enter(m="outer", depth=1),
                _call(line=5, site=1, owner="java/io/PrintStream", name="println"),
                _step(6, 2, m="outer", depth=1),
                _enter(cls="com.example.D", m="inner", depth=2),
                _exit(cls="com.example.D", m="inner", depth=2),
                _exit(m="outer", depth=1),
            )
        )
        body = rehydrate(walk_lines(events))["roots"][0]["body"]
        assert [(item["what"], item["line"]) for item in body] == [
            ("call", 5),
            ("step", 6),
            ("call", 0),
        ]
        assert [len(item["callees"]) for item in body if item["what"] == "call"] == [
            0,
            1,
        ]

    def test_the_class_event_becomes_the_records_file(self):
        events = read_events(
            _ndjson(
                {"t": "class", "tid": 1, "cls": "com.example.C", "file": "C.java"},
                _enter(depth=1),
                _exit(depth=1),
            )
        )
        assert [r["file"] for r in read_records(walk_lines(events)) if is_node(r)] == [
            "C.java"
        ]

    def test_depth_is_the_frames_own_nesting(self):
        events = read_events(
            _ndjson(
                _enter(m="outer", depth=1),
                _enter(cls="com.example.D", m="inner", depth=2),
                _exit(cls="com.example.D", m="inner", depth=2),
                _exit(m="outer", depth=1),
            )
        )
        nodes = [r for r in read_records(walk_lines(events)) if is_node(r)]
        assert [(n["method"]["method"], n["depth"]) for n in nodes] == [
            ("inner", 1),
            ("outer", 0),
        ]

    def test_frames_open_at_end_of_stream_are_emitted_innermost_first(self):
        events = read_events(
            _ndjson(
                _enter(m="outer", depth=1),
                _enter(cls="com.example.D", m="inner", depth=2),
            )
        )
        nodes = [r for r in read_records(walk_lines(events)) if is_node(r)]
        assert [(n["method"]["method"], n["exitKind"]) for n in nodes] == [
            ("inner", "unterminated"),
            ("outer", "unterminated"),
        ]

    def test_read_events_is_lazy(self):
        pulled = []

        def lines():
            for event in (_enter(depth=1), _exit(depth=1)):
                pulled.append(event["t"])
                yield json.dumps(event)

        stream = read_events(lines())
        next(stream)
        assert pulled == ["enter"]


# ── output ────────────────────────────────────────────────────────────────────


class TestOutput:
    def test_class_events_become_a_class_to_file_mapping(self):
        # The binding now rides on each invocation node, so a class contributes a source only once
        # something in it has been invoked.
        walk = _walk(
            {"t": "class", "tid": 1, "cls": "com.example.C", "file": "C.java"},
            {"t": "class", "tid": 1, "cls": "com.example.B", "file": "B.java"},
            _enter(),
            _enter(cls="com.example.B", m="record", depth=2),
            _exit(cls="com.example.B", m="record", depth=2),
            _exit(),
        )
        assert walk["sources"] == {
            "com.example.C": "C.java",
            "com.example.B": "B.java",
        }

    def test_a_trace_with_no_class_events_yields_an_empty_mapping(self):
        assert _walk(_enter(), _exit())["sources"] == {}

    def test_json_round_trips_the_whole_shape(self):
        out = _walk(
            {"t": "class", "tid": 1, "cls": "com.example.C", "file": "C.java"},
            _enter(),
            _step(14, 0),
            _call(15, 1),
            _enter(cls="com.example.B", m="record", depth=2),
            _exit(cls="com.example.B", m="record", depth=2),
            _exit(),
        )

        assert out == {
            "sources": {"com.example.C": "C.java"},
            "roots": [
                {
                    "method": {
                        "cls": "com.example.C",
                        "method": "work",
                        "desc": "(I)V",
                    },
                    "tid": 1,
                    "thread": {"tid": 1, "name": ""},
                    "exitKind": "normal",
                    "exception": "",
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
                                    "tid": 1,
                                    "exitKind": "normal",
                                    "exception": "",
                                    "body": [],
                                }
                            ],
                        },
                    ],
                }
            ],
        }

    def test_every_emitted_line_is_json(self):
        lines = list(walk_lines(read_events(_ndjson(_enter(), _step(14, 0), _exit()))))
        assert [json.loads(line)["exitKind"] for line in lines] == ["normal"]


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

        out = rehydrate(capsys.readouterr().out.splitlines())
        assert out["roots"][0]["method"]["method"] == "work"
        assert out["roots"][0]["body"] == [{"what": "step", "line": 14, "site": 0}]

    def test_writes_to_a_file_when_output_is_given(self, tmp_path):
        trace = tmp_path / "trace.ndjson"
        trace.write_text("\n".join(_ndjson(_enter(), _exit())))
        out_path = tmp_path / "walk.ndjson"

        main(["--input", str(trace), "--output", str(out_path)])

        out = rehydrate(out_path.read_text().splitlines())
        assert out["roots"][0]["exitKind"] == "normal"


# ── branch events ─────────────────────────────────────────────────────────────


def _branch(line, taken, target_line, cls="com.example.C", m="work", depth=1):
    return {
        "t": "branch",
        "tid": 1,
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
        (inv,) = _walk(
            _enter(), _step(14, 0), _branch(14, True, 20), _step(20, 1), _exit()
        )["roots"]
        assert inv["body"] == [
            {"what": "step", "line": 14, "site": 0},
            {
                "what": "branch",
                "line": 14,
                "site": 0,
                "taken": True,
                "targetLine": 20,
            },
            {"what": "step", "line": 20, "site": 1},
        ]

    def test_the_outcome_and_target_are_both_kept(self):
        (inv,) = _walk(_enter(), _branch(14, False, 20), _exit())["roots"]
        (branch,) = inv["body"]
        assert (branch["taken"], branch["targetLine"]) == (False, 20)


class TestBranchSite:
    def test_a_branch_keeps_its_site(self):
        # The site is what attributes a branch to one of several conditions on a line; dropping it
        # here makes every downstream construct claim every branch.
        raw = {
            "t": "branch",
            "tid": 1,
            "cls": "com.example.C",
            "m": "work",
            "l": 14,
            "site": 3,
            "op": "IFNE",
            "taken": True,
            "targetLine": 20,
            "depth": 1,
        }
        (inv,) = _walk(_enter(), raw, _exit())["roots"]
        assert inv["body"] == [
            {"what": "branch", "line": 14, "site": 3, "taken": True, "targetLine": 20}
        ]


class TestSwitchBranch:
    def test_a_switch_branch_keeps_its_key_and_arm(self):
        # The key names the source case; without it every switch reads as taking the default.
        raw = {
            "t": "branch",
            "tid": 1,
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
        assert _walk(_enter(), raw, _exit())["roots"][0]["body"] == [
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
        # -1 would mean "default taken"; a plain conditional has no arm at all, so the keys are
        # absent rather than present with a sentinel.
        raw = {
            "t": "branch",
            "tid": 1,
            "cls": "com.example.C",
            "m": "work",
            "l": 14,
            "site": 0,
            "op": "IFNE",
            "taken": True,
            "targetLine": 20,
            "depth": 1,
        }
        (inv,) = _walk(_enter(), raw, _exit())["roots"]
        assert inv["body"] == [
            {"what": "branch", "line": 14, "site": 0, "taken": True, "targetLine": 20}
        ]


# ── payload nodes ─────────────────────────────────────────────────────────────


class TestPayloadNodes:
    def test_a_sql_event_becomes_a_node_an_emits_edge_and_a_body_item(self):
        events = read_events(
            _ndjson(
                _enter(depth=1),
                _step(4, 0),
                {
                    "t": "sql",
                    "tid": 1,
                    "cls": "com.example.C",
                    "m": "prepareStatement",
                    "l": 30,
                    "method": "prepareStatement",
                    "sql": "select 1 from dual",
                },
                _exit(depth=1),
            )
        )
        records = list(read_records(walk_lines(events)))
        assert records[0] == {
            "n": "sql",
            "id": 2,
            "line": 30,
            "method": "prepareStatement",
            "text": "select 1 from dual",
        }
        assert records[1] == {"e": "emits", "from": 1, "to": 2, "slot": 1}
        assert records[2]["body"] == [
            {"what": "step", "line": 4, "site": 0},
            {"what": "sql", "line": 30},
        ]

    def test_a_hook_event_becomes_a_node_carrying_its_payload(self):
        events = read_events(
            _ndjson(
                _enter(depth=1),
                {
                    "t": "hook",
                    "tid": 1,
                    "cls": "com.example.C",
                    "m": "work",
                    "l": 12,
                    "depth": 1,
                    "target": "com/example/Base.process",
                    "h": {"map": "Screen001"},
                },
                _exit(depth=1),
            )
        )
        records = list(read_records(walk_lines(events)))
        assert records[0] == {
            "n": "hook",
            "id": 2,
            "line": 12,
            "target": "com/example/Base.process",
            "payload": {"map": "Screen001"},
        }
        assert records[1] == {"e": "hooks", "from": 1, "to": 2, "slot": 0}
        assert records[2]["body"] == [{"what": "hook", "line": 12}]

    def test_a_payload_event_outside_any_frame_is_dropped(self):
        events = read_events(
            _ndjson({"t": "sql", "tid": 1, "l": 30, "method": "q", "sql": "select 1"})
        )
        assert list(walk_lines(events)) == []

    def test_a_payload_node_makes_a_pending_call_ineligible(self):
        # A payload node appends a body item, so a pending call site is no longer last. This is
        # correct: a sql/hook probe between a call and its callee means that call had no
        # instrumented callee, and the entry that follows belongs at its own position.
        events = read_events(
            _ndjson(
                _enter(m="outer", depth=1),
                _call(line=5, site=1, owner="java/io/PrintStream", name="println"),
                {
                    "t": "sql",
                    "tid": 1,
                    "cls": "com.example.C",
                    "m": "outer",
                    "l": 6,
                    "method": "prepareStatement",
                    "sql": "select 1",
                },
                _enter(cls="com.example.D", m="inner", depth=2),
                _exit(cls="com.example.D", m="inner", depth=2),
                _exit(m="outer", depth=1),
            )
        )
        body = rehydrate(walk_lines(events))["roots"][0]["body"]
        assert [(item["what"], item["line"]) for item in body] == [
            ("call", 5),
            ("sql", 6),
            ("call", 0),
        ]
        assert [len(item["callees"]) for item in body if item["what"] == "call"] == [
            0,
            1,
        ]


# ── laziness ──────────────────────────────────────────────────────────────────


class TestWalkLinesLaziness:
    def test_walk_lines_is_lazy(self):
        pulled = []

        def event_stream():
            for event in (
                _enter(depth=1),
                _step(14, 0),
                _exit(depth=1),
                _enter(depth=1, m="other"),
                _step(15, 0),
                _exit(depth=1, m="other"),
            ):
                pulled.append(event["t"])
                yield json.dumps(event)

        stream = walk_lines(read_events(event_stream()))
        next(stream)
        assert pulled == ["enter", "trace", "exit"]


class TestThreads:
    def test_interleaved_threads_build_separate_trees_tagged_with_their_thread(self):
        doc = _walk(
            _thread(1, "main"),
            _enter(m="a", tid=1),
            _thread(7, "worker"),
            _enter(m="b", tid=7),
            _step(14, 0, m="a", tid=1),
            _step(30, 0, m="b", tid=7),
            _exit(m="a", tid=1),
            _exit(m="b", tid=7),
        )
        assert [
            (r["method"]["method"], r["tid"], r["thread"], r["body"])
            for r in doc["roots"]
        ] == [
            (
                "a",
                1,
                {"tid": 1, "name": "main"},
                [{"what": "step", "line": 14, "site": 0}],
            ),
            (
                "b",
                7,
                {"tid": 7, "name": "worker"},
                [{"what": "step", "line": 30, "site": 0}],
            ),
        ]

    def test_a_callee_carries_its_tid_and_only_the_root_carries_the_thread(self):
        (root,) = _walk(
            _thread(3, "pool-1"),
            _enter(tid=3),
            _call(15, 1, tid=3),
            _enter(cls="com.example.B", m="record", depth=2, tid=3),
            _exit(cls="com.example.B", m="record", depth=2, tid=3),
            _exit(tid=3),
        )["roots"]
        (callee,) = root["body"][0]["callees"]
        assert (root["tid"], root["thread"]) == (3, {"tid": 3, "name": "pool-1"})
        assert callee["tid"] == 3
        assert "thread" not in callee

    def test_a_thread_whose_announcement_was_cut_off_keeps_its_tid_with_no_name(self):
        (root,) = _walk(_enter(tid=9), _exit(tid=9))["roots"]
        assert root["thread"] == {"tid": 9, "name": ""}

    def test_frames_left_open_are_closed_unterminated_per_thread(self):
        doc = _walk(
            _enter(m="a", tid=1),
            _enter(m="b", tid=2),
            _exit(m="a", tid=1),
        )
        assert [(r["method"]["method"], r["exitKind"]) for r in doc["roots"]] == [
            ("a", "normal"),
            ("b", "unterminated"),
        ]

    def test_an_event_without_a_tid_is_not_accepted(self):
        with pytest.raises(KeyError):
            tuple(read_events(_ndjson({"t": "enter", "cls": "C", "m": "m"})))
