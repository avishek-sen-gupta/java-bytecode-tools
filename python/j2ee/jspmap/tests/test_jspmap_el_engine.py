"""Tests for jspmap driven by ElPrecompute JSON instead of classify_el."""

import json
import logging
import pathlib
from unittest.mock import patch

import pytest

from org.mojo.tools.j2ee.jspmap.jspmap import run

# --- Minimal fixtures ---

BEAN_REGISTRY = {
    "beans": {
        "orderBean": {
            "fqcn": "com.example.web.OrderBean",
            "scope": "session",
            "framework": "jsf",
            "wiring": {},
            "metadata": {"entry_points": []},
        }
    }
}

CALL_GRAPH = {
    "callees": {
        "<com.example.web.OrderBean: void submit()>": [
            "<com.example.svc.OrderService: void place()>"
        ],
        "<com.example.svc.OrderService: void place()>": [],
        "<com.example.web.OrderBean: java.lang.String getName()>": [],
    },
    "callsites": {},
    "methodLines": {},
}

# ElPrecompute output for two expressions
EL_PRECOMPUTE_OUTPUT = {
    "metadata": {
        "tool": "el-precompute",
        "total_occurrences": 2,
        "unique_expressions": 2,
        "resolved": 2,
        "unresolved": 0,
    },
    "resolutions": {
        "#{orderBean.submit}": {
            "kind": "action",
            "chain": [
                {
                    "step": "property",
                    "property": "submit",
                    "declaring_class": "com.example.web.OrderBean",
                    "getter": "submit",
                    "return_type": "void",
                    "element_type": None,
                }
            ],
            "terminal": {
                "declaring_class": "com.example.web.OrderBean",
                "method_name": "submit",
            },
        },
        "#{orderBean.name}": {
            "kind": "value",
            "chain": [
                {
                    "step": "property",
                    "property": "name",
                    "declaring_class": "com.example.web.OrderBean",
                    "getter": "getName",
                    "return_type": "java.lang.String",
                    "element_type": None,
                }
            ],
            "terminal": {
                "declaring_class": "com.example.web.OrderBean",
                "method_name": "getName",
            },
        },
    },
    "occurrences": [
        {"file": "order.xhtml", "expression": "#{orderBean.submit}"},
        {"file": "display.xhtml", "expression": "#{orderBean.name}"},
    ],
}


def _make_workspace(tmp_path: pathlib.Path) -> dict:
    registry = tmp_path / "beans.json"
    registry.write_text(json.dumps(BEAN_REGISTRY))
    cg = tmp_path / "cg.json"
    cg.write_text(json.dumps(CALL_GRAPH))
    jsp_dir = tmp_path / "jsps"
    jsp_dir.mkdir()
    # JSP files not scanned by Python anymore — ElPrecompute handles scanning
    # but jspmap still needs --jsp-dir to pass to ElPrecompute
    return {"registry": registry, "cg": cg, "jsp_dir": jsp_dir, "tmp": tmp_path}


def _run_with_mock_elprecompute(ws, el_output=None):
    """Run jspmap with ElPrecompute mocked to return el_output."""
    output = el_output or EL_PRECOMPUTE_OUTPUT

    def mock_run_elprecompute(classpath, jsps_root, beans_path, extensions):
        return output

    with patch(
        "org.mojo.tools.j2ee.jspmap.jspmap._run_elprecompute",
        side_effect=mock_run_elprecompute,
    ):
        return run(
            jsps=ws["jsp_dir"],
            bean_registry=ws["registry"],
            call_graph_path=ws["cg"],
            classpath="app.jar",
            on_unresolved="skip",
        )


class TestElEngineGrafting:
    def test_action_expression_traverses_call_graph(self, tmp_path):
        ws = _make_workspace(tmp_path)
        result = _run_with_mock_elprecompute(ws)
        sigs = {c["to"] for c in result["calls"]}
        assert "<com.example.web.OrderBean: void submit()>" in sigs
        assert "<com.example.svc.OrderService: void place()>" in sigs

    def test_value_expression_leaf_edge_only(self, tmp_path):
        ws = _make_workspace(tmp_path)
        result = _run_with_mock_elprecompute(ws)
        # getName is in the graph as a leaf edge
        sigs = {c["to"] for c in result["calls"]}
        assert "<com.example.web.OrderBean: java.lang.String getName()>" in sigs
        # but OrderService is NOT reachable from getName
        froms_to_service = [
            c
            for c in result["calls"]
            if c["to"] == "<com.example.svc.OrderService: void place()>"
            and "getName" in c.get("from", "")
        ]
        assert froms_to_service == []

    def test_el_expression_node_carries_kind_and_chain(self, tmp_path):
        ws = _make_workspace(tmp_path)
        result = _run_with_mock_elprecompute(ws)
        el_nodes = {
            k: v
            for k, v in result["nodes"].items()
            if v.get("node_type") == "el_expression"
        }
        submit_node = next(
            (v for v in el_nodes.values() if "submit" in v.get("method", "")), None
        )
        assert submit_node is not None
        assert submit_node["kind"] == "action"
        assert len(submit_node["chain"]) == 1
        assert submit_node["chain"][0]["getter"] == "submit"

    def test_unresolved_expression_recorded_in_metadata(self, tmp_path):
        ws = _make_workspace(tmp_path)
        el_output = {
            **EL_PRECOMPUTE_OUTPUT,
            "resolutions": {
                **EL_PRECOMPUTE_OUTPUT["resolutions"],
                "#{unknownBean.action}": {
                    "kind": "unresolved",
                    "chain": [],
                    "terminal": None,
                    "reason": "unknown bean: unknownBean",
                },
            },
            "occurrences": [
                *EL_PRECOMPUTE_OUTPUT["occurrences"],
                {"file": "broken.xhtml", "expression": "#{unknownBean.action}"},
            ],
        }
        result = _run_with_mock_elprecompute(ws, el_output)
        unresolved = result["metadata"].get("unresolved_expressions", [])
        assert any("unknownBean" in str(u) for u in unresolved)

    def test_classpath_required(self, tmp_path):
        ws = _make_workspace(tmp_path)
        # Omitting classpath is the point: pyright now catches it at author time, and this
        # asserts it still fails loudly for an untyped caller.
        with pytest.raises((ValueError, TypeError)):
            run(  # pyright: ignore[reportCallIssue]
                jsps=ws["jsp_dir"],
                bean_registry=ws["registry"],
                call_graph_path=ws["cg"],
                # no classpath
            )


CONDITIONAL_OUTPUT = {
    "resolutions": {
        "#{true ? orderBean.submit : orderBean.name}": {
            "kind": "conditional",
            "unresolved_reason": "none",
            "terminal": None,
            "chain": [
                {
                    "step": "conditional",
                    "true_branch": {
                        "kind": "action",
                        "unresolved_reason": "none",
                        "terminal": {
                            "declaring_class": "com.example.web.OrderBean",
                            "method_name": "submit",
                        },
                        "chain": [],
                    },
                    "false_branch": {
                        "kind": "value",
                        "unresolved_reason": "none",
                        "terminal": {
                            "declaring_class": "com.example.web.OrderBean",
                            "method_name": "getName",
                        },
                        "chain": [],
                    },
                }
            ],
        }
    },
    "occurrences": [
        {"file": "c.xhtml", "expression": "#{true ? orderBean.submit : orderBean.name}"}
    ],
    "metadata": {},
}


class TestConditionalBranches:
    def test_branch_kind_is_read_from_the_data_not_re_derived(self, tmp_path):
        ws = _make_workspace(tmp_path)
        result = _run_with_mock_elprecompute(ws, CONDITIONAL_OUTPUT)
        sigs = {c["to"] for c in result["calls"]}
        # the action branch traverses, so its callee is reached
        assert "<com.example.svc.OrderService: void place()>" in sigs
        # the value branch contributes a leaf edge only
        assert "<com.example.web.OrderBean: java.lang.String getName()>" in sigs


_ALIAS = {
    "kind": "unresolved",
    "unresolved_reason": "unknown_bean",
    "reason": "unknown bean: row",
    "chain": [],
    "terminal": None,
}
_TYPO = {
    "kind": "unresolved",
    "unresolved_reason": "no_such_member",
    "reason": "no such member: typo on com.example.web.OrderBean",
    "chain": [],
    "terminal": None,
}


class TestFatality:
    def _output(self, extra_resolutions, extra_occurrences, metadata=None):
        return {
            "resolutions": {**EL_PRECOMPUTE_OUTPUT["resolutions"], **extra_resolutions},
            "occurrences": [*EL_PRECOMPUTE_OUTPUT["occurrences"], *extra_occurrences],
            "metadata": metadata or {},
        }

    def _run(self, ws, el_output, on_unresolved):
        def mock(classpath, jsps_root, beans_path, extensions):
            return el_output

        with patch(
            "org.mojo.tools.j2ee.jspmap.jspmap._run_elprecompute", side_effect=mock
        ):
            return run(
                jsps=ws["jsp_dir"],
                bean_registry=ws["registry"],
                call_graph_path=ws["cg"],
                classpath="app.jar",
                on_unresolved=on_unresolved,
            )

    def test_unknown_bean_does_not_abort_the_default_mode(self, tmp_path):
        ws = _make_workspace(tmp_path)
        el = self._output(
            {"#{row.name}": _ALIAS}, [{"file": "list.jsp", "expression": "#{row.name}"}]
        )
        result = self._run(ws, el, "error")
        codes = {u["reason_code"] for u in result["metadata"]["unresolved_expressions"]}
        assert codes == {"unknown_bean"}

    def test_no_such_member_still_aborts_the_default_mode(self, tmp_path):
        ws = _make_workspace(tmp_path)
        el = self._output(
            {"#{orderBean.typo}": _TYPO},
            [{"file": "o.jsp", "expression": "#{orderBean.typo}"}],
        )
        with pytest.raises(ValueError, match="no_such_member"):
            self._run(ws, el, "error")

    def test_counts_are_per_occurrence_and_carry_the_population(self, tmp_path):
        ws = _make_workspace(tmp_path)
        el = self._output(
            {"#{row.name}": _ALIAS},
            [
                {"file": "a.jsp", "expression": "#{row.name}"},
                {"file": "b.jsp", "expression": "#{row.name}"},
            ],
        )
        result = self._run(ws, el, "skip")
        counts = result["metadata"]["unresolved_counts"]
        assert (
            counts["unknown_bean"] == 2
        ), "one entry per occurrence, not per expression"
        assert counts["checked"] == 4

    def test_the_bean_readability_counts_are_visible(self, tmp_path):
        # bean_load_failures was retired: once a bean whose supertype is absent is read from its
        # class file, "failed to load" stops meaning "cannot be used".
        ws = _make_workspace(tmp_path)
        el = self._output(
            {},
            [],
            metadata={
                "bean_count": 40,
                "beans_reflected": 0,
                "beans_read_from_class_file": 0,
                "beans_unreadable": 40,
            },
        )
        result = self._run(ws, el, "skip")
        assert result["metadata"]["beans_unreadable"] == 40
        assert result["metadata"]["bean_count"] == 40


class TestOverloads:
    def test_only_the_no_arg_signature_is_grafted(self, tmp_path):
        ws = _make_workspace(tmp_path)
        cg = {
            "callees": {
                "<com.example.web.OrderBean: java.lang.String getName()>": [],
                "<com.example.web.OrderBean: java.lang.String getName(int)>": [],
            },
            "callsites": {},
            "methodLines": {},
        }
        ws["cg"].write_text(json.dumps(cg))
        el = {
            "resolutions": {
                "#{orderBean.name}": EL_PRECOMPUTE_OUTPUT["resolutions"][
                    "#{orderBean.name}"
                ]
            },
            "occurrences": [{"file": "d.xhtml", "expression": "#{orderBean.name}"}],
            "metadata": {},
        }

        def mock(classpath, jsps_root, beans_path, extensions):
            return el

        with patch(
            "org.mojo.tools.j2ee.jspmap.jspmap._run_elprecompute", side_effect=mock
        ):
            result = run(
                jsps=ws["jsp_dir"],
                bean_registry=ws["registry"],
                call_graph_path=ws["cg"],
                classpath="app.jar",
                on_unresolved="skip",
            )
        targets = [c["to"] for c in result["calls"] if "getName" in c["to"]]
        assert targets == ["<com.example.web.OrderBean: java.lang.String getName()>"]


class TestExtensionsForwarding:
    def test_extensions_reach_the_subprocess(self, tmp_path, monkeypatch):
        captured: dict = {}

        class _Done:
            returncode = 0
            stderr = b""

        def fake_run(argv, **kwargs):
            captured["argv"] = argv
            pathlib.Path(argv[argv.index("--output") + 1]).write_text("{}")
            return _Done()

        monkeypatch.setattr(
            "org.mojo.tools.j2ee.jspmap.jspmap._jbt_home", lambda: str(tmp_path)
        )
        monkeypatch.setattr(
            "org.mojo.tools.j2ee.jspmap.jspmap.subprocess.run", fake_run
        )
        from org.mojo.tools.j2ee.jspmap.jspmap import _run_elprecompute

        _run_elprecompute("app.jar", tmp_path, tmp_path / "beans.json", ["jspx", "tag"])

        argv = captured["argv"]
        assert "--extensions" in argv
        assert argv[argv.index("--extensions") + 1] == "jspx,tag"


class TestAmbiguityIsLogged:
    def test_ambiguous_kind_is_logged(self, tmp_path, caplog):
        ws = _make_workspace(tmp_path)
        el = {
            "resolutions": {
                "#{orderBean.submitNow}": {
                    "kind": "ambiguous",
                    "unresolved_reason": "none",
                    "chain": [],
                    "terminal": {
                        "declaring_class": "com.example.web.OrderBean",
                        "method_name": "submitNow",
                    },
                }
            },
            "occurrences": [
                {"file": "a.xhtml", "expression": "#{orderBean.submitNow}"}
            ],
            "metadata": {},
        }
        cg = {
            "callees": {
                "<com.example.web.OrderBean: java.lang.String submitNow()>": []
            },
            "callsites": {},
            "methodLines": {},
        }
        ws["cg"].write_text(json.dumps(cg))
        with caplog.at_level(logging.WARNING):
            _run_with_mock_elprecompute(ws, el)
        assert any("ambiguous" in r.message.lower() for r in caplog.records)


_COND_WITH_BAD_BRANCH = {
    "resolutions": {
        "#{orderBean.flag ? orderBean.tpyo : orderBean.name}": {
            "kind": "conditional",
            "unresolved_reason": "none",
            "terminal": None,
            "chain": [
                {
                    "step": "conditional",
                    "true_branch": {
                        "kind": "unresolved",
                        "unresolved_reason": "no_such_member",
                        "reason": "no such member: tpyo on com.example.web.OrderBean",
                        "terminal": None,
                        "chain": [],
                    },
                    "false_branch": {
                        "kind": "value",
                        "unresolved_reason": "none",
                        "terminal": {
                            "declaring_class": "com.example.web.OrderBean",
                            "method_name": "getName",
                        },
                        "chain": [],
                    },
                }
            ],
        }
    },
    "occurrences": [
        {
            "file": "t.xhtml",
            "expression": "#{orderBean.flag ? orderBean.tpyo : orderBean.name}",
        }
    ],
    "metadata": {},
}


class TestConditionalBranchReasons:
    def _run(self, ws, on_unresolved):
        def mock(classpath, jsps_root, beans_path, extensions):
            return _COND_WITH_BAD_BRANCH

        with patch(
            "org.mojo.tools.j2ee.jspmap.jspmap._run_elprecompute", side_effect=mock
        ):
            return run(
                jsps=ws["jsp_dir"],
                bean_registry=ws["registry"],
                call_graph_path=ws["cg"],
                classpath="app.jar",
                on_unresolved=on_unresolved,
            )

    def test_a_fatal_branch_aborts_like_the_same_expression_standalone(self, tmp_path):
        ws = _make_workspace(tmp_path)
        with pytest.raises(ValueError, match="no_such_member"):
            self._run(ws, "error")

    def test_an_unresolved_branch_is_recorded_and_counted(self, tmp_path):
        ws = _make_workspace(tmp_path)
        result = self._run(ws, "skip")
        recorded = result["metadata"]["unresolved_expressions"]
        assert [u["reason_code"] for u in recorded] == ["no_such_member"]
        assert result["metadata"]["unresolved_counts"]["no_such_member"] == 1
        # the resolved branch still grafts
        assert any("getName" in c["to"] for c in result["calls"])


_AMBIGUOUS_EL = {
    "resolutions": {
        "#{orderBean.submitNow}": {
            "kind": "ambiguous",
            "unresolved_reason": "none",
            "chain": [],
            "terminal": {
                "declaring_class": "com.example.web.OrderBean",
                "method_name": "submitNow",
            },
        }
    },
    "occurrences": [{"file": "a.xhtml", "expression": "#{orderBean.submitNow}"}],
    "metadata": {},
}

# A ROOT-SEEDED graph whose seed root is something else. The bound signature is present as a key,
# so it resolves -- but traversing from it would return silently truncated callees.
_ROOTED_CG = {
    "callees": {
        "<com.example.web.OrderBean: java.lang.String submitNow()>": [],
        "<com.example.other.Seed: void main()>": [],
    },
    "callsites": {},
    "methodLines": {},
    "seededFrom": ["<com.example.other.Seed: void main()>"],
}


class TestAmbiguousOnASeededGraph:
    def _run(self, ws, on_unresolved):
        ws["cg"].write_text(json.dumps(_ROOTED_CG))

        def mock(classpath, jsps_root, beans_path, extensions):
            return _AMBIGUOUS_EL

        with patch(
            "org.mojo.tools.j2ee.jspmap.jspmap._run_elprecompute", side_effect=mock
        ):
            return run(
                jsps=ws["jsp_dir"],
                bean_registry=ws["registry"],
                call_graph_path=ws["cg"],
                classpath="app.jar",
                on_unresolved=on_unresolved,
            )

    def test_skip_mode_does_not_abort_and_says_why_it_did_not_traverse(self, tmp_path):
        ws = _make_workspace(tmp_path)
        result = self._run(ws, "skip")
        codes = {u["reason_code"] for u in result["metadata"]["unresolved_expressions"]}
        assert codes == {"not_seeded_for_traversal"}
        # the leaf edge is still there; only the forward walk was withheld
        assert any("submitNow" in c["to"] for c in result["calls"])

    def test_error_mode_still_refuses(self, tmp_path):
        ws = _make_workspace(tmp_path)
        with pytest.raises(ValueError, match="root-seeded"):
            self._run(ws, "error")


class TestEveryBeanFailedToLoad:
    """A --classpath that does not contain the application loads no bean classes at all.

    Every expression then comes back unknown_bean, which is non-fatal, so the run exits 0 having
    emitted JSP and EL nodes and no java-method edges -- output a renderer draws as a plausible
    diagram. The only number that distinguishes it is beans_unreadable.
    """

    def _el(self, reflected, from_class_file, unreadable):
        return {
            "resolutions": {},
            "occurrences": [],
            "metadata": {
                "bean_count": reflected + from_class_file + unreadable,
                "beans_reflected": reflected,
                "beans_read_from_class_file": from_class_file,
                "beans_unreadable": unreadable,
            },
        }

    def _run(self, ws, el, on_unresolved):
        def mock(classpath, jsps_root, beans_path, extensions):
            return el

        with patch(
            "org.mojo.tools.j2ee.jspmap.jspmap._run_elprecompute", side_effect=mock
        ):
            return run(
                jsps=ws["jsp_dir"],
                bean_registry=ws["registry"],
                call_graph_path=ws["cg"],
                classpath="wrong.jar",
                on_unresolved=on_unresolved,
            )

    def test_error_mode_refuses_when_no_bean_is_readable(self, tmp_path):
        ws = _make_workspace(tmp_path)
        with pytest.raises(ValueError, match="bean class"):
            self._run(ws, self._el(0, 0, 40), "error")

    def test_skip_mode_warns_instead(self, tmp_path, caplog):
        ws = _make_workspace(tmp_path)
        with caplog.at_level(logging.WARNING):
            self._run(ws, self._el(0, 0, 40), "skip")
        assert any("bean class" in r.message for r in caplog.records)

    def test_a_bean_read_from_its_class_file_is_not_a_failure(self, tmp_path):
        ws = _make_workspace(tmp_path)
        result = self._run(ws, self._el(37, 3, 0), "error")
        assert result["metadata"]["beans_read_from_class_file"] == 3
        assert result["metadata"]["beans_unreadable"] == 0

    def test_a_partial_failure_is_not_treated_as_a_broken_classpath(self, tmp_path):
        ws = _make_workspace(tmp_path)
        result = self._run(ws, self._el(37, 0, 3), "error")
        assert result["metadata"]["beans_unreadable"] == 3


_UNLINKABLE = {
    "kind": "unresolved",
    "unresolved_reason": "unresolvable_class",
    "reason": "com.demo.MissingDep is not on the classpath",
    "chain": [],
    "terminal": None,
}


class TestUnresolvableClass:
    """A bean whose signatures name an absent type must not abort the run.

    An application classpath is routinely incomplete; this is not a stale registry and nobody
    reading the message can fix it by editing the JSP.
    """

    def _run(self, ws, on_unresolved):
        el = {
            "resolutions": {
                **EL_PRECOMPUTE_OUTPUT["resolutions"],
                "#{demoBean.name}": _UNLINKABLE,
            },
            "occurrences": [
                *EL_PRECOMPUTE_OUTPUT["occurrences"],
                {"file": "d.jsp", "expression": "#{demoBean.name}"},
            ],
            "metadata": {},
        }

        def mock(classpath, jsps_root, beans_path, extensions):
            return el

        with patch(
            "org.mojo.tools.j2ee.jspmap.jspmap._run_elprecompute", side_effect=mock
        ):
            return run(
                jsps=ws["jsp_dir"],
                bean_registry=ws["registry"],
                call_graph_path=ws["cg"],
                classpath="app.jar",
                on_unresolved=on_unresolved,
            )

    def test_it_does_not_abort_the_default_mode(self, tmp_path):
        ws = _make_workspace(tmp_path)
        result = self._run(ws, "error")
        assert result["metadata"]["unresolved_counts"]["unresolvable_class"] == 1

    def test_the_code_is_recognised_rather_than_defaulted(self, tmp_path, caplog):
        ws = _make_workspace(tmp_path)
        with caplog.at_level(logging.WARNING):
            self._run(ws, "skip")
        assert not any(
            "unrecognised unresolved_reason" in r.message for r in caplog.records
        )
