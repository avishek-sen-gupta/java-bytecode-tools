"""Integration tests for xtrace-src-flat-paths CLI."""

import json
import subprocess
import sys
from pathlib import Path


class TestFtracePathsCLI:
    def _run(
        self, args: list[str], input_json: dict, cwd: str = "."
    ) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "org.mojo.tools.xtrace_src_flat_paths", *args],
            input=json.dumps(input_json),
            capture_output=True,
            text=True,
            cwd=cwd,
        )

    def _envelope(self, tmp_path: Path) -> dict:
        # Write source file
        pkg_dir = tmp_path / "com" / "example"
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "Svc.java").write_text(
            "\n".join(
                [
                    *[""] * 9,
                    "Order o = new Order();",  # line 10
                    "validate(o);",  # line 11
                    *[""] * 8,
                    "repo.save(o);",  # line 20
                    *[""] * 9,
                    "return o;",  # line 30
                ]
            )
        )
        return {
            "sliceParams": {
                "fromClass": "com.example.Svc",
                "fromLine": 10,
                "toClass": "com.example.Svc",
                "toLine": 30,
            },
            "trace": {
                "class": "com.example.Svc",
                "method": "doWork",
                "methodSignature": "<com.example.Svc: void doWork()>",
                "blocks": [
                    {"id": "b0", "stmts": [{"line": 10}, {"line": 11}]},
                    {"id": "b1", "stmts": [{"line": 20}]},
                    {"id": "b2", "stmts": [{"line": 30}]},
                ],
                "edges": [
                    {"fromBlock": "b0", "toBlock": "b1"},
                    {"fromBlock": "b1", "toBlock": "b2"},
                ],
                "children": [],
            },
            "refIndex": {},
        }

    def test_outputs_valid_json_with_paths(self, tmp_path: Path):
        envelope = self._envelope(tmp_path)
        result = self._run(["--source-dir", str(tmp_path)], envelope)
        assert result.returncode == 0, result.stderr
        output = json.loads(result.stdout)
        assert "paths" in output
        assert "sliceParams" in output
        assert len(output["paths"]) == 1
        assert len(output["paths"][0]["steps"]) == 4

    def test_source_enrichment(self, tmp_path: Path):
        envelope = self._envelope(tmp_path)
        result = self._run(["--source-dir", str(tmp_path)], envelope)
        output = json.loads(result.stdout)
        steps = output["paths"][0]["steps"]
        assert steps[0]["source"] == "Order o = new Order();"
        assert steps[3]["source"] == "return o;"

    def test_missing_slice_params_exits_1(self):
        envelope = {"trace": {"blocks": [], "edges": []}, "refIndex": {}}
        result = self._run(["--source-dir", "/tmp"], envelope)
        assert result.returncode == 1
        assert "sliceParams" in result.stderr

    def test_no_source_dir_exits_1(self):
        envelope = {
            "sliceParams": {"fromLine": 10, "toLine": 30},
            "trace": {"blocks": [], "edges": []},
            "refIndex": {},
        }
        result = self._run([], envelope)
        assert result.returncode != 0

    def _branching_envelope(self, tmp_path: Path) -> dict:
        """Envelope with 3 independent branches → 8 paths."""
        pkg_dir = tmp_path / "com" / "example"
        pkg_dir.mkdir(parents=True, exist_ok=True)
        (pkg_dir / "Svc.java").write_text(
            "\n".join([*[""] * 9, "start;", "a;", "b;", "c;", "end;"])
        )
        return {
            "sliceParams": {
                "fromClass": "com.example.Svc",
                "fromLine": 10,
                "toClass": "com.example.Svc",
                "toLine": 14,
            },
            "trace": {
                "class": "com.example.Svc",
                "method": "m",
                "methodSignature": "<com.example.Svc: void m()>",
                "blocks": [
                    {"id": "b0", "stmts": [{"line": 10}]},
                    {"id": "b1a", "stmts": [{"line": 11}]},
                    {"id": "b1b", "stmts": [{"line": 11}]},
                    {"id": "b2a", "stmts": [{"line": 12}]},
                    {"id": "b2b", "stmts": [{"line": 12}]},
                    {"id": "b3a", "stmts": [{"line": 13}]},
                    {"id": "b3b", "stmts": [{"line": 13}]},
                    {"id": "b4", "stmts": [{"line": 14}]},
                ],
                "edges": [
                    {"fromBlock": "b0", "toBlock": "b1a", "label": "T"},
                    {"fromBlock": "b0", "toBlock": "b1b", "label": "F"},
                    {"fromBlock": "b1a", "toBlock": "b2a", "label": "T"},
                    {"fromBlock": "b1a", "toBlock": "b2b", "label": "F"},
                    {"fromBlock": "b1b", "toBlock": "b2a", "label": "T"},
                    {"fromBlock": "b1b", "toBlock": "b2b", "label": "F"},
                    {"fromBlock": "b2a", "toBlock": "b3a", "label": "T"},
                    {"fromBlock": "b2a", "toBlock": "b3b", "label": "F"},
                    {"fromBlock": "b2b", "toBlock": "b3a", "label": "T"},
                    {"fromBlock": "b2b", "toBlock": "b3b", "label": "F"},
                    {"fromBlock": "b3a", "toBlock": "b4"},
                    {"fromBlock": "b3b", "toBlock": "b4"},
                ],
                "children": [],
            },
            "refIndex": {},
        }

    def test_max_paths_limits_output(self, tmp_path: Path):
        envelope = self._branching_envelope(tmp_path)
        result = self._run(
            ["--source-dir", str(tmp_path), "--max-paths", "3"], envelope
        )
        assert result.returncode == 0, result.stderr
        output = json.loads(result.stdout)
        assert len(output["paths"]) == 3

    def test_max_paths_without_flag_returns_all(self, tmp_path: Path):
        """All eight paths, told apart by the outcome taken at each of the three branches.
        Counting alone passed while every path carried the same outcomes."""
        envelope = self._branching_envelope(tmp_path)
        result = self._run(["--source-dir", str(tmp_path)], envelope)
        assert result.returncode == 0, result.stderr
        output = json.loads(result.stdout)
        outcomes = sorted(
            tuple(s.get("branchOutcome", "") for s in p["steps"] if s["line"] < 13)
            for p in output["paths"]
        )
        assert outcomes == sorted(
            (a, b, c)
            for a in ("True", "False")
            for b in ("True", "False")
            for c in ("True", "False")
        )

    def test_max_paths_larger_than_total_returns_all(self, tmp_path: Path):
        envelope = self._branching_envelope(tmp_path)
        result = self._run(
            ["--source-dir", str(tmp_path), "--max-paths", "100"], envelope
        )
        assert result.returncode == 0, result.stderr
        output = json.loads(result.stdout)
        assert len(output["paths"]) == 8

    def test_output_to_file(self, tmp_path: Path):
        envelope = self._envelope(tmp_path)
        out_file = tmp_path / "out.json"
        result = self._run(
            ["--source-dir", str(tmp_path), "--output", str(out_file)],
            envelope,
        )
        assert result.returncode == 0, result.stderr
        output = json.loads(out_file.read_text())
        assert "paths" in output
