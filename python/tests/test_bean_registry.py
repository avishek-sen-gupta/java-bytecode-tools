"""Tests for bean_registry — merge JSF + Spring beans into JSON."""

import json
import textwrap

import pytest

from org.mojo.tools.j2ee.bean_registry import (
    NOTHING_TO_REGISTER,
    merge_beans,
    find_collisions,
    build_output,
    main as br_main,
)
from org.mojo.tools.j2ee.jspmap.protocols import BeanInfo


class TestMergeBeans:
    """merge_beans resolves a repeated name by source priority: jsf, jsf-annotation, spring."""

    def test_single_source(self):
        jsf = {"foo": BeanInfo(name="foo", fqcn="com.Foo", scope="session")}
        result = merge_beans([("jsf", jsf)])
        assert result["foo"] == ("jsf", jsf["foo"])

    def test_faces_config_beats_annotation(self):
        jsf = {"dup": BeanInfo(name="dup", fqcn="com.XmlDup", scope="session")}
        ann = {"dup": BeanInfo(name="dup", fqcn="com.AnnDup", scope="request")}
        source, bean = merge_beans([("jsf-annotation", ann), ("jsf", jsf)])["dup"]
        assert source == "jsf"
        assert bean.fqcn == "com.XmlDup"

    def test_annotation_beats_spring(self):
        ann = {"dup": BeanInfo(name="dup", fqcn="com.AnnDup", scope="request")}
        spring = {"dup": BeanInfo(name="dup", fqcn="com.SpringDup", scope="singleton")}
        source, bean = merge_beans([("spring", spring), ("jsf-annotation", ann)])["dup"]
        assert source == "jsf-annotation"
        assert bean.fqcn == "com.AnnDup"

    def test_faces_config_wins_a_three_way_collision(self):
        jsf = {"d": BeanInfo(name="d", fqcn="com.Xml", scope="session")}
        ann = {"d": BeanInfo(name="d", fqcn="com.Ann", scope="request")}
        spring = {"d": BeanInfo(name="d", fqcn="com.Spring", scope="singleton")}
        source, bean = merge_beans(
            [("spring", spring), ("jsf", jsf), ("jsf-annotation", ann)]
        )["d"]
        assert (source, bean.fqcn) == ("jsf", "com.Xml")

    def test_argument_order_does_not_decide(self):
        jsf = {"d": BeanInfo(name="d", fqcn="com.Xml", scope="session")}
        spring = {"d": BeanInfo(name="d", fqcn="com.Spring", scope="singleton")}
        assert (
            merge_beans([("jsf", jsf), ("spring", spring)])["d"]
            == merge_beans([("spring", spring), ("jsf", jsf)])["d"]
        )

    def test_non_colliding_beans_merged(self):
        jsf = {"a": BeanInfo(name="a", fqcn="com.A", scope="request")}
        ann = {"b": BeanInfo(name="b", fqcn="com.B", scope="request")}
        spring = {"c": BeanInfo(name="c", fqcn="com.C", scope="singleton")}
        result = merge_beans(
            [("jsf", jsf), ("jsf-annotation", ann), ("spring", spring)]
        )
        assert set(result) == {"a", "b", "c"}

    def test_empty_inputs(self):
        assert merge_beans([]) == {}
        assert merge_beans([("jsf", {}), ("spring", {})]) == {}

    def test_does_not_mutate_input(self):
        jsf = {"a": BeanInfo(name="a", fqcn="com.A", scope="request")}
        jsf_copy = dict(jsf)
        merge_beans([("jsf", jsf)])
        assert jsf == jsf_copy


class TestFindCollisions:
    """A name declared by more than one source, with the sources and the winner named."""

    def test_no_collision(self):
        jsf = {"a": BeanInfo(name="a", fqcn="com.A", scope="request")}
        spring = {"b": BeanInfo(name="b", fqcn="com.B", scope="singleton")}
        assert find_collisions([("jsf", jsf), ("spring", spring)]) == []

    def test_two_way_collision_records_sources_and_winner(self):
        jsf = {"d": BeanInfo(name="d", fqcn="com.Xml", scope="session")}
        ann = {"d": BeanInfo(name="d", fqcn="com.Ann", scope="request")}
        assert find_collisions([("jsf-annotation", ann), ("jsf", jsf)]) == [
            {"name": "d", "sources": ["jsf", "jsf-annotation"], "winner": "jsf"}
        ]

    def test_three_way_collision(self):
        b = BeanInfo(name="d", fqcn="com.D", scope="request")
        result = find_collisions(
            [("spring", {"d": b}), ("jsf-annotation", {"d": b}), ("jsf", {"d": b})]
        )
        assert result[0]["sources"] == ["jsf", "jsf-annotation", "spring"]
        assert result[0]["winner"] == "jsf"

    def test_collisions_sorted_by_name(self):
        b = BeanInfo(name="x", fqcn="com.X", scope="request")
        result = find_collisions(
            [("jsf", {"z": b, "a": b}), ("spring", {"z": b, "a": b})]
        )
        assert [c["name"] for c in result] == ["a", "z"]


class TestBuildOutput:
    """build_output produces the registry JSON schema."""

    def _merged(self, sources):
        return merge_beans(sources)

    def test_output_has_beans_and_metadata(self):
        jsf = {"foo": BeanInfo(name="foo", fqcn="com.Foo", scope="session")}
        sources = [("jsf", jsf)]
        out = build_output(
            merged=self._merged(sources),
            sources=sources,
            collisions=[],
            web_xml_path="WEB-INF/web.xml",
            faces_config_path="WEB-INF/faces-config.xml",
            spring_config_paths=[],
            source_root_paths=[],
        )
        assert set(out) == {"beans", "metadata"}

    def test_bean_entry_has_fqcn_scope_source(self):
        jsf = {"foo": BeanInfo(name="foo", fqcn="com.Foo", scope="session")}
        sources = [("jsf", jsf)]
        out = build_output(
            merged=self._merged(sources),
            sources=sources,
            collisions=[],
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=[],
            source_root_paths=[],
        )
        assert out["beans"]["foo"] == {
            "fqcn": "com.Foo",
            "scope": "session",
            "source": "jsf",
        }

    def test_annotation_bean_is_tagged_jsf_annotation(self):
        ann = {"bar": BeanInfo(name="bar", fqcn="com.Bar", scope="request")}
        sources = [("jsf-annotation", ann)]
        out = build_output(
            merged=self._merged(sources),
            sources=sources,
            collisions=[],
            web_xml_path="w.xml",
            faces_config_path="",
            spring_config_paths=[],
            source_root_paths=["/src"],
        )
        assert out["beans"]["bar"]["source"] == "jsf-annotation"

    def test_counts_are_per_source_before_merging(self):
        jsf = {"d": BeanInfo(name="d", fqcn="com.Xml", scope="session")}
        ann = {"d": BeanInfo(name="d", fqcn="com.Ann", scope="request")}
        sources = [("jsf", jsf), ("jsf-annotation", ann)]
        out = build_output(
            merged=self._merged(sources),
            sources=sources,
            collisions=find_collisions(sources),
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=[],
            source_root_paths=["/src"],
        )
        assert out["metadata"]["counts"] == {"jsf": 1, "jsf-annotation": 1}
        assert len(out["beans"]) == 1

    def test_collisions_carried_through(self):
        jsf = {"d": BeanInfo(name="d", fqcn="com.Xml", scope="session")}
        ann = {"d": BeanInfo(name="d", fqcn="com.Ann", scope="request")}
        sources = [("jsf", jsf), ("jsf-annotation", ann)]
        out = build_output(
            merged=self._merged(sources),
            sources=sources,
            collisions=find_collisions(sources),
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=[],
            source_root_paths=["/src"],
        )
        assert out["metadata"]["collision_count"] == 1
        assert out["metadata"]["collisions"][0]["winner"] == "jsf"

    def test_source_roots_recorded_when_given(self):
        sources = [("jsf-annotation", {})]
        out = build_output(
            merged={},
            sources=sources,
            collisions=[],
            web_xml_path="",
            faces_config_path="",
            spring_config_paths=[],
            source_root_paths=["/a", "/b"],
        )
        assert out["metadata"]["source_roots"] == ["/a", "/b"]

    def test_source_roots_omitted_when_absent(self):
        out = build_output(
            merged={},
            sources=[],
            collisions=[],
            web_xml_path="w.xml",
            faces_config_path="f.xml",
            spring_config_paths=[],
            source_root_paths=[],
        )
        assert "source_roots" not in out["metadata"]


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

    def test_no_configs_found_exits_with_nothing_to_register(
        self, tmp_path, monkeypatch
    ):
        """Its own status, not 1: the downstream trace pipeline's views stage writes an empty registry on this one
        and stops on every other nonzero code, which is how a crash stays visible."""
        webinf = tmp_path / "WEB-INF"
        webinf.mkdir()
        (webinf / "web.xml").write_text("<web-app/>")
        monkeypatch.setattr(
            "sys.argv",
            ["bean-registry", "--web-xml", str(webinf / "web.xml")],
        )
        with pytest.raises(SystemExit) as exc_info:
            br_main()
        assert exc_info.value.code == NOTHING_TO_REGISTER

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


class TestSourceRootsCli:
    """--source-roots registers annotated beans, and faces-config still overrides them."""

    def _faces_config(self, path, name, fqcn):
        path.write_text(textwrap.dedent(f"""\
                <?xml version="1.0"?>
                <faces-config>
                  <managed-bean>
                    <managed-bean-name>{name}</managed-bean-name>
                    <managed-bean-class>{fqcn}</managed-bean-class>
                    <managed-bean-scope>session</managed-bean-scope>
                  </managed-bean>
                </faces-config>
            """))

    def _web_xml(self, web_inf, faces_config_name):
        (web_inf / "web.xml").write_text(textwrap.dedent(f"""\
                <?xml version="1.0"?>
                <web-app>
                  <context-param>
                    <param-name>javax.faces.CONFIG_FILES</param-name>
                    <param-value>/WEB-INF/{faces_config_name}</param-value>
                  </context-param>
                </web-app>
            """))

    def _annotated(self, src, rel, body):
        path = src / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(body))

    def test_annotated_bean_reaches_the_registry(self, tmp_path, monkeypatch, capsys):
        web_inf = tmp_path / "WebContent" / "WEB-INF"
        web_inf.mkdir(parents=True)
        self._faces_config(web_inf / "faces-config.xml", "xmlBean", "com.XmlBean")
        self._web_xml(web_inf, "faces-config.xml")
        src = tmp_path / "src"
        self._annotated(
            src,
            "com/AnnBean.java",
            """\
            package com;

            @ManagedBean(name = "annBean")
            @SessionScoped
            public class AnnBean {
            }
        """,
        )
        out = tmp_path / "beans.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "bean-registry",
                "--web-xml",
                str(web_inf / "web.xml"),
                "--source-roots",
                str(src),
                "--output",
                str(out),
            ],
        )
        br_main()
        data = json.loads(out.read_text())
        assert data["beans"]["annBean"] == {
            "fqcn": "com.AnnBean",
            "scope": "session",
            "source": "jsf-annotation",
        }
        assert data["beans"]["xmlBean"]["source"] == "jsf"
        assert data["metadata"]["counts"] == {
            "jsf": 1,
            "jsf-annotation": 1,
            "spring": 0,
        }

    def test_faces_config_overrides_the_annotation(self, tmp_path, monkeypatch):
        web_inf = tmp_path / "WebContent" / "WEB-INF"
        web_inf.mkdir(parents=True)
        self._faces_config(web_inf / "faces-config.xml", "dup", "com.FromXml")
        self._web_xml(web_inf, "faces-config.xml")
        src = tmp_path / "src"
        self._annotated(
            src,
            "com/Dup.java",
            """\
            package com;

            @ManagedBean(name = "dup")
            @RequestScoped
            public class Dup {
            }
        """,
        )
        out = tmp_path / "beans.json"
        monkeypatch.setattr(
            "sys.argv",
            [
                "bean-registry",
                "--web-xml",
                str(web_inf / "web.xml"),
                "--source-roots",
                str(src),
                "--output",
                str(out),
            ],
        )
        br_main()
        data = json.loads(out.read_text())
        assert data["beans"]["dup"]["fqcn"] == "com.FromXml"
        assert data["beans"]["dup"]["source"] == "jsf"
        assert data["metadata"]["collisions"] == [
            {"name": "dup", "sources": ["jsf", "jsf-annotation"], "winner": "jsf"}
        ]

    def test_source_roots_alone_is_enough(self, tmp_path, monkeypatch):
        src = tmp_path / "src"
        self._annotated(
            src,
            "com/Only.java",
            """\
            package com;

            @ManagedBean(name = "only")
            public class Only {
            }
        """,
        )
        out = tmp_path / "beans.json"
        monkeypatch.setattr(
            "sys.argv",
            ["bean-registry", "--source-roots", str(src), "--output", str(out)],
        )
        br_main()
        data = json.loads(out.read_text())
        assert data["beans"]["only"]["source"] == "jsf-annotation"

    def test_no_inputs_at_all_still_exits_nothing_to_register(
        self, tmp_path, monkeypatch
    ):
        """--source-roots is what usually keeps this branch out of reach; without it, and with
        nothing in the web.xml either, there is genuinely nothing to register."""
        web_inf = tmp_path / "WEB-INF"
        web_inf.mkdir(parents=True)
        (web_inf / "web.xml").write_text('<?xml version="1.0"?><web-app/>')
        monkeypatch.setattr(
            "sys.argv", ["bean-registry", "--web-xml", str(web_inf / "web.xml")]
        )
        with pytest.raises(SystemExit) as exc:
            br_main()
        assert exc.value.code == NOTHING_TO_REGISTER
