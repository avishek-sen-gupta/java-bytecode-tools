"""Tests for trace_ast: control-flow constructs read straight from Java source."""

from org.mojo.tools.trace_ast import Construct, constructs_of


def _of(src: str, method: str = "m"):
    return constructs_of(src.encode(), "C", method, ())


class TestConstructs:
    def test_an_if_records_its_condition_and_arm_ranges(self):
        (c,) = _of(
            "class C {\n"
            "  void m(int x) {\n"
            "    if (x > 0) {\n"
            "      a();\n"
            "    } else {\n"
            "      b();\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        assert (c.kind, c.line, c.text) == ("if", 3, "x > 0")
        # Statements, not braces: a jump past an arm is attributed to its closing brace, so a
        # brace-inclusive range makes leaving an arm look like entering it.
        assert c.first == (4, 4)
        assert c.second == (6, 6)

    def test_an_if_without_an_else_has_no_second_arm(self):
        (c,) = _of("class C {\n  void m(int x) {\n    if (x > 0) { a(); }\n  }\n}\n")
        assert c.second == ()

    def test_nesting_is_preserved(self):
        (outer,) = _of(
            "class C {\n"
            "  void m(int x) {\n"
            "    while (x > 0) {\n"
            "      if (x > 5) { a(); }\n"
            "      x--;\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        assert outer.kind == "loop:while"
        assert [c.kind for c in outer.children] == ["if"]
        assert outer.children[0].line == 4

    def test_every_loop_form_is_recognised(self):
        forms = {
            "while (x > 0) { a(); }": ("loop:while", "x > 0"),
            "for (int i = 0; i < x; i++) { a(); }": ("loop:for", "i < x"),
            "for (String s : xs) { a(); }": ("loop:for-each", "xs"),
            "do { a(); } while (x > 0);": ("loop:do", "x > 0"),
        }
        for stmt, (kind, text) in forms.items():
            (c,) = _of("class C {\n  void m(int x) {\n    " + stmt + "\n  }\n}\n")
            assert (c.kind, c.text) == (kind, text), stmt

    def test_a_ternary_is_a_construct_with_two_arms(self):
        (c,) = _of(
            "class C {\n  void m(int x) {\n    int y = x > 0 ? 1 : -1;\n  }\n}\n"
        )
        assert (c.kind, c.line, c.text) == ("ternary", 3, "x > 0")
        assert c.first != () and c.second != ()

    def test_a_switch_records_its_selector(self):
        (c,) = _of(
            "class C {\n"
            "  void m(int k) {\n"
            "    switch (k) {\n      case 1: a(); break;\n      default: b();\n    }\n"
            "  }\n"
            "}\n"
        )
        assert (c.kind, c.line, c.text) == ("switch", 3, "k")

    def test_two_conditions_on_one_line_are_ordered_left_to_right(self):
        # Java evaluates left to right, so source order is the order their branches fire in.
        (outer,) = _of(
            "class C {\n"
            "  void m(int k) {\n"
            "    if (k > 0) { if (k > 10) { a(); } }\n"
            "  }\n"
            "}\n"
        )
        assert outer.text == "k > 0"
        assert outer.children[0].text == "k > 10"
        assert outer.line == outer.children[0].line == 3
        assert outer.column < outer.children[0].column

    def test_a_short_circuit_condition_is_one_construct(self):
        # `a || b` is two branch events but one `if`; the operands are not separate constructs.
        (c,) = _of(
            "class C {\n"
            "  void m(String s) {\n"
            "    if (s == null || s.isEmpty()) { a(); }\n"
            "  }\n"
            "}\n"
        )
        assert c.kind == "if"
        assert c.children == ()
        assert c.operands == 2

    def test_a_simple_condition_has_one_operand(self):
        (c,) = _of("class C {\n  void m(int x) {\n    if (x > 0) { a(); }\n  }\n}\n")
        assert c.operands == 1

    def test_an_overload_is_selected_by_parameter_types(self):
        src = (
            "class C {\n"
            "  void m(String s) { if (s != null) { a(); } }\n"
            "  void m(int i) { while (i > 0) { b(); } }\n"
            "}\n"
        )
        (by_int,) = constructs_of(src.encode(), "C", "m", ("int",))
        assert by_int.kind == "loop:while"
        (by_str,) = constructs_of(src.encode(), "C", "m", ("String",))
        assert by_str.kind == "if"


class TestTryCatch:
    SRC = (
        "class C {\n"
        "  void m(int k) {\n"
        "    try {\n"
        "      a();\n"
        "    } catch (ArithmeticException e) {\n"
        "      b();\n"
        "    } finally {\n"
        "      c();\n"
        "    }\n"
        "  }\n"
        "}\n"
    )

    def test_a_try_carries_its_catches_and_finally_as_children(self):
        (t,) = _of(self.SRC)
        assert (t.kind, t.line) == ("try", 3)
        assert [c.kind for c in t.children] == [
            "catch:ArithmeticException",
            "finally",
        ]

    def test_each_part_spans_its_statements_not_its_braces(self):
        # javac attributes the normal path's jump past a catch to the catch's closing brace, so a
        # range covering the braces would report every catch as having run.
        (t,) = _of(self.SRC)
        catch, finally_ = t.children
        assert t.first == (4, 4)
        assert catch.first == (6, 6)
        assert finally_.first == (8, 8)

    def test_a_try_with_no_finally_has_only_catches(self):
        src = (
            "class C {\n"
            "  void m() {\n"
            "    try { a(); } catch (Exception e) { b(); }\n"
            "  }\n"
            "}\n"
        )
        (t,) = _of(src)
        assert [c.kind for c in t.children] == ["catch:Exception"]

    def test_constructs_inside_the_try_body_are_still_found(self):
        src = (
            "class C {\n"
            "  void m(int k) {\n"
            "    try {\n"
            "      if (k > 0) { a(); }\n"
            "    } catch (Exception e) {\n"
            "      b();\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        (t,) = _of(src)
        assert [c.kind for c in t.children] == ["if", "catch:Exception"]


class TestConditionText:
    def test_a_condition_wrapped_over_lines_is_collapsed(self):
        # Real code wraps long conditions. Raw text would break the rendered layout.
        src = (
            "class C {\n"
            "  void m(String a, String b) {\n"
            "    if (isEmpty(a)\n"
            "\t\t\t|| (isNotEmpty(b)\n"
            "\t\t\t\t\t&& !equals(a, b))) {\n"
            "      x();\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        (c,) = _of(src, "m")
        assert c.text == "isEmpty(a) || (isNotEmpty(b) && !equals(a, b))"
