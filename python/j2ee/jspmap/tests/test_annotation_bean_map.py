"""Tests for AnnotationBeanResolver."""

import textwrap

from org.mojo.tools.j2ee.jspmap.annotation_bean_map import AnnotationBeanResolver
from org.mojo.tools.j2ee.jspmap.protocols import BeanInfo


def _write(root, rel_path, body):
    path = root / rel_path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(body))
    return path


class TestExplicitName:
    def test_reads_name_attribute(self, tmp_path):
        _write(tmp_path, "demo/mb/OrderMB.java", """\
            package demo.mb;

            import javax.faces.bean.ManagedBean;
            import javax.faces.bean.SessionScoped;

            @ManagedBean(name = "XYOrderMasterMB")
            @SessionScoped
            public class OrderMB {
            }
        """)
        result = AnnotationBeanResolver([tmp_path]).resolve()
        assert set(result) == {"XYOrderMasterMB"}

    def test_fqcn_is_package_plus_class(self, tmp_path):
        _write(tmp_path, "demo/mb/OrderMB.java", """\
            package demo.mb;

            @ManagedBean(name = "orderMB")
            public class OrderMB {
            }
        """)
        bean = AnnotationBeanResolver([tmp_path]).resolve()["orderMB"]
        assert bean.fqcn == "demo.mb.OrderMB"

    def test_returns_bean_info(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @ManagedBean(name = "a")
            public class A {
            }
        """)
        assert isinstance(AnnotationBeanResolver([tmp_path]).resolve()["a"], BeanInfo)

    def test_name_field_matches_key(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @ManagedBean(name = "aliased")
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve()["aliased"].name == "aliased"


class TestDefaultName:
    def test_no_arguments_decapitalizes_class_name(self, tmp_path):
        _write(tmp_path, "demo/UploadBean.java", """\
            package demo;

            @ManagedBean
            @SessionScoped
            public class UploadBean {
            }
        """)
        result = AnnotationBeanResolver([tmp_path]).resolve()
        assert set(result) == {"uploadBean"}
        assert result["uploadBean"].fqcn == "demo.UploadBean"

    def test_arguments_without_name_decapitalizes_class_name(self, tmp_path):
        _write(tmp_path, "EagerBean.java", """\
            @ManagedBean(eager = true)
            public class EagerBean {
            }
        """)
        assert set(AnnotationBeanResolver([tmp_path]).resolve()) == {"eagerBean"}


class TestScope:
    def test_session_scoped(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @ManagedBean(name = "a")
            @SessionScoped
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve()["a"].scope == "session"

    def test_view_scoped(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @ManagedBean(name = "a")
            @ViewScoped
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve()["a"].scope == "view"

    def test_application_scoped(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @ManagedBean(name = "a")
            @ApplicationScoped
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve()["a"].scope == "application"

    def test_no_scope_annotation_defaults_to_request(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @ManagedBean(name = "a")
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve()["a"].scope == "request"

    def test_fully_qualified_scope_annotation(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @ManagedBean(name = "a")
            @javax.faces.bean.SessionScoped
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve()["a"].scope == "session"


class TestWhatIsNotABean:
    def test_commented_out_annotation_registers_nothing(self, tmp_path):
        _write(tmp_path, "A.java", """\
            //@ManagedBean(name = "a")
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve() == {}

    def test_annotation_name_in_a_string_registers_nothing(self, tmp_path):
        _write(tmp_path, "A.java", """\
            public class A {
                String s = "@ManagedBean(name = \\"a\\")";
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve() == {}

    def test_nested_class_is_skipped(self, tmp_path):
        _write(tmp_path, "Outer.java", """\
            @ManagedBean(name = "outer")
            public class Outer {
                @ManagedBean(name = "inner")
                public static class Inner {
                }
            }
        """)
        assert set(AnnotationBeanResolver([tmp_path]).resolve()) == {"outer"}

    def test_unannotated_class_registers_nothing(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @SessionScoped
            public class A {
            }
        """)
        assert AnnotationBeanResolver([tmp_path]).resolve() == {}

    def test_non_java_file_ignored(self, tmp_path):
        (tmp_path / "notes.txt").write_text('@ManagedBean(name = "a")')
        assert AnnotationBeanResolver([tmp_path]).resolve() == {}


class TestRoots:
    def test_qualified_annotation_name(self, tmp_path):
        _write(tmp_path, "A.java", """\
            @javax.faces.bean.ManagedBean(name = "a")
            public class A {
            }
        """)
        assert set(AnnotationBeanResolver([tmp_path]).resolve()) == {"a"}

    def test_two_roots_are_unioned(self, tmp_path):
        one, two = tmp_path / "one", tmp_path / "two"
        _write(one, "A.java", '@ManagedBean(name = "a")\npublic class A {\n}\n')
        _write(two, "B.java", '@ManagedBean(name = "b")\npublic class B {\n}\n')
        assert set(AnnotationBeanResolver([one, two]).resolve()) == {"a", "b"}

    def test_missing_root_is_skipped(self, tmp_path):
        _write(tmp_path, "A.java", '@ManagedBean(name = "a")\npublic class A {\n}\n')
        result = AnnotationBeanResolver([tmp_path, tmp_path / "nope"]).resolve()
        assert set(result) == {"a"}

    def test_no_roots_gives_empty_registry(self, tmp_path):
        assert AnnotationBeanResolver([]).resolve() == {}

    def test_unparseable_file_does_not_abort_the_walk(self, tmp_path):
        _write(tmp_path, "Broken.java", "this is not java {{{")
        _write(tmp_path, "A.java", '@ManagedBean(name = "a")\npublic class A {\n}\n')
        assert set(AnnotationBeanResolver([tmp_path]).resolve()) == {"a"}
