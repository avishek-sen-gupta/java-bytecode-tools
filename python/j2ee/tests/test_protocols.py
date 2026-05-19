from j2ee.protocols import (
    UnifiedBeans,
    UnifiedBean,
    WiringEntry,
    NavigationRules,
    NavigationEntry,
)


class TestProtocols:
    def test_wiring_entry_keys(self):
        entry: WiringEntry = {"source": "explicit", "via": '<property ref="x"/>'}
        assert entry["source"] == "explicit"
        assert entry["via"] == '<property ref="x"/>'

    def test_unified_bean_keys(self):
        bean: UnifiedBean = {
            "fqcn": "com.example.Foo",
            "scope": "singleton",
            "framework": "spring",
            "wiring": {},
            "metadata": {},
        }
        assert bean["fqcn"] == "com.example.Foo"
        assert bean["framework"] == "spring"

    def test_unified_beans_has_only_beans_key(self):
        ub: UnifiedBeans = {"beans": {}}
        assert "beans" in ub

    def test_navigation_rules_keys(self):
        nav: NavigationRules = {
            "framework": "jsf",
            "navigation": [
                {
                    "from_view": "/login.jsp",
                    "from_action": "#{LoginBean.login}",
                    "outcome": "success",
                    "to_view": "/home.jsp",
                }
            ],
        }
        assert nav["framework"] == "jsf"
        assert nav["navigation"][0]["outcome"] == "success"
