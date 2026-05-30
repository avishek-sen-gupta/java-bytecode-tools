"""TDD tests for parse-faces-config — UnifiedBeans schema from faces-config.xml.

Uses permanent fixture files in fixtures/. Tests drive implementation of:
- parse_faces_config() returning UnifiedBeans schema
- Namespace-transparent parsing (DTD vs JSF 1.2 namespace)
- Method-level entry points via ctags enrichment
"""

import json
from pathlib import Path

from org.mojo.tools.j2ee.faces_config_parser import parse_faces_config

FIXTURES = Path(__file__).parent / "fixtures"


class TestParseFacesConfigUnified:
    """Tests for the UnifiedBeans output schema."""

    FIXTURE = FIXTURES / "faces-config-basic.xml"

    def test_returns_unified_beans_schema(self):
        result = parse_faces_config(self.FIXTURE)
        assert "beans" in result
        assert "entry_points" not in result
        assert "navigation" not in result

    def test_bean_fqcn_correct(self):
        result = parse_faces_config(self.FIXTURE)
        assert (
            result["beans"]["RememberMeLogin"]["fqcn"]
            == "com.example.web.login.RememberMeLogin"
        )

    def test_bean_framework_is_jsf(self):
        result = parse_faces_config(self.FIXTURE)
        assert result["beans"]["RememberMeLogin"]["framework"] == "jsf"

    def test_bean_scope_correct(self):
        result = parse_faces_config(self.FIXTURE)
        assert result["beans"]["RememberMeLogin"]["scope"] == "session"
        assert result["beans"]["orderAction"]["scope"] == "request"

    def test_bean_wiring_is_empty(self):
        result = parse_faces_config(self.FIXTURE)
        assert result["beans"]["RememberMeLogin"]["wiring"] == {}

    def test_entry_points_in_metadata(self):
        result = parse_faces_config(self.FIXTURE)
        assert "entry_points" in result["beans"]["RememberMeLogin"]["metadata"]
        assert isinstance(
            result["beans"]["RememberMeLogin"]["metadata"]["entry_points"], list
        )

    def test_entry_point_has_method_and_trigger(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "checkLogin"),
        )
        result = parse_faces_config(self.FIXTURE, ctags)
        eps = result["beans"]["RememberMeLogin"]["metadata"]["entry_points"]
        assert len(eps) == 1
        assert eps[0]["method"] == "checkLogin"
        assert eps[0]["trigger"] == "#{RememberMeLogin.checkLogin}"

    def test_entry_point_does_not_contain_fqcn_or_framework(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "checkLogin"),
        )
        result = parse_faces_config(self.FIXTURE, ctags)
        eps = result["beans"]["RememberMeLogin"]["metadata"]["entry_points"]
        assert "fqcn" not in eps[0]
        assert "framework" not in eps[0]

    def test_both_beans_present(self):
        result = parse_faces_config(self.FIXTURE)
        assert "RememberMeLogin" in result["beans"]
        assert "orderAction" in result["beans"]

    def test_does_not_mutate_input(self):
        path = self.FIXTURE
        content_before = path.read_text()
        parse_faces_config(path)
        parse_faces_config(path)
        assert path.read_text() == content_before

    def test_namespaced_xml_produces_same_beans(self):
        basic = parse_faces_config(self.FIXTURE)
        ns = parse_faces_config(FIXTURES / "faces-config-namespaced.xml")
        assert set(basic["beans"].keys()) == set(ns["beans"].keys())
        assert (
            basic["beans"]["RememberMeLogin"]["fqcn"]
            == ns["beans"]["RememberMeLogin"]["fqcn"]
        )

    def test_output_is_json_serialisable(self):
        result = parse_faces_config(self.FIXTURE)
        serialised = json.dumps(result)
        assert "beans" in serialised

    def test_no_ctags_gives_empty_entry_points_per_bean(self):
        result = parse_faces_config(self.FIXTURE)
        assert result["beans"]["RememberMeLogin"]["metadata"]["entry_points"] == []
        assert result["beans"]["orderAction"]["metadata"]["entry_points"] == []


def _ctag(
    fqcn: str, method: str, return_type: str = "String", access: str = "public"
) -> dict:
    class_name = fqcn.split(".")[-1]
    path = fqcn.replace(".", "/") + ".java"
    return {
        "_type": "tag",
        "name": f"{class_name}.{method}",
        "path": path,
        "pattern": f"/^\tpublic {return_type} {method}() {{$/",
        "kind": "method",
        "access": access,
        "scope": class_name,
        "scopeKind": "class",
        "roles": "def",
        "extras": "qualified",
    }


def _ctags_file(tmp_path, *tags) -> Path:
    path = tmp_path / "ctags.json"
    path.write_text(json.dumps(list(tags)))
    return path


class TestMethodLevelEntryPoints:
    def test_two_string_methods_produce_two_entry_points(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "checkLogin"),
            _ctag("com.example.web.login.RememberMeLogin", "logout"),
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        login_eps = out["beans"]["RememberMeLogin"]["metadata"]["entry_points"]
        assert len(login_eps) == 2

    def test_entry_point_method_field_populated(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "CheckLogin"),
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        login_eps = out["beans"]["RememberMeLogin"]["metadata"]["entry_points"]
        assert login_eps[0]["method"] == "CheckLogin"

    def test_trigger_uses_el_expression_format(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "CheckLogin"),
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        login_ep = next(
            ep
            for ep in out["beans"]["RememberMeLogin"]["metadata"]["entry_points"]
            if ep.get("method") == "CheckLogin"
        )
        assert login_ep["trigger"] == "#{RememberMeLogin.CheckLogin}"

    def test_non_string_methods_not_included(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "init", return_type="void"),
            _ctag("com.example.web.login.RememberMeLogin", "checkLogin"),
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        login_eps = out["beans"]["RememberMeLogin"]["metadata"]["entry_points"]
        methods = {ep.get("method") for ep in login_eps}
        assert "init" not in methods
        assert "checkLogin" in methods

    def test_no_ctags_gives_empty_entry_points(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        assert out["beans"]["RememberMeLogin"]["metadata"]["entry_points"] == []

    def test_missing_class_in_ctags_falls_back_to_empty_entry_points(self, tmp_path):
        # ctags has no entries for RememberMeLogin
        ctags = _ctags_file(tmp_path)
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        assert out["beans"]["RememberMeLogin"]["metadata"]["entry_points"] == []

    def test_multiple_beans_all_enumerated(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "CheckLogin"),
            _ctag("com.example.web.order.OrderAction", "placeOrder"),
            _ctag("com.example.web.order.OrderAction", "cancelOrder"),
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        login_methods = {
            ep["method"]
            for ep in out["beans"]["RememberMeLogin"]["metadata"]["entry_points"]
        }
        order_methods = {
            ep["method"]
            for ep in out["beans"]["orderAction"]["metadata"]["entry_points"]
        }
        assert "CheckLogin" in login_methods
        assert "placeOrder" in order_methods
        assert "cancelOrder" in order_methods

    def test_string_in_param_not_confused_with_string_return(self, tmp_path):
        # pattern: public void foo(String bar) — should NOT be included
        tag = _ctag(
            "com.example.web.login.RememberMeLogin", "setName", return_type="void"
        )
        tag["pattern"] = "/^\tpublic void setName(String name) {$/"
        ctags = _ctags_file(tmp_path, tag)
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        login_eps = out["beans"]["RememberMeLogin"]["metadata"]["entry_points"]
        methods = {ep.get("method") for ep in login_eps}
        assert "setName" not in methods
