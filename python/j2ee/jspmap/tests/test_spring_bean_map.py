"""Tests for SpringBeanResolver."""

import textwrap

from org.mojo.tools.j2ee.jspmap.protocols import BeanInfo
from org.mojo.tools.j2ee.jspmap.spring_bean_map import SpringBeanResolver

SPRING_BASIC = textwrap.dedent("""\
    <?xml version="1.0"?>
    <beans>
      <bean id="orderDao" class="com.example.dao.HibernateOrderDao" scope="prototype"/>
      <bean id="userService" class="com.example.svc.UserServiceImpl" scope="session"/>
    </beans>
""")

SPRING_DEFAULT_SCOPE = textwrap.dedent("""\
    <?xml version="1.0"?>
    <beans>
      <bean id="orderDao" class="com.example.dao.HibernateOrderDao"/>
    </beans>
""")

SPRING_MISSING_CLASS = textwrap.dedent("""\
    <?xml version="1.0"?>
    <beans>
      <bean id="broken"/>
      <bean id="orderDao" class="com.example.dao.HibernateOrderDao"/>
    </beans>
""")

SPRING_MISSING_ID = textwrap.dedent("""\
    <?xml version="1.0"?>
    <beans>
      <bean class="com.example.dao.OrphanDao"/>
      <bean id="orderDao" class="com.example.dao.HibernateOrderDao"/>
    </beans>
""")

SPRING_NAMESPACED = textwrap.dedent("""\
    <?xml version="1.0"?>
    <beans xmlns="http://www.springframework.org/schema/beans"
           xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
      <bean id="orderDao" class="com.example.dao.HibernateOrderDao" scope="request"/>
    </beans>
""")

SPRING_WITH_CHILDREN = textwrap.dedent("""\
    <?xml version="1.0"?>
    <beans>
      <bean id="orderDao" class="com.example.dao.HibernateOrderDao">
        <property name="sessionFactory" ref="sessionFactory"/>
        <constructor-arg value="foo"/>
      </bean>
    </beans>
""")


class TestSpringBeanResolverBasic:
    def test_parses_two_beans(self, tmp_path):
        config = tmp_path / "app.xml"
        config.write_text(SPRING_BASIC)
        result = SpringBeanResolver([config]).resolve()
        assert set(result.keys()) == {"orderDao", "userService"}

    def test_bean_name_from_id(self, tmp_path):
        config = tmp_path / "app.xml"
        config.write_text(SPRING_BASIC)
        assert SpringBeanResolver([config]).resolve()["orderDao"].name == "orderDao"

    def test_bean_fqcn_from_class(self, tmp_path):
        config = tmp_path / "app.xml"
        config.write_text(SPRING_BASIC)
        assert (
            SpringBeanResolver([config]).resolve()["orderDao"].fqcn
            == "com.example.dao.HibernateOrderDao"
        )

    def test_bean_scope_explicit(self, tmp_path):
        config = tmp_path / "app.xml"
        config.write_text(SPRING_BASIC)
        assert SpringBeanResolver([config]).resolve()["orderDao"].scope == "prototype"
        assert SpringBeanResolver([config]).resolve()["userService"].scope == "session"

    def test_bean_scope_default_singleton(self, tmp_path):
        config = tmp_path / "app.xml"
        config.write_text(SPRING_DEFAULT_SCOPE)
        assert SpringBeanResolver([config]).resolve()["orderDao"].scope == "singleton"

    def test_returns_frozen_bean_info(self, tmp_path):
        config = tmp_path / "app.xml"
        config.write_text(SPRING_BASIC)
        assert isinstance(SpringBeanResolver([config]).resolve()["orderDao"], BeanInfo)

    def test_skips_bean_with_no_class(self, tmp_path, capsys):
        config = tmp_path / "app.xml"
        config.write_text(SPRING_MISSING_CLASS)
        result = SpringBeanResolver([config]).resolve()
        assert "broken" not in result
        assert "orderDao" in result
        assert "broken" in capsys.readouterr().err

    def test_skips_bean_with_no_id(self, tmp_path, capsys):
        config = tmp_path / "app.xml"
        config.write_text(SPRING_MISSING_ID)
        result = SpringBeanResolver([config]).resolve()
        assert len(result) == 1
        assert "orderDao" in result
        assert "OrphanDao" in capsys.readouterr().err

    def test_parses_namespaced_xml(self, tmp_path):
        config = tmp_path / "app.xml"
        config.write_text(SPRING_NAMESPACED)
        result = SpringBeanResolver([config]).resolve()
        assert "orderDao" in result
        assert result["orderDao"].fqcn == "com.example.dao.HibernateOrderDao"
        assert result["orderDao"].scope == "request"

    def test_parses_bean_with_child_elements(self, tmp_path):
        config = tmp_path / "app.xml"
        config.write_text(SPRING_WITH_CHILDREN)
        result = SpringBeanResolver([config]).resolve()
        assert result["orderDao"].fqcn == "com.example.dao.HibernateOrderDao"


class TestSpringBeanResolverImports:
    def test_follows_single_import(self, tmp_path):
        dao_xml = tmp_path / "dao.xml"
        dao_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <bean id="orderDao" class="com.example.dao.HibernateOrderDao"/>
            </beans>
        """))
        main_xml = tmp_path / "app.xml"
        main_xml.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <import resource="dao.xml"/>
              <bean id="orderService" class="com.example.svc.OrderServiceImpl"/>
            </beans>
        """))
        result = SpringBeanResolver([main_xml]).resolve()
        assert set(result.keys()) == {"orderDao", "orderService"}

    def test_follows_nested_imports(self, tmp_path):
        leaf = tmp_path / "leaf.xml"
        leaf.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <bean id="leafBean" class="com.example.Leaf"/>
            </beans>
        """))
        mid = tmp_path / "mid.xml"
        mid.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <import resource="leaf.xml"/>
              <bean id="midBean" class="com.example.Mid"/>
            </beans>
        """))
        root = tmp_path / "root.xml"
        root.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <import resource="mid.xml"/>
              <bean id="rootBean" class="com.example.Root"/>
            </beans>
        """))
        result = SpringBeanResolver([root]).resolve()
        assert set(result.keys()) == {"leafBean", "midBean", "rootBean"}

    def test_deduplicates_imported_files(self, tmp_path):
        shared = tmp_path / "shared.xml"
        shared.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <bean id="sharedBean" class="com.example.Shared"/>
            </beans>
        """))
        root = tmp_path / "root.xml"
        root.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <import resource="shared.xml"/>
              <import resource="shared.xml"/>
            </beans>
        """))
        result = SpringBeanResolver([root]).resolve()
        assert "sharedBean" in result

    def test_handles_circular_imports(self, tmp_path):
        a = tmp_path / "a.xml"
        b = tmp_path / "b.xml"
        a.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <import resource="b.xml"/>
              <bean id="beanA" class="com.example.A"/>
            </beans>
        """))
        b.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <import resource="a.xml"/>
              <bean id="beanB" class="com.example.B"/>
            </beans>
        """))
        result = SpringBeanResolver([a]).resolve()
        assert set(result.keys()) == {"beanA", "beanB"}

    def test_skips_nonexistent_import(self, tmp_path, capsys):
        root = tmp_path / "root.xml"
        root.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <import resource="missing.xml"/>
              <bean id="rootBean" class="com.example.Root"/>
            </beans>
        """))
        result = SpringBeanResolver([root]).resolve()
        assert "rootBean" in result
        assert "missing.xml" in capsys.readouterr().err

    def test_follows_subdirectory_import(self, tmp_path):
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "dao.xml").write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <bean id="subDao" class="com.example.dao.SubDao"/>
            </beans>
        """))
        root = tmp_path / "root.xml"
        root.write_text(textwrap.dedent("""\
            <?xml version="1.0"?>
            <beans>
              <import resource="sub/dao.xml"/>
            </beans>
        """))
        result = SpringBeanResolver([root]).resolve()
        assert "subDao" in result
