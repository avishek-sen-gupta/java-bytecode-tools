"""Tests for xtrace_src_flat_paths_assemble — path assembly from MethodCFG to enriched output."""

from pathlib import Path

from org.mojo.tools.xtrace_src_flat_paths_assemble import assemble_intra_paths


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

    def test_diamond_produces_two_paths(self):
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

    def test_branch_step_has_branch_outcome(self):
        cfg = {
            "class": "com.example.Svc",
            "method": "doWork",
            "methodSignature": "<com.example.Svc: void doWork()>",
            "blocks": [
                {"id": "b0", "stmts": [{"line": 10}]},
                {"id": "b1", "stmts": [{"line": 20}]},
                {"id": "b2", "stmts": [{"line": 30}]},
            ],
            "edges": [
                {"fromBlock": "b0", "toBlock": "b1", "label": "T"},
                {"fromBlock": "b0", "toBlock": "b2", "label": "F"},
            ],
            "children": [],
        }
        paths = assemble_intra_paths(cfg, 10, 20, ())
        assert len(paths) == 1
        assert paths[0][0] == {
            "line": 10,
            "class": "com.example.Svc",
            "source": "",
            "branchOutcome": "True",
        }
        assert paths[0][1] == {
            "line": 20,
            "class": "com.example.Svc",
            "source": "",
        }

    def test_branch_false_outcome(self):
        cfg = {
            "class": "com.example.Svc",
            "method": "doWork",
            "methodSignature": "<com.example.Svc: void doWork()>",
            "blocks": [
                {"id": "b0", "stmts": [{"line": 10}]},
                {"id": "b1", "stmts": [{"line": 20}]},
                {"id": "b2", "stmts": [{"line": 30}]},
            ],
            "edges": [
                {"fromBlock": "b0", "toBlock": "b1", "label": "T"},
                {"fromBlock": "b0", "toBlock": "b2", "label": "F"},
            ],
            "children": [],
        }
        paths = assemble_intra_paths(cfg, 10, 30, ())
        assert len(paths) == 1
        assert paths[0][0]["branchOutcome"] == "False"

    def test_non_branch_steps_have_no_branch_outcome(self):
        cfg = self._simple_cfg()  # no edge labels
        paths = assemble_intra_paths(cfg, 10, 30, ())
        assert len(paths) == 1
        for step in paths[0]:
            assert "branchOutcome" not in step

    def test_diamond_both_branches_labeled(self):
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
                {"fromBlock": "b0", "toBlock": "b1", "label": "T"},
                {"fromBlock": "b0", "toBlock": "b2", "label": "F"},
                {"fromBlock": "b1", "toBlock": "b3"},
                {"fromBlock": "b2", "toBlock": "b3"},
            ],
            "children": [],
        }
        paths = assemble_intra_paths(cfg, 10, 30, ())
        assert len(paths) == 2
        outcomes = sorted(
            [paths[0][0].get("branchOutcome", ""), paths[1][0].get("branchOutcome", "")]
        )
        assert outcomes == ["False", "True"]


from org.mojo.tools.xtrace_src_flat_paths_assemble import assemble_inter_paths


class TestAssembleInterPaths:
    def test_recurses_into_child_at_call_site(self):
        cfg = {
            "class": "com.example.Svc",
            "method": "doWork",
            "methodSignature": "<com.example.Svc: void doWork()>",
            "blocks": [
                {"id": "b0", "stmts": [{"line": 10}]},
                {"id": "b1", "stmts": [{"line": 20}]},
                {"id": "b2", "stmts": [{"line": 30}]},
            ],
            "edges": [
                {"fromBlock": "b0", "toBlock": "b1"},
                {"fromBlock": "b1", "toBlock": "b2"},
            ],
            "children": [
                {
                    "class": "com.example.Repo",
                    "method": "save",
                    "methodSignature": "<com.example.Repo: void save()>",
                    "callSiteLine": 20,
                    "blocks": [
                        {"id": "c0", "stmts": [{"line": 100}]},
                        {"id": "c1", "stmts": [{"line": 110}]},
                    ],
                    "edges": [{"fromBlock": "c0", "toBlock": "c1"}],
                    "children": [],
                }
            ],
        }
        slice_params = {"fromLine": 10, "toLine": 30}
        paths = assemble_inter_paths(cfg, slice_params, ())
        assert len(paths) == 1
        # Steps should include parent + child inline
        classes = [step["class"] for step in paths[0]]
        assert "com.example.Svc" in classes
        assert "com.example.Repo" in classes

    def test_no_children_same_as_intra(self):
        cfg = {
            "class": "com.example.Svc",
            "method": "doWork",
            "methodSignature": "<com.example.Svc: void doWork()>",
            "blocks": [
                {"id": "b0", "stmts": [{"line": 10}]},
                {"id": "b1", "stmts": [{"line": 30}]},
            ],
            "edges": [{"fromBlock": "b0", "toBlock": "b1"}],
            "children": [],
        }
        slice_params = {"fromLine": 10, "toLine": 30}
        paths = assemble_inter_paths(cfg, slice_params, ())
        assert len(paths) == 1
        assert all(step["class"] == "com.example.Svc" for step in paths[0])

    def test_child_with_ref_marker_skipped(self):
        cfg = {
            "class": "com.example.Svc",
            "method": "doWork",
            "methodSignature": "<com.example.Svc: void doWork()>",
            "blocks": [
                {"id": "b0", "stmts": [{"line": 10}]},
                {"id": "b1", "stmts": [{"line": 20}]},
            ],
            "edges": [{"fromBlock": "b0", "toBlock": "b1"}],
            "children": [
                {
                    "class": "com.example.Ref",
                    "method": "refMethod",
                    "methodSignature": "<com.example.Ref: void refMethod()>",
                    "callSiteLine": 20,
                    "ref": True,
                    "blocks": [],
                    "edges": [],
                    "children": [],
                }
            ],
        }
        slice_params = {"fromLine": 10, "toLine": 20}
        paths = assemble_inter_paths(cfg, slice_params, ())
        assert len(paths) == 1
        # Ref child should not contribute steps
        assert all(step["class"] == "com.example.Svc" for step in paths[0])

    def test_does_not_mutate_input(self):
        cfg = {
            "class": "com.example.Svc",
            "method": "doWork",
            "methodSignature": "<com.example.Svc: void doWork()>",
            "blocks": [
                {"id": "b0", "stmts": [{"line": 10}]},
                {"id": "b1", "stmts": [{"line": 30}]},
            ],
            "edges": [{"fromBlock": "b0", "toBlock": "b1"}],
            "children": [],
        }
        import copy

        original = copy.deepcopy(cfg)
        assemble_inter_paths(cfg, {"fromLine": 10, "toLine": 30}, ())
        assert cfg == original

    def test_branch_in_parent_has_outcome(self):
        cfg = {
            "class": "com.example.Svc",
            "method": "doWork",
            "methodSignature": "<com.example.Svc: void doWork()>",
            "blocks": [
                {"id": "b0", "stmts": [{"line": 10}]},
                {"id": "b1", "stmts": [{"line": 20}]},
                {"id": "b2", "stmts": [{"line": 30}]},
            ],
            "edges": [
                {"fromBlock": "b0", "toBlock": "b1", "label": "T"},
                {"fromBlock": "b0", "toBlock": "b2", "label": "F"},
            ],
            "children": [],
        }
        slice_params = {"fromLine": 10, "toLine": 20}
        paths = assemble_inter_paths(cfg, slice_params, ())
        assert len(paths) == 1
        assert paths[0][0]["branchOutcome"] == "True"

    def test_branch_in_child_has_outcome(self):
        cfg = {
            "class": "com.example.Svc",
            "method": "doWork",
            "methodSignature": "<com.example.Svc: void doWork()>",
            "blocks": [
                {"id": "b0", "stmts": [{"line": 10}]},
                {"id": "b1", "stmts": [{"line": 20}]},
            ],
            "edges": [{"fromBlock": "b0", "toBlock": "b1"}],
            "children": [
                {
                    "class": "com.example.Child",
                    "method": "check",
                    "methodSignature": "<com.example.Child: void check()>",
                    "callSiteLine": 20,
                    "blocks": [
                        {"id": "c0", "stmts": [{"line": 100}]},
                        {"id": "c1", "stmts": [{"line": 110}]},
                        {"id": "c2", "stmts": [{"line": 120}]},
                    ],
                    "edges": [
                        {"fromBlock": "c0", "toBlock": "c1", "label": "T"},
                        {"fromBlock": "c0", "toBlock": "c2", "label": "F"},
                    ],
                    "children": [],
                }
            ],
        }
        slice_params = {"fromLine": 10, "toLine": 20}
        paths = assemble_inter_paths(cfg, slice_params, ())
        # Children walk all blocks sequentially; consecutive pair (c0,c1) has label "T"
        assert len(paths) == 1
        child_steps = [
            step for step in paths[0] if step["class"] == "com.example.Child"
        ]
        # c0 step (line 100) gets branchOutcome "True" from edge c0->c1
        assert child_steps[0] == {
            "line": 100,
            "class": "com.example.Child",
            "source": "",
            "branchOutcome": "True",
        }
        # c1 and c2 steps have no branchOutcome
        assert "branchOutcome" not in child_steps[1]
        assert "branchOutcome" not in child_steps[2]

    def test_inter_non_branch_steps_have_no_branch_outcome(self):
        cfg = {
            "class": "com.example.Svc",
            "method": "doWork",
            "methodSignature": "<com.example.Svc: void doWork()>",
            "blocks": [
                {"id": "b0", "stmts": [{"line": 10}]},
                {"id": "b1", "stmts": [{"line": 30}]},
            ],
            "edges": [{"fromBlock": "b0", "toBlock": "b1"}],
            "children": [],
        }
        slice_params = {"fromLine": 10, "toLine": 30}
        paths = assemble_inter_paths(cfg, slice_params, ())
        assert len(paths) == 1
        for step in paths[0]:
            assert "branchOutcome" not in step
