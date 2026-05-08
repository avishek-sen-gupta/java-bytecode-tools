"""Integration tests for prolog_emit: end-to-end JSON → Prolog text."""

import json
import subprocess
import tempfile
from pathlib import Path

from prolog_extract import extract_combined
from prolog_render import render_fact_base

# === Fixtures ===

SIG_A = "<com.example.app.OrderService: java.lang.String processOrder(int)>"
SIG_B = "<com.example.app.OrderRepository: java.util.List findAll()>"


def _cfg_json():
    return {
        "trace": {
            "class": "com.example.app.OrderService",
            "method": "processOrder",
            "methodSignature": SIG_A,
            "lineStart": 10,
            "lineEnd": 20,
            "sourceLineCount": 11,
            "sourceTrace": [],
            "blocks": [
                {"id": "B0", "stmts": [{"line": 10}]},
                {
                    "id": "B1",
                    "stmts": [{"line": 12, "branch": "x > 0"}],
                    "branchCondition": "x > 0",
                },
            ],
            "edges": [
                {"fromBlock": "B0", "toBlock": "B1"},
                {"fromBlock": "B1", "toBlock": "B0", "label": "T"},
            ],
            "traps": [],
            "children": [
                {
                    "class": "com.example.app.OrderRepository",
                    "method": "findAll",
                    "methodSignature": SIG_B,
                    "lineStart": 30,
                    "lineEnd": 35,
                    "sourceLineCount": 6,
                    "sourceTrace": [],
                    "blocks": [{"id": "B0", "stmts": [{"line": 30}]}],
                    "edges": [],
                    "traps": [],
                    "children": [],
                    "callSiteLine": 15,
                }
            ],
        },
        "refIndex": {},
    }


def _ddg_json():
    return {
        "metadata": {"root": SIG_A, "tool": "ddg-inter-cfg"},
        "calltree": {
            "nodes": [
                {
                    "id": SIG_A,
                    "class_name": "com.example.app.OrderService",
                    "method_name": "processOrder",
                },
                {
                    "id": SIG_B,
                    "class_name": "com.example.app.OrderRepository",
                    "method_name": "findAll",
                },
            ],
            "edges": [{"from": SIG_A, "to": SIG_B}],
        },
        "ddg": {
            "nodes": [
                {
                    "id": f"{SIG_A}#s0",
                    "method": SIG_A,
                    "stmt_id": "s0",
                    "stmt": "i0 := @parameter0: int",
                    "line": -1,
                    "kind": "IDENTITY",
                    "call": {},
                },
                {
                    "id": f"{SIG_A}#s1",
                    "method": SIG_A,
                    "stmt_id": "s1",
                    "stmt": "return x",
                    "line": 20,
                    "kind": "RETURN",
                    "call": {},
                },
            ],
            "edges": [
                {
                    "from": f"{SIG_A}#s0",
                    "to": f"{SIG_A}#s1",
                    "edge_info": {"kind": "LOCAL"},
                },
            ],
        },
    }


# === Integration Tests ===


class TestEndToEnd:
    def test_extract_and_render_produces_valid_prolog(self):
        result = extract_combined(_cfg_json(), _ddg_json())
        text = render_fact_base(result)
        assert "method_id(" in text
        assert "class_id(" in text
        assert "cfg_block(" in text
        assert "identity_stmt(" in text
        assert "data_flows(" in text
        assert "entry_point(" in text

    def test_every_line_ends_with_period(self):
        result = extract_combined(_cfg_json(), _ddg_json())
        text = render_fact_base(result)
        for line in text.strip().split("\n"):
            if line.strip():
                assert line.strip().endswith("."), f"Line missing period: {line}"

    def test_no_none_in_output(self):
        result = extract_combined(_cfg_json(), _ddg_json())
        text = render_fact_base(result)
        assert "None" not in text


class TestCliEntryPoint:
    def test_cli_produces_output_file(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "cfg.json"
            ddg_path = Path(tmpdir) / "ddg.json"
            out_path = Path(tmpdir) / "facts.pl"

            cfg_path.write_text(json.dumps(_cfg_json()))
            ddg_path.write_text(json.dumps(_ddg_json()))

            script = str(Path(__file__).resolve().parent.parent / "prolog_emit.py")
            result = subprocess.run(
                [
                    "uv",
                    "run",
                    "python",
                    script,
                    "--cfg",
                    str(cfg_path),
                    "--ddg",
                    str(ddg_path),
                    "--output",
                    str(out_path),
                ],
                capture_output=True,
                text=True,
            )
            assert result.returncode == 0, f"stderr: {result.stderr}"
            assert out_path.exists()
            content = out_path.read_text()
            assert "method_id(" in content
            assert "entry_point(" in content


class TestPrologEmitWithAst:
    def test_ast_flag_produces_ast_facts(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "cfg.json"
            ddg_path = Path(tmpdir) / "ddg.json"
            ast_path = Path(tmpdir) / "ast.json"
            out_path = Path(tmpdir) / "facts.pl"

            cfg_path.write_text(json.dumps(_cfg_json()))
            ddg_path.write_text(json.dumps(_ddg_json()))
            ast_path.write_text(
                json.dumps(
                    {
                        "classes": [
                            {
                                "class_name": "com.example.Foo",
                                "source_file": "Foo.java",
                                "scoped_by_calltree": True,
                                "nodes": [
                                    {
                                        "id": "n0",
                                        "kind": "class",
                                        "parent": "",
                                        "start_line": 1,
                                        "end_line": 10,
                                        "text": "",
                                        "children": [],
                                    }
                                ],
                                "declarations": {
                                    "fields": [],
                                    "methods": [],
                                    "local_vars": [],
                                },
                                "imports": [],
                            }
                        ],
                        "metadata": {
                            "source_dir": "/src",
                            "calltree_classes": 1,
                            "transitive_classes": 0,
                            "total_classes": 1,
                            "tool": "ast-emit",
                            "version": "0.1.0",
                        },
                    }
                )
            )

            script = str(Path(__file__).resolve().parent.parent / "prolog_emit.py")
            result = subprocess.run(
                [
                    "uv",
                    "run",
                    "python",
                    script,
                    "--cfg",
                    str(cfg_path),
                    "--ddg",
                    str(ddg_path),
                    "--ast",
                    str(ast_path),
                    "--output",
                    str(out_path),
                ],
                capture_output=True,
                text=True,
            )
            assert result.returncode == 0, f"stderr: {result.stderr}"
            content = out_path.read_text()
            assert "ast_node(" in content
            assert "ast_class_decl(" in content

    def test_without_ast_flag_backward_compatible(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_path = Path(tmpdir) / "cfg.json"
            ddg_path = Path(tmpdir) / "ddg.json"
            out_path = Path(tmpdir) / "facts.pl"

            cfg_path.write_text(json.dumps(_cfg_json()))
            ddg_path.write_text(json.dumps(_ddg_json()))

            script = str(Path(__file__).resolve().parent.parent / "prolog_emit.py")
            result = subprocess.run(
                [
                    "uv",
                    "run",
                    "python",
                    script,
                    "--cfg",
                    str(cfg_path),
                    "--ddg",
                    str(ddg_path),
                    "--output",
                    str(out_path),
                ],
                capture_output=True,
                text=True,
            )
            assert result.returncode == 0, f"stderr: {result.stderr}"
            content = out_path.read_text()
            assert "ast_node(" not in content
