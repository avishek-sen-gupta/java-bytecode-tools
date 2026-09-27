"""Tests for jspmap driven by ElPrecompute JSON instead of classify_el."""

import json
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

    def test_unresolved_expression_raises_on_error_mode(self, tmp_path):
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

        def mock_run_elprecompute(classpath, jsps_root, beans_path, extensions):
            return el_output

        with patch(
            "org.mojo.tools.j2ee.jspmap.jspmap._run_elprecompute",
            side_effect=mock_run_elprecompute,
        ):
            with pytest.raises(ValueError, match="could not resolve expression"):
                run(
                    jsps=ws["jsp_dir"],
                    bean_registry=ws["registry"],
                    call_graph_path=ws["cg"],
                    classpath="app.jar",
                    on_unresolved="error",
                )

    def test_classpath_required(self, tmp_path):
        ws = _make_workspace(tmp_path)
        with pytest.raises((ValueError, TypeError)):
            run(
                jsps=ws["jsp_dir"],
                bean_registry=ws["registry"],
                call_graph_path=ws["cg"],
                # no classpath
            )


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
