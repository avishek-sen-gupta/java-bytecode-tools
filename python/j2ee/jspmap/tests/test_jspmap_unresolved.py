"""`on_unresolved` — what jspmap does with an EL expression ElPrecompute could not resolve.

Erroring is right for one application, where the usual cause is that the wrong graph was passed,
and wrong for a sweep over many: stopping on the first miss means never seeing the other views,
and a per-view inventory of what failed is the useful output.
"""

import json
from unittest.mock import patch

import pytest

from org.mojo.tools.j2ee.jspmap.jspmap import run

BEAN = "com.example.web.OrderAction"
SUBMIT = f"<{BEAN}: void submit()>"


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

# seededFrom is what makes the absence ambiguous, and so worth refusing over: on a root-seeded
# graph "genuinely absent" and "never reached by the seed" produce the identical empty result.
SEEDED_CG = {
    "callees": {SUBMIT: []},
    "methodLines": {SUBMIT: {}},
    "seededFrom": [SUBMIT],
}

# ElPrecompute output where #{orderAction.cancel} resolves as action but cancel
# is not in the call graph (SEEDED_CG only has submit).
CANCEL_EL_OUTPUT = {
    "metadata": {
        "tool": "el-precompute",
        "total_occurrences": 1,
        "unique_expressions": 1,
        "resolved": 1,
        "unresolved": 0,
    },
    "resolutions": {
        "#{orderAction.cancel}": {
            "kind": "action",
            "chain": [
                {
                    "step": "property",
                    "property": "cancel",
                    "declaring_class": BEAN,
                    "getter": "cancel",
                    "return_type": "void",
                    "element_type": None,
                }
            ],
            "terminal": {"declaring_class": BEAN, "method_name": "cancel"},
        }
    },
    "occurrences": [{"file": "order.jsp", "expression": "#{orderAction.cancel}"}],
}

SUBMIT_EL_OUTPUT = {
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
                    "declaring_class": BEAN,
                    "getter": "submit",
                    "return_type": "void",
                    "element_type": None,
                }
            ],
            "terminal": {"declaring_class": BEAN, "method_name": "submit"},
        }
    },
    "occurrences": [{"file": "good.jsp", "expression": "#{orderAction.submit}"}],
}

CANCEL_AND_SUBMIT_EL_OUTPUT = {
    "metadata": {
        "tool": "el-precompute",
        "total_occurrences": 2,
        "unique_expressions": 2,
        "resolved": 2,
        "unresolved": 0,
    },
    "resolutions": {
        **CANCEL_EL_OUTPUT["resolutions"],
        **SUBMIT_EL_OUTPUT["resolutions"],
    },
    "occurrences": [
        {"file": "bad.jsp", "expression": "#{orderAction.cancel}"},
        {"file": "good.jsp", "expression": "#{orderAction.submit}"},
    ],
}


def _mock_run(el_output):
    def _fake(classpath, jsps_root, beans_path, extensions):
        return el_output

    return patch(
        "org.mojo.tools.j2ee.jspmap.jspmap._run_elprecompute", side_effect=_fake
    )


def workspace(tmp_path, jsps: dict[str, str], cg: dict) -> dict:
    jsp_dir = tmp_path / "jsps"
    jsp_dir.mkdir()
    for name, body in jsps.items():
        (jsp_dir / name).write_text(body)
    registry = tmp_path / "beans.json"
    registry.write_text(json.dumps(BEAN_REGISTRY))
    cg_path = tmp_path / "callgraph.json"
    cg_path.write_text(json.dumps(cg))
    return {"jsps": jsp_dir, "registry": registry, "cg": cg_path}


def invoke(ws: dict, el_output=CANCEL_EL_OUTPUT, **kwargs) -> dict:
    with _mock_run(el_output):
        return run(
            jsps=ws["jsps"],
            bean_registry=ws["registry"],
            call_graph_path=ws["cg"],
            classpath="app.jar",
            **kwargs,
        )


def edges_to(result: dict, sig: str) -> list[dict]:
    return [c for c in result["calls"] if c["to"] == sig]


class TestOnUnresolved:
    """A binding the graph cannot account for — ElPrecompute resolves to action but
    the call graph (seeded) does not contain the method."""

    MISSING_JSP = '<h:commandButton action="#{orderAction.cancel}" />'

    def test_error_is_the_default(self, tmp_path):
        ws = workspace(tmp_path, {"order.jsp": self.MISSING_JSP}, SEEDED_CG)
        with pytest.raises(ValueError, match="could not resolve"):
            invoke(ws)

    def test_an_invalid_mode_is_refused_before_any_work(self, tmp_path):
        ws = workspace(tmp_path, {"order.jsp": self.MISSING_JSP}, SEEDED_CG)
        with pytest.raises(ValueError, match="on_unresolved must be"):
            invoke(ws, on_unresolved="warn")

    def test_skip_completes(self, tmp_path):
        ws = workspace(tmp_path, {"order.jsp": self.MISSING_JSP}, SEEDED_CG)
        assert invoke(ws, on_unresolved="skip")["nodes"]

    def test_skip_inventories_the_binding_that_failed(self, tmp_path):
        ws = workspace(tmp_path, {"order.jsp": self.MISSING_JSP}, SEEDED_CG)
        unresolved = invoke(ws, on_unresolved="skip")["metadata"][
            "unresolved_expressions"
        ]

        assert len(unresolved) == 1
        entry = unresolved[0]
        assert entry["file"] == "order.jsp"
        assert "#{orderAction.cancel}" in entry["expression"]
        assert (
            "could not resolve" in entry["reason"]
        ), "the reason must be machine-readable, not a log line"

    def test_skip_keeps_the_bindings_that_did_resolve(self, tmp_path):
        ws = workspace(
            tmp_path,
            {
                "bad.jsp": self.MISSING_JSP,
                "good.jsp": '<h:commandButton action="#{orderAction.submit}" />',
            },
            SEEDED_CG,
        )
        result = invoke(ws, el_output=CANCEL_AND_SUBMIT_EL_OUTPUT, on_unresolved="skip")

        assert edges_to(result, SUBMIT), "one bad view must not cost the whole sweep"
        assert [u["file"] for u in result["metadata"]["unresolved_expressions"]] == [
            "bad.jsp"
        ]

    def test_skip_keeps_the_el_node_of_the_failed_binding(self, tmp_path):
        # An EL node with no outgoing method edge is the truthful record: the view binds something
        # the graph cannot account for. Dropping the node would hide the binding entirely.
        ws = workspace(tmp_path, {"order.jsp": self.MISSING_JSP}, SEEDED_CG)
        result = invoke(ws, on_unresolved="skip")

        el_keys = [k for k in result["nodes"] if k.startswith("el:/")]
        assert el_keys
        assert not [c for c in result["calls"] if c["from"] in el_keys]

    def test_skip_says_nothing_when_everything_resolved(self, tmp_path):
        ws = workspace(
            tmp_path,
            {"good.jsp": '<h:commandButton action="#{orderAction.submit}" />'},
            SEEDED_CG,
        )
        assert (
            "unresolved_expressions"
            not in invoke(ws, el_output=SUBMIT_EL_OUTPUT, on_unresolved="skip")[
                "metadata"
            ]
        )

    def test_a_whole_program_graph_skips_unresolved_without_error(self, tmp_path):
        # Without seededFrom the absence is unambiguous — a typo, or the member does not exist.
        # "skip" must complete and optionally record the unresolved expression.
        ws = workspace(
            tmp_path, {"order.jsp": self.MISSING_JSP}, {"callees": {SUBMIT: []}}
        )
        # cancel is not in the graph at all (no seededFrom); _assert_resolvable_on_seeded
        # does nothing, so skip just records the expression silently.
        result = invoke(ws, on_unresolved="skip")
        # The key may or may not be present: the expression was not found, not an error.
        # What matters is that run() did not raise.
        assert result["nodes"]
