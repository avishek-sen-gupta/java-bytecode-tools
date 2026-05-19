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
