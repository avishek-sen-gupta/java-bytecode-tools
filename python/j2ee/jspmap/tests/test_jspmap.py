"""Integration tests for jspmap CLI — flat {nodes, calls, metadata} schema."""

import json
import re
from unittest.mock import patch

import pytest

from org.mojo.tools.j2ee.jspmap.jspmap import run

# UnifiedBeans JSON — the format produced by merge-beans / parse-faces-config
BEAN_REGISTRY = {
    "beans": {
        "orderAction": {
            "fqcn": "com.example.web.OrderAction",
            "scope": "session",
            "framework": "jsf",
            "wiring": {},
            "metadata": {"entry_points": []},
        }
    },
}

# Raw callees dict — jspmap reads cg_data.get("callees", cg_data) so this works
CALL_GRAPH = {
    "<com.example.web.OrderAction: void submit()>": [
        "<com.example.svc.OrderService: void place()>"
    ],
    "<com.example.svc.OrderService: void place()>": [
        "<com.example.dao.JdbcDao: void save()>"
    ],
    "<com.example.dao.JdbcDao: void save()>": [],
}

JSP_KEY = "jsp:/order.jsp"
EL_KEY = "el:/order.jsp##{orderAction.submit}"
ENTRY_SIG = "<com.example.web.OrderAction: void submit()>"
SVC_SIG = "<com.example.svc.OrderService: void place()>"
DAO_SIG = "<com.example.dao.JdbcDao: void save()>"

# Default ElPrecompute output for the standard fixture (order.jsp with #{orderAction.submit})
_DEFAULT_EL_OUTPUT = {
    "metadata": {
        "tool": "el-precompute",
        "total_occurrences": 1,
        "unique_expressions": 1,
        "resolved": 1,
        "unresolved": 0,
    },
    "resolutions": {
        "#{orderAction.submit}": {
            "kind": "action",
            "chain": [
                {
                    "step": "property",
                    "property": "submit",
                    "declaring_class": "com.example.web.OrderAction",
                    "getter": "submit",
                    "return_type": "void",
                    "element_type": None,
                }
            ],
            "terminal": {
                "declaring_class": "com.example.web.OrderAction",
                "method_name": "submit",
            },
        }
    },
    "occurrences": [{"file": "order.jsp", "expression": "#{orderAction.submit}"}],
}


def _mock_run(el_output=None):
    """Context manager: patch _run_elprecompute to return el_output."""
    output = el_output if el_output is not None else _DEFAULT_EL_OUTPUT

    def _fake(classpath, jsps_root, beans_path, extensions):
        return output

    return patch(
        "org.mojo.tools.j2ee.jspmap.jspmap._run_elprecompute", side_effect=_fake
    )


@pytest.fixture()
def workspace(tmp_path):
    jsp_dir = tmp_path / "jsps"
    jsp_dir.mkdir()
    (jsp_dir / "order.jsp").write_text(
        '<h:commandButton action="#{orderAction.submit}" />'
    )
    registry = tmp_path / "beans.json"
    registry.write_text(json.dumps(BEAN_REGISTRY))
    cg = tmp_path / "callgraph.json"
    cg.write_text(json.dumps(CALL_GRAPH))
    return {"jsp_dir": jsp_dir, "registry": registry, "cg": cg, "tmp": tmp_path}


@pytest.fixture()
def result(workspace):
    with _mock_run():
        return run(
            jsps=workspace["jsp_dir"],
            bean_registry=workspace["registry"],
            call_graph_path=workspace["cg"],
            classpath="app.jar",
        )


class TestFlatSchemaStructure:
    def test_output_has_nodes_calls_metadata(self, result):
        assert "nodes" in result
        assert "calls" in result
        assert "metadata" in result

    def test_no_legacy_meta_or_actions_keys(self, result):
        assert "meta" not in result
        assert "actions" not in result

    def test_metadata_tool_is_jspmap(self, result):
        assert result["metadata"]["tool"] == "jspmap"

    def test_metadata_has_required_keys(self, result):
        meta = result["metadata"]
        assert "jsps_root" in meta
        assert "bean_registry" in meta
        assert "call_graph" in meta

    def test_output_is_json_serialisable(self, result):
        serialised = json.dumps(result)
        assert json.loads(serialised) == result


class TestJspNode:
    def test_jsp_node_present(self, result):
        assert JSP_KEY in result["nodes"]

    def test_jsp_node_type(self, result):
        assert result["nodes"][JSP_KEY]["node_type"] == "jsp"

    def test_jsp_node_method_signature(self, result):
        assert result["nodes"][JSP_KEY]["methodSignature"] == JSP_KEY

    def test_jsp_node_method_is_empty(self, result):
        assert result["nodes"][JSP_KEY]["method"] == ""


class TestElNode:
    def test_el_node_present(self, result):
        assert EL_KEY in result["nodes"]

    def test_el_node_type(self, result):
        assert result["nodes"][EL_KEY]["node_type"] == "el_expression"

    def test_el_node_has_expression_field(self, result):
        assert result["nodes"][EL_KEY]["expression"] == "#{orderAction.submit}"

    def test_el_node_method_signature(self, result):
        assert result["nodes"][EL_KEY]["methodSignature"] == EL_KEY


class TestJavaNodes:
    def test_entry_sig_node_present(self, result):
        assert ENTRY_SIG in result["nodes"]

    def test_entry_sig_node_type_java_method(self, result):
        assert result["nodes"][ENTRY_SIG]["node_type"] == "java_method"

    def test_dao_node_present(self, result):
        assert DAO_SIG in result["nodes"]

    def test_all_java_nodes_have_node_type(self, result):
        java_sigs = [ENTRY_SIG, SVC_SIG, DAO_SIG]
        for sig in java_sigs:
            assert result["nodes"][sig]["node_type"] == "java_method"


class TestCallEdges:
    def _edge(self, result, from_key, to_key):
        return next(
            (c for c in result["calls"] if c["from"] == from_key and c["to"] == to_key),
            None,
        )

    def test_jsp_to_el_edge_present(self, result):
        assert self._edge(result, JSP_KEY, EL_KEY) is not None

    def test_jsp_to_el_edge_type(self, result):
        edge = self._edge(result, JSP_KEY, EL_KEY)
        assert edge is not None
        assert edge["edge_info"] == {"edge_type": "el_call"}

    def test_el_to_entry_edge_present(self, result):
        assert self._edge(result, EL_KEY, ENTRY_SIG) is not None

    def test_el_to_entry_edge_type(self, result):
        edge = self._edge(result, EL_KEY, ENTRY_SIG)
        assert edge is not None
        assert edge["edge_info"] == {"edge_type": "method_call"}

    def test_java_java_edges_have_empty_edge_info(self, result):
        java_edges = [
            c
            for c in result["calls"]
            if c["from"] not in (JSP_KEY, EL_KEY)
            and c["to"] not in (JSP_KEY, EL_KEY)
            and not c.get("filtered")
            and not c.get("cycle")
        ]
        assert java_edges, "expected at least one Java→Java edge"
        for edge in java_edges:
            assert edge["edge_info"] == {}

    def test_all_edges_have_edge_info_key(self, result):
        for edge in result["calls"]:
            assert "edge_info" in edge, f"missing edge_info on: {edge}"


class TestNewCallgraphFormat:
    def test_callees_subkey_format_works(self, workspace, tmp_path):
        cg = tmp_path / "cg_new.json"
        cg.write_text(
            json.dumps({"callees": CALL_GRAPH, "callsites": {}, "methodLines": {}})
        )
        with _mock_run():
            result = run(
                jsps=workspace["jsp_dir"],
                bean_registry=workspace["registry"],
                call_graph_path=cg,
                classpath="app.jar",
            )
        assert ENTRY_SIG in result["nodes"]
        assert DAO_SIG in result["nodes"]


class TestBeanRegistryWithStdin:
    """--bean-registry - reads from stdin."""

    def test_stdin_mode(self, workspace):
        """Verify run() accepts bean_registry as a path (stdin tested via CLI)."""
        with _mock_run():
            result = run(
                jsps=workspace["jsp_dir"],
                bean_registry=workspace["registry"],
                call_graph_path=workspace["cg"],
                classpath="app.jar",
            )
        assert ENTRY_SIG in result["nodes"]


class TestUnresolvedBean:
    def test_unresolved_bean_produces_only_jsp_node(self, workspace, tmp_path):
        jsp_dir = tmp_path / "j2"
        jsp_dir.mkdir()
        (jsp_dir / "page.jsp").write_text(
            '<h:commandButton action="#{unknownBean.go}" />'
        )
        el_output = {
            "metadata": {
                "tool": "el-precompute",
                "total_occurrences": 1,
                "unique_expressions": 1,
                "resolved": 0,
                "unresolved": 1,
            },
            "resolutions": {
                "#{unknownBean.go}": {
                    "kind": "unresolved",
                    "chain": [],
                    "terminal": None,
                    "reason": "unknown bean: unknownBean",
                }
            },
            "occurrences": [{"file": "page.jsp", "expression": "#{unknownBean.go}"}],
        }
        with _mock_run(el_output):
            result = run(
                jsps=jsp_dir,
                bean_registry=workspace["registry"],
                call_graph_path=workspace["cg"],
                classpath="app.jar",
                on_unresolved="skip",
            )
        assert "jsp:/page.jsp" in result["nodes"]
        assert not any(k.startswith("<") for k in result["nodes"])


class TestPatternFiltering:
    def test_pattern_filters_out_of_scope_nodes(self, workspace):
        with _mock_run():
            result = run(
                jsps=workspace["jsp_dir"],
                bean_registry=workspace["registry"],
                call_graph_path=workspace["cg"],
                classpath="app.jar",
                pattern=r"com\.example\.web",
            )
        assert ENTRY_SIG in result["nodes"]
        assert SVC_SIG not in result["nodes"]
        assert DAO_SIG not in result["nodes"]


class TestGetterResolution:
    def test_get_getter_produces_method_call_edge(self, tmp_path):
        """#{bean.status} should resolve to getStatus() via getter convention."""
        registry = {
            "beans": {
                "orderAction": {
                    "fqcn": "com.example.web.OrderAction",
                    "scope": "session",
                    "framework": "jsf",
                    "wiring": {},
                    "metadata": {"entry_points": []},
                }
            }
        }
        cg = {"<com.example.web.OrderAction: java.lang.String getStatus()>": []}
        reg_file = tmp_path / "registry.json"
        reg_file.write_text(json.dumps(registry))
        cg_file = tmp_path / "cg.json"
        cg_file.write_text(json.dumps(cg))
        el_output = {
            "metadata": {
                "tool": "el-precompute",
                "total_occurrences": 1,
                "unique_expressions": 1,
                "resolved": 1,
                "unresolved": 0,
            },
            "resolutions": {
                "#{orderAction.status}": {
                    "kind": "value",
                    "chain": [
                        {
                            "step": "property",
                            "property": "status",
                            "declaring_class": "com.example.web.OrderAction",
                            "getter": "getStatus",
                            "return_type": "java.lang.String",
                            "element_type": None,
                        }
                    ],
                    "terminal": {
                        "declaring_class": "com.example.web.OrderAction",
                        "method_name": "getStatus",
                    },
                }
            },
            "occurrences": [
                {"file": "page.jsp", "expression": "#{orderAction.status}"}
            ],
        }
        getter_sig = "<com.example.web.OrderAction: java.lang.String getStatus()>"
        with _mock_run(el_output):
            result = run(
                jsps=tmp_path,
                bean_registry=reg_file,
                call_graph_path=cg_file,
                classpath="app.jar",
            )
        assert getter_sig in result["nodes"]
        mc_edges = [
            c
            for c in result["calls"]
            if c.get("edge_info", {}).get("edge_type") == "method_call"
            and c["to"] == getter_sig
        ]
        assert mc_edges, "expected a method_call edge to getStatus()"

    def test_is_getter_produces_method_call_edge(self, tmp_path):
        """#{bean.enabled} should resolve to isEnabled() via getter convention."""
        registry = {
            "beans": {
                "orderAction": {
                    "fqcn": "com.example.web.OrderAction",
                    "scope": "session",
                    "framework": "jsf",
                    "wiring": {},
                    "metadata": {"entry_points": []},
                }
            }
        }
        cg = {"<com.example.web.OrderAction: boolean isEnabled()>": []}
        reg_file = tmp_path / "registry.json"
        reg_file.write_text(json.dumps(registry))
        cg_file = tmp_path / "cg.json"
        cg_file.write_text(json.dumps(cg))
        el_output = {
            "metadata": {
                "tool": "el-precompute",
                "total_occurrences": 1,
                "unique_expressions": 1,
                "resolved": 1,
                "unresolved": 0,
            },
            "resolutions": {
                "#{orderAction.enabled}": {
                    "kind": "value",
                    "chain": [
                        {
                            "step": "property",
                            "property": "enabled",
                            "declaring_class": "com.example.web.OrderAction",
                            "getter": "isEnabled",
                            "return_type": "boolean",
                            "element_type": None,
                        }
                    ],
                    "terminal": {
                        "declaring_class": "com.example.web.OrderAction",
                        "method_name": "isEnabled",
                    },
                }
            },
            "occurrences": [
                {"file": "page.jsp", "expression": "#{orderAction.enabled}"}
            ],
        }
        getter_sig = "<com.example.web.OrderAction: boolean isEnabled()>"
        with _mock_run(el_output):
            result = run(
                jsps=tmp_path,
                bean_registry=reg_file,
                call_graph_path=cg_file,
                classpath="app.jar",
            )
        assert getter_sig in result["nodes"]
        mc_edges = [
            c
            for c in result["calls"]
            if c.get("edge_info", {}).get("edge_type") == "method_call"
            and c["to"] == getter_sig
        ]
        assert mc_edges, "expected a method_call edge to isEnabled()"


class TestNoRegistry:
    def test_no_bean_registry_raises(self, workspace):
        # Omitting bean_registry is the point: pyright now catches it at author time, and this
        # asserts it still fails loudly for an untyped caller.
        with pytest.raises((ValueError, TypeError)):
            run(  # pyright: ignore[reportCallIssue]
                jsps=workspace["jsp_dir"],
                call_graph_path=workspace["cg"],
                classpath="app.jar",
            )


class TestSeededGraphGuard:
    """jspmap's entry points come from JSP EL expressions (bean.method), resolved to Java
    signatures via the call graph. A root-seeded callgraph.json only holds what its seed root
    reached -- for a rooted graph to answer jspmap, every EL-derived entry point would have to be
    in seededFrom, which is vanishingly unlikely. Before this guard, jspmap walked a seeded graph
    unchecked and produced a well-formed, SILENTLY TRUNCATED flat graph.
    """

    def test_run_refuses_when_el_entry_is_not_in_seeded_from(self, workspace, tmp_path):
        cg = tmp_path / "seeded-cg.json"
        cg.write_text(
            json.dumps(
                {
                    "seededFrom": ["<com.example.other.Unrelated: void go()>"],
                    "callees": CALL_GRAPH,
                    "callsites": {},
                }
            )
        )
        with _mock_run():
            with pytest.raises(ValueError, match="root-seeded"):
                run(
                    jsps=workspace["jsp_dir"],
                    bean_registry=workspace["registry"],
                    call_graph_path=cg,
                    classpath="app.jar",
                )

    def test_run_refusal_names_the_offending_entry_point(self, workspace, tmp_path):
        cg = tmp_path / "seeded-cg.json"
        cg.write_text(
            json.dumps(
                {
                    "seededFrom": ["<com.example.other.Unrelated: void go()>"],
                    "callees": CALL_GRAPH,
                    "callsites": {},
                }
            )
        )
        with _mock_run():
            with pytest.raises(ValueError, match=re.escape(ENTRY_SIG)):
                run(
                    jsps=workspace["jsp_dir"],
                    bean_registry=workspace["registry"],
                    call_graph_path=cg,
                    classpath="app.jar",
                )

    def test_run_accepts_a_seeded_graph_when_the_el_entry_is_the_seed_root(
        self, workspace, tmp_path
    ):
        cg = tmp_path / "seeded-cg.json"
        cg.write_text(
            json.dumps(
                {"seededFrom": [ENTRY_SIG], "callees": CALL_GRAPH, "callsites": {}}
            )
        )
        with _mock_run():
            result = run(
                jsps=workspace["jsp_dir"],
                bean_registry=workspace["registry"],
                call_graph_path=cg,
                classpath="app.jar",
            )
        assert ENTRY_SIG in result["nodes"]

    def test_run_accepts_a_whole_program_graph(self, workspace):
        """No seededFrom => whole-program => guards must not break today's use."""
        with _mock_run():
            result = run(
                jsps=workspace["jsp_dir"],
                bean_registry=workspace["registry"],
                call_graph_path=workspace["cg"],
                classpath="app.jar",
            )
        assert ENTRY_SIG in result["nodes"]

    def test_run_refuses_when_el_entry_is_ABSENT_from_a_rooted_graphs_keys(
        self, workspace, tmp_path
    ):
        """The deeper trap: on a genuinely rooted graph, ENTRY_SIG is not merely 'present but
        unauthorized' -- it is not a key in `callees` AT ALL, because CHA never reached it from
        the seed root. _graft_terminal's name-pattern search then finds NOTHING, so the loop
        that calls assert_can_answer never runs -- and without a separate check, jspmap would
        silently emit only the JSP/EL nodes, omitting the entire Java-side subtree, with NO
        error. This is indistinguishable from 'this bean method genuinely doesn't exist', which
        is why it must refuse instead of guessing.
        """
        cg = tmp_path / "rooted-cg.json"
        cg.write_text(
            json.dumps(
                {
                    "seededFrom": ["<com.example.other.Unrelated: void go()>"],
                    # ENTRY_SIG is NOT a key here -- simulates a graph rooted elsewhere that
                    # never reached OrderAction.submit.
                    "callees": {"<com.example.other.Unrelated: void go()>": []},
                    "callsites": {},
                }
            )
        )
        with _mock_run():
            with pytest.raises(ValueError, match="root-seeded"):
                run(
                    jsps=workspace["jsp_dir"],
                    bean_registry=workspace["registry"],
                    call_graph_path=cg,
                    classpath="app.jar",
                )

    def test_getter_only_binding_is_not_flagged_as_ambiguous(self, tmp_path):
        """A getter-only EL binding (#{bean.status} with no direct action method of that name)
        is a normal, valid state on ANY graph -- it must NOT be treated as the same ambiguity as
        a fully-unresolved direct action method."""
        registry = {
            "beans": {
                "orderAction": {
                    "fqcn": "com.example.web.OrderAction",
                    "scope": "session",
                    "framework": "jsf",
                    "wiring": {},
                    "metadata": {"entry_points": []},
                }
            }
        }
        getter_sig = "<com.example.web.OrderAction: java.lang.String getStatus()>"
        cg = {"seededFrom": [getter_sig], "callees": {getter_sig: []}, "callsites": {}}
        reg_file = tmp_path / "registry.json"
        reg_file.write_text(json.dumps(registry))
        cg_file = tmp_path / "cg.json"
        cg_file.write_text(json.dumps(cg))
        el_output = {
            "metadata": {
                "tool": "el-precompute",
                "total_occurrences": 1,
                "unique_expressions": 1,
                "resolved": 1,
                "unresolved": 0,
            },
            "resolutions": {
                "#{orderAction.status}": {
                    "kind": "value",
                    "chain": [
                        {
                            "step": "property",
                            "property": "status",
                            "declaring_class": "com.example.web.OrderAction",
                            "getter": "getStatus",
                            "return_type": "java.lang.String",
                            "element_type": None,
                        }
                    ],
                    "terminal": {
                        "declaring_class": "com.example.web.OrderAction",
                        "method_name": "getStatus",
                    },
                }
            },
            "occurrences": [
                {"file": "page.jsp", "expression": "#{orderAction.status}"}
            ],
        }
        with _mock_run(el_output):
            result = run(
                jsps=tmp_path,
                bean_registry=reg_file,
                call_graph_path=cg_file,
                classpath="app.jar",
            )
        assert getter_sig in result["nodes"]


class TestMainWiresTheSeededGraphGuard:
    """Nothing above exercises jspmap.main() itself -- these invoke main() via monkeypatched
    argv to prove the CLI actually refuses, loudly, rather than silently truncating."""

    def test_main_refuses_a_seeded_graph_missing_the_el_entry(
        self, workspace, tmp_path, monkeypatch, capsys
    ):
        from org.mojo.tools.j2ee.jspmap.jspmap import main

        cg = tmp_path / "seeded-cg.json"
        cg.write_text(
            json.dumps(
                {
                    "seededFrom": ["<com.example.other.Unrelated: void go()>"],
                    "callees": CALL_GRAPH,
                    "callsites": {},
                }
            )
        )
        monkeypatch.setattr(
            "sys.argv",
            [
                "jspmap",
                "--jsp-dir",
                str(workspace["jsp_dir"]),
                "--beans",
                str(workspace["registry"]),
                "--call-graph",
                str(cg),
                "--classpath",
                "app.jar",
            ],
        )
        with _mock_run():
            with pytest.raises(SystemExit) as exc_info:
                main()
        assert exc_info.value.code != 0
        err = capsys.readouterr().err
        assert "ERROR: " in err
        assert "root-seeded" in err


class TestRefusesABackwardSlicedGraph:
    """jspmap walks forward from each EL-derived entry point. A `seededTo` graph holds path
    edges only, to targets jspmap has no knowledge of -- it must refuse outright rather than
    silently walking a graph that cannot answer a forward query."""

    def test_run_refuses_a_backward_sliced_graph(self, workspace, tmp_path):
        cg = tmp_path / "backward-sliced-cg.json"
        cg.write_text(
            json.dumps(
                {
                    "seededTo": ["<com.example.svc.OrderService: void place()>"],
                    "callees": CALL_GRAPH,
                    "callsites": {},
                }
            )
        )
        with _mock_run():
            with pytest.raises(ValueError, match="backward-sliced"):
                run(
                    jsps=workspace["jsp_dir"],
                    bean_registry=workspace["registry"],
                    call_graph_path=cg,
                    classpath="app.jar",
                )

    def test_run_refuses_even_when_the_el_entry_is_absent_from_the_slice(
        self, workspace, tmp_path
    ):
        """The deeper trap: `_assert_resolvable_on_seeded` only ever checks `seededFrom`, so an
        EL entry point absent from a `seededTo` graph's keys would otherwise pass through
        unrefused (no `seededFrom` on this graph at all) and be silently dropped, the same class
        of bug `TestSeededGraphGuard` catches for `seededFrom`."""
        cg = tmp_path / "backward-sliced-cg.json"
        cg.write_text(
            json.dumps(
                {
                    "seededTo": ["<com.example.other.Unrelated: void go()>"],
                    # ENTRY_SIG is NOT a key here.
                    "callees": {"<com.example.other.Unrelated: void go()>": []},
                    "callsites": {},
                }
            )
        )
        with _mock_run():
            with pytest.raises(ValueError, match="backward-sliced"):
                run(
                    jsps=workspace["jsp_dir"],
                    bean_registry=workspace["registry"],
                    call_graph_path=cg,
                    classpath="app.jar",
                )
