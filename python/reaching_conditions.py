"""reaching-conditions2: per-path reaching conditions from ftrace-intra-slice + IR sidecar.

Pure functional core — all functions are stateless and do not mutate their inputs.
Imperative shell is in main().
"""

import argparse
import json
import logging
import sys
from pathlib import Path

import duckdb
import ijson

from db_index.index_db import StatementRow, stmts_in
from ftrace_src_flat_paths_core import enumerate_block_paths
from ftrace_types import RawBlock, RawBlockEdge


def collect_needed_stmt_ids(cfg_artifact: dict) -> frozenset[str]:
    """Return the set of stmtIds referenced in all blocks of the CFG artifact."""
    blocks = cfg_artifact.get("trace", {}).get("blocks", [])
    return frozenset(
        stmt["stmtId"]
        for block in blocks
        for stmt in block.get("stmts", [])
        if "stmtId" in stmt
    )


def load_ir_sidecar(path: Path, needed_ids: frozenset[str]) -> dict[str, dict]:
    """Stream-parse the IR sidecar JSON, returning only entries in needed_ids.

    Uses ijson to avoid loading the full (potentially multi-GB) file into memory.
    """
    result: dict[str, dict] = {}
    with path.open("rb") as f:
        for key, value in ijson.kvitems(f, ""):
            if key in needed_ids:
                result[key] = value
    return result


def build_edge_label_index(edges: list[RawBlockEdge]) -> dict[tuple[str, str], str]:
    """Build {(fromBlock, toBlock): label} index. Label is "T", "F", or "" for unlabeled."""
    return {
        (e["fromBlock"], e["toBlock"]): e.get("label", "")
        for e in edges
        if e.get("kind") != "drilldown"
    }


def build_block_index(blocks: list[RawBlock]) -> dict[str, dict]:
    """Build {block_id: block} index for O(1) lookup."""
    return {b["id"]: dict(b) for b in blocks}


def extract_class_from_method_sig(method_sig: str) -> str:
    """Extract FQCN from '<com.example.app.Foo: returnType name(params)>'."""
    return method_sig[1 : method_sig.index(":")]


def build_stack_def_index(ir_sidecar: dict[str, dict]) -> dict[str, str]:
    """Build {stack_var_name: rhs_jimple} for JAssignStmts with a $-prefixed LHS.

    Used to substitute stack temporaries with their defining expression when
    rendering condition operands.
    """
    return {
        entry["ast"]["leftOp"]["name"]: entry["jimple"].split(" = ", 1)[1]
        for entry in ir_sidecar.values()
        if entry.get("stmtKind") == "JAssignStmt"
        and entry.get("ast", {}).get("leftOp", {}).get("name", "").startswith("$")
    }


def collect_method_sigs(ir_sidecar: dict[str, dict]) -> frozenset[str]:
    """Return unique methodSignature values from all entries in the IR sidecar."""
    return frozenset(
        entry["methodSignature"]
        for entry in ir_sidecar.values()
        if "methodSignature" in entry
    )


def _stack_var_lhs(row: StatementRow) -> str:
    """Extract $-prefixed LHS name from a JAssignStmt DB row, or '' if not applicable."""
    if row["stmt_kind"] != "JAssignStmt" or not row["ast"]:
        return ""
    return json.loads(row["ast"]).get("leftOp", {}).get("name", "")


def load_stack_def_index_from_db(
    db: duckdb.DuckDBPyConnection, method_sigs: frozenset[str]
) -> dict[str, str]:
    """Build {$var: rhs_jimple} by querying DuckDB for all JAssignStmts in method_sigs.

    Covers stack variable assignments that fall outside the current CFG slice.
    """
    all_rows = [row for sig in method_sigs for row in stmts_in(db, sig)]
    return {
        lhs: row["jimple"].split(" = ", 1)[1]
        for row in all_rows
        for lhs in [_stack_var_lhs(row)]
        if lhs.startswith("$") and " = " in row["jimple"]
    }


def render_condition_expr(
    condition: dict, stack_def_index: dict[str, str] | None = None
) -> str:
    """Render a Jimple binary condition to 'op1 symbol op2'.

    op1/op2 may be locals (with 'name') or constants (with 'value').
    symbol already includes surrounding spaces (e.g. ' != ').
    Stack temporaries ($stack*) are substituted from stack_def_index when present.
    """
    index = stack_def_index or {}
    op1 = condition["op1"]
    op2 = condition["op2"]
    op1_str = index.get(op1.get("name", ""), op1.get("name", str(op1.get("value", ""))))
    op2_str = index.get(op2.get("name", ""), op2.get("name", str(op2.get("value", ""))))
    return f"{op1_str}{condition['symbol']}{op2_str}"


def render_field_access_jimple(
    right_op: dict, stack_def_index: dict[str, str] = {}
) -> str:
    """Render a Jimple field reference: 'base.<FQCN: type fieldName>'.

    base is resolved through stack_def_index when it is a stack temporary.
    """
    raw_base = right_op["base"]["name"]
    base_name = stack_def_index.get(raw_base, raw_base)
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


def render_invoke_jimple(
    invoke_expr: dict, stack_def_index: dict[str, str] = {}
) -> str:
    """Render a Jimple virtual/interface invoke: 'base.<FQCN: retType name(params)>()'.

    base is resolved through stack_def_index when it is a stack temporary.
    """
    raw_base = invoke_expr["base"]["name"]
    base_name = stack_def_index.get(raw_base, raw_base)
    ms = invoke_expr["methodSignature"]
    fqcn = ms["declClassType"]["fullyQualifiedName"]
    ret_type = ms["type"].get("fullyQualifiedName", "void")
    method_name = ms["name"]
    params_str = _render_param_types(ms.get("parameterTypes", []))
    return f"{base_name}.<{fqcn}: {ret_type} {method_name}({params_str})>()"


def conditions_for_stmt(
    ir_entry: dict,
    current_block_id: str,
    next_block_id: str,
    edge_label_index: dict[tuple[str, str], str],
    stack_def_index: dict[str, str] | None = None,
) -> list[dict]:
    """Extract conditions from a single IR sidecar entry.

    Returns zero or more condition dicts. next_block_id is "" for the last block in a path.
    """
    stmt_kind = ir_entry.get("stmtKind", "")
    ast = ir_entry.get("ast", {}) or {}
    source_names = ir_entry.get("sourceNames", {}) or {}
    cls = extract_class_from_method_sig(ir_entry.get("methodSignature", "<: >"))
    line = ir_entry.get("line", 0)

    conditions: list[dict] = []

    # Explicit condition: JIfStmt on a labeled edge
    if stmt_kind == "JIfStmt" and next_block_id:
        label = edge_label_index.get((current_block_id, next_block_id), "")
        if label in ("T", "F"):
            condition_ast = ast.get("condition", {})
            source = condition_ast.get("op1", {}).get("name", "")
            conditions.append(
                {
                    "type": "explicit",
                    "jimple": render_condition_expr(condition_ast, stack_def_index),
                    "source": source,
                    "sourceName": source_names.get(source, source),
                    "polarity": "true" if label == "T" else "false",
                    "class": cls,
                    "line": line,
                }
            )

    # Implicit null: instance field read (base != "this")
    right_op = ast.get("rightOp") or {}
    if (
        stmt_kind == "JAssignStmt"
        and right_op.get("base")
        and right_op.get("fieldSignature")
        and right_op["base"].get("name", "this") != "this"
    ):
        source = right_op["base"]["name"]
        conditions.append(
            {
                "type": "implicit_null",
                "jimple": render_field_access_jimple(right_op, stack_def_index or {}),
                "source": source,
                "sourceName": source_names.get(source, source),
                "polarity": "not_null",
                "class": cls,
                "line": line,
            }
        )

    # Implicit null: virtual/interface invoke (base != "this", not <init>)
    invoke_expr = ast.get("invokeExpr") or {}
    if (
        stmt_kind in ("JAssignStmt", "JInvokeStmt")
        and invoke_expr
        and invoke_expr.get("base")
        and invoke_expr["base"].get("name", "this") != "this"
        and (invoke_expr.get("methodSignature") or {}).get("name") != "<init>"
    ):
        source = invoke_expr["base"]["name"]
        conditions.append(
            {
                "type": "implicit_null",
                "jimple": render_invoke_jimple(invoke_expr, stack_def_index or {}),
                "source": source,
                "sourceName": source_names.get(source, source),
                "polarity": "not_null",
                "class": cls,
                "line": line,
            }
        )

    return conditions


def conditions_for_path(
    path: list[str],
    block_index: dict[str, dict],
    ir_sidecar: dict[str, dict],
    edge_label_index: dict[tuple[str, str], str],
    stack_def_index: dict[str, str] = {},
) -> list[dict]:
    """Extract all conditions along a single CFG path.

    Walks blocks and stmts in path order. Skips stmts without a stmtId or whose
    stmtId is absent from the IR sidecar. stack_def_index substitutes stack
    temporaries; if empty, falls back to building one from ir_sidecar.
    """
    effective_sdi = stack_def_index or build_stack_def_index(ir_sidecar)
    return [
        condition
        for block_pos, block_id in enumerate(path)
        for stmt in block_index.get(block_id, {}).get("stmts", [])
        if stmt.get("stmtId", "") in ir_sidecar
        for condition in conditions_for_stmt(
            ir_sidecar[stmt["stmtId"]],
            block_id,
            path[block_pos + 1] if block_pos + 1 < len(path) else "",
            edge_label_index,
            effective_sdi,
        )
    ]


def extract_conditions(
    cfg_artifact: dict,
    ir_sidecar: dict[str, dict],
    max_paths: int = 0,
    stack_def_index: dict[str, str] = {},
) -> list[dict]:
    """Top-level function: enumerate all paths and extract conditions for each.

    Reads sliceParams.fromLine and sliceParams.toLine from the CFG artifact.
    max_paths: cap on paths explored; 0 means unlimited.
    stack_def_index: pre-built index of stack temporaries; if empty, built from ir_sidecar.
    Returns [] if there are no paths between source and sink.
    """
    slice_params = cfg_artifact.get("sliceParams", {})
    from_line: int = slice_params["fromLine"]
    to_line: int = slice_params["toLine"]
    trace = cfg_artifact.get("trace", {})
    blocks = trace.get("blocks", [])
    edges = trace.get("edges", [])

    paths = enumerate_block_paths(
        blocks, edges, from_line, to_line, max_paths=max_paths
    )
    edge_label_index = build_edge_label_index(edges)
    block_index = build_block_index(blocks)

    return [
        {
            "path_index": i,
            "conditions": conditions_for_path(
                path, block_index, ir_sidecar, edge_label_index, stack_def_index
            ),
        }
        for i, path in enumerate(paths)
    ]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Per-path reaching conditions from an ftrace-intra-slice artifact and IR AST sidecar."
    )
    parser.add_argument(
        "--cfg",
        type=Path,
        required=True,
        help="ftrace-intra-slice output JSON (contains sliceParams, trace.blocks, trace.edges)",
    )
    parser.add_argument("--ir", type=Path, required=True, help="IR AST sidecar JSON")
    parser.add_argument(
        "--max-paths",
        dest="max_paths",
        type=int,
        default=0,
        metavar="N",
        help="Cap number of paths explored (default: 0 = unlimited)",
    )
    parser.add_argument("--output", type=Path, help="Output file (default: stdout)")
    parser.add_argument(
        "--db",
        type=Path,
        help="DuckDB program model index for full-method stack variable resolution",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stderr)
    log = logging.getLogger("reaching-conditions")

    log.info("Loading CFG artifact: %s", args.cfg)
    cfg_artifact = json.loads(args.cfg.read_text())
    slice_params = cfg_artifact.get("sliceParams", {})
    from_line = slice_params.get("fromLine", "?")
    to_line = slice_params.get("toLine", "?")
    trace = cfg_artifact.get("trace", {})
    n_blocks = len(trace.get("blocks", []))
    n_edges = len(trace.get("edges", []))
    log.info(
        "CFG: %d blocks, %d edges, fromLine=%s, toLine=%s",
        n_blocks,
        n_edges,
        from_line,
        to_line,
    )

    needed_ids = collect_needed_stmt_ids(cfg_artifact)
    log.info(
        "CFG references %d stmt IDs — streaming IR sidecar: %s",
        len(needed_ids),
        args.ir,
    )
    ir_sidecar = load_ir_sidecar(args.ir, needed_ids)
    log.info("IR sidecar loaded: %d matching statements", len(ir_sidecar))

    stack_def_index: dict[str, str] = {}
    if args.db:
        log.info("Building stack variable index from DB: %s", args.db)
        method_sigs = collect_method_sigs(ir_sidecar)
        log.info("Querying %d method signature(s) in DB", len(method_sigs))
        db_conn = duckdb.connect(str(args.db), read_only=True)
        stack_def_index = load_stack_def_index_from_db(db_conn, method_sigs)
        db_conn.close()
        log.info("Stack variable index: %d entries from DB", len(stack_def_index))
    else:
        log.info("No --db provided; stack variables resolved from slice only")

    if args.max_paths:
        log.info("Enumerating paths (max %d)...", args.max_paths)
    else:
        log.info("Enumerating paths (unlimited)...")
    paths_conditions = extract_conditions(
        cfg_artifact,
        ir_sidecar,
        max_paths=args.max_paths,
        stack_def_index=stack_def_index,
    )
    if not paths_conditions:
        log.error("No paths found between source and sink in the CFG artifact.")
        sys.exit(1)

    total_conditions = sum(len(p["conditions"]) for p in paths_conditions)
    log.info(
        "Found %d path(s), %d condition(s) total",
        len(paths_conditions),
        total_conditions,
    )

    output = json.dumps(paths_conditions, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output)
        log.info("Wrote output to %s", args.output)
    else:
        print(output)


if __name__ == "__main__":
    main()
