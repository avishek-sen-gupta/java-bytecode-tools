"""Tests for trace_project: wiring source constructs onto a trace-walk invocation graph."""

import pytest
from pathlib import Path

from org.mojo.tools.trace_project import (
    constructs_for_method,
    descriptor_params,
    project_lines,
    project_node,
    source_path,
)
from org.mojo.tools.trace_stream import (
    EdgeKind,
    NodeKind,
    edge_line,
    node_line,
    read_records,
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

PLAIN_SRC = (
    "package demo;\n"
    "class C {\n"
    "  int plain(int x) {\n"
    "    return x + 1;\n"
    "  }\n"
    "}\n"
)

METHOD = {"cls": "demo.C", "method": "m", "desc": "(I)V"}
PLAIN_METHOD = {"cls": "demo.C", "method": "plain", "desc": "(I)I"}
BRANCH_ITEM = {"what": "branch", "line": 4, "site": 0, "taken": False, "targetLine": 6}


@pytest.fixture
def source_dir(tmp_path):
    pkg = tmp_path / "demo"
    pkg.mkdir()
    (pkg / "C.java").write_text(SRC + "\n" + PLAIN_SRC)
    return tmp_path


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


class TestProjectNode:
    def test_an_invocation_gains_a_decision_per_construct(self, source_dir):
        node = {
            "n": "inv",
            "id": 1,
            "depth": 0,
            "method": METHOD,
            "file": "C.java",
            "exitKind": "normal",
            "body": [
                {
                    "what": "branch",
                    "line": 4,
                    "site": 0,
                    "taken": False,
                    "targetLine": 6,
                }
            ],
        }

        projected = project_node(node, (Path(source_dir),))

        assert projected["sourceMissing"] is False
        assert [(d["kind"], d["text"], d["taken"]) for d in projected["decisions"]] == [
            ("if", "x > 0", ["then"])
        ]

    def test_a_method_with_no_source_is_marked_rather_than_dropped(self, tmp_path):
        node = {
            "n": "inv",
            "id": 1,
            "depth": 0,
            "method": METHOD,
            "file": "",
            "exitKind": "normal",
            "body": [],
        }

        projected = project_node(node, (tmp_path,))

        assert projected["sourceMissing"] is True
        assert projected["decisions"] == []
        assert projected["method"]["method"] == "m"

    def test_a_branch_taken_yields_skip(self, source_dir):
        node = {
            "n": "inv",
            "id": 1,
            "depth": 0,
            "method": METHOD,
            "file": "C.java",
            "exitKind": "normal",
            "body": [
                {"what": "branch", "line": 4, "site": 0, "taken": True, "targetLine": 6}
            ],
        }

        projected = project_node(node, (Path(source_dir),))

        assert projected["decisions"][0]["taken"] == ["skip"]


class TestSourcePath:
    def test_the_class_name_is_tried_before_the_bare_file_name(self, tmp_path):
        pkg = tmp_path / "demo"
        pkg.mkdir()
        (pkg / "C.java").write_text(SRC)

        found = source_path("demo.C", {"demo.C": "C.java"}, (tmp_path,))

        assert found == pkg / "C.java"

    def test_an_unknown_class_yields_no_path(self, tmp_path):
        assert source_path("demo.Absent", {}, (tmp_path,)).name == ""


class TestConstructsForMethod:
    """`constructs_for_method` returns (found, constructs) so emptiness can be distinguished."""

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

    def test_a_branch_free_method_is_found_with_empty_constructs(self, tmp_path):
        found, constructs = constructs_for_method(
            ("demo.C", "m", "(I)I"), "C.java", self._dirs(tmp_path)
        )

        assert found is True
        assert constructs == ()

    def test_an_unreadable_source_is_not_found(self, tmp_path):
        found, constructs = constructs_for_method(
            ("demo.Absent", "m", "()V"), "", (tmp_path,)
        )

        assert found is False
        assert constructs == ()


class TestProjectLines:
    def test_projects_an_invocation_node_and_leaves_edges_alone(self, source_dir):
        lines = [
            node_line(
                NodeKind.INVOCATION,
                2,
                {
                    "depth": 1,
                    "method": METHOD,
                    "file": "C.java",
                    "exitKind": "normal",
                    "body": [BRANCH_ITEM],
                },
            ),
            edge_line(EdgeKind.CALL, 1, 2, 0),
        ]
        out = list(read_records(project_lines(lines, (Path(source_dir),))))
        assert out[0]["decisions"][0]["taken"] == ["then"]
        assert out[0]["sourceMissing"] is False
        assert out[1] == {"e": "call", "from": 1, "to": 2, "slot": 0}

    def test_a_branch_free_method_is_not_source_missing(self, source_dir):
        lines = [
            node_line(
                NodeKind.INVOCATION,
                1,
                {
                    "depth": 0,
                    "method": PLAIN_METHOD,
                    "file": "C.java",
                    "exitKind": "normal",
                    "body": [{"what": "step", "line": 8, "site": 0}],
                },
            )
        ]
        out = list(read_records(project_lines(lines, (Path(source_dir),))))
        assert (out[0]["sourceMissing"], out[0]["decisions"]) == (False, [])

    def test_an_unreadable_source_is_source_missing(self, tmp_path):
        lines = [
            node_line(
                NodeKind.INVOCATION,
                1,
                {
                    "depth": 0,
                    "method": {"cls": "demo.Absent", "method": "m", "desc": "()V"},
                    "file": "",
                    "exitKind": "normal",
                    "body": [],
                },
            )
        ]
        out = list(read_records(project_lines(lines, (tmp_path,))))
        assert out[0]["sourceMissing"] is True

    def test_a_payload_node_passes_through_untouched(self, source_dir):
        sql = node_line(
            NodeKind.SQL, 1, {"line": 30, "method": "q", "text": "select 1"}
        )
        assert list(project_lines([sql], (Path(source_dir),))) == [sql]

    def test_is_lazy(self, source_dir):
        pulled = []

        def lines():
            for node_id in (1, 2):
                pulled.append(node_id)
                yield node_line(
                    NodeKind.INVOCATION,
                    node_id,
                    {
                        "depth": 0,
                        "method": METHOD,
                        "file": "C.java",
                        "exitKind": "normal",
                        "body": [],
                    },
                )

        stream = project_lines(lines(), (Path(source_dir),))
        next(stream)
        assert pulled == [1]
