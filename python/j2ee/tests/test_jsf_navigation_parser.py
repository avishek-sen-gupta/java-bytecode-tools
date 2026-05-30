"""TDD tests for parse_jsf_navigation — emit NavigationRules from faces-config.xml."""

import json
from pathlib import Path

from org.mojo.tools.j2ee.jsf_navigation_parser import parse_jsf_navigation

FIXTURES = Path(__file__).parent / "fixtures"


class TestParseJsfNavigation:
    def test_framework_field_is_jsf(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        assert out["framework"] == "jsf"

    def test_navigation_list_present(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        assert "navigation" in out
        assert isinstance(out["navigation"], list)

    def test_navigation_rule_produces_two_cases(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        assert len(out["navigation"]) == 2

    def test_from_view_correct(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        from_views = {n["from_view"] for n in out["navigation"]}
        assert "/pages/home/login.jsp" in from_views

    def test_from_action_populated_when_present(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        from_actions = {n["from_action"] for n in out["navigation"]}
        assert "#{RememberMeLogin.checkLogin}" in from_actions

    def test_from_action_empty_string_when_absent(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        actions = [n["from_action"] for n in out["navigation"]]
        assert "" in actions

    def test_outcome_correct(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        outcomes = {n["outcome"] for n in out["navigation"]}
        assert "success" in outcomes
        assert "failure" in outcomes

    def test_to_view_correct(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        success = next(n for n in out["navigation"] if n["outcome"] == "success")
        assert success["to_view"] == "/pages/home/index.jsp"

    def test_namespaced_xml_parses_same(self):
        basic = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        ns = parse_jsf_navigation(FIXTURES / "faces-config-namespaced.xml")
        assert basic["navigation"] == ns["navigation"]

    def test_output_is_json_serialisable(self):
        out = parse_jsf_navigation(FIXTURES / "faces-config-basic.xml")
        assert json.loads(json.dumps(out)) == out

    def test_does_not_mutate_fixture_file(self):
        path = FIXTURES / "faces-config-basic.xml"
        content_before = path.read_text()
        parse_jsf_navigation(path)
        assert path.read_text() == content_before
