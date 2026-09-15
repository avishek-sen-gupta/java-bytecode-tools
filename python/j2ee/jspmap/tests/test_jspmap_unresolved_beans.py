"""Tests for jspmap's inventory of EL rooted at a bean the registry does not have.

A different bucket from metadata.unresolved_actions: that one is a bean the registry HAS
whose member the call graph cannot account for. This one is a bean the registry never heard
of, which until now produced no diagnostic at all.
"""

import json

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


class TestUnresolvedBeans:
    def test_unknown_bean_is_listed(self, tmp_path):
        jsps = tmp_path / "web"
        _view(jsps, "a.xhtml", '<h:inputText value="#{varRow.field}"/>')
        out = tmp_path / "unresolved.json"
        run(
            jsps=jsps,
            call_graph_path=_call_graph(tmp_path),
            bean_registry=_registry(tmp_path, {}),
            on_unresolved="skip",
            unresolved_output=out,
        )
        data = json.loads(out.read_text())
        assert data["unresolved"] == [
            {"jsp": "a.xhtml", "el": "#{varRow.field}", "bean_name": "varRow"}
        ]

    def test_metadata_counts(self, tmp_path):
        jsps = tmp_path / "web"
        _view(
            jsps,
            "a.xhtml",
            '<h:inputText value="#{one.f}"/><h:inputText value="#{two.f}"/>',
        )
        out = tmp_path / "unresolved.json"
        run(
            jsps=jsps,
            call_graph_path=_call_graph(tmp_path),
            bean_registry=_registry(tmp_path, {}),
            on_unresolved="skip",
            unresolved_output=out,
        )
        data = json.loads(out.read_text())
        assert data["metadata"]["total_el_actions"] == 2
        assert data["metadata"]["unresolved_count"] == 2

    def test_known_bean_is_not_listed(self, tmp_path):
        jsps = tmp_path / "web"
        _view(jsps, "a.xhtml", '<h:inputText value="#{known.field}"/>')
        out = tmp_path / "unresolved.json"
        run(
            jsps=jsps,
            call_graph_path=_call_graph(tmp_path),
            bean_registry=_registry(
                tmp_path, {"known": {"fqcn": "com.Known", "scope": "request"}}
            ),
            on_unresolved="skip",
            unresolved_output=out,
        )
        assert json.loads(out.read_text())["unresolved"] == []

    def test_no_output_path_writes_nothing(self, tmp_path):
        jsps = tmp_path / "web"
        _view(jsps, "a.xhtml", '<h:inputText value="#{varRow.field}"/>')
        result = run(
            jsps=jsps,
            call_graph_path=_call_graph(tmp_path),
            bean_registry=_registry(tmp_path, {}),
            on_unresolved="skip",
        )
        assert not list(tmp_path.glob("unresolved*.json"))
        assert result["nodes"]

    def test_graph_is_unchanged_by_the_new_argument(self, tmp_path):
        jsps = tmp_path / "web"
        _view(jsps, "a.xhtml", '<h:inputText value="#{varRow.field}"/>')
        call_graph = _call_graph(tmp_path)
        registry = _registry(tmp_path, {})
        without = run(
            jsps=jsps,
            call_graph_path=call_graph,
            bean_registry=registry,
            on_unresolved="skip",
        )
        with_output = run(
            jsps=jsps,
            call_graph_path=call_graph,
            bean_registry=registry,
            on_unresolved="skip",
            unresolved_output=tmp_path / "u.json",
        )
        assert without == with_output
