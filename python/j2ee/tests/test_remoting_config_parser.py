"""TDD tests for U4 parse-remoting-config — parse remoting-servlet.xml into endpoint map."""

from pathlib import Path

from org.mojo.tools.j2ee.remoting_config_parser import parse_remoting_config

FIXTURES = Path(__file__).parent / "fixtures"


class TestParseRemotingConfig:
    def test_output_has_endpoints_key(self):
        out = parse_remoting_config(FIXTURES / "remoting-servlet.xml")
        assert "endpoints" in out

    def test_parses_two_endpoints(self):
        out = parse_remoting_config(FIXTURES / "remoting-servlet.xml")
        assert len(out["endpoints"]) == 2

    def test_strips_leading_slash_from_url_tail(self):
        out = parse_remoting_config(FIXTURES / "remoting-servlet.xml")
        assert "userService" in out["endpoints"]
        assert "/userService" not in out["endpoints"]

    def test_service_interface_extracted(self):
        out = parse_remoting_config(FIXTURES / "remoting-servlet.xml")
        assert out["endpoints"]["userService"]["service_interface"] == (
            "com.example.ejb.um.IUserServiceFacade"
        )

    def test_ref_bean_extracted(self):
        out = parse_remoting_config(FIXTURES / "remoting-servlet.xml")
        assert out["endpoints"]["userService"]["ref"] == "userManager"

    def test_second_endpoint_correct(self):
        out = parse_remoting_config(FIXTURES / "remoting-servlet.xml")
        assert out["endpoints"]["authService"]["ref"] == "authManager"
        assert out["endpoints"]["authService"]["service_interface"] == (
            "com.example.ejb.auth.IAuthServiceFacade"
        )

    def test_output_is_json_serialisable(self):
        import json

        out = parse_remoting_config(FIXTURES / "remoting-servlet.xml")
        assert "userService" in json.dumps(out)

    def test_does_not_mutate_input(self):
        path = FIXTURES / "remoting-servlet.xml"
        content_before = path.read_text()
        parse_remoting_config(path)
        assert path.read_text() == content_before
