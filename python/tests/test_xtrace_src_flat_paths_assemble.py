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

SVC = "com.example.Svc"
REPO = "com.example.Repo"
SVC_SIG = "<com.example.Svc: void run()>"
REPO_SIG = "<com.example.Repo: String find()>"


def _stmt(sig: str, n: int, line: int) -> dict:
    return {"stmtId": f"{sig}#s{n}", "line": line}


def _block(sig: str, *stmts: dict) -> dict:
    return {"id": stmts[0]["stmtId"], "stmts": list(stmts)}


def _edge(a: dict, b: dict, label: str = "") -> dict:
    return {
        "fromBlock": a["id"],
        "toBlock": b["id"],
        **({"label": label} if label else {}),
    }


def _branching_repo(call_stmt_id: str) -> dict:
    """Repo.find: `if` on line 100, then line 101 (T) or line 102 (F). Two paths."""
    c0 = _block(REPO_SIG, _stmt(REPO_SIG, 0, 100))
    c1 = _block(REPO_SIG, _stmt(REPO_SIG, 1, 101))
    c2 = _block(REPO_SIG, _stmt(REPO_SIG, 2, 102))
    return {
        "class": REPO,
        "method": "find",
        "methodSignature": REPO_SIG,
        "callSiteLine": 11,
        "callSiteStmtId": call_stmt_id,
        "blocks": [c0, c1, c2],
        "edges": [_edge(c0, c1, "T"), _edge(c0, c2, "F")],
        "children": [],
    }


def _svc(children: list[dict]) -> dict:
    """Svc.run: line 10, then the call on line 11 (three statements share it), then 12."""
    b0 = _block(
        SVC_SIG,
        _stmt(SVC_SIG, 0, 10),
        _stmt(SVC_SIG, 1, 11),
        _stmt(SVC_SIG, 2, 11),
        _stmt(SVC_SIG, 3, 11),
    )
    b1 = _block(SVC_SIG, _stmt(SVC_SIG, 4, 12))
    return {
        "class": SVC,
        "method": "run",
        "methodSignature": SVC_SIG,
        "blocks": [b0, b1],
        "edges": [_edge(b0, b1)],
        "children": children,
    }


def _render(paths: list[list[dict]]) -> list[str]:
    """Each path as one comparable string of Class:line[outcome] tokens."""
    return [
        " ".join(
            f"{s['class'].split('.')[-1]}:{s['line']}"
            + (f"[{s['branchOutcome']}]" if "branchOutcome" in s else "")
            for s in path
        )
        for path in paths
    ]


class TestAssembleInterPaths:
    def test_sink_inside_a_callee_is_reached_through_its_call_site(self):
        cfg = _svc([_branching_repo(f"{SVC_SIG}#s2")])
        params = {"fromClass": SVC, "fromLine": 10, "toClass": REPO, "toLine": 101}
        assert _render(assemble_inter_paths(cfg, params, ())) == [
            "Svc:10 Svc:11 Repo:100[True] Repo:101"
        ]

    def test_each_call_inlines_one_path_through_the_callee(self):
        """One path per callee arm; the callee entered once, at its own statement, however many
        statements share the call line."""
        cfg = _svc([_branching_repo(f"{SVC_SIG}#s2")])
        params = {"fromClass": SVC, "fromLine": 10, "toClass": SVC, "toLine": 12}
        assert sorted(_render(assemble_inter_paths(cfg, params, ()))) == [
            "Svc:10 Svc:11 Repo:100[False] Repo:102 Svc:11 Svc:12",
            "Svc:10 Svc:11 Repo:100[True] Repo:101 Svc:11 Svc:12",
        ]

    def test_sink_line_ends_the_path(self):
        """Statements after the sink line, even in the sink's own block, are not on the path."""
        b0 = _block(
            SVC_SIG, _stmt(SVC_SIG, 0, 10), _stmt(SVC_SIG, 1, 11), _stmt(SVC_SIG, 2, 12)
        )
        cfg = {"class": SVC, "blocks": [b0], "edges": [], "children": []}
        params = {"fromClass": SVC, "fromLine": 10, "toClass": SVC, "toLine": 11}
        assert _render(assemble_inter_paths(cfg, params, ())) == ["Svc:10 Svc:11"]

    def test_polymorphic_call_gives_a_path_per_target(self):
        other = {
            **_branching_repo(f"{SVC_SIG}#s2"),
            "class": "com.example.OtherRepo",
            "blocks": [_block("<O>", _stmt("<O>", 0, 200))],
            "edges": [],
        }
        cfg = _svc([_branching_repo(f"{SVC_SIG}#s2"), other])
        params = {"fromClass": SVC, "fromLine": 10, "toClass": SVC, "toLine": 12}
        rendered = _render(assemble_inter_paths(cfg, params, ()))
        assert len(rendered) == 3
        assert "Svc:10 Svc:11 OtherRepo:200 Svc:11 Svc:12" in rendered

    def test_leaf_children_and_calls_without_a_statement_id_are_not_inlined(self):
        """ref/cycle/filtered children have no body here; a call with no statement id sits in
        unreachable code and is on no path."""
        unreachable = {**_branching_repo(""), "callSiteStmtId": ""}
        del unreachable["callSiteStmtId"]
        ref = {**_branching_repo(f"{SVC_SIG}#s2"), "ref": True}
        cfg = _svc([unreachable, ref])
        params = {"fromClass": SVC, "fromLine": 10, "toClass": SVC, "toLine": 12}
        assert _render(assemble_inter_paths(cfg, params, ())) == [
            "Svc:10 Svc:11 Svc:12"
        ]

    def test_branch_in_parent_has_outcome(self):
        b0 = _block(SVC_SIG, _stmt(SVC_SIG, 0, 10))
        b1 = _block(SVC_SIG, _stmt(SVC_SIG, 1, 20))
        b2 = _block(SVC_SIG, _stmt(SVC_SIG, 2, 30))
        cfg = {
            "class": SVC,
            "blocks": [b0, b1, b2],
            "edges": [_edge(b0, b1, "T"), _edge(b0, b2, "F")],
            "children": [],
        }
        params = {"fromClass": SVC, "fromLine": 10, "toClass": SVC, "toLine": 20}
        assert _render(assemble_inter_paths(cfg, params, ())) == ["Svc:10[True] Svc:20"]

    def test_max_paths_caps_the_enumeration(self):
        cfg = _svc([_branching_repo(f"{SVC_SIG}#s2")])
        params = {"fromClass": SVC, "fromLine": 10, "toClass": SVC, "toLine": 12}
        assert len(assemble_inter_paths(cfg, params, (), max_paths=1)) == 1

    def test_does_not_mutate_input(self):
        import copy

        cfg = _svc([_branching_repo(f"{SVC_SIG}#s2")])
        original = copy.deepcopy(cfg)
        assemble_inter_paths(
            cfg, {"fromClass": SVC, "fromLine": 10, "toClass": REPO, "toLine": 101}, ()
        )
        assert cfg == original
