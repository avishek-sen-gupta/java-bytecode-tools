"""Tests for ftrace_src_flat_paths_assemble — path assembly from MethodCFG to enriched output."""

from pathlib import Path

from ftrace_src_flat_paths_assemble import assemble_intra_paths


class TestAssembleIntraPaths:
    def _simple_cfg(self) -> dict:
        return {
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
        }

    def test_linear_path_produces_correct_steps(self, tmp_path: Path):
        # Write a source file
        pkg_dir = tmp_path / "com" / "example"
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "Svc.java").write_text(
            "\n".join(
                [
                    *[""] * 9,  # lines 1-9 blank
                    "Order o = new Order();",  # line 10
                    "validate(o);",  # line 11
                    *[""] * 8,  # lines 12-19 blank
                    "repo.save(o);",  # line 20
                    *[""] * 9,  # lines 21-29 blank
                    "return o;",  # line 30
                ]
            )
        )
        cfg = self._simple_cfg()
        paths = assemble_intra_paths(cfg, 10, 30, (tmp_path,))
        assert len(paths) == 1
        steps = paths[0]
        assert len(steps) == 4
        assert steps[0] == {
            "line": 10,
            "class": "com.example.Svc",
            "source": "Order o = new Order();",
        }
        assert steps[1] == {
            "line": 11,
            "class": "com.example.Svc",
            "source": "validate(o);",
        }
        assert steps[2] == {
            "line": 20,
            "class": "com.example.Svc",
            "source": "repo.save(o);",
        }
        assert steps[3] == {
            "line": 30,
            "class": "com.example.Svc",
            "source": "return o;",
        }

    def test_missing_source_returns_empty_string(self):
        cfg = self._simple_cfg()
        # No source dirs → no source files
        paths = assemble_intra_paths(cfg, 10, 30, ())
        assert len(paths) == 1
        assert all(step["source"] == "" for step in paths[0])

    def test_diamond_produces_two_paths(self, tmp_path: Path):
        cfg = {
            "class": "com.example.Svc",
            "method": "doWork",
            "methodSignature": "<com.example.Svc: void doWork()>",
            "blocks": [
                {"id": "b0", "stmts": [{"line": 10}]},
                {"id": "b1", "stmts": [{"line": 20}]},
                {"id": "b2", "stmts": [{"line": 21}]},
                {"id": "b3", "stmts": [{"line": 30}]},
            ],
            "edges": [
                {"fromBlock": "b0", "toBlock": "b1"},
                {"fromBlock": "b0", "toBlock": "b2"},
                {"fromBlock": "b1", "toBlock": "b3"},
                {"fromBlock": "b2", "toBlock": "b3"},
            ],
            "children": [],
        }
        paths = assemble_intra_paths(cfg, 10, 30, ())
        assert len(paths) == 2

    def test_does_not_mutate_input(self):
        cfg = self._simple_cfg()
        import copy

        original = copy.deepcopy(cfg)
        assemble_intra_paths(cfg, 10, 30, ())
        assert cfg == original
