"""Tests for the collapsible-HTML rendering of a trace outline."""

from __future__ import annotations

from pathlib import Path

from org.mojo.tools.trace_md import (
    Branch,
    CodeBlock,
    Frame,
    Query,
    QueryGroup,
    Repeat,
    ThreadGroup,
    Throw,
)
from org.mojo.tools.trace_md_html import render_html

FRAMEWORK = "com.acme.runtime.Session"
PROGRAM = "com.example.Flow"

LONG_SQL = "select " + ",".join(f"COL_{index}" for index in range(40)) + " from T_THING"


def _write_java_file(root: Path) -> None:
    java_file = root / "com" / "example" / "Flow.java"
    java_file.parent.mkdir(parents=True, exist_ok=True)
    java_file.write_text(
        "\n".join(
            [
                "package com.example;",
                "public class Flow {",
                "  void run(boolean cond, int a, int b) {",
                "    int x = 1;",
                "    int y = x + 1;",
                "  if (cond && a < b) {",
                "      x = y;",
                "    }",
                "  }",
                "}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )


def _render(*items: object, **kwargs: object) -> str:
    return render_html(
        input_file=Path("/tmp/run.ndjson"),
        outline=tuple(items),
        events_read=kwargs.pop("events_read", 0),
        events_kept=kwargs.pop("events_kept", 0),
        **kwargs,
    )


def _code(count: int = 1, start: int = 4, end: int = 5) -> CodeBlock:
    return CodeBlock(
        cls=PROGRAM, method="run", start_line=start, end_line=end, event_count=count
    )


# --------------------------------------------------------------------------- #
# Structure
# --------------------------------------------------------------------------- #


def test_render_html_puts_a_call_frame_in_a_collapsible_details() -> None:
    page = _render(Frame(cls=PROGRAM, method="run", items=(_code(),)))

    assert '<details class="frame"' in page
    assert "Flow.run" in page
    assert "</details>" in page


def test_render_html_opens_the_top_level_and_leaves_the_rest_closed() -> None:
    inner = Frame(cls=PROGRAM, method="inner", items=(_code(),))
    page = _render(Frame(cls=PROGRAM, method="outer", items=(inner,)))

    assert '<details class="frame" open>' in page
    assert page.count("<details") == 2
    assert page.count(" open>") == 1


def test_render_html_nests_a_callee_inside_its_caller() -> None:
    callee = Frame(cls=PROGRAM, method="callee", items=(_code(),))
    page = _render(Frame(cls=PROGRAM, method="caller", items=(callee,)))

    assert page.index("Flow.caller") < page.index("Flow.callee")
    assert page.index("Flow.callee") < page.index("</details>")


def test_render_html_labels_a_program_entry_as_its_own_kind() -> None:
    entry = Frame(cls=PROGRAM, method="main", items=(_code(),), program_entry=True)
    page = _render(Frame(cls=PROGRAM, method="run", items=(entry,)))

    assert '<details class="frame entry"' in page
    assert ">PROGRAM</span> Flow.main" in page
    assert ">CALL</span> Flow.main" not in page


def test_render_html_puts_a_banner_rule_above_a_program_entry() -> None:
    entry = Frame(cls=PROGRAM, method="main", items=(_code(),), program_entry=True)
    page = _render(Frame(cls=PROGRAM, method="run", items=(_code(), entry)))
    lines = page.splitlines()
    banner = next(index for index, line in enumerate(lines) if 'class="banner"' in line)

    # A relabelled lozenge is invisible in a two-thousand-line tree, so the
    # boundary gets a full-width rule directly above the frame it announces.
    assert "PROGRAM ENTRY" in lines[banner]
    assert "Flow.main" in lines[banner]
    assert 'class="frame entry"' in lines[banner + 1]


def test_render_html_banners_no_ordinary_call() -> None:
    page = _render(Frame(cls=PROGRAM, method="run", items=(_code(),)))

    assert '<div class="banner">' not in page
    assert "PROGRAM ENTRY" not in page


def test_render_html_pulls_a_nested_banner_back_to_the_page_edge() -> None:
    entry = Frame(cls=PROGRAM, method="main", items=(_code(),), program_entry=True)
    middle = Frame(cls=PROGRAM, method="middle", items=(entry,))
    page = _render(Frame(cls=PROGRAM, method="run", items=(middle,)))

    # Each enclosing <details> indents its contents, so a banner nested two
    # frames deep starts two indents in and stops being a division of the page.
    # Cancelling its own margin is not enough: the ancestors' has to come off too.
    assert 'style="margin-left: -2.2rem"' in page


def test_render_html_leaves_a_top_level_banner_where_it_is() -> None:
    entry = Frame(cls=PROGRAM, method="main", items=(_code(),), program_entry=True)
    page = _render(entry)

    assert "margin-left: -" not in page


def test_render_html_draws_the_banner_as_a_full_width_rule() -> None:
    style = _stylesheet(_render(_code()))
    rule = style.split("div.banner {")[1].split("}")[0]

    assert "border-top" in rule
    assert "border-bottom" in rule
    assert "margin-left: 0" in rule


def test_render_html_opens_the_whole_path_down_to_a_program_entry() -> None:
    entry = Frame(cls=PROGRAM, method="main", items=(_code(),), program_entry=True)
    middle = Frame(cls=PROGRAM, method="middle", items=(entry,))
    page = _render(Frame(cls=PROGRAM, method="run", items=(middle,)))

    # A closed ancestor hides everything under it, so marking the entry open is
    # worth nothing unless the frames leading to it open too.
    assert '<details class="frame entry" open>' in page
    assert page.count(" open>") == 3


def test_render_html_leaves_a_branch_with_no_entry_below_it_closed() -> None:
    entry = Frame(cls=PROGRAM, method="main", items=(_code(),), program_entry=True)
    with_entry = Frame(cls=PROGRAM, method="left", items=(entry,))
    without = Frame(cls=PROGRAM, method="right", items=(_code(),))
    page = _render(Frame(cls=PROGRAM, method="run", items=(with_entry, without)))

    assert '<details class="frame">' in page
    assert page.index("Flow.right") > page.index("Flow.main")
    assert page.count(" open>") == 3


def test_render_html_opens_a_repeat_that_a_program_entry_sits_inside() -> None:
    entry = Frame(cls=PROGRAM, method="main", items=(_code(),), program_entry=True)
    page = _render(
        Frame(cls=PROGRAM, method="run", items=(Repeat(items=(entry,), count=4),))
    )

    assert '<details class="repeat" open>' in page
    assert page.count(" open>") == 3


def test_render_html_gives_a_program_entry_its_own_fill() -> None:
    style = _stylesheet(_render(_code()))

    assert ".entry > summary > span.kind { background: #" in style


def test_render_html_shows_a_repeat_with_its_count() -> None:
    page = _render(Repeat(items=(_code(),), count=7))

    assert '<details class="repeat"' in page
    assert "REPEAT</span> &times;7" in page


# --------------------------------------------------------------------------- #
# Weights
# --------------------------------------------------------------------------- #


def test_render_html_labels_a_frame_with_the_events_below_it() -> None:
    page = _render(Frame(cls=PROGRAM, method="run", items=(_code(count=3),)))

    assert '<span class="weight">3 events</span>' in page


def test_render_html_multiplies_a_repeat_into_the_weight_it_reports() -> None:
    body = Repeat(items=(_code(count=2),), count=5)
    page = _render(Frame(cls=PROGRAM, method="run", items=(body,)))

    assert '<span class="weight">10 events</span>' in page


# --------------------------------------------------------------------------- #
# Leaves
# --------------------------------------------------------------------------- #


def test_render_html_renders_a_code_block_with_its_span_and_count() -> None:
    page = _render(_code(count=9, start=4, end=12))

    assert "CODE" in page
    assert "Flow.run:4-12" in page
    assert "9 events" in page


def test_render_html_renders_a_throw() -> None:
    page = _render(Throw(cls=PROGRAM, method="run", line=42))

    assert "THROW" in page
    assert "Flow.run:42" in page


def test_render_html_shows_a_branch_decision_with_its_operator() -> None:
    page = _render(
        Branch(cls=PROGRAM, method="run", line=6, operator="IFEQ", taken=True)
    )

    assert "IFEQ" in page
    assert "taken=True" in page


def test_render_html_escapes_the_source_text_it_annotates_a_branch_with(
    tmp_path: Path,
) -> None:
    source_root = tmp_path / "src"
    _write_java_file(source_root)
    page = _render(
        Branch(cls=PROGRAM, method="run", line=6, operator="IFEQ", taken=False),
        source_root=source_root,
    )

    assert "if (cond &amp;&amp; a &lt; b) {" in page
    assert "a < b" not in page


# --------------------------------------------------------------------------- #
# SQL
# --------------------------------------------------------------------------- #


def test_render_html_puts_the_full_statement_behind_a_clipped_summary() -> None:
    page = _render(
        Query(cls=FRAMEWORK, method="prepare", line=101, sql=LONG_SQL),
        max_sql_chars=40,
    )

    assert "select COL_0,COL_1,COL_2,COL_3,COL_4,COL&hellip;" in page
    assert f"<pre>{LONG_SQL}</pre>" in page


def test_render_html_escapes_a_statement_containing_markup() -> None:
    page = _render(
        Query(cls=FRAMEWORK, method="prepare", line=101, sql="select * where a < 1")
    )

    assert "select * where a &lt; 1" in page
    assert "a < 1" not in page


# --------------------------------------------------------------------------- #
# SQL attached to code
# --------------------------------------------------------------------------- #


def _query(statement: str) -> Query:
    return Query(cls=FRAMEWORK, method="prepare", line=101, sql=statement)


def test_render_html_makes_a_code_block_with_queries_expandable() -> None:
    block = CodeBlock(
        cls=PROGRAM,
        method="run",
        start_line=4,
        end_line=6,
        event_count=3,
        queries=(_query("select 1 from T_THING"),),
    )
    page = _render(block)

    assert '<details class="code"' in page
    assert "Flow.run:4-6" in page
    assert '<span class="weight">1 query</span>' in page
    assert "select 1 from T_THING" in page


def test_render_html_leaves_a_code_block_without_queries_a_flat_leaf() -> None:
    page = _render(_code(count=3))

    assert '<div class="leaf code">' in page
    assert "<details" not in page


def test_render_html_nests_every_query_inside_the_block_that_issued_it() -> None:
    block = CodeBlock(
        cls=PROGRAM,
        method="run",
        start_line=4,
        end_line=6,
        event_count=3,
        queries=(_query("select 1 from T_THING"), _query("select 2 from T_X")),
    )
    page = _render(block)

    assert '<span class="weight">2 queries</span>' in page
    assert page.index("Flow.run:4-6") < page.index("select 1 from T_THING")
    assert page.index("select 1 from T_THING") < page.index("select 2 from T_X")
    assert page.index("select 2 from T_X") < page.rindex("</details>")


def test_render_html_starts_a_code_blocks_queries_closed() -> None:
    block = CodeBlock(
        cls=PROGRAM,
        method="run",
        start_line=4,
        end_line=6,
        event_count=3,
        queries=(_query("select 1 from T_THING"),),
    )
    page = _render(Frame(cls=PROGRAM, method="run", items=(block,)))

    assert '<details class="code">' in page
    assert page.count(" open>") == 1


def test_render_html_counts_a_blocks_queries_towards_nothing_but_its_own_label() -> (
    None
):
    block = CodeBlock(
        cls=PROGRAM,
        method="run",
        start_line=4,
        end_line=6,
        event_count=3,
        queries=(_query("select 1 from T_THING"), _query("select 2 from T_X")),
    )
    page = _render(Frame(cls=PROGRAM, method="run", items=(block,)))

    assert '<span class="weight">3 events</span>' in page


def test_render_html_gathers_loose_queries_under_one_labelled_node() -> None:
    group = QueryGroup(
        queries=(_query("select 1 from T_THING"), _query("select 2 from T_X"))
    )
    page = _render(group)

    assert '<details class="sqlgroup"' in page
    assert "SQL BEFORE ANY TRACED CODE" in page
    assert '<span class="weight">2 queries</span>' in page
    assert "select 1 from T_THING" in page
    assert "select 2 from T_X" in page


# --------------------------------------------------------------------------- #
# Kind lozenges
# --------------------------------------------------------------------------- #


def _stylesheet(page: str) -> str:
    return page.split("<style>")[1].split("</style>")[0]


def test_render_html_draws_a_kind_label_as_a_lozenge() -> None:
    rule = _stylesheet(_render(_code())).split("span.kind {")[1].split("}")[0]

    assert "display: inline-block" in rule
    assert "border-radius: 999px" in rule


def test_render_html_inverts_a_kind_label_so_the_colour_is_the_fill() -> None:
    style = _stylesheet(_render(_code()))
    rule = style.split("span.kind {")[1].split("}")[0]

    assert "color: #fff" in rule
    # The per-kind colour must paint the lozenge, not the text, or the label
    # renders white-on-white.
    assert "span.kind { color: #" not in style
    assert "span.kind { background: #" in style


def test_render_html_gives_every_kind_its_own_fill() -> None:
    style = _stylesheet(_render(_code()))
    fills = {
        selector.strip(): declaration
        for selector, declaration in (
            line.split(" { ", 1)
            for line in style.splitlines()
            if " { " in line and "span.kind" in line
        )
    }

    assert set(fills) == {
        ".frame > summary > span.kind",
        ".entry > summary > span.kind",
        ".repeat > summary > span.kind",
        ".sql > summary > span.kind",
        ".sqlgroup > summary > span.kind",
        ".code span.kind",
        ".if span.kind",
        ".throw span.kind",
    }
    assert all(
        declaration.startswith("background: #") for declaration in fills.values()
    )


# --------------------------------------------------------------------------- #
# Document
# --------------------------------------------------------------------------- #


def test_render_html_reports_how_much_was_read_and_kept() -> None:
    page = _render(_code(), events_read=124325, events_kept=24344)

    assert "124325" in page
    assert "24344" in page


def test_render_html_warns_that_branch_polarity_is_inverted() -> None:
    page = _render(_code())

    assert "taken=True</code> usually means the guarded block was skipped" in page


def test_render_html_loads_nothing_from_the_network() -> None:
    page = _render(_code())

    assert "http" not in page
    assert "<script src" not in page
    assert "<style>" in page


def test_render_html_says_so_when_nothing_survived() -> None:
    page = _render()

    assert "No events survived selection." in page


def test_render_html_is_a_complete_document() -> None:
    page = _render(Frame(cls=PROGRAM, method="run", items=(_code(),)))

    assert page.startswith("<!DOCTYPE html>")
    assert page.rstrip().endswith("</html>")
    assert page.count("<details") == page.count("</details>")


def test_a_thread_group_renders_as_an_open_disclosure_headed_by_the_thread() -> None:
    page = _render(ThreadGroup(tid=7, name="worker", items=(_code(),)))

    assert '<details class="thread" open>' in page
    assert '<summary><span class="kind">THREAD</span> worker (7)</summary>' in page
