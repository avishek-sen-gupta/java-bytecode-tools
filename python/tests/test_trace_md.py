"""Tests for NDJSON-to-Markdown trace outline generation."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

from org.mojo.tools.trace_md import (
    DEFAULT_MAX_SQL_CHARS,
    EventType,
    build_outline,
    build_thread_outlines,
    collapse_repeats,
    fold_straight_line,
    group_loose_queries,
    main,
    mark_program_entries,
    read_events,
    render_markdown,
    select_events,
    thread_view,
)

FRAMEWORK = "com.acme.runtime.Session"
PROGRAM = "com.example.Flow"
MAIN_TID = 1

LONG_SQL = (
    "select "
    + ",".join(f"COL_{index}" for index in range(60))
    + " from t_wide where a=?"
)


def _write_ndjson(path: Path, events: list[dict[str, object]]) -> None:
    path.write_text(
        "\n".join(json.dumps(event) for event in events) + "\n", encoding="utf-8"
    )


def _write_java_file(root: Path) -> None:
    java_file = root / "com" / "example" / "Flow.java"
    java_file.parent.mkdir(parents=True, exist_ok=True)
    java_file.write_text(
        "\n".join(
            [
                "package com.example;",
                "public class Flow {",
                "  void run(boolean cond) {",
                "    int a = 1;",
                "    int b = a + 1;",
                "    if (cond) {",
                "      a = b;",
                "    }",
                "  }",
                "}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def _thread(tid: int, name: str) -> dict[str, object]:
    return {"t": "thread", "tid": tid, "name": name}


def _enter(method: str = "run", tid: int = MAIN_TID) -> dict[str, object]:
    return {"t": "enter", "tid": tid, "cls": PROGRAM, "m": method, "depth": 1}


def _exit(method: str = "run", tid: int = MAIN_TID) -> dict[str, object]:
    return {
        "t": "exit",
        "tid": tid,
        "cls": PROGRAM,
        "m": method,
        "depth": 1,
        "outcome": "return",
    }


def _trace(line: int, method: str = "run", tid: int = MAIN_TID) -> dict[str, object]:
    return {
        "t": "trace",
        "tid": tid,
        "cls": PROGRAM,
        "m": method,
        "l": line,
        "depth": 1,
    }


def _branch(
    line: int, taken: bool, method: str = "run", tid: int = MAIN_TID
) -> dict[str, object]:
    return {
        "t": "branch",
        "tid": tid,
        "cls": PROGRAM,
        "m": method,
        "l": line,
        "op": "IFEQ",
        "taken": taken,
        "depth": 1,
    }


def _sql(
    statement: str, cls: str = FRAMEWORK, tid: int = MAIN_TID
) -> dict[str, object]:
    return {
        "t": "sql",
        "tid": tid,
        "cls": cls,
        "m": "prepareStatement",
        "l": 363,
        "method": "prepareStatement",
        "sql": statement,
        "depth": 2,
    }


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #


def test_read_events_strips_the_agent_json_prefix(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    ndjson_file.write_text(
        '[J] {"t":"trace","tid":1,"cls":"com.example.Flow","m":"run","l":4,"depth":1}\n',
        encoding="utf-8",
    )

    events = read_events(ndjson_file)

    assert len(events) == 1
    assert events[0].event_type == EventType.TRACE
    assert events[0].line == 4


def test_read_events_skips_lines_that_are_not_json(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    ndjson_file.write_text(
        "\n".join(
            [
                "[INFO] Building module",
                json.dumps(_trace(4)),
                "Tests run: 1, Failures: 0",
                json.dumps(_trace(5)),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    events = read_events(ndjson_file)

    assert [event.line for event in events] == [4, 5]


def test_read_events_defaults_a_missing_line_to_zero(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_enter()])

    events = read_events(ndjson_file)

    assert events[0].line == 0


# --------------------------------------------------------------------------- #
# Selection
# --------------------------------------------------------------------------- #


def test_select_events_keeps_only_sql_from_a_sql_only_class(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [
            {
                "t": "trace",
                "tid": MAIN_TID,
                "cls": FRAMEWORK,
                "m": "prepare",
                "l": 101,
                "depth": 1,
            },
            {
                "t": "enter",
                "tid": MAIN_TID,
                "cls": FRAMEWORK,
                "m": "prepareStatement",
                "depth": 1,
            },
            {
                "t": "branch",
                "tid": MAIN_TID,
                "cls": FRAMEWORK,
                "m": "prepareStatement",
                "l": 103,
                "taken": True,
            },
            _sql("select 1 from t_thing"),
            _trace(4),
        ],
    )

    selected = select_events(read_events(ndjson_file), sql_only_classes=(FRAMEWORK,))

    assert [(event.event_type, event.cls) for event in selected] == [
        (EventType.SQL, FRAMEWORK),
        (EventType.TRACE, PROGRAM),
    ]


def test_select_events_matches_a_sql_only_class_as_a_regex(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [
            {
                "t": "trace",
                "tid": MAIN_TID,
                "cls": FRAMEWORK,
                "m": "prepare",
                "l": 101,
                "depth": 1,
            },
            _sql("select 1 from t_thing"),
        ],
    )

    selected = select_events(
        read_events(ndjson_file), sql_only_classes=(r"com\.acme\.runtime\..*",)
    )

    assert [event.event_type for event in selected] == [EventType.SQL]


def test_select_events_drops_an_excluded_class_entirely_including_its_sql(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_sql("select 1 from t_thing"), _trace(4)])

    selected = select_events(read_events(ndjson_file), excluded_classes=(FRAMEWORK,))

    assert [event.cls for event in selected] == [PROGRAM]


def test_select_events_drops_events_from_an_excluded_method(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [_enter("DEBUG42"), _trace(9001, "DEBUG42"), _exit("DEBUG42"), _trace(4)],
    )

    selected = select_events(read_events(ndjson_file), excluded_methods=(r"DEBUG\d+",))

    assert [event.line for event in selected] == [4]


def test_select_events_keeps_everything_when_no_filter_is_given(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_sql("select 1 from t_thing"), _trace(4)])

    assert len(select_events(read_events(ndjson_file))) == 2


# --------------------------------------------------------------------------- #
# Call tree
# --------------------------------------------------------------------------- #


def test_build_outline_nests_a_callee_inside_its_caller(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [
            _enter("outer"),
            _trace(4, "outer"),
            _enter("inner"),
            _trace(20, "inner"),
            _exit("inner"),
            _trace(5, "outer"),
            _exit("outer"),
        ],
    )

    outline = build_outline(read_events(ndjson_file))

    assert len(outline) == 1
    outer = outline[0]
    assert outer.method == "outer"
    assert [type(item).__name__ for item in outer.items] == [
        "CodeBlock",
        "Frame",
        "CodeBlock",
    ]
    assert outer.items[1].method == "inner"


def test_build_outline_keeps_a_frame_that_the_trace_never_closed(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [_enter("outer"), _trace(4, "outer"), _enter("inner"), _trace(20, "inner")],
    )

    outline = build_outline(read_events(ndjson_file))

    assert outline[0].method == "outer"
    assert outline[0].items[1].method == "inner"
    assert outline[0].items[1].items[0].start_line == 20


def test_build_outline_ignores_an_exit_with_no_matching_enter(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_exit("orphan"), _trace(4)])

    outline = build_outline(read_events(ndjson_file))

    assert [type(item).__name__ for item in outline] == ["CodeBlock"]


# --------------------------------------------------------------------------- #
# Straight-line folding
# --------------------------------------------------------------------------- #


def test_fold_straight_line_merges_contiguous_trace_events_into_one_block(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4), _trace(5), _trace(7)])

    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    assert len(folded) == 1
    block = folded[0]
    assert (block.start_line, block.end_line, block.event_count) == (4, 7, 3)


def test_fold_straight_line_does_not_merge_across_a_branch(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4), _branch(6, True), _trace(7)])

    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    assert [type(item).__name__ for item in folded] == [
        "CodeBlock",
        "Branch",
        "CodeBlock",
    ]


def test_fold_straight_line_does_not_merge_across_a_method_boundary(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4, "one"), _trace(90, "two")])

    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    assert [item.method for item in folded] == ["one", "two"]


def test_fold_straight_line_reports_the_span_low_to_high_when_a_loop_runs_backwards(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(9), _trace(4)])

    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    assert (folded[0].start_line, folded[0].end_line) == (4, 9)


def test_fold_straight_line_absorbs_a_query_into_the_block_that_issued_it(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file, [_trace(4), _sql("select 1 from t_thing"), _trace(5), _trace(6)]
    )

    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    assert len(folded) == 1
    block = folded[0]
    assert (block.start_line, block.end_line, block.event_count) == (4, 6, 3)
    assert [query.sql for query in block.queries] == ["select 1 from t_thing"]


def test_fold_straight_line_keeps_every_query_the_block_issued_in_order(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [
            _trace(4),
            _sql("select 1 from t_thing"),
            _trace(5),
            _sql("select 2 from t_x"),
        ],
    )

    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    assert [query.sql for query in folded[0].queries] == [
        "select 1 from t_thing",
        "select 2 from t_x",
    ]


def test_fold_straight_line_starts_a_new_block_when_a_branch_follows_a_query(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [_trace(4), _sql("select 1 from t_thing"), _branch(6, True), _trace(7)],
    )

    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    assert [type(item).__name__ for item in folded] == [
        "CodeBlock",
        "Branch",
        "CodeBlock",
    ]
    assert [query.sql for query in folded[0].queries] == ["select 1 from t_thing"]
    assert folded[2].queries == ()


def test_fold_straight_line_leaves_a_query_with_no_code_before_it_on_its_own(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_sql("select 1 from t_thing"), _trace(4)])

    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    assert [type(item).__name__ for item in folded] == ["Query", "CodeBlock"]
    assert folded[1].queries == ()


def test_fold_straight_line_does_not_carry_a_query_across_a_method_boundary(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [_trace(4, "one"), _sql("select 1 from t_thing"), _trace(90, "two")],
    )

    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    assert [item.method for item in folded] == ["one", "two"]
    assert [query.sql for query in folded[0].queries] == ["select 1 from t_thing"]
    assert folded[1].queries == ()


# --------------------------------------------------------------------------- #
# Loose queries


def test_group_loose_queries_gathers_a_run_of_unattached_queries(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [_sql("select 1 from t_thing"), _sql("select 2 from t_x"), _enter("run")],
    )
    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    grouped = group_loose_queries(folded)

    assert [type(item).__name__ for item in grouped] == ["QueryGroup", "Frame"]
    assert [query.sql for query in grouped[0].queries] == [
        "select 1 from t_thing",
        "select 2 from t_x",
    ]


def test_group_loose_queries_leaves_a_single_loose_query_alone(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_sql("select 1 from t_thing"), _enter("run")])
    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    grouped = group_loose_queries(folded)

    assert [type(item).__name__ for item in grouped] == ["Query", "Frame"]


def test_group_loose_queries_does_not_reach_inside_a_frame(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [
            _enter("run"),
            _sql("select 1 from t_thing"),
            _sql("select 2 from t_x"),
            _exit("run"),
        ],
    )
    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    grouped = group_loose_queries(folded)

    assert [type(item).__name__ for item in grouped[0].items] == ["Query", "Query"]


# --------------------------------------------------------------------------- #
# Program entries
# --------------------------------------------------------------------------- #


def test_mark_program_entries_marks_a_frame_whose_method_matches(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_enter("main"), _trace(4, "main"), _exit("main")])
    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    marked = mark_program_entries(folded, ("main",))

    assert marked[0].program_entry


def test_mark_program_entries_leaves_an_ordinary_call_unmarked(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_enter("run"), _trace(4), _exit("run")])
    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    marked = mark_program_entries(folded, ("main",))

    assert not marked[0].program_entry


def test_mark_program_entries_reaches_a_nested_entry(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [_enter("run"), _enter("main"), _trace(4, "main"), _exit("main"), _exit("run")],
    )
    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    marked = mark_program_entries(folded, ("main",))

    assert not marked[0].program_entry
    assert marked[0].items[0].program_entry


def test_mark_program_entries_matches_on_the_qualified_name_too(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_enter("start"), _trace(4, "start"), _exit("start")])
    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    # A pattern is matched against ``cls.method`` as well as the bare method, so
    # an entry point identified by where it lives can be named.
    marked = mark_program_entries(folded, (r"com\.example\..*\.start",))

    assert marked[0].program_entry


def test_mark_program_entries_marks_nothing_without_a_pattern(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_enter("main"), _trace(4, "main"), _exit("main")])
    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    marked = mark_program_entries(folded, ())

    assert not marked[0].program_entry


def test_mark_program_entries_survives_repeat_collapsing(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [_enter("outer")]
        + [_enter("main"), _trace(4, "main"), _exit("main")] * 3
        + [_exit("outer")],
    )
    folded = fold_straight_line(build_outline(read_events(ndjson_file)))

    collapsed = collapse_repeats(mark_program_entries(folded, ("main",)))

    repeat = collapsed[0].items[0]
    assert repeat.count == 3
    assert repeat.items[0].program_entry


def test_collapse_repeats_does_not_fold_an_entry_with_an_ordinary_call(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [
            _enter("main"),
            _trace(4, "main"),
            _exit("main"),
            _enter("main"),
            _trace(4, "main"),
            _exit("main"),
        ],
    )
    folded = fold_straight_line(build_outline(read_events(ndjson_file)))
    # One of the two identical frames is an entry point and the other is not, so
    # they are not the same step: collapsing them would erase the distinction.
    marked = (
        replace(folded[0], program_entry=True),
        folded[1],
    )

    collapsed = collapse_repeats(marked)

    assert len(collapsed) == 2


# --------------------------------------------------------------------------- #
# Repeat collapsing
# --------------------------------------------------------------------------- #


def test_collapse_repeats_folds_a_repeated_pair_into_one_repeat(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [_trace(4), _branch(6, False)] * 3,
    )

    collapsed = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    assert len(collapsed) == 1
    assert collapsed[0].count == 3
    assert [type(item).__name__ for item in collapsed[0].items] == [
        "CodeBlock",
        "Branch",
    ]


def test_collapse_repeats_leaves_a_single_occurrence_alone(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4), _branch(6, False)])

    collapsed = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    assert [type(item).__name__ for item in collapsed] == ["CodeBlock", "Branch"]


def test_collapse_repeats_does_not_fold_branches_that_decided_differently(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_branch(6, True), _branch(6, False)])

    collapsed = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    assert [item.taken for item in collapsed] == [True, False]


def test_collapse_repeats_folds_a_repeated_call_subtree(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [_enter("helper"), _trace(20, "helper"), _exit("helper")] * 4,
    )

    collapsed = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    assert len(collapsed) == 1
    assert collapsed[0].count == 4
    assert collapsed[0].items[0].method == "helper"


def test_collapse_repeats_does_not_fold_calls_whose_bodies_differ(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [
            _enter("helper"),
            _trace(20, "helper"),
            _exit("helper"),
            _enter("helper"),
            _trace(21, "helper"),
            _exit("helper"),
        ],
    )

    collapsed = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    assert len(collapsed) == 2


def test_collapse_repeats_folds_inside_a_call_frame(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [_enter("outer")]
        + [_trace(4, "outer"), _branch(6, False)] * 5
        + [_exit("outer")],
    )

    collapsed = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    assert collapsed[0].items[0].count == 5


def test_fold_straight_line_merges_identical_adjacent_lines_before_any_repeat(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4), _trace(4), _trace(4), _trace(4)])

    # Four visits to one line are contiguous straight-line execution, so folding
    # claims them first and leaves the collapser nothing to repeat. The event
    # count is what preserves that the line ran four times.
    collapsed = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    assert len(collapsed) == 1
    assert collapsed[0].event_count == 4


def test_collapse_repeats_prefers_the_longest_period_it_can_find(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_branch(6, True)] * 4)

    # Four identical branches read as one item repeated four times, not two
    # items repeated twice.
    collapsed = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    assert len(collapsed) == 1
    assert collapsed[0].count == 4
    assert len(collapsed[0].items) == 1


def test_collapse_repeats_honours_the_maximum_period(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4), _branch(6, False), _branch(7, True)] * 2)

    collapsed = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file))), max_period=2
    )

    # The repeating unit is three items long, so a two-item ceiling cannot see it.
    assert len(collapsed) == 6


def test_collapse_repeats_does_not_mutate_its_input(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4), _branch(6, False)] * 3)
    folded = fold_straight_line(build_outline(read_events(ndjson_file)))
    before = list(folded)

    collapse_repeats(folded)

    assert list(folded) == before


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #


def test_render_markdown_writes_an_indented_outline(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [
            _enter("outer"),
            _trace(4, "outer"),
            _enter("inner"),
            _trace(20, "inner"),
            _exit("inner"),
        ],
    )
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(ndjson_file, outline, events_read=5, events_kept=5)

    assert "CALL Flow.outer" in report
    assert "    CODE Flow.inner:20" in report


def test_render_markdown_labels_a_program_entry_differently_from_a_call(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [
            _enter("run"),
            _enter("main"),
            _trace(4, "main"),
            _exit("main"),
            _exit("run"),
        ],
    )
    outline = collapse_repeats(
        mark_program_entries(
            fold_straight_line(build_outline(read_events(ndjson_file))), ("main",)
        )
    )

    report = render_markdown(ndjson_file, outline, events_read=5, events_kept=5)

    assert "CALL Flow.run" in report
    assert "  PROGRAM Flow.main" in report
    assert "  CALL Flow.main" not in report


def test_render_markdown_rules_off_a_program_entry(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [
            _enter("run"),
            _trace(4),
            _enter("main"),
            _trace(9, "main"),
            _exit("main"),
            _exit("run"),
        ],
    )
    outline = collapse_repeats(
        mark_program_entries(
            fold_straight_line(build_outline(read_events(ndjson_file))), ("main",)
        )
    )

    report = render_markdown(ndjson_file, outline, events_read=6, events_kept=6)
    lines = report.splitlines()
    entry = next(
        index for index, line in enumerate(lines) if line.strip().startswith("PROGRAM ")
    )

    # A relabelled lozenge is invisible in two thousand lines. The boundary that
    # matters most to a reader gets a rule they cannot scroll past.
    assert lines[entry - 3].startswith("=====")
    assert lines[entry - 2] == "== PROGRAM ENTRY: Flow.main"
    assert lines[entry - 1].startswith("=====")


def test_render_markdown_rules_off_nothing_when_no_entry_was_marked(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_enter("main"), _trace(4, "main"), _exit("main")])
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(ndjson_file, outline, events_read=3, events_kept=3)

    assert "PROGRAM ENTRY" not in report


def test_render_markdown_labels_a_straight_line_run_as_code(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4), _trace(5)])
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(ndjson_file, outline, events_read=2, events_kept=2)

    assert "CODE Flow.run:4-5 (2 lines)" in report


def test_render_markdown_shows_a_repeat_with_its_count(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4), _branch(6, False)] * 7)
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(ndjson_file, outline, events_read=14, events_kept=14)

    assert "REPEAT x7" in report


def test_render_markdown_shows_a_branch_decision_and_its_operator(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_branch(6, True)])
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(ndjson_file, outline, events_read=1, events_kept=1)

    assert "IF Flow.run:6 IFEQ taken=True" in report


def test_render_markdown_resolves_a_branch_to_its_source_line(tmp_path: Path) -> None:
    source_root = tmp_path / "src"
    _write_java_file(source_root)
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_branch(6, True)])
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(
        ndjson_file, outline, events_read=1, events_kept=1, source_root=source_root
    )

    assert "if (cond) {" in report


def test_render_markdown_omits_source_text_when_the_file_is_absent(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_branch(6, True)])
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(
        ndjson_file,
        outline,
        events_read=1,
        events_kept=1,
        source_root=tmp_path / "nowhere",
    )

    assert "IF Flow.run:6 IFEQ taken=True" in report
    assert "if (cond)" not in report


def test_render_markdown_lists_each_distinct_query_once_with_its_count(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [
            _sql("select 1 from t_thing"),
            _sql("select 1 from t_thing"),
            _sql("select 2 from t_other"),
        ],
    )
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(ndjson_file, outline, events_read=3, events_kept=3)

    assert (
        report.count("select 1 from t_thing") == 2
    )  # once in the outline, once in the section
    assert "Run 2 times:" in report
    assert "## Queries" in report
    assert "2 distinct" in report


def test_render_markdown_indents_a_blocks_queries_under_it(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4), _sql("select 1 from t_thing"), _trace(5)])
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(ndjson_file, outline, events_read=3, events_kept=3)
    body = report.split("## Queries")[0]

    assert "CODE Flow.run:4-5 (2 lines, 1 query)" in body
    assert "  SQL select 1 from t_thing" in body


def test_render_markdown_counts_a_blocks_queries_in_its_label(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [_trace(4), _sql("select 1 from t_thing"), _sql("select 2 from t_x")],
    )
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(ndjson_file, outline, events_read=3, events_kept=3)

    assert "CODE Flow.run:4 (1 line, 2 queries)" in report.split("## Queries")[0]


def test_render_markdown_omits_the_query_count_from_a_block_that_ran_none(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4), _trace(5)])
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(ndjson_file, outline, events_read=2, events_kept=2)

    assert "CODE Flow.run:4-5 (2 lines)" in report


def test_render_markdown_labels_a_loose_query_group_with_its_size(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file, [_sql("select 1 from t_thing"), _sql("select 2 from t_x")]
    )
    outline = collapse_repeats(
        group_loose_queries(fold_straight_line(build_outline(read_events(ndjson_file))))
    )

    report = render_markdown(ndjson_file, outline, events_read=2, events_kept=2)
    body = report.split("## Queries")[0]

    assert "SQL BEFORE ANY TRACED CODE (2 queries)" in body
    assert "  SQL select 1 from t_thing" in body


def test_render_markdown_still_counts_a_query_absorbed_into_a_block(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [_trace(4), _sql("select 1 from t_thing")] * 3,
    )
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(ndjson_file, outline, events_read=6, events_kept=6)

    assert "Run 3 times:" in report


def test_render_markdown_truncates_a_query_absorbed_into_a_block(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4), _sql(LONG_SQL)])
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(
        ndjson_file, outline, events_read=2, events_kept=2, max_sql_chars=40
    )

    assert (
        "SQL select COL_0,COL_1,COL_2,COL_3,COL_4,COL…" in report.split("## Queries")[0]
    )
    assert LONG_SQL in report.split("## Queries")[1]


def test_render_markdown_lists_each_distinct_branch_decision_with_its_count(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_branch(6, True), _branch(6, True), _branch(7, False)])
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(ndjson_file, outline, events_read=3, events_kept=3)

    assert "## Branch decisions" in report
    assert "`Flow.run:6` `IFEQ` taken=True — 2 times" in report
    assert "`Flow.run:7` `IFEQ` taken=False — 1 time" in report


def test_render_markdown_counts_a_query_inside_a_repeat_once_per_iteration(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    # Alternating so the pair is the repeating unit and the query is inside it.
    _write_ndjson(ndjson_file, [_sql("select 1 from t_thing"), _branch(6, True)] * 5)
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(ndjson_file, outline, events_read=10, events_kept=10)

    # The outline shows the query once; the summary must still say it ran five times.
    assert "REPEAT x5" in report
    assert "Run 5 times:" in report
    assert "taken=True — 5 times" in report


def test_render_markdown_multiplies_nested_repeats_together(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    inner = [_sql("select 1 from t_thing"), _branch(6, True)] * 3
    _write_ndjson(ndjson_file, [_enter("outer"), *inner, _exit("outer")] * 4)
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(ndjson_file, outline, events_read=32, events_kept=32)

    assert "Run 12 times:" in report


def test_render_markdown_truncates_a_long_query_in_the_outline_body(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_sql(LONG_SQL)])
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(
        ndjson_file, outline, events_read=1, events_kept=1, max_sql_chars=40
    )

    body = report.split("## Branch decisions")[0]
    assert "SQL select COL_0,COL_1,COL_2,COL_3,COL_4,COL…" in body
    assert "t_wide" not in body


def test_render_markdown_keeps_the_full_query_in_the_queries_section(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_sql(LONG_SQL)])
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(
        ndjson_file, outline, events_read=1, events_kept=1, max_sql_chars=40
    )

    assert LONG_SQL in report.split("## Queries")[1]


def test_render_markdown_leaves_a_short_query_untruncated(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_sql("select 1 from t_thing")])
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(
        ndjson_file, outline, events_read=1, events_kept=1, max_sql_chars=40
    )

    assert "SQL select 1 from t_thing\n" in report
    assert "…" not in report


def test_render_markdown_treats_a_non_positive_limit_as_no_truncation(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_sql(LONG_SQL)])
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(
        ndjson_file, outline, events_read=1, events_kept=1, max_sql_chars=0
    )

    assert f"SQL {LONG_SQL}" in report.split("## Branch decisions")[0]


def test_render_markdown_truncates_by_default(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    padded = LONG_SQL + " " + "x" * DEFAULT_MAX_SQL_CHARS
    _write_ndjson(ndjson_file, [_sql(padded)])
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(ndjson_file, outline, events_read=1, events_kept=1)

    body = report.split("## Branch decisions")[0]
    sql_line = next(line for line in body.splitlines() if line.startswith("SQL "))
    assert len(sql_line) == len("SQL ") + DEFAULT_MAX_SQL_CHARS + 1
    assert sql_line.endswith("…")


def test_render_markdown_reports_how_much_was_read_kept_and_rendered(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4), _trace(5)])
    outline = collapse_repeats(
        fold_straight_line(build_outline(read_events(ndjson_file)))
    )

    report = render_markdown(ndjson_file, outline, events_read=99, events_kept=2)

    assert "Events read: 99" in report
    assert "Events kept: 2" in report
    assert "Outline lines: 1" in report


def test_render_markdown_says_so_when_nothing_survived(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    ndjson_file.write_text("", encoding="utf-8")

    report = render_markdown(ndjson_file, (), events_read=0, events_kept=0)

    assert "No events" in report


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #


def test_main_writes_the_report_and_applies_the_filters(tmp_path: Path) -> None:
    source_root = tmp_path / "src"
    _write_java_file(source_root)
    ndjson_file = tmp_path / "run.ndjson"
    output_md = tmp_path / "report.md"
    _write_ndjson(
        ndjson_file,
        [
            {
                "t": "trace",
                "tid": MAIN_TID,
                "cls": FRAMEWORK,
                "m": "prepare",
                "l": 101,
                "depth": 1,
            },
            _sql("select 1 from t_thing"),
            _enter("run"),
        ]
        + [_trace(4), _branch(6, False)] * 3
        + [_exit("run")],
    )

    exit_code = main(
        [
            str(ndjson_file),
            "--output-md",
            str(output_md),
            "--source-root",
            str(source_root),
            "--sql-only-class",
            FRAMEWORK,
        ]
    )

    assert exit_code == 0
    report = output_md.read_text(encoding="utf-8")
    assert "select 1 from t_thing" in report
    assert "REPEAT x3" in report
    assert "Session.prepare:101" not in report


def test_main_passes_the_sql_limit_through_to_the_outline(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    output_md = tmp_path / "report.md"
    _write_ndjson(ndjson_file, [_sql(LONG_SQL)])

    exit_code = main(
        [str(ndjson_file), "--output-md", str(output_md), "--max-sql-chars", "40"]
    )

    assert exit_code == 0
    report = output_md.read_text(encoding="utf-8")
    assert (
        "SQL select COL_0,COL_1,COL_2,COL_3,COL_4,COL…" in report.split("## Queries")[0]
    )
    assert LONG_SQL in report.split("## Queries")[1]


def test_main_handles_an_empty_input_file(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "empty.ndjson"
    ndjson_file.write_text("", encoding="utf-8")
    output_md = tmp_path / "report.md"

    assert main([str(ndjson_file), "--output-md", str(output_md)]) == 0
    assert "No events" in output_md.read_text(encoding="utf-8")


def test_main_creates_the_output_directory(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4)])
    output_md = tmp_path / "nested" / "deeper" / "report.md"

    assert main([str(ndjson_file), "--output-md", str(output_md)]) == 0
    assert output_md.exists()


def test_main_reports_a_missing_input_file(tmp_path: Path) -> None:
    exit_code = main(
        [str(tmp_path / "absent.ndjson"), "--output-md", str(tmp_path / "report.md")]
    )

    assert exit_code == 1


def test_main_writes_html_when_asked_for_it(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    output_html = tmp_path / "report.html"
    _write_ndjson(ndjson_file, [_enter("run"), _trace(4), _exit("run")])

    assert main([str(ndjson_file), "--output-html", str(output_html)]) == 0
    page = output_html.read_text(encoding="utf-8")
    assert page.startswith("<!DOCTYPE html>")
    assert '<details class="frame"' in page


def test_main_writes_both_outputs_from_one_pass(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    output_md = tmp_path / "report.md"
    output_html = tmp_path / "report.html"
    _write_ndjson(
        ndjson_file,
        [_enter("run")] + [_trace(4), _branch(6, False)] * 3 + [_exit("run")],
    )

    exit_code = main(
        [
            str(ndjson_file),
            "--output-md",
            str(output_md),
            "--output-html",
            str(output_html),
        ]
    )

    assert exit_code == 0
    assert "REPEAT x3" in output_md.read_text(encoding="utf-8")
    assert "REPEAT</span> &times;3" in output_html.read_text(encoding="utf-8")


def test_main_creates_the_html_output_directory(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4)])
    output_html = tmp_path / "nested" / "deeper" / "report.html"

    assert main([str(ndjson_file), "--output-html", str(output_html)]) == 0
    assert output_html.exists()


def test_main_requires_at_least_one_output(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_trace(4)])

    assert main([str(ndjson_file)]) == 2


def test_main_marks_a_program_entry_when_told_what_one_looks_like(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_enter("main"), _trace(4, "main"), _exit("main")])
    report_file = tmp_path / "out.md"

    exit_code = main(
        [
            str(ndjson_file),
            "--output-md",
            str(report_file),
            "--program-entry",
            "main",
        ]
    )

    assert exit_code == 0
    assert "PROGRAM Flow.main" in report_file.read_text(encoding="utf-8")


def test_main_marks_no_entry_when_not_asked_to(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_enter("main"), _trace(4, "main"), _exit("main")])
    report_file = tmp_path / "out.md"

    # The marker is opt-in: nothing about a method called ``main`` is universal,
    # and a trace of a library has no program entry to find.
    main([str(ndjson_file), "--output-md", str(report_file)])

    report = report_file.read_text(encoding="utf-8")
    assert "CALL Flow.main" in report
    assert "PROGRAM" not in report


def test_main_groups_the_queries_that_ran_before_any_traced_code(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    output_md = tmp_path / "report.md"
    _write_ndjson(
        ndjson_file,
        [
            _sql("select 1 from t_thing"),
            _sql("select 2 from t_x"),
            _enter("run"),
            _trace(4),
            _sql("select 3 from t_y"),
            _exit("run"),
        ],
    )

    assert main([str(ndjson_file), "--output-md", str(output_md)]) == 0
    body = output_md.read_text(encoding="utf-8").split("## Queries")[0]
    assert "SQL BEFORE ANY TRACED CODE (2 queries)" in body
    assert "CODE Flow.run:4 (1 line, 1 query)" in body


def test_build_thread_outlines_gives_each_thread_its_own_tree(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [
            _thread(1, "main"),
            _enter("outer", tid=1),
            _thread(7, "worker"),
            _enter("inner", tid=7),
            _trace(4, "outer", tid=1),
            _trace(20, "inner", tid=7),
            _exit("outer", tid=1),
            _exit("inner", tid=7),
        ],
    )

    groups = build_thread_outlines(read_events(ndjson_file))

    assert [(g.tid, g.name) for g in groups] == [(1, "main"), (7, "worker")]
    assert [[(f.method, f.items[0].start_line) for f in g.items] for g in groups] == [
        [("outer", 4)],
        [("inner", 20)],
    ]


def test_thread_view_is_the_bare_outline_for_a_single_thread(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_thread(1, "main"), _enter(), _trace(4), _exit()])

    view = thread_view(build_thread_outlines(read_events(ndjson_file)))

    assert [type(item).__name__ for item in view] == ["Frame"]


def test_render_markdown_heads_each_thread_when_there_are_several(
    tmp_path: Path,
) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [
            _thread(1, "main"),
            _enter("outer", tid=1),
            _thread(7, "worker"),
            _enter("inner", tid=7),
            _exit("outer", tid=1),
            _exit("inner", tid=7),
        ],
    )
    outline = thread_view(build_thread_outlines(read_events(ndjson_file)))

    report = render_markdown(ndjson_file, outline, events_read=6, events_kept=6)

    body = report.split("```")[1].strip("\n").splitlines()
    assert body == [
        "Thread main (1)",
        "  CALL Flow.outer",
        "Thread worker (7)",
        "  CALL Flow.inner",
    ]


def test_a_foreign_json_line_between_agent_events_is_unknown(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [_enter(), {"level": "INFO", "msg": "x"}, _exit()],
    )

    events = read_events(ndjson_file)

    assert [(e.event_type, e.tid) for e in events] == [
        (EventType.ENTER, MAIN_TID),
        (EventType.UNKNOWN, 0),
        (EventType.EXIT, MAIN_TID),
    ]


def test_main_groups_a_two_thread_trace_under_thread_headers(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    output_md = tmp_path / "out.md"
    _write_ndjson(
        ndjson_file,
        [
            _thread(1, "main"),
            _enter("outer", tid=1),
            _thread(7, "worker"),
            _enter("inner", tid=7),
            _trace(4, "outer", tid=1),
            _trace(20, "inner", tid=7),
            _exit("outer", tid=1),
            _exit("inner", tid=7),
        ],
    )

    assert main([str(ndjson_file), "--output-md", str(output_md)]) == 0

    body = output_md.read_text(encoding="utf-8").split("```")[1].strip("\n")
    assert body.splitlines() == [
        "Thread main (1)",
        "  CALL Flow.outer",
        "    CODE Flow.outer:4 (1 line)",
        "Thread worker (7)",
        "  CALL Flow.inner",
        "    CODE Flow.inner:20 (1 line)",
    ]
