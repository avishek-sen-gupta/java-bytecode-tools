"""Tests for jspmap's inventory of EL rooted at a bean the registry does not have.

In the ElPrecompute-driven design, unknown beans are reported as kind="unresolved" in the
resolutions, and unresolved_output writes the full list of unresolved expressions.
"""

import json
from unittest.mock import patch

from org.mojo.tools.j2ee.jspmap.jspmap import run


def _registry(tmp_path, beans):
    path = tmp_path / "beans.json"
    path.write_text(json.dumps({"beans": beans}))
    return path


def _call_graph(tmp_path, callees=None):
    path = tmp_path / "cg.json"
    path.write_text(json.dumps({"callees": callees or {}}))
    return path


def _view(jsp_dir, name, body):
    jsp_dir.mkdir(parents=True, exist_ok=True)
    (jsp_dir / name).write_text(body)


def _mock_run(el_output):
    def _fake(classpath, jsps_root, beans_path, extensions):
        return el_output

    return patch(
        "org.mojo.tools.j2ee.jspmap.jspmap._run_elprecompute", side_effect=_fake
    )


def _unresolved_el(file, expr, reason="unknown bean"):
    return {
        "kind": "unresolved",
        "chain": [],
        "terminal": None,
        "reason": reason,
    }, {"file": file, "expression": expr}


class TestUnresolvedBeans:
    def test_unknown_bean_is_listed(self, tmp_path):
        jsps = tmp_path / "web"
        _view(jsps, "a.xhtml", '<h:inputText value="#{varRow.field}"/>')
        out = tmp_path / "unresolved.json"
        resolution, occurrence = _unresolved_el(
            "a.xhtml", "#{varRow.field}", reason="unknown bean: varRow"
        )
        el_output = {
            "metadata": {
                "tool": "el-precompute",
                "total_occurrences": 1,
                "unique_expressions": 1,
                "resolved": 0,
                "unresolved": 1,
            },
            "resolutions": {"#{varRow.field}": resolution},
            "occurrences": [occurrence],
        }
        with _mock_run(el_output):
            run(
                jsps=jsps,
                call_graph_path=_call_graph(tmp_path),
                bean_registry=_registry(tmp_path, {}),
                classpath="app.jar",
                on_unresolved="skip",
                unresolved_output=out,
            )
        data = json.loads(out.read_text())
        assert any(u["expression"] == "#{varRow.field}" for u in data["unresolved"])

    def test_metadata_counts(self, tmp_path):
        jsps = tmp_path / "web"
        _view(
            jsps,
            "a.xhtml",
            '<h:inputText value="#{one.f}"/><h:inputText value="#{two.f}"/>',
        )
        out = tmp_path / "unresolved.json"
        res1, occ1 = _unresolved_el("a.xhtml", "#{one.f}", "unknown bean: one")
        res2, occ2 = _unresolved_el("a.xhtml", "#{two.f}", "unknown bean: two")
        el_output = {
            "metadata": {
                "tool": "el-precompute",
                "total_occurrences": 2,
                "unique_expressions": 2,
                "resolved": 0,
                "unresolved": 2,
            },
            "resolutions": {"#{one.f}": res1, "#{two.f}": res2},
            "occurrences": [occ1, occ2],
        }
        with _mock_run(el_output):
            run(
                jsps=jsps,
                call_graph_path=_call_graph(tmp_path),
                bean_registry=_registry(tmp_path, {}),
                classpath="app.jar",
                on_unresolved="skip",
                unresolved_output=out,
            )
        data = json.loads(out.read_text())
        assert data["metadata"]["total_occurrences"] == 2
        assert data["metadata"]["unresolved_count"] == 2

    def test_known_bean_is_not_listed(self, tmp_path):
        jsps = tmp_path / "web"
        _view(jsps, "a.xhtml", '<h:inputText value="#{known.field}"/>')
        out = tmp_path / "unresolved.json"
        # known bean resolves successfully
        el_output = {
            "metadata": {
                "tool": "el-precompute",
                "total_occurrences": 1,
                "unique_expressions": 1,
                "resolved": 1,
                "unresolved": 0,
            },
            "resolutions": {
                "#{known.field}": {
                    "kind": "value",
                    "chain": [
                        {
                            "step": "property",
                            "property": "field",
                            "declaring_class": "com.Known",
                            "getter": "getField",
                            "return_type": "java.lang.String",
                            "element_type": None,
                        }
                    ],
                    "terminal": {
                        "declaring_class": "com.Known",
                        "method_name": "getField",
                    },
                }
            },
            "occurrences": [{"file": "a.xhtml", "expression": "#{known.field}"}],
        }
        cg_path = _call_graph(
            tmp_path, {"<com.Known: java.lang.String getField()>": []}
        )
        reg = _registry(tmp_path, {"known": {"fqcn": "com.Known", "scope": "request"}})
        with _mock_run(el_output):
            run(
                jsps=jsps,
                call_graph_path=cg_path,
                bean_registry=reg,
                classpath="app.jar",
                on_unresolved="skip",
                unresolved_output=out,
            )
        assert json.loads(out.read_text())["unresolved"] == []

    def test_no_output_path_writes_nothing(self, tmp_path):
        jsps = tmp_path / "web"
        _view(jsps, "a.xhtml", '<h:inputText value="#{varRow.field}"/>')
        res, occ = _unresolved_el("a.xhtml", "#{varRow.field}")
        el_output = {
            "metadata": {
                "tool": "el-precompute",
                "total_occurrences": 1,
                "unique_expressions": 1,
                "resolved": 0,
                "unresolved": 1,
            },
            "resolutions": {"#{varRow.field}": res},
            "occurrences": [occ],
        }
        with _mock_run(el_output):
            result = run(
                jsps=jsps,
                call_graph_path=_call_graph(tmp_path),
                bean_registry=_registry(tmp_path, {}),
                classpath="app.jar",
                on_unresolved="skip",
            )
        assert not list(tmp_path.glob("unresolved*.json"))
        assert result["nodes"]

    def test_graph_is_unchanged_by_the_new_argument(self, tmp_path):
        jsps = tmp_path / "web"
        _view(jsps, "a.xhtml", '<h:inputText value="#{varRow.field}"/>')
        call_graph = _call_graph(tmp_path)
        registry = _registry(tmp_path, {})
        res, occ = _unresolved_el("a.xhtml", "#{varRow.field}")
        el_output = {
            "metadata": {
                "tool": "el-precompute",
                "total_occurrences": 1,
                "unique_expressions": 1,
                "resolved": 0,
                "unresolved": 1,
            },
            "resolutions": {"#{varRow.field}": res},
            "occurrences": [occ],
        }
        with _mock_run(el_output):
            without = run(
                jsps=jsps,
                call_graph_path=call_graph,
                bean_registry=registry,
                classpath="app.jar",
                on_unresolved="skip",
            )
        with _mock_run(el_output):
            with_output = run(
                jsps=jsps,
                call_graph_path=call_graph,
                bean_registry=registry,
                classpath="app.jar",
                on_unresolved="skip",
                unresolved_output=tmp_path / "u.json",
            )
        assert without == with_output
