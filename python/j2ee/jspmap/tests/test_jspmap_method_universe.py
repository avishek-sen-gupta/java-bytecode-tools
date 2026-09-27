"""jspmap resolves an EL binding against the graph's whole METHOD UNIVERSE, not its caller keys.

A property getter that returns a field calls nothing, so it is not a key in `callees` — and
scanning those keys was how bindings used to be resolved. The miss was silent and looked exactly
like "the bean has no such member", which is the one thing it was not.
"""

import json
from unittest.mock import patch

import pytest

from org.mojo.tools.j2ee.jspmap.jspmap import run

BEAN = "com.example.web.OrderAction"
SUBMIT = f"<{BEAN}: void submit()>"
GET_TOTAL = f"<{BEAN}: int getTotal()>"

BEAN_REGISTRY = {
    "beans": {
        "orderAction": {
            "fqcn": BEAN,
            "scope": "session",
            "framework": "jsf",
            "wiring": {},
            "metadata": {"entry_points": []},
        }
    },
}

# ElPrecompute resolves #{orderAction.total} as value kind with getter getTotal
EL_OUTPUT = {
    "metadata": {
        "tool": "el-precompute",
        "total_occurrences": 1,
        "unique_expressions": 1,
        "resolved": 1,
        "unresolved": 0,
    },
    "resolutions": {
        "#{orderAction.total}": {
            "kind": "value",
            "chain": [
                {
                    "step": "property",
                    "property": "total",
                    "declaring_class": BEAN,
                    "getter": "getTotal",
                    "return_type": "int",
                    "element_type": None,
                }
            ],
            "terminal": {"declaring_class": BEAN, "method_name": "getTotal"},
        }
    },
    "occurrences": [{"file": "order.jsp", "expression": "#{orderAction.total}"}],
}


def _mock_run(el_output=EL_OUTPUT):
    def _fake(classpath, jsps_root, beans_path, extensions):
        return el_output

    return patch(
        "org.mojo.tools.j2ee.jspmap.jspmap._run_elprecompute", side_effect=_fake
    )


@pytest.fixture()
def result(tmp_path):
    # getTotal is in methodLines only: it is nobody's caller and nobody's callee.
    jsp_dir = tmp_path / "jsps"
    jsp_dir.mkdir()
    (jsp_dir / "order.jsp").write_text('<h:outputText value="#{orderAction.total}" />')
    registry = tmp_path / "beans.json"
    registry.write_text(json.dumps(BEAN_REGISTRY))
    cg = tmp_path / "callgraph.json"
    cg.write_text(
        json.dumps(
            {
                "callees": {SUBMIT: []},
                "methodLines": {GET_TOTAL: {"start": 20, "end": 22}},
            }
        )
    )
    with _mock_run():
        return run(
            jsps=jsp_dir,
            bean_registry=registry,
            call_graph_path=cg,
            classpath="app.jar",
        )


def edges_to(result: dict, sig: str) -> list[dict]:
    return [c for c in result["calls"] if c["to"] == sig]


class TestLeafGetterResolution:
    def test_the_getter_edge_is_recorded(self, result):
        assert edges_to(
            result, GET_TOTAL
        ), "a leaf getter is absent from callees keys; resolving against them alone finds nothing"

    def test_it_is_a_method_call_edge(self, result):
        assert edges_to(result, GET_TOTAL)[0]["edge_info"]["edge_type"] == "method_call"

    def test_the_getter_is_not_traversed(self, result):
        # A property binding is an edge, not an entry point: nothing is walked out of it.
        assert not [c for c in result["calls"] if c["from"] == GET_TOTAL]
