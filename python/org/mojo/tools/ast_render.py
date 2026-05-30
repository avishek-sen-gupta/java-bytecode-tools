"""AST intermediate model → JSON output (pure functions).

Renders an AstOutput model into a JSON string matching the AST JSON schema.
"""

import json

from org.mojo.tools.ast_model import (
    AstClass,
    AstNode,
    AstOutput,
    FieldDecl,
    ImportDecl,
    LocalVarDecl,
    MethodDecl,
    ParamDecl,
)


def render_ast_json(output: AstOutput) -> str:
    """Render an AstOutput model to a JSON string."""
    return json.dumps(_render_output(output), indent=2)


def _render_output(output: AstOutput) -> dict:
    return {
        "classes": [_render_class(c) for c in output.classes],
        "metadata": {
            "source_dir": output.metadata.source_dir,
            "calltree_classes": output.metadata.calltree_classes,
            "transitive_classes": output.metadata.transitive_classes,
            "total_classes": output.metadata.total_classes,
            "tool": "ast-emit",
            "version": "0.1.0",
        },
    }


def _render_class(cls: AstClass) -> dict:
    return {
        "class_name": cls.class_name,
        "source_file": cls.source_file,
        "scoped_by_calltree": cls.scoped_by_calltree,
        "nodes": [_render_node(n) for n in cls.nodes],
        "declarations": {
            "fields": [_render_field(f) for f in cls.declarations.fields],
            "methods": [_render_method(m) for m in cls.declarations.methods],
            "local_vars": [_render_local_var(lv) for lv in cls.declarations.local_vars],
        },
        "imports": [_render_import(i) for i in cls.imports],
    }


def _render_node(node: AstNode) -> dict:
    return {
        "id": node.id,
        "kind": node.kind,
        "parent": node.parent if node.parent else None,
        "start_line": node.start_line,
        "end_line": node.end_line,
        "text": node.text if node.text else None,
        "children": list(node.children),
    }


def _render_field(f: FieldDecl) -> dict:
    return {"name": f.name, "type": f.type_name, "line": f.line}


def _render_param(p: ParamDecl) -> dict:
    return {"index": p.index, "name": p.name, "type": p.type_name, "line": p.line}


def _render_method(m: MethodDecl) -> dict:
    return {
        "name": m.name,
        "return_type": m.return_type,
        "start_line": m.start_line,
        "end_line": m.end_line,
        "params": [_render_param(p) for p in m.params],
    }


def _render_local_var(lv: LocalVarDecl) -> dict:
    return {"method": lv.method, "name": lv.name, "type": lv.type_name, "line": lv.line}


def _render_import(i: ImportDecl) -> dict:
    return {"name": i.name, "static": i.is_static}
