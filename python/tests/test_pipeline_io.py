"""Every stage reads stdin when --input is omitted and writes stdout when --output is."""

import json

import pytest

from org.mojo.tools import trace_fold, trace_narrate, trace_project

WALK = {
    "sources": {"demo.C": "C.java"},
    "roots": [
        {
            "method": {"cls": "demo.C", "method": "m", "desc": "(I)V"},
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
        }
    ],
}

SRC = (
    "package demo;\n"
    "class C {\n"
    "  void m(int x) {\n"
    "    if (x > 0) {\n"
    "      a();\n"
    "    }\n"
    "  }\n"
    "}\n"
)


@pytest.fixture
def source_dir(tmp_path):
    pkg = tmp_path / "demo"
    pkg.mkdir()
    (pkg / "C.java").write_text(SRC)
    return str(tmp_path)


def _feed(monkeypatch, payload):
    import io

    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(payload)))


class TestStdinStdout:
    def test_project_reads_stdin_and_writes_stdout(
        self, monkeypatch, capsys, source_dir
    ):
        _feed(monkeypatch, WALK)
        trace_project.main(["--source-dir", source_dir])
        out = json.loads(capsys.readouterr().out)
        assert out["roots"][0]["decisions"][0]["taken"] == ["then"]

    def test_fold_reads_stdin_and_writes_stdout(self, monkeypatch, capsys, source_dir):
        _feed(monkeypatch, WALK)
        trace_project.main(["--source-dir", source_dir, "--output", "/tmp/_p.json"])
        _feed(monkeypatch, json.load(open("/tmp/_p.json")))
        trace_fold.main([])
        out = json.loads(capsys.readouterr().out)
        assert out["roots"][0]["signature"]

    def test_narrate_reads_stdin_and_writes_stdout(
        self, monkeypatch, capsys, source_dir
    ):
        _feed(monkeypatch, WALK)
        trace_project.main(["--source-dir", source_dir, "--output", "/tmp/_p.json"])
        _feed(monkeypatch, json.load(open("/tmp/_p.json")))
        trace_fold.main(["--output", "/tmp/_f.json"])
        _feed(monkeypatch, json.load(open("/tmp/_f.json")))
        trace_narrate.main([])
        assert "if (x > 0) @4 → then" in capsys.readouterr().out

    def test_input_flag_still_works(self, capsys, source_dir, tmp_path):
        walk = tmp_path / "w.json"
        walk.write_text(json.dumps(WALK))
        trace_project.main(["--input", str(walk), "--source-dir", source_dir])
        assert json.loads(capsys.readouterr().out)["roots"]
