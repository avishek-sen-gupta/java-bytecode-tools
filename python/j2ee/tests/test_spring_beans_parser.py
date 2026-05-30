"""TDD tests for U2 parse-spring-beans — property extraction from Spring XML.

Tests use permanent fixture files in fixtures/ and drive the implementation of:
- BeanInfo.properties field (dict of property name -> {value: ...} or {ref: ...})
- BeanInfo.autowire field
- SpringBeanResolver extended to extract <property> children and autowire attribute
- parse_spring_beans() function returning the CLI output schema
"""

import copy
import json
import tempfile
from pathlib import Path

import pytest

from org.mojo.tools.j2ee.jspmap.protocols import BeanInfo
from org.mojo.tools.j2ee.jspmap.spring_bean_map import SpringBeanResolver
from org.mojo.tools.j2ee.spring_beans_parser import (
    _split_properties,
    parse_spring_beans,
)

FIXTURES = Path(__file__).parent / "fixtures"


class TestBeanInfoProperties:
    def test_bean_info_has_properties_field(self):
        b = BeanInfo(name="x", fqcn="a.b.C", scope="singleton")
        assert hasattr(b, "properties")
        assert b.properties == {}

    def test_bean_info_has_autowire_field(self):
        b = BeanInfo(name="x", fqcn="a.b.C", scope="singleton")
        assert hasattr(b, "autowire")
        assert b.autowire == ""


class TestSpringBeanResolverProperties:
    def test_parses_property_value(self):
        resolver = SpringBeanResolver()
        result = resolver.resolve(FIXTURES / "applicationContext-basic.xml")
        props = result["userService"].properties
        assert "serviceUrl" in props
        assert props["serviceUrl"] == {
            "value": "${um.serverName}/app/remoting/userService"
        }

    def test_parses_property_ref(self):
        resolver = SpringBeanResolver()
        result = resolver.resolve(FIXTURES / "applicationContext-basic.xml")
        props = result["userService"].properties
        assert "httpInvokerRequestExecutor" in props
        assert props["httpInvokerRequestExecutor"] == {"ref": "httpParamObject"}

    def test_parses_property_value_on_plain_bean(self):
        resolver = SpringBeanResolver()
        result = resolver.resolve(FIXTURES / "applicationContext-basic.xml")
        props = result["httpParamObject"].properties
        assert "timeout" in props
        assert props["timeout"] == {"value": "30000"}

    def test_autowire_attribute_preserved(self):
        resolver = SpringBeanResolver()
        result = resolver.resolve(FIXTURES / "applicationContext-with-autowire.xml")
        assert result["userManager"].autowire == "byName"

    def test_no_autowire_defaults_to_empty(self):
        resolver = SpringBeanResolver()
        result = resolver.resolve(FIXTURES / "applicationContext-basic.xml")
        assert result["userService"].autowire == ""

    def test_follows_import_directive(self):
        resolver = SpringBeanResolver()
        result = resolver.resolve(FIXTURES / "applicationContext-import.xml")
        assert "importedService" in result
        assert "localBean" in result

    def test_does_not_mutate_input_fixture(self):
        resolver = SpringBeanResolver()
        path = FIXTURES / "applicationContext-basic.xml"
        content_before = path.read_text()
        resolver.resolve(path)
        assert path.read_text() == content_before


class TestParseSpringBeans:
    def test_output_has_beans_key(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        assert "beans" in out

    def test_bean_fqcn_in_output(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        assert out["beans"]["userService"]["fqcn"] == (
            "org.springframework.remoting.httpinvoker.HttpInvokerProxyFactoryBean"
        )

    def test_bean_scope_in_output(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        assert out["beans"]["userService"]["scope"] == "singleton"

    def test_bean_framework_is_spring(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        assert out["beans"]["userService"]["framework"] == "spring"

    def test_ref_property_in_wiring(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        wiring = out["beans"]["userService"]["wiring"]
        assert "httpParamObject" in wiring
        assert wiring["httpParamObject"] == {
            "source": "explicit",
            "via": '<property ref="httpParamObject"/>',
        }

    def test_wiring_keyed_by_ref_target_not_property_name(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
<beans xmlns="http://www.springframework.org/schema/beans"
       xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
       xsi:schemaLocation="http://www.springframework.org/schema/beans
         http://www.springframework.org/schema/beans/spring-beans.xsd">
    <bean id="myBean" class="com.example.MyBean" scope="singleton">
        <property name="executorService" ref="threadPoolExecutor"/>
    </bean>
</beans>"""
        with tempfile.NamedTemporaryFile(suffix=".xml", mode="w", delete=False) as f:
            f.write(xml)
            tmp_path = Path(f.name)
        out = parse_spring_beans(tmp_path)
        wiring = out["beans"]["myBean"]["wiring"]
        assert "threadPoolExecutor" in wiring
        assert "executorService" not in wiring
        assert wiring["threadPoolExecutor"] == {
            "source": "explicit",
            "via": '<property ref="threadPoolExecutor"/>',
        }

    def test_does_not_mutate_input(self):
        props = {"svc": {"ref": "serviceBean"}}
        original = copy.deepcopy(props)
        _split_properties(props, "")
        assert props == original

    def test_value_property_in_metadata(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        metadata = out["beans"]["userService"]["metadata"]
        assert metadata["serviceInterface"] == {
            "value": "com.example.ejb.um.IUserServiceFacade"
        }

    def test_autowire_in_metadata(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-with-autowire.xml")
        assert out["beans"]["userManager"]["metadata"]["autowire"] == "byName"

    def test_no_class_key_in_output(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        assert "class" not in out["beans"]["userService"]

    def test_no_properties_key_in_output(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        assert "properties" not in out["beans"]["userService"]

    def test_output_is_json_serialisable(self):
        out = parse_spring_beans(FIXTURES / "applicationContext-basic.xml")
        assert "userService" in json.dumps(out)
