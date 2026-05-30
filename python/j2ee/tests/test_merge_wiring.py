"""Tests for merge_wiring — join explicit spring-bean deps with implicit getBean() deps."""

import json

from org.mojo.tools.j2ee.merge_wiring import merge_wiring


def _spring_beans(*beans):
    """Build a spring-beans dict from (bean_id, class, autowire, props) tuples."""
    return {
        "beans": {
            bean_id: {
                "class": fqcn,
                "scope": "singleton",
                "autowire": autowire,
                "properties": props,
            }
            for bean_id, fqcn, autowire, props in beans
        }
    }


def _implicit(entry, *deps):
    return {"entry": entry, "implicit_deps": list(deps)}


class TestExplicitDeps:
    def test_explicit_dep_from_property_ref(self):
        spring_beans = _spring_beans(
            (
                "orderSvc",
                "com.example.OrderService",
                "",
                {"userDao": {"ref": "userDaoBean"}},
            )
        )
        out = merge_wiring(spring_beans, _implicit(""))
        deps = out["wiring"]["com.example.OrderService"]["deps"]
        assert "userDao" in deps
        assert deps["userDao"]["source"] == "explicit"

    def test_explicit_dep_via_field_contains_property_ref(self):
        spring_beans = _spring_beans(
            ("svc", "com.example.Svc", "", {"dao": {"ref": "daoBean"}})
        )
        out = merge_wiring(spring_beans, _implicit(""))
        assert (
            '<property ref="dao"/>'
            in out["wiring"]["com.example.Svc"]["deps"]["dao"]["via"]
        )

    def test_value_property_not_recorded_as_dep(self):
        spring_beans = _spring_beans(
            ("svc", "com.example.Svc", "", {"url": {"value": "http://host"}})
        )
        out = merge_wiring(spring_beans, _implicit(""))
        assert out["wiring"]["com.example.Svc"]["deps"] == {}

    def test_explicit_dep_from_autowire_recorded_on_bean(self):
        spring_beans = _spring_beans(
            ("userManager", "com.example.UserServiceManager", "byName", {})
        )
        out = merge_wiring(spring_beans, _implicit(""))
        bean_wiring = out["wiring"]["com.example.UserServiceManager"]
        assert bean_wiring.get("autowire") == "byName"

    def test_no_autowire_field_when_autowire_empty(self):
        spring_beans = _spring_beans(("svc", "com.example.Svc", "", {}))
        out = merge_wiring(spring_beans, _implicit(""))
        assert "autowire" not in out["wiring"]["com.example.Svc"]

    def test_bean_keyed_by_fqcn_not_bean_id(self):
        spring_beans = _spring_beans(("myBeanId", "com.example.MyClass", "", {}))
        out = merge_wiring(spring_beans, _implicit(""))
        assert "com.example.MyClass" in out["wiring"]
        assert "myBeanId" not in out["wiring"]


class TestImplicitDeps:
    def test_implicit_dep_from_scan_getbean(self):
        out = merge_wiring(
            {"beans": {}},
            _implicit("com.example.web.login.LoginBean.doLogin", "userService"),
        )
        assert "com.example.web.login.LoginBean" in out["wiring"]
        deps = out["wiring"]["com.example.web.login.LoginBean"]["deps"]
        assert "userService" in deps
        assert deps["userService"]["source"] == "implicit"

    def test_implicit_dep_via_field_is_getbean_call(self):
        out = merge_wiring(
            {"beans": {}},
            _implicit("com.example.LoginBean.login", "authService"),
        )
        assert (
            'getBean("authService")'
            in out["wiring"]["com.example.LoginBean"]["deps"]["authService"]["via"]
        )

    def test_multiple_implicit_deps_all_recorded(self):
        out = merge_wiring(
            {"beans": {}},
            _implicit("com.example.LoginBean.login", "userService", "authService"),
        )
        deps = out["wiring"]["com.example.LoginBean"]["deps"]
        assert "userService" in deps
        assert "authService" in deps

    def test_empty_implicit_entry_skipped(self):
        out = merge_wiring({"beans": {}}, _implicit(""))
        assert out["wiring"] == {}

    def test_entry_fqcn_strips_method_name(self):
        out = merge_wiring(
            {"beans": {}},
            _implicit("com.example.pkg.MyBean.myMethod", "svc"),
        )
        assert "com.example.pkg.MyBean" in out["wiring"]


class TestBothSources:
    def test_both_sources_when_dep_in_explicit_and_implicit(self):
        spring_beans = _spring_beans(
            (
                "loginSvc",
                "com.example.LoginBean",
                "",
                {"userService": {"ref": "userServiceBean"}},
            )
        )
        implicit = _implicit("com.example.LoginBean.doLogin", "userService")
        out = merge_wiring(spring_beans, implicit)
        sources = out["wiring"]["com.example.LoginBean"]["deps"]["userService"][
            "source"
        ]
        assert "explicit" in sources
        assert "implicit" in sources

    def test_dep_only_in_explicit_has_string_source(self):
        spring_beans = _spring_beans(
            ("svc", "com.example.Svc", "", {"dao": {"ref": "daoBean"}})
        )
        out = merge_wiring(spring_beans, _implicit(""))
        assert out["wiring"]["com.example.Svc"]["deps"]["dao"]["source"] == "explicit"

    def test_dep_only_in_implicit_has_string_source(self):
        out = merge_wiring(
            {"beans": {}},
            _implicit("com.example.Bean.method", "authSvc"),
        )
        assert (
            out["wiring"]["com.example.Bean"]["deps"]["authSvc"]["source"] == "implicit"
        )


class TestOutputStructure:
    def test_output_has_wiring_key(self):
        out = merge_wiring({"beans": {}}, _implicit(""))
        assert "wiring" in out

    def test_output_is_json_serialisable(self):
        spring_beans = _spring_beans(
            ("svc", "com.example.Svc", "byName", {"dao": {"ref": "daoBean"}})
        )
        implicit = _implicit("com.example.Svc.run", "dao", "cache")
        out = merge_wiring(spring_beans, implicit)
        assert json.loads(json.dumps(out)) == out

    def test_does_not_mutate_spring_beans_input(self):
        spring_beans = _spring_beans(
            ("svc", "com.example.Svc", "", {"dao": {"ref": "daoBean"}})
        )
        spring_copy = json.loads(json.dumps(spring_beans))
        merge_wiring(spring_beans, _implicit(""))
        assert spring_beans == spring_copy

    def test_does_not_mutate_implicit_input(self):
        implicit = _implicit("com.example.Bean.m", "svc")
        implicit_copy = dict(implicit)
        merge_wiring({"beans": {}}, implicit)
        assert implicit == implicit_copy
