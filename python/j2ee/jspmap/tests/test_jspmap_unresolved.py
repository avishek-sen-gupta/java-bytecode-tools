"""`on_unresolved` — what jspmap does with an EL binding the call graph cannot account for.

Erroring is right for one application, where the usual cause is that the wrong graph was passed,
and wrong for a sweep over many: stopping on the first miss means never seeing the other views,
and a per-view inventory of what failed is the useful output.
"""

import json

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


def invoke(ws: dict, **kwargs) -> dict:
    return run(
        jsps=ws["jsps"],
        bean_registry=ws["registry"],
        call_graph_path=ws["cg"],
        **kwargs,
    )


def edges_to(result: dict, sig: str) -> list[dict]:
    return [c for c in result["calls"] if c["to"] == sig]


class TestOnUnresolved:
    """A binding the graph genuinely cannot account for."""

    MISSING_JSP = '<h:commandButton action="#{orderAction.cancel}" />'
    # seededFrom is what makes the absence ambiguous, and so worth refusing over: on a root-seeded
    # graph "genuinely absent" and "never reached by the seed" produce the identical empty result.
    SEEDED_CG = {
        "callees": {SUBMIT: []},
        "methodLines": {SUBMIT: {}},
        "seededFrom": [SUBMIT],
    }

    def test_error_is_the_default(self, tmp_path):
        ws = workspace(tmp_path, {"order.jsp": self.MISSING_JSP}, self.SEEDED_CG)
        with pytest.raises(ValueError, match="could not resolve"):
            invoke(ws)

    def test_an_invalid_mode_is_refused_before_any_work(self, tmp_path):
        ws = workspace(tmp_path, {"order.jsp": self.MISSING_JSP}, self.SEEDED_CG)
        with pytest.raises(ValueError, match="on_unresolved must be"):
            invoke(ws, on_unresolved="warn")

    def test_skip_completes(self, tmp_path):
        ws = workspace(tmp_path, {"order.jsp": self.MISSING_JSP}, self.SEEDED_CG)
        assert invoke(ws, on_unresolved="skip")["nodes"]

    def test_skip_inventories_the_binding_that_failed(self, tmp_path):
        ws = workspace(tmp_path, {"order.jsp": self.MISSING_JSP}, self.SEEDED_CG)
        unresolved = invoke(ws, on_unresolved="skip")["metadata"]["unresolved_actions"]

        assert len(unresolved) == 1
        entry = unresolved[0]
        assert entry["jsp"] == "order.jsp"
        assert entry["bean"] == "orderAction"
        assert entry["member"] == "cancel"
        assert "#{orderAction.cancel}" in entry["el"]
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
            self.SEEDED_CG,
        )
        result = invoke(ws, on_unresolved="skip")

        assert edges_to(result, SUBMIT), "one bad view must not cost the whole sweep"
        assert [u["jsp"] for u in result["metadata"]["unresolved_actions"]] == [
            "bad.jsp"
        ]

    def test_skip_keeps_the_el_node_of_the_failed_binding(self, tmp_path):
        # An EL node with no outgoing method edge is the truthful record: the view binds something
        # the graph cannot account for. Dropping the node would hide the binding entirely.
        ws = workspace(tmp_path, {"order.jsp": self.MISSING_JSP}, self.SEEDED_CG)
        result = invoke(ws, on_unresolved="skip")

        el_keys = [k for k in result["nodes"] if k.startswith("el:/")]
        assert el_keys
        assert not [c for c in result["calls"] if c["from"] in el_keys]

    def test_skip_says_nothing_when_everything_resolved(self, tmp_path):
        ws = workspace(
            tmp_path,
            {"good.jsp": '<h:commandButton action="#{orderAction.submit}" />'},
            self.SEEDED_CG,
        )
        assert "unresolved_actions" not in invoke(ws, on_unresolved="skip")["metadata"]

    def test_a_whole_program_graph_never_reports_unresolved(self, tmp_path):
        # Without seededFrom the absence is unambiguous — a typo, or the member does not exist —
        # and jspmap has always simply omitted the edge. "skip" must not change that behaviour.
        ws = workspace(
            tmp_path, {"order.jsp": self.MISSING_JSP}, {"callees": {SUBMIT: []}}
        )
        result = invoke(ws, on_unresolved="skip")

        assert "unresolved_actions" not in result["metadata"]
