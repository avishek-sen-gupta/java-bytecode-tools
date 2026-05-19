"""TDD tests for U1 parse-faces-config — uniform entry_points schema from faces-config.xml.

Uses permanent fixture files in fixtures/. Tests drive implementation of:
- parse_faces_config() returning entry_points + navigation in framework-agnostic schema
- Navigation rule extraction from <navigation-rule>/<navigation-case> elements
- Namespace-transparent parsing (DTD vs JSF 1.2 namespace)
"""

import json
from pathlib import Path

from j2ee.faces_config_parser import parse_faces_config

FIXTURES = Path(__file__).parent / "fixtures"


class TestEntryPoints:
    def test_output_has_entry_points_key(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        assert "entry_points" in out

    def test_entry_points_contains_both_beans(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        fqcns = {ep["fqcn"] for ep in out["entry_points"]}
        assert "com.example.web.login.RememberMeLogin" in fqcns
        assert "com.example.web.order.OrderAction" in fqcns

    def test_entry_point_framework_is_jsf(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        assert all(ep["framework"] == "jsf" for ep in out["entry_points"])

    def test_entry_point_has_fqcn(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        login_eps = [
            ep for ep in out["entry_points"] if "RememberMeLogin" in ep["fqcn"]
        ]
        assert len(login_eps) >= 1
        assert login_eps[0]["fqcn"] == "com.example.web.login.RememberMeLogin"

    def test_entry_point_has_bean_name(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        names = {ep["bean_name"] for ep in out["entry_points"]}
        assert "RememberMeLogin" in names
        assert "orderAction" in names

    def test_namespaced_xml_produces_same_entry_points(self):
        basic = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        ns = parse_faces_config(FIXTURES / "faces-config-namespaced.xml")
        assert {ep["fqcn"] for ep in basic["entry_points"]} == {
            ep["fqcn"] for ep in ns["entry_points"]
        }

    def test_does_not_mutate_input_fixture(self):
        path = FIXTURES / "faces-config-basic.xml"
        content_before = path.read_text()
        parse_faces_config(path)
        assert path.read_text() == content_before


class TestNavigation:
    def test_output_has_navigation_key(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        assert "navigation" in out

    def test_navigation_rule_produces_two_cases(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        assert len(out["navigation"]) == 2

    def test_navigation_from_view_correct(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        from_views = {n["from_view"] for n in out["navigation"]}
        assert "/pages/home/login.jsp" in from_views

    def test_navigation_outcome_correct(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        outcomes = {n["outcome"] for n in out["navigation"]}
        assert "success" in outcomes
        assert "failure" in outcomes

    def test_navigation_to_view_correct(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        success = next(n for n in out["navigation"] if n["outcome"] == "success")
        assert success["to_view"] == "/pages/home/index.jsp"

    def test_namespaced_xml_produces_same_navigation(self):
        basic = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        ns = parse_faces_config(FIXTURES / "faces-config-namespaced.xml")
        basic_outcomes = {n["outcome"] for n in basic["navigation"]}
        ns_outcomes = {n["outcome"] for n in ns["navigation"]}
        assert "success" in basic_outcomes
        assert "success" in ns_outcomes


class TestOutputSchema:
    def test_output_is_json_serialisable(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        serialised = json.dumps(out)
        assert "entry_points" in serialised
        assert "navigation" in serialised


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
        login_eps = [
            ep for ep in out["entry_points"] if "RememberMeLogin" in ep["fqcn"]
        ]
        assert len(login_eps) == 2

    def test_entry_point_method_field_populated(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "CheckLogin"),
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        login_eps = [
            ep for ep in out["entry_points"] if "RememberMeLogin" in ep["fqcn"]
        ]
        assert login_eps[0]["method"] == "CheckLogin"

    def test_trigger_uses_el_expression_format(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "CheckLogin"),
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        login_ep = next(
            ep for ep in out["entry_points"] if ep.get("method") == "CheckLogin"
        )
        assert login_ep["trigger"] == "#{RememberMeLogin.CheckLogin}"

    def test_non_string_methods_not_included(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "init", return_type="void"),
            _ctag("com.example.web.login.RememberMeLogin", "checkLogin"),
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        login_eps = [
            ep for ep in out["entry_points"] if "RememberMeLogin" in ep["fqcn"]
        ]
        methods = {ep.get("method") for ep in login_eps}
        assert "init" not in methods
        assert "checkLogin" in methods

    def test_no_ctags_gives_one_entry_per_bean(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        fqcns = [ep["fqcn"] for ep in out["entry_points"]]
        assert fqcns.count("com.example.web.login.RememberMeLogin") == 1

    def test_missing_class_in_ctags_falls_back_to_bean_level(self, tmp_path):
        # ctags has no entries for RememberMeLogin
        ctags = _ctags_file(tmp_path)
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        fqcns = [ep["fqcn"] for ep in out["entry_points"]]
        assert fqcns.count("com.example.web.login.RememberMeLogin") == 1

    def test_multiple_beans_all_enumerated(self, tmp_path):
        ctags = _ctags_file(
            tmp_path,
            _ctag("com.example.web.login.RememberMeLogin", "CheckLogin"),
            _ctag("com.example.web.order.OrderAction", "placeOrder"),
            _ctag("com.example.web.order.OrderAction", "cancelOrder"),
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        methods = {ep.get("method") for ep in out["entry_points"] if ep.get("method")}
        assert "CheckLogin" in methods
        assert "placeOrder" in methods
        assert "cancelOrder" in methods

    def test_string_in_param_not_confused_with_string_return(self, tmp_path):
        # pattern: public void foo(String bar) — should NOT be included
        tag = _ctag(
            "com.example.web.login.RememberMeLogin", "setName", return_type="void"
        )
        tag["pattern"] = "/^\tpublic void setName(String name) {$/"
        ctags = _ctags_file(tmp_path, tag)
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", ctags)
        login_eps = [
            ep for ep in out["entry_points"] if "RememberMeLogin" in ep["fqcn"]
        ]
        methods = {ep.get("method") for ep in login_eps}
        assert "setName" not in methods
