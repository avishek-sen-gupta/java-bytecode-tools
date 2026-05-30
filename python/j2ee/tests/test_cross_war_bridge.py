"""TDD tests for U5 bridge-cross-war — join proxy map (U3) with endpoints (U4) on URL tail."""

import io
import json
from pathlib import Path

from org.mojo.tools.j2ee.cross_war_bridge import bridge_cross_war

PROXIES = {
    "proxies": {
        "userService": {
            "service_interface": "com.example.ejb.um.IUserServiceFacade",
            "url_tail": "userService",
        },
        "authService": {
            "service_interface": "com.example.ejb.auth.IAuthServiceFacade",
            "url_tail": "authService",
        },
        "orphanProxy": {
            "service_interface": "com.example.ejb.foo.IFooFacade",
            "url_tail": "orphanService",
        },
    }
}

ENDPOINTS = {
    "endpoints": {
        "userService": {
            "service_interface": "com.example.ejb.um.IUserServiceFacade",
            "ref": "userManager",
        },
        "authService": {
            "service_interface": "com.example.ejb.auth.IAuthServiceFacade",
            "ref": "authManager",
        },
    }
}

MISMATCH_ENDPOINTS = {
    "endpoints": {
        "userService": {
            "service_interface": "com.example.ejb.WRONG.IDifferentFacade",
            "ref": "userManager",
        },
    }
}


class TestBridgeCrossWar:
    def test_output_has_bridges_key(self):
        out = bridge_cross_war(PROXIES, ENDPOINTS)
        assert "bridges" in out

    def test_joins_on_url_tail(self):
        out = bridge_cross_war(PROXIES, ENDPOINTS)
        assert "userService" in out["bridges"]
        assert "authService" in out["bridges"]

    def test_joined_record_has_service_interface(self):
        out = bridge_cross_war(PROXIES, ENDPOINTS)
        assert out["bridges"]["userService"]["service_interface"] == (
            "com.example.ejb.um.IUserServiceFacade"
        )

    def test_joined_record_has_url_tail(self):
        out = bridge_cross_war(PROXIES, ENDPOINTS)
        assert out["bridges"]["userService"]["url_tail"] == "userService"

    def test_joined_record_has_server_ref(self):
        out = bridge_cross_war(PROXIES, ENDPOINTS)
        assert out["bridges"]["userService"]["server_ref"] == "userManager"

    def test_unmatched_proxy_not_in_output(self):
        out = bridge_cross_war(PROXIES, ENDPOINTS)
        assert "orphanProxy" not in out["bridges"]
        assert "orphanService" not in out["bridges"]

    def test_warns_on_interface_mismatch(self):
        stderr_buf = io.StringIO()
        bridge_cross_war(
            {
                "proxies": {
                    "userService": {
                        "service_interface": "com.example.ejb.WRONG.IFoo",
                        "url_tail": "userService",
                    }
                }
            },
            MISMATCH_ENDPOINTS,
            warn_sink=stderr_buf,
        )
        assert (
            "mismatch" in stderr_buf.getvalue().lower()
            or "userService" in stderr_buf.getvalue()
        )

    def test_mismatch_excludes_from_bridges(self):
        out = bridge_cross_war(
            {
                "proxies": {
                    "userService": {
                        "service_interface": "com.example.ejb.WRONG.IFoo",
                        "url_tail": "userService",
                    }
                }
            },
            MISMATCH_ENDPOINTS,
        )
        assert "userService" not in out["bridges"]

    def test_empty_proxies_returns_empty_bridges(self):
        out = bridge_cross_war({"proxies": {}}, ENDPOINTS)
        assert out["bridges"] == {}

    def test_output_is_json_serialisable(self):
        out = bridge_cross_war(PROXIES, ENDPOINTS)
        assert "userService" in json.dumps(out)
