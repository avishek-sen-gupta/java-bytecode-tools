"""Tests for web_xml_parser — extract JSF and Spring config paths from web.xml."""

import textwrap

import pytest

from org.mojo.tools.j2ee.jspmap.web_xml_parser import parse_web_xml, WebXmlConfig


class TestJsfConfigExtraction:
    """Extract faces-config path from web.xml."""

    def test_explicit_javax_faces_config_files(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>javax.faces.CONFIG_FILES</param-name>
                <param-value>/WEB-INF/custom-faces.xml</param-value>
              </context-param>
            </web-app>
        """))
        faces = tmp_path / "WEB-INF" / "custom-faces.xml"
        faces.write_text("<faces-config/>")
        config = parse_web_xml(web_xml)
        assert config.faces_config == faces.resolve()

    def test_default_faces_config_when_no_param(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app/>
        """))
        faces = tmp_path / "WEB-INF" / "faces-config.xml"
        faces.write_text("<faces-config/>")
        config = parse_web_xml(web_xml)
        assert config.faces_config == faces.resolve()

    def test_no_faces_config_when_default_missing(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text("<web-app/>")
        config = parse_web_xml(web_xml)
        assert config.faces_config == ""

    def test_explicit_faces_config_missing_warns(self, tmp_path, capsys):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>javax.faces.CONFIG_FILES</param-name>
                <param-value>/WEB-INF/missing.xml</param-value>
              </context-param>
            </web-app>
        """))
        config = parse_web_xml(web_xml)
        assert config.faces_config == ""
        assert "not found" in capsys.readouterr().err


class TestSpringConfigExtraction:
    """Extract Spring contextConfigLocation paths from web.xml."""

    def test_single_spring_config(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>/WEB-INF/applicationContext.xml</param-value>
              </context-param>
            </web-app>
        """))
        ctx = tmp_path / "WEB-INF" / "applicationContext.xml"
        ctx.write_text("<beans/>")
        config = parse_web_xml(web_xml)
        assert config.spring_configs == [ctx.resolve()]

    def test_comma_separated_spring_configs(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>
                  /WEB-INF/ctx-a.xml,
                  /WEB-INF/ctx-b.xml
                </param-value>
              </context-param>
            </web-app>
        """))
        (tmp_path / "WEB-INF" / "ctx-a.xml").write_text("<beans/>")
        (tmp_path / "WEB-INF" / "ctx-b.xml").write_text("<beans/>")
        config = parse_web_xml(web_xml)
        assert len(config.spring_configs) == 2

    def test_newline_separated_spring_configs(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>
                  /WEB-INF/ctx-a.xml
                  /WEB-INF/ctx-b.xml
                </param-value>
              </context-param>
            </web-app>
        """))
        (tmp_path / "WEB-INF" / "ctx-a.xml").write_text("<beans/>")
        (tmp_path / "WEB-INF" / "ctx-b.xml").write_text("<beans/>")
        config = parse_web_xml(web_xml)
        assert len(config.spring_configs) == 2

    def test_no_spring_configs(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text("<web-app/>")
        config = parse_web_xml(web_xml)
        assert config.spring_configs == []

    def test_missing_spring_config_warns_and_skips(self, tmp_path, capsys):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>/WEB-INF/missing.xml</param-value>
              </context-param>
            </web-app>
        """))
        config = parse_web_xml(web_xml)
        assert config.spring_configs == []
        assert "not found" in capsys.readouterr().err


class TestBothConfigs:
    """web.xml with both JSF and Spring configs."""

    def test_both_jsf_and_spring(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>javax.faces.CONFIG_FILES</param-name>
                <param-value>/WEB-INF/faces-config.xml</param-value>
              </context-param>
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>/WEB-INF/applicationContext.xml</param-value>
              </context-param>
            </web-app>
        """))
        (tmp_path / "WEB-INF" / "faces-config.xml").write_text("<faces-config/>")
        (tmp_path / "WEB-INF" / "applicationContext.xml").write_text("<beans/>")
        config = parse_web_xml(web_xml)
        assert config.faces_config != ""
        assert len(config.spring_configs) == 1


class TestNamespaceHandling:
    """web.xml with XML namespaces."""

    def test_javaee_namespace(self, tmp_path):
        web_xml = tmp_path / "WEB-INF" / "web.xml"
        web_xml.parent.mkdir()
        web_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app xmlns="http://java.sun.com/xml/ns/javaee">
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>/WEB-INF/ctx.xml</param-value>
              </context-param>
            </web-app>
        """))
        (tmp_path / "WEB-INF" / "ctx.xml").write_text("<beans/>")
        config = parse_web_xml(web_xml)
        assert len(config.spring_configs) == 1
