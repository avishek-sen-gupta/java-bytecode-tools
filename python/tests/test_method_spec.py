"""Tests for method_spec — one self-contained string naming one method, as buildcg's --from."""

import pytest

from org.mojo.tools.method_spec import (
    MethodSpec,
    SpecForm,
    parse_method_spec,
    resolve_method_spec,
)

FOO = "<com.example.A: void foo()>"
FOO_INT = "<com.example.A: int foo(int)>"
BAR = "<com.example.A: void bar()>"
LAMBDA = "<com.example.A: void lambda$bar$0()>"
OTHER_FOO = "<com.example.B: void foo()>"
FOOBAR = "<com.example.A: void foobar()>"

METHOD_LINES = {
    FOO: {"line_start": 10, "line_end": 20},
    BAR: {"line_start": 30, "line_end": 40},
    LAMBDA: {"line_start": 33, "line_end": 35},
    OTHER_FOO: {"line_start": 10, "line_end": 20},
}


class TestParseMethodSpec:
    def test_signature_form_keeps_the_signature_whole(self):
        assert parse_method_spec(FOO) == MethodSpec(
            form=SpecForm.SIGNATURE, text=FOO, signature=FOO
        )

    def test_signature_is_decided_before_line_so_its_colons_are_not_split(self):
        spec = parse_method_spec("<com.example.A: int foo(int)>")
        assert spec.form == SpecForm.SIGNATURE
        assert spec.line == 0

    def test_class_and_method_form(self):
        assert parse_method_spec("com.example.A#foo") == MethodSpec(
            form=SpecForm.CLASS_AND_METHOD,
            text="com.example.A#foo",
            class_name="com.example.A",
            method_name="foo",
        )

    def test_class_and_line_form(self):
        assert parse_method_spec("com.example.A:42") == MethodSpec(
            form=SpecForm.CLASS_AND_LINE,
            text="com.example.A:42",
            class_name="com.example.A",
            line=42,
        )

    def test_nested_class_names_survive_both_forms(self):
        assert parse_method_spec("com.example.A$Inner#run").class_name == (
            "com.example.A$Inner"
        )
        assert parse_method_spec("com.example.A$Inner:7").class_name == (
            "com.example.A$Inner"
        )

    @pytest.mark.parametrize(
        "text",
        [
            "com.example.A",
            "#foo",
            "com.example.A#",
            ":42",
            "com.example.A:",
            "com.example.A:4x",
            "com.example.A:-3",
            "",
        ],
    )
    def test_malformed_spec_is_rejected_with_the_accepted_forms(self, text):
        with pytest.raises(ValueError) as exc_info:
            parse_method_spec(text)
        message = str(exc_info.value)
        assert f"'{text}'" in message
        assert "'C#methodName'" in message and "'C:lineNumber'" in message


class TestResolveMethodSpec:
    ALL_SIGS = frozenset({FOO, BAR, LAMBDA, OTHER_FOO, FOOBAR})

    def _resolve(self, text, all_sigs=ALL_SIGS, method_lines=METHOD_LINES):
        return resolve_method_spec(parse_method_spec(text), all_sigs, method_lines)

    def test_signature_present_in_graph_resolves_to_itself(self):
        assert self._resolve(BAR) == BAR

    def test_signature_absent_from_graph_resolves_to_empty(self):
        assert self._resolve("<com.example.A: void missing()>") == ""

    def test_class_and_method_matches_only_that_class_and_exact_name(self):
        assert self._resolve("com.example.A#foo") == FOO
        assert self._resolve("com.example.B#foo") == OTHER_FOO
        assert self._resolve("com.example.A#oobar") == ""

    def test_class_and_method_absent_resolves_to_empty(self):
        assert self._resolve("com.example.Missing#foo") == ""
        assert self._resolve("com.example.A#missing") == ""

    def test_overloaded_method_name_is_reported_not_guessed(self):
        with pytest.raises(ValueError) as exc_info:
            self._resolve("com.example.A#foo", all_sigs=frozenset({FOO, FOO_INT}))
        message = str(exc_info.value)
        assert "com.example.A#foo" in message
        assert FOO in message and FOO_INT in message

    def test_line_resolves_to_the_method_whose_body_spans_it(self):
        assert self._resolve("com.example.A:10") == FOO
        assert self._resolve("com.example.A:15") == FOO
        assert self._resolve("com.example.A:20") == FOO
        assert self._resolve("com.example.B:15") == OTHER_FOO

    def test_line_inside_a_lambda_resolves_to_the_innermost_body(self):
        assert self._resolve("com.example.A:31") == BAR
        assert self._resolve("com.example.A:34") == LAMBDA

    def test_line_outside_every_body_resolves_to_empty(self):
        assert self._resolve("com.example.A:25") == ""
        assert self._resolve("com.example.Missing:15") == ""

    def test_line_ignores_a_method_with_no_recorded_lines(self):
        assert self._resolve("com.example.A:15", method_lines={}) == ""

    def test_two_bodies_spanning_exactly_the_same_lines_are_reported(self):
        twin = "<com.example.A: void twin()>"
        with pytest.raises(ValueError) as exc_info:
            self._resolve(
                "com.example.A:15",
                all_sigs=frozenset({FOO, twin}),
                method_lines={FOO: METHOD_LINES[FOO], twin: METHOD_LINES[FOO]},
            )
        message = str(exc_info.value)
        assert FOO in message and twin in message

    def test_does_not_mutate_input(self):
        method_lines = {k: dict(v) for k, v in METHOD_LINES.items()}
        snapshot = {k: dict(v) for k, v in method_lines.items()}
        self._resolve("com.example.A:34", method_lines=method_lines)
        assert method_lines == snapshot
