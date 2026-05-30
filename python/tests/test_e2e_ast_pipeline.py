"""End-to-end test: calltree + source → ast-emit → AST JSON → prolog-emit → Prolog facts."""

import json
import re
from pathlib import Path

from org.mojo.tools.ast_extract import extract_ast
from org.mojo.tools.ast_render import render_ast_json
from org.mojo.tools.prolog_extract import extract_combined
from org.mojo.tools.prolog_render import render_fact_base

FIXTURES = Path(__file__).parent / "fixtures"

SIG = "<com.example.SimpleClass: java.lang.String process(int)>"


def _calltree_for(*classes: str) -> dict:
    nodes = {}
    for cls in classes:
        sig = f"<{cls}: void main()>"
        nodes[sig] = {
            "class": cls,
            "method": "main",
            "methodSignature": sig,
        }
    first_sig = next(iter(nodes))
    return {"nodes": nodes, "calls": [], "metadata": {"root": first_sig}}


def _minimal_cfg_json():
    return {
        "trace": {
            "class": "com.example.SimpleClass",
            "method": "process",
            "methodSignature": SIG,
            "lineStart": 9,
            "lineEnd": 14,
            "sourceTrace": [],
            "blocks": [{"id": "B0", "stmts": [{"line": 9}]}],
            "edges": [],
            "traps": [],
            "children": [],
        },
        "refIndex": {},
    }


def _minimal_ddg_json():
    return {
        "metadata": {"root": SIG, "tool": "ddg-inter-cfg"},
        "calltree": {
            "nodes": [
                {
                    "id": SIG,
                    "class_name": "com.example.SimpleClass",
                    "method_name": "process",
                }
            ],
            "edges": [],
        },
        "ddg": {
            "nodes": [
                {
                    "id": f"{SIG}#s0",
                    "method": SIG,
                    "stmt_id": "s0",
                    "stmt": "i0 := @parameter0: int",
                    "line": -1,
                    "kind": "IDENTITY",
                    "call": {},
                },
            ],
            "edges": [],
        },
    }


class TestE2eAstPipeline:
    def test_full_pipeline(self):
        # Phase 1: ast-emit
        calltree = _calltree_for("com.example.SimpleClass")
        ast_output = extract_ast(calltree, FIXTURES)
        ast_json_str = render_ast_json(ast_output)
        ast_json = json.loads(ast_json_str)

        # Verify AST JSON structure
        assert len(ast_json["classes"]) >= 1
        assert ast_json["classes"][0]["class_name"] == "com.example.SimpleClass"

        # Phase 2: prolog-emit with --ast
        fact_base = extract_combined(_minimal_cfg_json(), _minimal_ddg_json(), ast_json)
        prolog_text = render_fact_base(fact_base)

        # Verify AST facts appear in Prolog output
        assert "ast_node(" in prolog_text
        assert "ast_class_decl(" in prolog_text
        assert "ast_method_decl(" in prolog_text

        # Verify existing CFG facts still present
        assert "method_id(" in prolog_text

    def test_transitive_classes_in_pipeline(self):
        calltree = _calltree_for("com.example.TypeRefs")
        ast_output = extract_ast(calltree, FIXTURES)
        ast_json = json.loads(render_ast_json(ast_output))

        class_names = {c["class_name"] for c in ast_json["classes"]}
        assert "com.example.TypeRefs" in class_names
        assert "com.example.DataClass" in class_names

    def test_ast_facts_have_line_numbers(self):
        calltree = _calltree_for("com.example.ControlFlow")
        ast_output = extract_ast(calltree, FIXTURES)
        ast_json = json.loads(render_ast_json(ast_output))

        fact_base = extract_combined(_minimal_cfg_json(), _minimal_ddg_json(), ast_json)
        prolog_text = render_fact_base(fact_base)

        assert re.search(
            r"ast_node\(", prolog_text
        ), "prolog text must contain ast_node facts"

        # All ast_node facts should have positive line numbers
        for match in re.finditer(
            r"ast_node\((\w+), '[^']+', \w*, (\d+), (\d+)\)\.", prolog_text
        ):
            start = int(match.group(2))
            end = int(match.group(3))
            assert start >= 1
            assert end >= start
