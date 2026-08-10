"""Tests for trace_project: wiring source constructs onto a trace-walk invocation tree."""

from pathlib import Path

from org.mojo.tools.trace_project import (
    constructs_for,
    descriptor_params,
    method_keys,
    project_walk,
    source_path,
)

SRC = (
    "package demo;\n"
    "class C {\n"
    "  void m(int x) {\n"
    "    if (x > 0) {\n"
    "      a();\n"
    "    }\n"
    "  }\n"
    "}\n"
)


def _walk(body):
    return {
        "sources": {"demo.C": "C.java"},
        "roots": [
            {
                "method": {"cls": "demo.C", "method": "m", "desc": "(I)V"},
                "exitKind": "normal",
                "body": body,
            }
        ],
    }


class TestDescriptorParams:
    def test_object_parameters_reduce_to_their_simple_name(self):
        assert descriptor_params("(Ljava/lang/String;)Lorg/x/Y;") == ("String",)

    def test_several_parameters_keep_their_order(self):
        assert descriptor_params("(Ljava/util/Optional;Ljava/lang/String;)V") == (
            "Optional",
            "String",
        )

    def test_primitives_use_their_java_names(self):
        assert descriptor_params("(IJZD)V") == ("int", "long", "boolean", "double")

    def test_arrays_report_their_element_type(self):
        assert descriptor_params("([Ljava/lang/String;[I)V") == ("String", "int")

    def test_no_parameters_is_an_empty_tuple(self):
        assert descriptor_params("()V") == ()


class TestMethodKeys:
    def test_callees_are_included(self):
        walk = _walk(
            [
                {
                    "what": "call",
                    "line": 5,
                    "callees": [
                        {
                            "method": {"cls": "demo.C", "method": "a", "desc": "()V"},
                            "exitKind": "normal",
                            "body": [],
                        }
                    ],
                }
            ]
        )
        assert method_keys(walk) == frozenset(
            {("demo.C", "m", "(I)V"), ("demo.C", "a", "()V")}
        )


class TestProjectWalk:
    def _dirs(self, tmp_path: Path) -> tuple[Path, ...]:
        pkg = tmp_path / "demo"
        pkg.mkdir()
        (pkg / "C.java").write_text(SRC)
        return (tmp_path,)

    def test_an_invocation_gains_a_decision_per_construct(self, tmp_path):
        walk = _walk(
            [{"what": "branch", "line": 4, "site": 0, "taken": False, "targetLine": 6}]
        )
        constructs = constructs_for(walk, self._dirs(tmp_path))

        root = project_walk(walk, constructs)["roots"][0]

        assert root["sourceMissing"] is False
        assert [(d["kind"], d["text"], d["taken"]) for d in root["decisions"]] == [
            ("if", "x > 0", ["then"])
        ]

    def test_a_method_with_no_source_is_marked_rather_than_dropped(self, tmp_path):
        walk = _walk([])
        root = project_walk(walk, {})["roots"][0]

        assert root["sourceMissing"] is True
        assert root["decisions"] == []
        assert root["method"]["method"] == "m"

    def test_callees_are_projected_too(self, tmp_path):
        walk = _walk(
            [
                {
                    "what": "call",
                    "line": 5,
                    "callees": [
                        {
                            "method": {"cls": "demo.C", "method": "m", "desc": "(I)V"},
                            "exitKind": "normal",
                            "body": [
                                {
                                    "what": "branch",
                                    "line": 4,
                                    "site": 0,
                                    "taken": True,
                                    "targetLine": 6,
                                }
                            ],
                        }
                    ],
                }
            ]
        )
        constructs = constructs_for(walk, self._dirs(tmp_path))

        callee = project_walk(walk, constructs)["roots"][0]["body"][0]["callees"][0]

        assert callee["decisions"][0]["taken"] == ["skip"]


class TestSourcePath:
    def test_the_class_name_is_tried_before_the_bare_file_name(self, tmp_path):
        pkg = tmp_path / "demo"
        pkg.mkdir()
        (pkg / "C.java").write_text(SRC)

        found = source_path("demo.C", {"demo.C": "C.java"}, (tmp_path,))

        assert found == pkg / "C.java"

    def test_an_unknown_class_yields_no_path(self, tmp_path):
        assert source_path("demo.Absent", {}, (tmp_path,)).name == ""


class TestSourceMissingMeaning:
    """`sourceMissing` means the source could not be read, not that the method is branch-free."""

    STRAIGHT_LINE = (
        "package demo;\n"
        "class C {\n"
        "  int m(int x) {\n"
        "    return x + 1;\n"
        "  }\n"
        "}\n"
    )

    def _dirs(self, tmp_path):
        pkg = tmp_path / "demo"
        pkg.mkdir()
        (pkg / "C.java").write_text(self.STRAIGHT_LINE)
        return (tmp_path,)

    def _walk(self):
        return {
            "sources": {"demo.C": "C.java"},
            "roots": [
                {
                    "method": {"cls": "demo.C", "method": "m", "desc": "(I)I"},
                    "exitKind": "normal",
                    "body": [{"what": "step", "line": 4, "site": 0}],
                }
            ],
        }

    def test_a_method_with_no_constructs_is_not_reported_as_missing_source(
        self, tmp_path
    ):
        walk = self._walk()
        constructs = constructs_for(walk, self._dirs(tmp_path))

        root = project_walk(walk, constructs)["roots"][0]

        assert root["sourceMissing"] is False
        assert root["decisions"] == []

    def test_a_method_whose_source_is_absent_is_reported_as_missing(self, tmp_path):
        walk = self._walk()
        root = project_walk(walk, {})["roots"][0]

        assert root["sourceMissing"] is True
