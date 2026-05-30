"""Tests for bean_registry — merge JSF + Spring beans into JSON."""

import json
import textwrap

import pytest

from org.mojo.tools.j2ee.bean_registry import merge_beans, build_output, main as br_main
from org.mojo.tools.j2ee.jspmap.protocols import BeanInfo


class TestMergeBeans:
    """merge_beans applies JSF-first precedence."""

    def test_jsf_only(self):
        jsf = {"foo": BeanInfo(name="foo", fqcn="com.Foo", scope="session")}
        result = merge_beans(jsf, {})
        assert result["foo"].fqcn == "com.Foo"
        assert result["foo"].scope == "session"

    def test_spring_only(self):
        spring = {"bar": BeanInfo(name="bar", fqcn="com.Bar", scope="singleton")}
        result = merge_beans({}, spring)
        assert result["bar"].fqcn == "com.Bar"

    def test_jsf_wins_on_collision(self):
        jsf = {"dup": BeanInfo(name="dup", fqcn="com.JsfDup", scope="session")}
        spring = {"dup": BeanInfo(name="dup", fqcn="com.SpringDup", scope="singleton")}
        result = merge_beans(jsf, spring)
        assert result["dup"].fqcn == "com.JsfDup"
        assert result["dup"].scope == "session"

    def test_non_colliding_beans_merged(self):
        jsf = {"a": BeanInfo(name="a", fqcn="com.A", scope="request")}
        spring = {"b": BeanInfo(name="b", fqcn="com.B", scope="singleton")}
        result = merge_beans(jsf, spring)
        assert set(result.keys()) == {"a", "b"}

    def test_empty_inputs(self):
        result = merge_beans({}, {})
        assert result == {}

    def test_does_not_mutate_input(self):
        jsf = {"a": BeanInfo(name="a", fqcn="com.A", scope="request")}
        spring = {"b": BeanInfo(name="b", fqcn="com.B", scope="singleton")}
        jsf_copy = dict(jsf)
        spring_copy = dict(spring)
        merge_beans(jsf, spring)
        assert jsf == jsf_copy
        assert spring == spring_copy


class TestBuildOutput:
    """build_output produces the JSON schema defined in the spec."""

    def test_output_has_beans_and_metadata(self):
        beans = {"foo": BeanInfo(name="foo", fqcn="com.Foo", scope="session")}
        out = build_output(
            beans=beans,
            jsf_beans=beans,
            spring_beans={},
            collisions=[],
            web_xml_path="WEB-INF/web.xml",
            faces_config_path="WEB-INF/faces-config.xml",
            spring_config_paths=[],
        )
        assert "beans" in out
        assert "metadata" in out

    def test_bean_entry_has_fqcn_scope_source(self):
        jsf = {"foo": BeanInfo(name="foo", fqcn="com.Foo", scope="session")}
        out = build_output(
            beans=jsf,
            jsf_beans=jsf,
            spring_beans={},
            collisions=[],
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=[],
        )
        entry = out["beans"]["foo"]
        assert entry["fqcn"] == "com.Foo"
        assert entry["scope"] == "session"
        assert entry["source"] == "jsf"

    def test_spring_source_tag(self):
        spring = {"bar": BeanInfo(name="bar", fqcn="com.Bar", scope="singleton")}
        out = build_output(
            beans=spring,
            jsf_beans={},
            spring_beans=spring,
            collisions=[],
            web_xml_path="w.xml",
            faces_config_path="",
            spring_config_paths=["ctx.xml"],
        )
        assert out["beans"]["bar"]["source"] == "spring"

    def test_collision_recorded_in_metadata(self):
        jsf = {"dup": BeanInfo(name="dup", fqcn="com.JsfDup", scope="session")}
        spring = {"dup": BeanInfo(name="dup", fqcn="com.SpringDup", scope="singleton")}
        merged = {**spring, **jsf}
        out = build_output(
            beans=merged,
            jsf_beans=jsf,
            spring_beans=spring,
            collisions=["dup"],
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=["ctx.xml"],
        )
        assert out["metadata"]["collision_count"] == 1
        assert "dup" in out["metadata"]["collisions"]

    def test_metadata_counts(self):
        jsf = {"a": BeanInfo(name="a", fqcn="com.A", scope="session")}
        spring = {"b": BeanInfo(name="b", fqcn="com.B", scope="singleton")}
        out = build_output(
            beans={**spring, **jsf},
            jsf_beans=jsf,
            spring_beans=spring,
            collisions=[],
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=["ctx.xml"],
        )
        assert out["metadata"]["jsf_count"] == 1
        assert out["metadata"]["spring_count"] == 1

    def test_output_is_json_serialisable(self):
        beans = {"x": BeanInfo(name="x", fqcn="com.X", scope="request")}
        out = build_output(
            beans=beans,
            jsf_beans=beans,
            spring_beans={},
            collisions=[],
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=[],
        )
        serialised = json.dumps(out)
        assert json.loads(serialised) == out


class TestCli:
    """bean-registry CLI reads web.xml, resolves beans, emits JSON to stdout."""

    @pytest.fixture()
    def web_xml_workspace(self, tmp_path):
        """Minimal web.xml with one JSF and one Spring bean."""
        webinf = tmp_path / "WEB-INF"
        webinf.mkdir()
        (webinf / "web.xml").write_text(textwrap.dedent("""\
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
        (webinf / "faces-config.xml").write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <faces-config>
              <managed-bean>
                <managed-bean-name>fooAction</managed-bean-name>
                <managed-bean-class>com.example.FooAction</managed-bean-class>
                <managed-bean-scope>session</managed-bean-scope>
              </managed-bean>
            </faces-config>
        """))
        (webinf / "applicationContext.xml").write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <bean id="barService" class="com.example.BarService" scope="singleton"/>
            </beans>
        """))
        return tmp_path

    def test_stdout_json(self, web_xml_workspace, capsys, monkeypatch):
        web_xml = web_xml_workspace / "WEB-INF" / "web.xml"
        monkeypatch.setattr("sys.argv", ["bean-registry", "--web-xml", str(web_xml)])
        br_main()
        out = json.loads(capsys.readouterr().out)
        assert "fooAction" in out["beans"]
        assert "barService" in out["beans"]
        assert out["beans"]["fooAction"]["source"] == "jsf"
        assert out["beans"]["barService"]["source"] == "spring"

    def test_output_file(self, web_xml_workspace, tmp_path, monkeypatch):
        web_xml = web_xml_workspace / "WEB-INF" / "web.xml"
        out_file = tmp_path / "out.json"
        monkeypatch.setattr(
            "sys.argv",
            ["bean-registry", "--web-xml", str(web_xml), "--output", str(out_file)],
        )
        br_main()
        out = json.loads(out_file.read_text())
        assert out["metadata"]["tool"] == "bean-registry"

    def test_collision_jsf_wins(self, tmp_path, capsys, monkeypatch):
        webinf = tmp_path / "WEB-INF"
        webinf.mkdir()
        (webinf / "web.xml").write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>javax.faces.CONFIG_FILES</param-name>
                <param-value>/WEB-INF/faces-config.xml</param-value>
              </context-param>
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>/WEB-INF/ctx.xml</param-value>
              </context-param>
            </web-app>
        """))
        (webinf / "faces-config.xml").write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <faces-config>
              <managed-bean>
                <managed-bean-name>dup</managed-bean-name>
                <managed-bean-class>com.jsf.Dup</managed-bean-class>
                <managed-bean-scope>session</managed-bean-scope>
              </managed-bean>
            </faces-config>
        """))
        (webinf / "ctx.xml").write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <bean id="dup" class="com.spring.Dup" scope="singleton"/>
            </beans>
        """))
        monkeypatch.setattr(
            "sys.argv",
            ["bean-registry", "--web-xml", str(webinf / "web.xml")],
        )
        br_main()
        out = json.loads(capsys.readouterr().out)
        assert out["beans"]["dup"]["fqcn"] == "com.jsf.Dup"
        assert out["beans"]["dup"]["source"] == "jsf"
        assert out["metadata"]["collision_count"] == 1

    def test_no_configs_found_exits_nonzero(self, tmp_path, monkeypatch):
        webinf = tmp_path / "WEB-INF"
        webinf.mkdir()
        (webinf / "web.xml").write_text("<web-app/>")
        monkeypatch.setattr(
            "sys.argv",
            ["bean-registry", "--web-xml", str(webinf / "web.xml")],
        )
        with pytest.raises(SystemExit) as exc_info:
            br_main()
        assert exc_info.value.code != 0

    def test_no_flags_exits_nonzero(self, tmp_path, monkeypatch):
        monkeypatch.setattr("sys.argv", ["bean-registry"])
        with pytest.raises(SystemExit) as exc_info:
            br_main()
        assert exc_info.value.code != 0


class TestSpringConfigsFlag:
    """--spring-configs provides explicit Spring XML paths."""

    def test_spring_configs_only(self, tmp_path, capsys, monkeypatch):
        ctx = tmp_path / "ctx.xml"
        ctx.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <bean id="svc" class="com.example.Svc" scope="singleton"/>
            </beans>
        """))
        monkeypatch.setattr(
            "sys.argv",
            ["bean-registry", "--spring-configs", str(ctx)],
        )
        br_main()
        out = json.loads(capsys.readouterr().out)
        assert "svc" in out["beans"]
        assert out["beans"]["svc"]["fqcn"] == "com.example.Svc"
        assert out["beans"]["svc"]["source"] == "spring"

    def test_spring_configs_multiple(self, tmp_path, capsys, monkeypatch):
        ctx1 = tmp_path / "ctx1.xml"
        ctx1.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans><bean id="a" class="com.A" scope="singleton"/></beans>
        """))
        ctx2 = tmp_path / "ctx2.xml"
        ctx2.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans><bean id="b" class="com.B" scope="prototype"/></beans>
        """))
        monkeypatch.setattr(
            "sys.argv",
            ["bean-registry", "--spring-configs", f"{ctx1},{ctx2}"],
        )
        br_main()
        out = json.loads(capsys.readouterr().out)
        assert "a" in out["beans"]
        assert "b" in out["beans"]

    def test_spring_configs_plus_web_xml_merged(self, tmp_path, capsys, monkeypatch):
        webinf = tmp_path / "WEB-INF"
        webinf.mkdir()
        (webinf / "web.xml").write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <web-app>
              <context-param>
                <param-name>contextConfigLocation</param-name>
                <param-value>/WEB-INF/appCtx.xml</param-value>
              </context-param>
            </web-app>
        """))
        (webinf / "appCtx.xml").write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans><bean id="fromWebXml" class="com.FromWebXml" scope="singleton"/></beans>
        """))
        extra = tmp_path / "extra.xml"
        extra.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans><bean id="fromExtra" class="com.FromExtra" scope="singleton"/></beans>
        """))
        monkeypatch.setattr(
            "sys.argv",
            [
                "bean-registry",
                "--web-xml",
                str(webinf / "web.xml"),
                "--spring-configs",
                str(extra),
            ],
        )
        br_main()
        out = json.loads(capsys.readouterr().out)
        assert "fromWebXml" in out["beans"]
        assert "fromExtra" in out["beans"]

    def test_metadata_includes_all_spring_configs(self, tmp_path, capsys, monkeypatch):
        ctx = tmp_path / "ctx.xml"
        ctx.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans><bean id="x" class="com.X" scope="singleton"/></beans>
        """))
        monkeypatch.setattr(
            "sys.argv",
            ["bean-registry", "--spring-configs", str(ctx)],
        )
        br_main()
        out = json.loads(capsys.readouterr().out)
        assert str(ctx) in out["metadata"]["spring_configs"]
