"""Every stage reads stdin when --input is omitted and writes stdout when --output is."""

import io
import json

import pytest

from org.mojo.tools import trace_fold, trace_narrate, trace_project, trace_walk
from org.mojo.tools.trace_stream import (
    EdgeKind,
    NodeKind,
    edge_line,
    is_node,
    node_line,
    read_records,
)

WALK_LINES = (
    "\n".join(
        [
            node_line(
                NodeKind.INVOCATION,
                1,
                {
                    "depth": 0,
                    "tid": 1,
                    "thread": {"tid": 1, "name": "main"},
                    "method": {"cls": "demo.C", "method": "m", "desc": "(I)V"},
                    "file": "C.java",
                    "exitKind": "normal",
                    "body": [
                        {
                            "what": "branch",
                            "line": 4,
                            "site": 0,
                            "taken": False,
                            "targetLine": 6,
                        }
                    ],
                },
            ),
        ]
    )
    + "\n"
)

WALK_LINES_WITH_SQL = (
    "\n".join(
        [
            node_line(
                NodeKind.SQL,
                2,
                {
                    "line": 5,
                    "method": "executeQuery",
                    "text": "SELECT * FROM demo_table",
                },
            ),
            edge_line(EdgeKind.EMITS, 1, 2, 0),
            node_line(
                NodeKind.INVOCATION,
                1,
                {
                    "depth": 0,
                    "tid": 1,
                    "thread": {"tid": 1, "name": "main"},
                    "method": {"cls": "demo.C", "method": "query", "desc": "()V"},
                    "file": "C.java",
                    "exitKind": "normal",
                    "body": [{"what": "sql", "line": 5}],
                },
            ),
        ]
    )
    + "\n"
)

WALK_LINES_WITH_HOOK = (
    "\n".join(
        [
            node_line(
                NodeKind.HOOK,
                2,
                {
                    "line": 10,
                    "target": "com.example.Base.process",
                    "payload": {"screen": "Screen001"},
                },
            ),
            edge_line(EdgeKind.HOOKS, 1, 2, 0),
            node_line(
                NodeKind.INVOCATION,
                1,
                {
                    "depth": 0,
                    "tid": 1,
                    "thread": {"tid": 1, "name": "main"},
                    "method": {
                        "cls": "com.example.App",
                        "method": "start",
                        "desc": "()V",
                    },
                    "file": "App.java",
                    "exitKind": "normal",
                    "body": [{"what": "hook", "line": 10}],
                },
            ),
        ]
    )
    + "\n"
)

SRC = (
    "package demo;\n"
    "class C {\n"
    "  void m(int x) {\n"
    "    if (x > 0) {\n"
    "      a();\n"
    "    }\n"
    "  }\n"
    "  void a() {\n"
    "  }\n"
    "}\n"
)


@pytest.fixture
def source_dir(tmp_path):
    pkg = tmp_path / "demo"
    pkg.mkdir()
    (pkg / "C.java").write_text(SRC)
    return str(tmp_path)


def _feed(monkeypatch, lines):
    text_buffer = io.StringIO(lines)
    byte_buffer = io.BytesIO(lines.encode("utf-8"))
    monkeypatch.setattr("sys.stdin", text_buffer)
    # trace_narrate uses sys.stdin.buffer for spooling; the two buffers hold independent
    # copies but no stage reads both, so the inconsistency is invisible.
    text_buffer.buffer = byte_buffer


class TestStdinStdout:
    def test_project_reads_stdin_and_writes_stdout(
        self, monkeypatch, capsys, source_dir
    ):
        _feed(monkeypatch, WALK_LINES)
        trace_project.main(["--source-dir", source_dir])
        lines = capsys.readouterr().out.strip().split("\n")
        records = list(read_records(lines))
        nodes = [r for r in records if is_node(r)]
        assert len(nodes) == 1
        assert nodes[0]["decisions"][0]["taken"] == ["then"]

    def test_fold_reads_stdin_and_writes_stdout(
        self, monkeypatch, capsys, source_dir, tmp_path
    ):
        _feed(monkeypatch, WALK_LINES)
        project_out = tmp_path / "p.ndjson"
        trace_project.main(["--source-dir", source_dir, "--output", str(project_out)])
        _feed(monkeypatch, project_out.read_text())
        trace_fold.main([])
        lines = capsys.readouterr().out.strip().split("\n")
        records = list(read_records(lines))
        nodes = [r for r in records if is_node(r)]
        assert len(nodes) == 1
        assert nodes[0]["signature"] == "bc2584e1ab2b126f"

    def test_narrate_reads_stdin_and_writes_stdout(
        self, monkeypatch, capsys, source_dir, tmp_path
    ):
        _feed(monkeypatch, WALK_LINES)
        project_out = tmp_path / "p.ndjson"
        trace_project.main(["--source-dir", source_dir, "--output", str(project_out)])
        _feed(monkeypatch, project_out.read_text())
        fold_out = tmp_path / "f.ndjson"
        trace_fold.main(["--output", str(fold_out)])
        _feed(monkeypatch, fold_out.read_text())
        trace_narrate.main([])
        assert "if (x > 0) @4 → then" in capsys.readouterr().out

    def test_input_flag_still_works(self, capsys, source_dir, tmp_path):
        walk = tmp_path / "w.ndjson"
        walk.write_text(WALK_LINES)
        trace_project.main(["--input", str(walk), "--source-dir", source_dir])
        lines = capsys.readouterr().out.strip().split("\n")
        records = list(read_records(lines))
        nodes = [r for r in records if is_node(r)]
        assert len(nodes) == 1

    def test_project_passes_through_sql_node(self, monkeypatch, capsys, source_dir):
        """trace_project passes SQL nodes through unchanged."""
        _feed(monkeypatch, WALK_LINES_WITH_SQL)
        trace_project.main(["--source-dir", source_dir])
        lines = capsys.readouterr().out.strip().split("\n")
        records = list(read_records(lines))
        sql_nodes = [r for r in records if is_node(r) and r["n"] == NodeKind.SQL.value]
        assert len(sql_nodes) == 1
        expected = json.loads(WALK_LINES_WITH_SQL.split("\n")[0])
        assert sql_nodes[0] == expected

    def test_project_passes_through_hook_node(self, monkeypatch, capsys, source_dir):
        """trace_project passes hook nodes through unchanged."""
        _feed(monkeypatch, WALK_LINES_WITH_HOOK)
        trace_project.main(["--source-dir", source_dir])
        lines = capsys.readouterr().out.strip().split("\n")
        records = list(read_records(lines))
        hook_nodes = [
            r for r in records if is_node(r) and r["n"] == NodeKind.HOOK.value
        ]
        assert len(hook_nodes) == 1
        expected = json.loads(WALK_LINES_WITH_HOOK.split("\n")[0])
        assert hook_nodes[0] == expected

    def test_end_to_end_pipeline(self, monkeypatch, capsys, source_dir, tmp_path):
        """All stages pipe together: agent events → walk → project → fold → narrate."""
        agent_events = "\n".join(
            [
                '[J] {"t": "thread", "tid": 1, "name": "main"}',
                '[J] {"t": "class", "tid": 1, "cls": "demo.C", "file": "C.java"}',
                '[J] {"t": "enter", "tid": 1, "cls": "demo.C", "m": "m", "desc": "(I)V", "depth": 0}',
                '[J] {"t": "branch", "tid": 1, "l": 4, "site": 0, "taken": false, "targetLine": 7, "depth": 0}',
                '[J] {"t": "call", "tid": 1, "l": 5, "site": 0, "targetOwner": "demo.C", "targetName": "a", "targetDesc": "()V", "depth": 0}',
                '[J] {"t": "enter", "tid": 1, "cls": "demo.C", "m": "a", "desc": "()V", "depth": 1}',
                '[J] {"t": "exit", "tid": 1, "depth": 1, "outcome": "return"}',
                '[J] {"t": "exit", "tid": 1, "depth": 0, "outcome": "return"}',
            ]
        )

        walk_out = tmp_path / "walk.ndjson"
        _feed(monkeypatch, agent_events)
        trace_walk.main(["--output", str(walk_out)])

        project_out = tmp_path / "project.ndjson"
        _feed(monkeypatch, walk_out.read_text())
        trace_project.main(["--source-dir", source_dir, "--output", str(project_out)])

        fold_out = tmp_path / "fold.ndjson"
        _feed(monkeypatch, project_out.read_text())
        trace_fold.main(["--output", str(fold_out)])

        _feed(monkeypatch, fold_out.read_text())
        trace_narrate.main([])
        narration = capsys.readouterr().out
        expected = "demo.C.m(I)V\n  if (x > 0) @4 → then\n  call\n    demo.C.a()V"
        assert narration.strip() == expected
