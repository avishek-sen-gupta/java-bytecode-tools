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
        _write(
            tmp_path,
            "demo/mb/OrderMB.java",
            """\
            package demo.mb;

            import javax.faces.bean.ManagedBean;
            import javax.faces.bean.SessionScoped;

            @ManagedBean(name = "XYOrderMasterMB")
            @SessionScoped
            public class OrderMB {
            }
        """,
        )
        result = AnnotationBeanResolver([tmp_path]).resolve()
        assert set(result) == {"XYOrderMasterMB"}

    def test_fqcn_is_package_plus_class(self, tmp_path):
        _write(
            tmp_path,
            "demo/mb/OrderMB.java",
            """\
            package demo.mb;

            @ManagedBean(name = "orderMB")
            public class OrderMB {
            }
        """,
        )
        bean = AnnotationBeanResolver([tmp_path]).resolve()["orderMB"]
        assert bean.fqcn == "demo.mb.OrderMB"

    def test_returns_bean_info(self, tmp_path):
        _write(
            tmp_path,
            "A.java",
            """\
            @ManagedBean(name = "a")
            public class A {
            }
        """,
        )
        assert isinstance(AnnotationBeanResolver([tmp_path]).resolve()["a"], BeanInfo)

    def test_name_field_matches_key(self, tmp_path):
        _write(
            tmp_path,
            "A.java",
            """\
            @ManagedBean(name = "aliased")
            public class A {
            }
        """,
        )
        assert AnnotationBeanResolver([tmp_path]).resolve()["aliased"].name == "aliased"


class TestDefaultName:
    def test_no_arguments_decapitalizes_class_name(self, tmp_path):
        _write(
            tmp_path,
            "demo/UploadBean.java",
            """\
            package demo;

            @ManagedBean
            @SessionScoped
            public class UploadBean {
            }
        """,
        )
        result = AnnotationBeanResolver([tmp_path]).resolve()
        assert set(result) == {"uploadBean"}
        assert result["uploadBean"].fqcn == "demo.UploadBean"

    def test_arguments_without_name_decapitalizes_class_name(self, tmp_path):
        _write(
            tmp_path,
            "EagerBean.java",
            """\
            @ManagedBean(eager = true)
            public class EagerBean {
            }
        """,
        )
        assert set(AnnotationBeanResolver([tmp_path]).resolve()) == {"eagerBean"}

    def test_two_leading_capitals_are_left_alone(self, tmp_path):
        """JSF calls java.beans.Introspector.decapitalize, which returns a name whose first two
        characters are both upper case unchanged -- so `URL` stays `URL` rather than becoming
        `uRL`. Every class in the corpus that surfaced this is that shape, and lower-casing the B alone would give it a name
        no view could bind."""
        _write(
            tmp_path,
            "XYValidation.java",
            """\
            @ManagedBean
            public class XYValidation {
            }
        """,
        )
        assert set(AnnotationBeanResolver([tmp_path]).resolve()) == {"XYValidation"}


class TestScope:
    def test_session_scoped(self, tmp_path):
        _write(
            tmp_path,
            "A.java",
            """\
            @ManagedBean(name = "a")
            @SessionScoped
            public class A {
            }
        """,
        )
        assert AnnotationBeanResolver([tmp_path]).resolve()["a"].scope == "session"

    def test_view_scoped(self, tmp_path):
        _write(
            tmp_path,
            "A.java",
            """\
            @ManagedBean(name = "a")
            @ViewScoped
            public class A {
            }
        """,
        )
        assert AnnotationBeanResolver([tmp_path]).resolve()["a"].scope == "view"

    def test_application_scoped(self, tmp_path):
        _write(
            tmp_path,
            "A.java",
            """\
            @ManagedBean(name = "a")
            @ApplicationScoped
            public class A {
            }
        """,
        )
        assert AnnotationBeanResolver([tmp_path]).resolve()["a"].scope == "application"

    def test_no_scope_annotation_defaults_to_request(self, tmp_path):
        _write(
            tmp_path,
            "A.java",
            """\
            @ManagedBean(name = "a")
            public class A {
            }
        """,
        )
        assert AnnotationBeanResolver([tmp_path]).resolve()["a"].scope == "request"

    def test_fully_qualified_scope_annotation(self, tmp_path):
        _write(
            tmp_path,
            "A.java",
            """\
            @ManagedBean(name = "a")
            @javax.faces.bean.SessionScoped
            public class A {
            }
        """,
        )
        assert AnnotationBeanResolver([tmp_path]).resolve()["a"].scope == "session"


class TestWhatIsNotABean:
    def test_commented_out_annotation_registers_nothing(self, tmp_path):
        _write(
            tmp_path,
            "A.java",
            """\
            //@ManagedBean(name = "a")
            public class A {
            }
        """,
        )
        assert AnnotationBeanResolver([tmp_path]).resolve() == {}

    def test_annotation_name_in_a_string_registers_nothing(self, tmp_path):
        _write(
            tmp_path,
            "A.java",
            """\
            public class A {
                String s = "@ManagedBean(name = \\"a\\")";
            }
        """,
        )
        assert AnnotationBeanResolver([tmp_path]).resolve() == {}

    def test_nested_class_is_skipped(self, tmp_path):
        _write(
            tmp_path,
            "Outer.java",
            """\
            @ManagedBean(name = "outer")
            public class Outer {
                @ManagedBean(name = "inner")
                public static class Inner {
                }
            }
        """,
        )
        assert set(AnnotationBeanResolver([tmp_path]).resolve()) == {"outer"}

    def test_unannotated_class_registers_nothing(self, tmp_path):
        _write(
            tmp_path,
            "A.java",
            """\
            @SessionScoped
            public class A {
            }
        """,
        )
        assert AnnotationBeanResolver([tmp_path]).resolve() == {}

    def test_non_java_file_ignored(self, tmp_path):
        (tmp_path / "notes.txt").write_text('@ManagedBean(name = "a")')
        assert AnnotationBeanResolver([tmp_path]).resolve() == {}


class TestWhatIsAmbiguous:
    """The two cases the scan resolves by rule rather than by evidence. Both keep the rule and
    both say so on stderr, which is where this module's other diagnostics go."""

    def test_two_classes_claiming_one_name_warn_and_the_later_file_wins(
        self, tmp_path, capsys
    ):
        """A real case from a production application, renamed: two classes in one package both ask for
        XYPendingIssueMB, and only filename order says which of them gets it."""
        _write(
            tmp_path,
            "com/XYCaseDetails.java",
            """\
            package com;

            @ManagedBean(name = "XYPendingIssueMB")
            public class XYCaseDetails {
            }
        """,
        )
        _write(
            tmp_path,
            "com/XYPendingIssueMB.java",
            """\
            package com;

            @ManagedBean(name = "XYPendingIssueMB")
            public class XYPendingIssueMB {
            }
        """,
        )
        result = AnnotationBeanResolver([tmp_path]).resolve()
        assert result["XYPendingIssueMB"].fqcn == "com.XYPendingIssueMB"
        warning = capsys.readouterr().err
        assert "bean 'XYPendingIssueMB' is declared by two annotated classes" in warning
        assert "'com.XYPendingIssueMB' wins by source-file order" in warning
        assert "'com.XYCaseDetails' is dropped" in warning

    def test_the_same_class_found_under_two_roots_is_not_a_duplicate(
        self, tmp_path, capsys
    ):
        """Nested source roots walk the same file twice. Same name, same class, nothing to warn
        about."""
        _write(
            tmp_path,
            "src/com/A.java",
            """\
            package com;

            @ManagedBean(name = "a")
            public class A {
            }
        """,
        )
        AnnotationBeanResolver([tmp_path, tmp_path / "src"]).resolve()
        assert capsys.readouterr().err == ""

    def test_a_non_literal_name_warns_and_falls_back_to_the_default(
        self, tmp_path, capsys
    ):
        """`name = Consts.NAME` is a name the AST does not hold. The default name stands in for
        it, and is very probably not the name the application binds against."""
        _write(
            tmp_path,
            "p/Foo.java",
            """\
            package p;

            @ManagedBean(name = Consts.NAME)
            public class Foo {
            }
        """,
        )
        assert set(AnnotationBeanResolver([tmp_path]).resolve()) == {"foo"}
        warning = capsys.readouterr().err
        assert "@ManagedBean on 'p.Foo' sets name to 'Consts.NAME'" in warning
        assert "not a string literal" in warning
        assert "using the default name 'foo'" in warning

    def test_a_literal_name_warns_about_nothing(self, tmp_path, capsys):
        _write(
            tmp_path,
            "p/Foo.java",
            """\
            package p;

            @ManagedBean(name = "explicit")
            public class Foo {
            }
        """,
        )
        AnnotationBeanResolver([tmp_path]).resolve()
        assert capsys.readouterr().err == ""


class TestRoots:
    def test_qualified_annotation_name(self, tmp_path):
        _write(
            tmp_path,
            "A.java",
            """\
            @javax.faces.bean.ManagedBean(name = "a")
            public class A {
            }
        """,
        )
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
