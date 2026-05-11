"""reaching-conditions2: per-path reaching conditions from ftrace-intra-slice + IR sidecar.

Pure functional core — all functions are stateless and do not mutate their inputs.
Imperative shell is in main().
"""

import argparse
import json
import sys
from pathlib import Path

from ftrace_src_flat_paths_core import enumerate_block_paths
from ftrace_types import RawBlock, RawBlockEdge


def build_edge_label_index(edges: list[RawBlockEdge]) -> dict[tuple[str, str], str]:
    """Build {(fromBlock, toBlock): label} index. Label is "T", "F", or "" for unlabeled."""
    return {(e["fromBlock"], e["toBlock"]): e.get("label", "") for e in edges}


def build_block_index(blocks: list[RawBlock]) -> dict[str, RawBlock]:
    """Build {block_id: block} index for O(1) lookup."""
    return {b["id"]: b for b in blocks}


def extract_class_from_method_sig(method_sig: str) -> str:
    """Extract FQCN from '<com.example.app.Foo: returnType name(params)>'."""
    return method_sig[1 : method_sig.index(":")]


def render_condition_expr(condition: dict) -> str:
    """Render a Jimple binary condition to 'op1 symbol op2'.

    op1/op2 may be locals (with 'name') or constants (with 'value').
    symbol already includes surrounding spaces (e.g. ' != ').
    """
    op1 = condition["op1"]
    op2 = condition["op2"]
    op1_str = op1.get("name", str(op1.get("value", "")))
    op2_str = op2.get("name", str(op2.get("value", "")))
    return f"{op1_str}{condition['symbol']}{op2_str}"


def render_field_access_jimple(right_op: dict) -> str:
    """Render a Jimple field reference: 'base.<FQCN: type fieldName>'."""
    base_name = right_op["base"]["name"]
    fs = right_op["fieldSignature"]
    fqcn = fs["declClassType"]["fullyQualifiedName"]
    field_type = fs["type"]["fullyQualifiedName"]
    field_name = fs["name"]
    return f"{base_name}.<{fqcn}: {field_type} {field_name}>"


def _render_param_types(param_types: list) -> str:
    return ", ".join(
        t.get("fullyQualifiedName", str(t)) if isinstance(t, dict) else str(t)
        for t in param_types
    )


def render_invoke_jimple(invoke_expr: dict) -> str:
    """Render a Jimple virtual/interface invoke: 'base.<FQCN: retType name(params)>()'."""
    base_name = invoke_expr["base"]["name"]
    ms = invoke_expr["methodSignature"]
    fqcn = ms["declClassType"]["fullyQualifiedName"]
    ret_type = ms["type"]["fullyQualifiedName"]
    method_name = ms["name"]
    params_str = _render_param_types(ms.get("parameterTypes", []))
    return f"{base_name}.<{fqcn}: {ret_type} {method_name}({params_str})>()"
