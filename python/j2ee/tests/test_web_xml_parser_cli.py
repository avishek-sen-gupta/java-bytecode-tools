"""Tests for parse-web-xml CLI — emit config file paths from web.xml."""

from pathlib import Path

from org.mojo.tools.j2ee.web_xml_parser_cli import (
    emit_faces_config,
    emit_spring_configs,
)


class TestEmitFacesConfig:
    def test_returns_faces_config_path_string(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        faces = tmp_path / "WEB-INF" / "faces-config.xml"
        faces.write_text("<faces-config/>")
        web_xml.write_text(
            '<?xml version="1.0"?><web-app>'
            "<context-param><param-name>javax.faces.CONFIG_FILES</param-name>"
            "<param-value>WEB-INF/faces-config.xml</param-value></context-param>"
            "</web-app>"
        )
        result = emit_faces_config(web_xml)
        assert result == str((tmp_path / "WEB-INF" / "faces-config.xml").resolve())

    def test_returns_empty_string_when_absent(self, tmp_path):
        web_xml = tmp_path / "web.xml"
        web_xml.write_text('<?xml version="1.0"?><web-app></web-app>')
        result = emit_faces_config(web_xml)
        assert result == ""


class TestEmitSpringConfigs:
    def test_returns_spring_config_paths_one_per_line(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        cfg = tmp_path / "WEB-INF" / "applicationContext.xml"
        cfg.write_text("<beans/>")
        web_xml.write_text(
            '<?xml version="1.0"?><web-app>'
            "<context-param><param-name>contextConfigLocation</param-name>"
            "<param-value>WEB-INF/applicationContext.xml</param-value></context-param>"
            "</web-app>"
        )
        result = emit_spring_configs(web_xml)
        assert result == str(
            (tmp_path / "WEB-INF" / "applicationContext.xml").resolve()
        )

    def test_returns_empty_string_when_absent(self, tmp_path):
        web_xml = tmp_path / "web.xml"
        web_xml.write_text('<?xml version="1.0"?><web-app></web-app>')
        result = emit_spring_configs(web_xml)
        assert result == ""

    def test_multiple_configs_one_per_line(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        for name in ("appCtx.xml", "security.xml"):
            (tmp_path / "WEB-INF" / name).write_text("<beans/>")
        web_xml.write_text(
            '<?xml version="1.0"?><web-app>'
            "<context-param><param-name>contextConfigLocation</param-name>"
            "<param-value>WEB-INF/appCtx.xml,WEB-INF/security.xml</param-value>"
            "</context-param></web-app>"
        )
        result = emit_spring_configs(web_xml)
        lines = result.splitlines()
        assert len(lines) == 2
        assert Path(lines[0]).name == "appCtx.xml"
        assert Path(lines[1]).name == "security.xml"
