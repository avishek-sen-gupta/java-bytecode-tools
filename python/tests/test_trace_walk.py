"""Tests for trace_walk: NDJSON runtime trace to invocation tree."""

import json

from org.mojo.tools.trace_walk import (
    Event,
    EventKind,
    MethodId,
    read_events,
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
            _ndjson({"t": "branch", "cls": "com.example.C", "m": "work"})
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
