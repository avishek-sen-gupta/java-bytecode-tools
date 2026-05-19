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


def _write_source(root, fqcn: str, body: str) -> None:
    parts = fqcn.split(".")
    pkg_dir = root.joinpath(*parts[:-1])
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / f"{parts[-1]}.java").write_text(
        f"package {'.'.join(parts[:-1])};\npublic class {parts[-1]} {{\n{body}\n}}"
    )


class TestMethodLevelEntryPoints:
    def test_two_string_methods_produce_two_entry_points(self, tmp_path):
        _write_source(
            tmp_path,
            "com.example.web.login.RememberMeLogin",
            "public String checkLogin() { return null; }\n"
            "public String logout() { return null; }",
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", tmp_path)
        login_eps = [
            ep for ep in out["entry_points"] if "RememberMeLogin" in ep["fqcn"]
        ]
        assert len(login_eps) == 2

    def test_entry_point_method_field_populated(self, tmp_path):
        _write_source(
            tmp_path,
            "com.example.web.login.RememberMeLogin",
            "public String CheckLogin() {}",
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", tmp_path)
        login_eps = [
            ep for ep in out["entry_points"] if "RememberMeLogin" in ep["fqcn"]
        ]
        assert login_eps[0]["method"] == "CheckLogin"

    def test_trigger_uses_el_expression_format(self, tmp_path):
        _write_source(
            tmp_path,
            "com.example.web.login.RememberMeLogin",
            "public String CheckLogin() {}",
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", tmp_path)
        login_ep = next(
            ep for ep in out["entry_points"] if ep.get("method") == "CheckLogin"
        )
        assert login_ep["trigger"] == "#{RememberMeLogin.CheckLogin}"

    def test_non_string_methods_not_included(self, tmp_path):
        _write_source(
            tmp_path,
            "com.example.web.login.RememberMeLogin",
            "public void init() {}\npublic String checkLogin() {}",
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", tmp_path)
        login_eps = [
            ep for ep in out["entry_points"] if "RememberMeLogin" in ep["fqcn"]
        ]
        methods = {ep.get("method") for ep in login_eps}
        assert "init" not in methods
        assert "checkLogin" in methods

    def test_no_source_root_gives_one_entry_per_bean(self):
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml")
        fqcns = [ep["fqcn"] for ep in out["entry_points"]]
        assert fqcns.count("com.example.web.login.RememberMeLogin") == 1

    def test_missing_source_file_falls_back_to_bean_level(self, tmp_path):
        # source_root given but file not present — no source for RememberMeLogin
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", tmp_path)
        fqcns = [ep["fqcn"] for ep in out["entry_points"]]
        assert fqcns.count("com.example.web.login.RememberMeLogin") == 1

    def test_multiple_beans_with_sources_all_enumerated(self, tmp_path):
        _write_source(
            tmp_path,
            "com.example.web.login.RememberMeLogin",
            "public String CheckLogin() {}",
        )
        _write_source(
            tmp_path,
            "com.example.web.order.OrderAction",
            "public String placeOrder() {}\npublic String cancelOrder() {}",
        )
        out = parse_faces_config(FIXTURES / "faces-config-basic.xml", tmp_path)
        methods = {ep.get("method") for ep in out["entry_points"] if ep.get("method")}
        assert "CheckLogin" in methods
        assert "placeOrder" in methods
        assert "cancelOrder" in methods
