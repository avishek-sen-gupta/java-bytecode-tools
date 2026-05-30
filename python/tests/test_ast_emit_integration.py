"""Integration tests for ast-emit: calltree JSON + source dir → AST JSON."""

import json
import subprocess
from pathlib import Path

from org.mojo.tools.ast_extract import extract_ast
from org.mojo.tools.ast_render import render_ast_json

FIXTURES = Path(__file__).parent / "fixtures"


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


class TestAstEmitEndToEnd:
    def test_extract_then_render_roundtrip(self):
        calltree = _calltree_for("com.example.SimpleClass")
        output = extract_ast(calltree, FIXTURES)
        json_str = render_ast_json(output)
        parsed = json.loads(json_str)
        assert len(parsed["classes"]) == 1
        assert parsed["classes"][0]["class_name"] == "com.example.SimpleClass"
        assert parsed["metadata"]["tool"] == "ast-emit"

    def test_transitive_roundtrip(self):
        calltree = _calltree_for("com.example.TypeRefs")
        output = extract_ast(calltree, FIXTURES)
        json_str = render_ast_json(output)
        parsed = json.loads(json_str)
        class_names = {c["class_name"] for c in parsed["classes"]}
        assert "com.example.TypeRefs" in class_names
        assert "com.example.DataClass" in class_names

    def test_cli_with_output_file(self, tmp_path):
        calltree_file = tmp_path / "calltree.json"
        calltree_file.write_text(json.dumps(_calltree_for("com.example.SimpleClass")))
        output_file = tmp_path / "ast.json"

        result = subprocess.run(
            [
                "uv",
                "run",
                "python",
                "org/mojo/tools/ast_emit.py",
                "--calltree",
                str(calltree_file),
                "--source-dir",
                str(FIXTURES),
                "--output",
                str(output_file),
            ],
            capture_output=True,
            text=True,
            cwd=str(Path(__file__).parent.parent),
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        parsed = json.loads(output_file.read_text())
        assert len(parsed["classes"]) >= 1

    def test_cli_stdout(self, tmp_path):
        calltree_file = tmp_path / "calltree.json"
        calltree_file.write_text(json.dumps(_calltree_for("com.example.SimpleClass")))

        result = subprocess.run(
            [
                "uv",
                "run",
                "python",
                "org/mojo/tools/ast_emit.py",
                "--calltree",
                str(calltree_file),
                "--source-dir",
                str(FIXTURES),
            ],
            capture_output=True,
            text=True,
            cwd=str(Path(__file__).parent.parent),
        )
        assert result.returncode == 0, f"stderr: {result.stderr}"
        parsed = json.loads(result.stdout)
        assert "classes" in parsed
