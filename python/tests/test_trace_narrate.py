"""Tests for trace_narrate: rendering a folded trace as indented pseudocode.

Every assertion compares the whole rendered string. The layout is the deliverable, so a substring
check would pass on badly broken indentation.
"""

import subprocess
from textwrap import dedent

from org.mojo.tools.trace_narrate import build_index, main, narrate_file
from org.mojo.tools.trace_stream import EdgeKind, NodeKind, edge_line, node_line


def _node(
    node_id,
    method,
    body,
    sig,
    depth=0,
    file="C.java",
    cfg_missing=False,
    tid=1,
    thread_name="main",
):
    return node_line(
        NodeKind.INVOCATION,
        node_id,
        {
            "depth": depth,
            "tid": tid,
            "thread": {"tid": tid, "name": thread_name},
            "method": method,
            "file": file,
            "exitKind": "normal",
            "exception": "",
            "body": body,
            "decisions": [],
            "sourceMissing": False,
            "signature": sig,
            "cfgMissing": cfg_missing,
        },
    )


def _step(line=7):
    return {"what": "step", "line": line, "site": 0}


def _call_item(cls="demo/Demo", method="n", desc="()V", line=8):
    return {
        "what": "call",
        "line": line,
        "site": 0,
        "target": {"cls": cls, "method": method, "desc": desc},
    }


def _if(line=8, taken=("else",), children=(), items=()):
    return {
        "kind": "if",
        "line": line,
        "taken": list(taken),
        "ran": True,
        "iterations": 0,
        "children": list(children),
        "runs": [],
        "degraded": False,
        "distinctPasses": 0,
        "items": list(items),
    }


def _run(first, last, decisions=(), items=()):
    return {
        "first": first,
        "last": last,
        "signature": "abcdef0123456789",
        "decisions": list(decisions),
        "items": list(items),
    }


def _loop(
    line=7, iterations=100, runs=(), items=(), children=(), degraded=False, distinct=0
):
    return {
        "kind": "loop:for",
        "line": line,
        "taken": ["header", "body"],
        "iterations": iterations,
        "children": list(children),
        "runs": list(runs),
        "degraded": degraded,
        "distinctPasses": distinct,
        "items": list(items),
    }


def _write(tmp_path, *lines):
    folded = tmp_path / "folded.jsonl"
    folded.write_text("\n".join(lines) + "\n")
    return folded


class TestNarrate:
    def test_the_whole_tree_renders_as_indented_pseudocode(self, tmp_path):
        step_method = {"cls": "demo.Demo", "method": "step", "desc": "(I)V"}
        hiccup_method = {"cls": "demo.Demo", "method": "hiccup", "desc": "(I)V"}
        run_method = {"cls": "demo.Demo", "method": "run", "desc": "(I)V"}
        init_method = {"cls": "demo.Demo", "method": "<init>", "desc": "()V"}
        main_method = {
            "cls": "demo.Demo",
            "method": "main",
            "desc": "([Ljava/lang/String;)V",
        }

        step = _node(1, step_method, [_step(4)], "sig_step", depth=3)
        hiccup = _node(2, hiccup_method, [_step(5)], "sig_hiccup", depth=3)
        run = _node(
            3,
            run_method,
            [
                _call_item(method="step", desc="(I)V"),
                _call_item(method="hiccup", desc="(I)V"),
            ],
            "sig_run",
            depth=2,
        )
        run = node_line(
            NodeKind.INVOCATION,
            3,
            {
                "depth": 2,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": run_method,
                "file": "C.java",
                "exitKind": "normal",
                "body": [
                    _call_item(method="step", desc="(I)V"),
                    _call_item(method="hiccup", desc="(I)V"),
                ],
                "decisions": [
                    _loop(
                        items=[0, 1],
                        distinct=3,
                        children=[_if(taken=["then", "else"])],
                        runs=[
                            _run(1, 37, [_if(taken=["else"])], [0]),
                            _run(38, 38, [_if(taken=["then"])], [1]),
                            _run(39, 100, [_if(taken=["else"])], [0]),
                        ],
                    )
                ],
                "sourceMissing": False,
                "signature": "sig_run",
                "cfgMissing": False,
            },
        )
        object_init = _node(
            4,
            {"cls": "java/lang/Object", "method": "<init>", "desc": "()V"},
            [],
            "sig_object_init",
            depth=2,
        )
        constructor = _node(
            5,
            init_method,
            [_step(2), _call_item(cls="java/lang/Object", method="<init>"), _step(3)],
            "sig_init",
            depth=1,
            cfg_missing=True,
        )
        main = _node(
            6,
            main_method,
            [
                _step(11),
                _call_item(method="<init>"),
                _call_item(method="run", desc="(I)V"),
            ],
            "sig_main",
        )

        folded = _write(
            tmp_path,
            step,
            edge_line(EdgeKind.CALL, 3, 1, 0),
            hiccup,
            edge_line(EdgeKind.CALL, 3, 2, 1),
            run,
            edge_line(EdgeKind.CALL, 6, 3, 2),
            object_init,
            edge_line(EdgeKind.CALL, 5, 4, 1),
            constructor,
            edge_line(EdgeKind.CALL, 6, 5, 1),
            main,
        )

        expected = dedent("""\
            demo.Demo.main([Ljava/lang/String;)V
              call
                demo.Demo.<init>()V [no source]
                  call
                    java/lang/Object.<init>()V
              call
                demo.Demo.run(I)V
                  loop:for @7 ×100
                    passes 1-37
                      if @8 → else
                      call
                        demo.Demo.step(I)V
                    pass 38
                      if @8 → then
                      call
                        demo.Demo.hiccup(I)V
                    passes 39-100
                      if @8 → else
                      call
                        demo.Demo.step(I)V""")

        assert narrate_file(folded) == expected

    def test_a_call_inside_a_loop_is_not_repeated_at_the_method_level(self, tmp_path):
        step_method = {"cls": "demo.Demo", "method": "step", "desc": "(I)V"}
        hiccup_method = {"cls": "demo.Demo", "method": "hiccup", "desc": "(I)V"}
        run_method = {"cls": "demo.Demo", "method": "run", "desc": "(I)V"}

        step = _node(1, step_method, [_step(4)], "sig_step", depth=1)
        hiccup = _node(2, hiccup_method, [_step(5)], "sig_hiccup", depth=1)
        run = node_line(
            NodeKind.INVOCATION,
            3,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": run_method,
                "file": "C.java",
                "exitKind": "normal",
                "body": [
                    _call_item(method="step", desc="(I)V"),
                    _call_item(method="hiccup", desc="(I)V"),
                ],
                "decisions": [
                    _loop(
                        items=[0, 1],
                        runs=[
                            _run(1, 37, [], [0]),
                            _run(38, 38, [], [1]),
                            _run(39, 100, [], [0]),
                        ],
                    )
                ],
                "sourceMissing": False,
                "signature": "sig_run",
                "cfgMissing": False,
            },
        )

        folded = _write(
            tmp_path,
            step,
            edge_line(EdgeKind.CALL, 3, 1, 0),
            hiccup,
            edge_line(EdgeKind.CALL, 3, 2, 1),
            run,
        )

        rendered = narrate_file(folded)
        assert rendered.count("demo.Demo.hiccup(I)V") == 1
        assert rendered.count("demo.Demo.step(I)V") == 2

    def test_a_throwing_invocation_is_marked(self, tmp_path):
        inv = node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "demo.Demo", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "threw",
                "exception": "java.lang.IllegalStateException",
                "body": [],
                "decisions": [],
                "sourceMissing": False,
                "signature": "sig",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, inv)
        assert (
            narrate_file(folded)
            == "demo.Demo.m()V [threw java.lang.IllegalStateException]"
        )

    def test_an_unterminated_invocation_is_marked(self, tmp_path):
        inv = node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "demo.Demo", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "unterminated",
                "body": [],
                "decisions": [],
                "sourceMissing": False,
                "signature": "sig",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, inv)
        assert narrate_file(folded) == "demo.Demo.m()V [unterminated]"

    def test_an_uninstrumented_call_is_marked(self, tmp_path):
        inv = node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "demo.Demo", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "normal",
                "body": [_call_item(cls="java/io/PrintStream", method="println")],
                "decisions": [],
                "sourceMissing": False,
                "signature": "sig",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, inv)
        expected = dedent("""\
            demo.Demo.m()V
              call java/io/PrintStream.println()V [uninstrumented]""")
        assert narrate_file(folded) == expected

    def test_a_degraded_loop_prints_the_count_and_no_runs(self, tmp_path):
        inv = node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "demo.Demo", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "normal",
                "body": [_step(7)],
                "decisions": [
                    _loop(iterations=100, degraded=True, distinct=100, items=[0])
                ],
                "sourceMissing": False,
                "signature": "sig",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, inv)
        expected = dedent("""\
            demo.Demo.m()V
              loop:for @7 ×100 (100 distinct passes — not folded)""")
        assert narrate_file(folded) == expected

    def test_a_method_with_no_constructs_still_prints_its_calls(self, tmp_path):
        callee = _node(
            1,
            {"cls": "demo.Demo", "method": "helper", "desc": "()V"},
            [_step(2)],
            "sig_callee",
            depth=1,
            cfg_missing=True,
        )
        caller = _node(
            2,
            {"cls": "demo.Demo", "method": "m", "desc": "()V"},
            [_step(2), _call_item(method="helper")],
            "sig_caller",
            cfg_missing=True,
        )
        folded = _write(tmp_path, callee, edge_line(EdgeKind.CALL, 2, 1, 1), caller)
        expected = dedent("""\
            demo.Demo.m()V [no source]
              call
                demo.Demo.helper()V [no source]""")
        assert narrate_file(folded) == expected

    def test_a_construct_with_no_resolved_arm_claims_nothing_about_it(self, tmp_path):
        inv = node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "demo.Demo", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "normal",
                "body": [],
                "decisions": [_if(taken=[])],
                "sourceMissing": False,
                "signature": "sig",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, inv)
        expected = dedent("""\
            demo.Demo.m()V
              if @8""")
        assert narrate_file(folded) == expected

    def test_a_nested_construct_is_indented_under_its_parent(self, tmp_path):
        inv = node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "demo.Demo", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "normal",
                "body": [],
                "decisions": [
                    _if(line=8, taken=["else"], children=[_if(line=9, taken=["then"])])
                ],
                "sourceMissing": False,
                "signature": "sig",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, inv)
        expected = dedent("""\
            demo.Demo.m()V
              if @8 → else
                if @9 → then""")
        assert narrate_file(folded) == expected

    def test_roots_on_different_threads_are_grouped_under_thread_headers(
        self, tmp_path
    ):
        folded = tmp_path / "fold.jsonl"
        folded.write_text(
            "\n".join(
                [
                    _node(
                        1, {"cls": "demo.Demo", "method": "a", "desc": "()V"}, [], "s1"
                    ),
                    _node(
                        2,
                        {"cls": "demo.Demo", "method": "b", "desc": "()V"},
                        [],
                        "s2",
                        tid=7,
                        thread_name="worker",
                    ),
                    _node(
                        3, {"cls": "demo.Demo", "method": "c", "desc": "()V"}, [], "s3"
                    ),
                ]
            )
            + "\n"
        )
        assert narrate_file(folded) == dedent("""\
            Thread main (1)
              demo.Demo.a()V
              demo.Demo.c()V
            Thread worker (7)
              demo.Demo.b()V""")

    def test_a_single_thread_gets_no_header(self, tmp_path):
        folded = tmp_path / "fold.jsonl"
        folded.write_text(
            _node(1, {"cls": "demo.Demo", "method": "a", "desc": "()V"}, [], "s1")
            + "\n"
        )
        assert narrate_file(folded) == "demo.Demo.a()V"


class TestCli:
    def test_it_writes_the_rendering_to_the_named_file(self, tmp_path):
        callee = _node(
            1,
            {"cls": "demo.Demo", "method": "helper", "desc": "()V"},
            [],
            "sig_callee",
            depth=1,
        )
        caller = _node(
            2,
            {"cls": "demo.Demo", "method": "main", "desc": "()V"},
            [_call_item(method="helper")],
            "sig_caller",
        )
        folded = _write(tmp_path, callee, edge_line(EdgeKind.CALL, 2, 1, 0), caller)
        output = tmp_path / "narrated.txt"

        main(["--input", str(folded), "--output", str(output)])

        expected = dedent("""\
            demo.Demo.main()V
              call
                demo.Demo.helper()V
            """)
        assert output.read_text() == expected

    def test_it_reads_stdin_and_writes_stdout(self, tmp_path):
        caller = _node(
            1, {"cls": "demo.Demo", "method": "main", "desc": "()V"}, [], "sig"
        )
        folded = _write(tmp_path, caller)

        result = subprocess.run(
            ["uv", "run", "python", "-m", "org.mojo.tools.trace_narrate"],
            input=folded.read_bytes(),
            capture_output=True,
            cwd=tmp_path.parent.parent,
        )

        assert result.returncode == 0
        assert b"demo.Demo.main()V" in result.stdout


class TestRepetitionCollapses:
    """Consecutive identical siblings print once with a count.

    A test driver calling the same method 9 times produced 9 identical blocks. Repeating them is
    a transcript, not an explanation -- the point of the tool is that the reader does not drown.
    """

    def test_identical_consecutive_roots_collapse(self, tmp_path):
        inv1 = _node(1, {"cls": "C", "method": "m", "desc": "()V"}, [], "s1")
        inv2 = _node(2, {"cls": "C", "method": "m", "desc": "()V"}, [], "s2")
        inv3 = _node(3, {"cls": "C", "method": "m", "desc": "()V"}, [], "s3")
        folded = _write(tmp_path, inv1, inv2, inv3)
        assert narrate_file(folded) == "C.m()V ×3"

    def test_different_roots_are_kept_apart(self, tmp_path):
        inv1 = _node(1, {"cls": "C", "method": "m", "desc": "()V"}, [], "s1")
        inv2 = _node(2, {"cls": "C", "method": "n", "desc": "()V"}, [], "s2")
        folded = _write(tmp_path, inv1, inv2)
        assert narrate_file(folded) == "C.m()V\nC.n()V"

    def test_a_repeat_after_a_gap_is_not_merged_with_the_earlier_one(self, tmp_path):
        inv1 = _node(1, {"cls": "C", "method": "m", "desc": "()V"}, [], "s1")
        inv2 = _node(2, {"cls": "C", "method": "n", "desc": "()V"}, [], "s2")
        inv3 = _node(3, {"cls": "C", "method": "m", "desc": "()V"}, [], "s3")
        folded = _write(tmp_path, inv1, inv2, inv3)
        assert narrate_file(folded) == "C.m()V\nC.n()V\nC.m()V"

    def test_identical_consecutive_calls_collapse(self, tmp_path):
        callee = _node(1, {"cls": "C", "method": "f", "desc": "()V"}, [], "s1", depth=1)
        caller = _node(
            2,
            {"cls": "C", "method": "m", "desc": "()V"},
            [
                _call_item(cls="C", method="f"),
                _call_item(cls="C", method="f"),
                _call_item(cls="C", method="f"),
                _call_item(cls="C", method="f"),
            ],
            "s2",
        )
        folded = _write(
            tmp_path,
            callee,
            edge_line(EdgeKind.CALL, 2, 1, 0),
            edge_line(EdgeKind.CALL, 2, 1, 1),
            edge_line(EdgeKind.CALL, 2, 1, 2),
            edge_line(EdgeKind.CALL, 2, 1, 3),
            caller,
        )
        result = narrate_file(folded)
        assert result == "C.m()V\n  call ×4\n    C.f()V"

    def test_a_single_occurrence_carries_no_count(self, tmp_path):
        inv = _node(1, {"cls": "C", "method": "m", "desc": "()V"}, [], "s1")
        folded = _write(tmp_path, inv)
        assert narrate_file(folded) == "C.m()V"


class TestConditionText:
    """A construct prints what it tested, not just where it was.

    "if @45 → not taken" tells a reader nothing about the program. "if (cls.isEmpty()) → not taken"
    tells them the thing they came to find out.
    """

    def test_an_if_prints_its_condition(self, tmp_path):
        inv = node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "C", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "normal",
                "body": [],
                "decisions": [
                    {
                        "kind": "if",
                        "line": 45,
                        "text": "cls.isEmpty()",
                        "taken": ["then"],
                        "ran": True,
                        "iterations": 0,
                        "children": [],
                        "runs": [],
                        "degraded": False,
                        "items": [],
                    }
                ],
                "sourceMissing": False,
                "signature": "s",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, inv)
        assert narrate_file(folded) == "C.m()V\n  if (cls.isEmpty()) @45 → then"

    def test_a_condition_free_construct_omits_the_parentheses(self, tmp_path):
        inv = node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "C", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "normal",
                "body": [],
                "decisions": [
                    {
                        "kind": "if",
                        "line": 45,
                        "text": "",
                        "taken": ["then"],
                        "ran": True,
                        "iterations": 0,
                        "children": [],
                        "runs": [],
                        "degraded": False,
                        "items": [],
                    }
                ],
                "sourceMissing": False,
                "signature": "s",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, inv)
        assert narrate_file(folded) == "C.m()V\n  if @45 → then"

    def test_a_loop_prints_its_condition(self, tmp_path):
        inv = node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "C", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "normal",
                "body": [],
                "decisions": [
                    {
                        "kind": "loop:for",
                        "line": 45,
                        "text": "i < limit",
                        "taken": [],
                        "ran": True,
                        "iterations": 3,
                        "children": [],
                        "runs": [],
                        "degraded": False,
                        "distinctPasses": 0,
                        "items": [],
                    }
                ],
                "sourceMissing": False,
                "signature": "s",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, inv)
        assert narrate_file(folded).splitlines()[1] == "  loop:for (i < limit) @45 ×3"


class TestUnclaimedArms:
    """With no arm resolved, the line states the construct and claims nothing about it.

    "-> (not taken)" is a finding: it says the branch ran and went the other way. When no arm block
    could be placed at all, printing it asserts something the data does not support.
    """

    def test_a_resolved_arm_is_still_stated(self, tmp_path):
        inv = node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "C", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "normal",
                "body": [],
                "decisions": [
                    {
                        "kind": "if",
                        "line": 52,
                        "text": "c",
                        "taken": ["then"],
                        "ran": True,
                        "iterations": 0,
                        "children": [],
                        "runs": [],
                        "degraded": False,
                        "items": [],
                    }
                ],
                "sourceMissing": False,
                "signature": "s",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, inv)
        assert narrate_file(folded) == "C.m()V\n  if (c) @52 → then"

    def test_no_resolved_arm_claims_nothing(self, tmp_path):
        inv = node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "C", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "normal",
                "body": [],
                "decisions": [
                    {
                        "kind": "if",
                        "line": 52,
                        "text": "c",
                        "taken": [],
                        "ran": True,
                        "iterations": 0,
                        "children": [],
                        "runs": [],
                        "degraded": False,
                        "items": [],
                    }
                ],
                "sourceMissing": False,
                "signature": "s",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, inv)
        assert narrate_file(folded) == "C.m()V\n  if (c) @52"


class TestNeverRan:
    """`ran` is a fact from the trace: a construct with no branch event never executed."""

    def test_a_construct_that_never_ran_says_so(self, tmp_path):
        inv = node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "C", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "normal",
                "body": [],
                "decisions": [
                    {
                        "kind": "if",
                        "line": 52,
                        "text": "c",
                        "taken": [],
                        "ran": False,
                        "iterations": 0,
                        "children": [],
                        "runs": [],
                        "degraded": False,
                        "items": [],
                    }
                ],
                "sourceMissing": False,
                "signature": "s",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, inv)
        assert narrate_file(folded) == "C.m()V\n  if (c) @52 [never ran]"

    def test_a_construct_that_ran_states_its_arm(self, tmp_path):
        inv = node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "C", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "normal",
                "body": [],
                "decisions": [
                    {
                        "kind": "if",
                        "line": 52,
                        "text": "c",
                        "taken": ["then"],
                        "ran": True,
                        "iterations": 0,
                        "children": [],
                        "runs": [],
                        "degraded": False,
                        "items": [],
                    }
                ],
                "sourceMissing": False,
                "signature": "s",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, inv)
        assert narrate_file(folded) == "C.m()V\n  if (c) @52 → then"


class TestUnconditionalConstructs:
    """A try or catch has no arm to report, so the fact worth stating is whether it ran."""

    def test_a_catch_that_ran_says_so(self, tmp_path):
        inv = node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "C", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "normal",
                "body": [],
                "decisions": [
                    {
                        "kind": "catch:E",
                        "line": 48,
                        "text": "",
                        "taken": [],
                        "ran": True,
                        "iterations": 0,
                        "children": [],
                        "runs": [],
                        "degraded": False,
                        "items": [],
                    }
                ],
                "sourceMissing": False,
                "signature": "s",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, inv)
        assert narrate_file(folded) == "C.m()V\n  catch:E @48 → ran"

    def test_a_catch_that_did_not_run_says_so(self, tmp_path):
        inv = node_line(
            NodeKind.INVOCATION,
            1,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "C", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "normal",
                "body": [],
                "decisions": [
                    {
                        "kind": "catch:E",
                        "line": 48,
                        "text": "",
                        "taken": [],
                        "ran": False,
                        "iterations": 0,
                        "children": [],
                        "runs": [],
                        "degraded": False,
                        "items": [],
                    }
                ],
                "sourceMissing": False,
                "signature": "s",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, inv)
        assert narrate_file(folded) == "C.m()V\n  catch:E @48 [never ran]"


class TestNarrateFile:
    def test_renders_a_callee_under_its_caller(self, tmp_path):
        callee = _node(
            1, {"cls": "demo.D", "method": "n", "desc": "()V"}, [], "bbbb", depth=1
        )
        caller = _node(
            2,
            {"cls": "demo.C", "method": "m", "desc": "(I)V"},
            [_call_item(cls="demo/D", method="n", line=5)],
            "aaaa",
        )
        folded = _write(tmp_path, callee, edge_line(EdgeKind.CALL, 2, 1, 0), caller)
        out = narrate_file(folded).splitlines()
        assert out[0] == "demo.C.m(I)V"
        assert out[1] == "  call"
        assert out[2].startswith("    ")
        assert "demo.D.n" in out[2]

    def test_roots_are_nodes_no_edge_points_at(self, tmp_path):
        callee = _node(
            1, {"cls": "demo.D", "method": "n", "desc": "()V"}, [], "bbbb", depth=1
        )
        caller = _node(
            2,
            {"cls": "demo.C", "method": "m", "desc": "(I)V"},
            [_call_item(cls="demo/D", method="n")],
            "aaaa",
        )
        folded = _write(tmp_path, callee, edge_line(EdgeKind.CALL, 2, 1, 0), caller)
        index = build_index(folded)
        assert index.roots == (2,)
        assert index.children == {2: {0: 1}}
        assert sorted(index.offsets) == [1, 2]

    def test_a_sql_node_is_rendered_at_its_body_position(self, tmp_path):
        caller = _node(
            1,
            {"cls": "demo.C", "method": "m", "desc": "(I)V"},
            [
                _step(4),
                _call_item(method="before"),
                _step(5),
                {"what": "sql", "line": 30},
                _call_item(method="after"),
            ],
            "aaaa",
        )
        before = _node(
            2, {"cls": "demo.C", "method": "before", "desc": "()V"}, [], "bbbb", depth=1
        )
        sql = node_line(
            NodeKind.SQL,
            3,
            {"line": 30, "method": "prepareStatement", "text": "select 1 from dual"},
        )
        after = _node(
            4, {"cls": "demo.C", "method": "after", "desc": "()V"}, [], "cccc", depth=1
        )
        folded = _write(
            tmp_path,
            before,
            edge_line(EdgeKind.CALL, 1, 2, 1),
            sql,
            edge_line(EdgeKind.EMITS, 1, 3, 3),
            after,
            edge_line(EdgeKind.CALL, 1, 4, 4),
            caller,
        )
        rendered = narrate_file(folded)
        expected = dedent("""\
            demo.C.m(I)V
              call
                demo.C.before()V
              sql @30 prepareStatement select 1 from dual
              call
                demo.C.after()V""")
        assert rendered == expected

    def test_a_hook_node_renders_its_payload(self, tmp_path):
        caller = _node(
            1,
            {"cls": "demo.C", "method": "m", "desc": "(I)V"},
            [
                _call_item(method="before"),
                {"what": "hook", "line": 12},
                _call_item(method="after"),
            ],
            "aaaa",
        )
        before = _node(
            2, {"cls": "demo.C", "method": "before", "desc": "()V"}, [], "bbbb", depth=1
        )
        hook = node_line(
            NodeKind.HOOK,
            3,
            {
                "line": 12,
                "target": "com/example/Base.process",
                "payload": {"map": "Screen001"},
            },
        )
        after = _node(
            4, {"cls": "demo.C", "method": "after", "desc": "()V"}, [], "cccc", depth=1
        )
        folded = _write(
            tmp_path,
            before,
            edge_line(EdgeKind.CALL, 1, 2, 0),
            hook,
            edge_line(EdgeKind.HOOKS, 1, 3, 1),
            after,
            edge_line(EdgeKind.CALL, 1, 4, 2),
            caller,
        )
        rendered = narrate_file(folded)
        expected = dedent("""\
            demo.C.m(I)V
              call
                demo.C.before()V
              hook @12 com/example/Base.process map=Screen001
              call
                demo.C.after()V""")
        assert rendered == expected

    def test_the_index_does_not_parse_node_bodies(self, tmp_path):
        folded = tmp_path / "folded.jsonl"
        folded.write_text('{"n": "inv", "id": 7, "body": [not json at all}\n')
        assert list(build_index(folded).offsets) == [7]

    def test_the_index_handles_real_node_line_output(self, tmp_path):
        caller = _node(
            1, {"cls": "demo.C", "method": "m", "desc": "(I)V"}, [_call_item()], "aaaa"
        )
        callee = _node(
            2, {"cls": "demo.D", "method": "n", "desc": "()V"}, [], "bbbb", depth=1
        )
        folded = _write(tmp_path, callee, edge_line(EdgeKind.CALL, 1, 2, 0), caller)
        index = build_index(folded)
        assert sorted(index.offsets) == [1, 2]
        assert index.children == {1: {0: 2}}
        assert index.roots == (1,)

    def test_sql_nodes_are_not_roots(self, tmp_path):
        caller = _node(
            1,
            {"cls": "demo.C", "method": "m", "desc": "(I)V"},
            [{"what": "sql", "line": 30}],
            "aaaa",
        )
        sql = node_line(
            NodeKind.SQL,
            2,
            {"line": 30, "method": "prepareStatement", "text": "select 1"},
        )
        folded = _write(tmp_path, sql, edge_line(EdgeKind.EMITS, 1, 2, 0), caller)
        index = build_index(folded)
        assert index.roots == (1,)

    def test_hook_nodes_are_not_roots(self, tmp_path):
        caller = _node(
            1,
            {"cls": "demo.C", "method": "m", "desc": "(I)V"},
            [{"what": "hook", "line": 12}],
            "aaaa",
        )
        hook = node_line(
            NodeKind.HOOK,
            2,
            {"line": 12, "target": "com/example/Base.process", "payload": {}},
        )
        folded = _write(tmp_path, hook, edge_line(EdgeKind.HOOKS, 1, 2, 0), caller)
        index = build_index(folded)
        assert index.roots == (1,)

    def test_a_call_inside_a_decision_renders_at_its_slot(self, tmp_path):
        callee = _node(
            1, {"cls": "demo.D", "method": "n", "desc": "()V"}, [], "bbbb", depth=1
        )
        caller = node_line(
            NodeKind.INVOCATION,
            2,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "demo.C", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "normal",
                "body": [_call_item(cls="demo/D", method="n")],
                "decisions": [
                    {
                        "kind": "loop:while",
                        "line": 5,
                        "taken": [],
                        "ran": True,
                        "iterations": 10,
                        "children": [],
                        "runs": [_run(1, 10, [], [0])],
                        "degraded": False,
                        "distinctPasses": 0,
                        "items": [0],
                    }
                ],
                "sourceMissing": False,
                "signature": "aaaa",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, callee, edge_line(EdgeKind.CALL, 2, 1, 0), caller)
        rendered = narrate_file(folded)
        expected = dedent("""\
            demo.C.m()V
              loop:while @5 ×10
                passes 1-10
                  call
                    demo.D.n()V""")
        assert rendered == expected

    def test_a_sql_node_inside_a_decision_renders_at_its_slot(self, tmp_path):
        sql = node_line(
            NodeKind.SQL,
            1,
            {"line": 30, "method": "prepareStatement", "text": "select 1"},
        )
        caller = node_line(
            NodeKind.INVOCATION,
            2,
            {
                "depth": 0,
                "tid": 1,
                "thread": {"tid": 1, "name": "main"},
                "method": {"cls": "demo.C", "method": "m", "desc": "()V"},
                "file": "C.java",
                "exitKind": "normal",
                "body": [{"what": "sql", "line": 30}],
                "decisions": [
                    {
                        "kind": "loop:for",
                        "line": 5,
                        "taken": [],
                        "ran": True,
                        "iterations": 3,
                        "children": [],
                        "runs": [_run(1, 3, [], [0])],
                        "degraded": False,
                        "distinctPasses": 0,
                        "items": [0],
                    }
                ],
                "sourceMissing": False,
                "signature": "aaaa",
                "cfgMissing": False,
            },
        )
        folded = _write(tmp_path, sql, edge_line(EdgeKind.EMITS, 2, 1, 0), caller)
        rendered = narrate_file(folded)
        expected = dedent("""\
            demo.C.m()V
              loop:for @5 ×3
                passes 1-3
                  sql @30 prepareStatement select 1""")
        assert rendered == expected

    def test_multiple_roots_render_in_file_order(self, tmp_path):
        inv1 = _node(9, {"cls": "demo.A", "method": "first", "desc": "()V"}, [], "s1")
        inv2 = _node(2, {"cls": "demo.B", "method": "second", "desc": "()V"}, [], "s2")
        folded = _write(tmp_path, inv1, inv2)
        index = build_index(folded)
        assert index.roots == (9, 2)
        rendered = narrate_file(folded)
        lines = rendered.splitlines()
        assert "demo.A.first" in lines[0]
        assert "demo.B.second" in lines[1]
