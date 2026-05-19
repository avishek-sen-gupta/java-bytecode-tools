"""TDD tests for U3 extract-http-invokers — filter spring-beans JSON to HttpInvoker proxies."""

import json
from pathlib import Path

from j2ee.http_invoker import extract_http_invokers

FIXTURES = Path(__file__).parent / "fixtures"


def _spring_beans_output() -> dict:
    """Simulate parse-spring-beans output from applicationContext-basic.xml."""
    from j2ee.spring_beans_parser import parse_spring_beans

    return parse_spring_beans(FIXTURES / "applicationContext-basic.xml")


class TestExtractHttpInvokers:
    def test_filters_to_http_invoker_beans_only(self):
        beans = _spring_beans_output()
        out = extract_http_invokers(beans)
        assert "userService" in out["proxies"]
        assert "httpParamObject" not in out["proxies"]

    def test_output_has_proxies_key(self):
        out = extract_http_invokers(_spring_beans_output())
        assert "proxies" in out

    def test_extracts_service_interface(self):
        out = extract_http_invokers(_spring_beans_output())
        assert out["proxies"]["userService"]["service_interface"] == (
            "com.example.ejb.um.IUserServiceFacade"
        )

    def test_extracts_url_tail_from_service_url(self):
        out = extract_http_invokers(_spring_beans_output())
        assert out["proxies"]["userService"]["url_tail"] == "userService"

    def test_url_tail_strips_placeholder_prefix(self):
        beans = {
            "beans": {
                "gmService": {
                    "class": "org.springframework.remoting.httpinvoker.HttpInvokerProxyFactoryBean",
                    "scope": "singleton",
                    "properties": {
                        "serviceUrl": {
                            "value": "${gm.serverName}/${contextPath}/remoting/gmService"
                        },
                        "serviceInterface": {
                            "value": "com.example.ejb.gm.IGmServiceFacade"
                        },
                    },
                }
            }
        }
        out = extract_http_invokers(beans)
        assert out["proxies"]["gmService"]["url_tail"] == "gmService"

    def test_empty_beans_returns_empty_proxies(self):
        out = extract_http_invokers({"beans": {}})
        assert out["proxies"] == {}

    def test_output_is_json_serialisable(self):
        out = extract_http_invokers(_spring_beans_output())
        assert "userService" in json.dumps(out)
