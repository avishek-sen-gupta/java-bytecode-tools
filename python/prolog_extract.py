"""JSON → intermediate model extraction (pure functions).

Extracts CFG and DDG JSON into frozen dataclasses for the Prolog fact emitter.
"""

import logging
import re
from dataclasses import dataclass
from itertools import count

_log = logging.getLogger(__name__)

from jimple_parse import parse_rhs, parse_invoke_expr, parse_branch_condition
from prolog_model import (
    AssignExprStmt,
    AssignFieldStmt,
    AssignInvokeStmt,
    AssignStaticFieldStmt,
    AstAnnotationFact,
    AstChildFact,
    AstClassDeclFact,
    AstFacts,
    AstFieldDeclFact,
    AstImportFact,
    AstInClassFact,
    AstInMethodFact,
    AstLocalVarDeclFact,
    AstMethodDeclFact,
    AstModifierFact,
    AstNodeFact,
    AstNodeTextFact,
    AstParamDeclFact,
    CallFact,
    CfgBlock,
    CfgBranch,
    CfgEdge,
    CfgFacts,
    CfgStmt,
    CfgStmtAssign,
    CfgStmtCall,
    CfgTrap,
    ClassEntry,
    DataFlowEdge,
    DdgFacts,
    EdgeType,
    ExprArrayRead,
    ExprBinop,
    ExprCast,
    ExprCaughtException,
    ExprConst,
    ExprConstNull,
    ExprFieldRead,
    ExprInstanceof,
    ExprLength,
    ExprNeg,
    ExprNew,
    ExprNewArray,
    ExprStaticFieldRead,
    ExprVar,
    FieldEntry,
    FlowKind,
    HeapFlowEdge,
    IdRegistry,
    IdentityStmt,
    InvokeArgExpr,
    InvokeKind,
    InvokeStmt,
    InvokeType,
    MethodEntry,
    PrologFactBase,
    ReturnExprStmt,
    ReturnVoidStmt,
    TypeArg,
    TypeKind,
    TypeNode,
)

# === Result Types ===


@dataclass(frozen=True)
class CfgExtractResult:
    """Result of CFG JSON extraction."""

    cfg: CfgFacts
    registry: IdRegistry
    calls: tuple[CallFact, ...]


@dataclass(frozen=True)
class DdgExtractResult:
    """Result of DDG JSON extraction."""

    ddg: DdgFacts
    registry: IdRegistry
    auxiliaries: tuple = ()


# === Signature Parsing (string ops, no regex) ===


def parse_method_signature(sig: str) -> dict:
    """Parse a Soot method signature into components using string ops."""
    colon = sig.find(": ")
    if colon < 0:
        return {"class": "", "method": "", "return_type": "void", "param_types": ()}
    class_name = sig[1:colon]
    rest = sig[colon + 2 :]
    space = rest.index(" ")
    return_type = rest[:space]
    paren_open = rest.index("(")
    method_name = rest[space + 1 : paren_open]
    paren_close = rest.index(")")
    params_str = rest[paren_open + 1 : paren_close].strip()
    param_types = (
        tuple(p.strip() for p in params_str.split(",") if p.strip())
        if params_str
        else ()
    )
    return {
        "class": class_name,
        "method": method_name,
        "return_type": return_type,
        "param_types": param_types,
    }


def _parse_field_signature(sig: str) -> dict:
    """Parse a Soot field signature into components using string ops."""
    colon = sig.find(": ")
    if colon < 0:
        return {"class": "", "field_type": "", "name": ""}
    class_name = sig[1:colon]
    rest = sig[colon + 2 :]
    space = rest.index(" ")
    field_type = rest[:space]
    field_name = rest[space + 1 :].rstrip(">")
    return {"class": class_name, "field_type": field_type, "name": field_name}


# === Type Tree Internalization ===


class _TypeTreeInternalizer:
    """Walks JSON type trees, deduplicates structurally, produces TypeNode + TypeArg facts."""

    def __init__(self):
        self._counter = count(1)
        self._cache: dict[str, str] = {}
        self._types: list[TypeNode] = []
        self._type_args: list[TypeArg] = []

    def internalize(self, tree: dict) -> str:
        """Convert a JSON type tree to a type ID, deduplicating by canonical key."""
        key = self._canonical_key(tree)
        if key in self._cache:
            return self._cache[key]

        kind = TypeKind(tree["kind"])
        tid = f"t{next(self._counter)}"
        self._cache[key] = tid

        match kind:
            case TypeKind.CLASS:
                self._types.append(TypeNode(id=tid, kind=kind, raw_name=tree["fqcn"]))
            case TypeKind.PARAMETERIZED:
                self._types.append(
                    TypeNode(id=tid, kind=kind, raw_name=tree["raw_type"])
                )
                for i, arg in enumerate(tree["args"]):
                    child_id = self.internalize(arg)
                    self._type_args.append(
                        TypeArg(parent_type_id=tid, index=i, child_type_id=child_id)
                    )
            case TypeKind.ARRAY:
                component_id = self.internalize(tree["component"])
                self._types.append(TypeNode(id=tid, kind=kind, raw_name=""))
                self._type_args.append(
                    TypeArg(parent_type_id=tid, index=0, child_type_id=component_id)
                )
            case TypeKind.WILDCARD:
                self._types.append(TypeNode(id=tid, kind=kind, raw_name="?"))
                for i, bound in enumerate(tree.get("upper", [])):
                    child_id = self.internalize(bound)
                    self._type_args.append(
                        TypeArg(parent_type_id=tid, index=i, child_type_id=child_id)
                    )
                offset = len(tree.get("upper", []))
                for i, bound in enumerate(tree.get("lower", [])):
                    child_id = self.internalize(bound)
                    self._type_args.append(
                        TypeArg(
                            parent_type_id=tid,
                            index=offset + i,
                            child_type_id=child_id,
                        )
                    )
            case TypeKind.TYPE_VAR:
                self._types.append(TypeNode(id=tid, kind=kind, raw_name=tree["name"]))

        return tid

    def internalize_erased(self, erased_name: str) -> str:
        """Create a leaf CLASS type node for an erased type name."""
        return self.internalize({"kind": "class", "fqcn": erased_name})

    def _canonical_key(self, tree: dict) -> str:
        """Structural canonical key for deduplication."""
        import json

        return json.dumps(tree, sort_keys=True)

    @property
    def types(self) -> frozenset[TypeNode]:
        return frozenset(self._types)

    @property
    def type_args(self) -> frozenset[TypeArg]:
        return frozenset(self._type_args)


# === ID Builder ===


class _IdBuilder:
    """Mutable builder for generating short IDs and collecting registry entries."""

    def __init__(self):
        self._method_counter = count(1)
        self._class_counter = count(1)
        self._field_counter = count(1)
        self._expr_counter = count(1)
        self._methods: dict[str, MethodEntry] = {}
        self._classes: dict[str, ClassEntry] = {}
        self._fields: dict[str, FieldEntry] = {}
        self._entry_points: set[str] = set()
        self._type_internalizer = _TypeTreeInternalizer()
        self._field_type_trees: dict[str, dict] = {}

    def set_field_type_trees(self, field_types: dict[str, dict]):
        """Set the field signature → type tree mapping from the artifact."""
        self._field_type_trees = field_types

    def register_method(self, sig: str, calltree_node: dict = {}) -> str:
        if sig in self._methods:
            return self._methods[sig].id
        parsed = parse_method_signature(sig)
        class_id = self.register_class(parsed["class"])
        mid = f"m{next(self._method_counter)}"

        return_type_tree = calltree_node.get("return_type", {})
        param_type_trees = calltree_node.get("param_types", [])

        return_type_id = (
            self._type_internalizer.internalize(return_type_tree)
            if return_type_tree
            else self._type_internalizer.internalize_erased(parsed["return_type"])
        )
        param_type_ids = (
            tuple(self._type_internalizer.internalize(pt) for pt in param_type_trees)
            if param_type_trees
            else tuple(
                self._type_internalizer.internalize_erased(pt)
                for pt in parsed["param_types"]
            )
        )

        self._methods[sig] = MethodEntry(
            id=mid,
            signature=sig,
            class_id=class_id,
            name=parsed["method"],
            return_type_id=return_type_id,
            param_type_ids=param_type_ids,
        )
        return mid

    def register_class(self, fqcn: str) -> str:
        if fqcn in self._classes:
            return self._classes[fqcn].id
        cid = f"c{next(self._class_counter)}"
        package = fqcn.rsplit(".", 1)[0] if "." in fqcn else ""
        short_name = fqcn.rsplit(".", 1)[-1]
        self._classes[fqcn] = ClassEntry(
            id=cid, fqcn=fqcn, package=package, short_name=short_name
        )
        return cid

    def register_field(self, sig: str) -> str:
        if sig in self._fields:
            return self._fields[sig].id
        parsed = _parse_field_signature(sig)
        class_id = self.register_class(parsed["class"])
        fid = f"f{next(self._field_counter)}"

        type_tree = self._field_type_trees.get(sig, {})
        field_type_id = (
            self._type_internalizer.internalize(type_tree)
            if type_tree
            else self._type_internalizer.internalize_erased(parsed["field_type"])
        )

        self._fields[sig] = FieldEntry(
            id=fid,
            signature=sig,
            class_id=class_id,
            name=parsed["name"],
            field_type_id=field_type_id,
        )
        return fid

    def next_expr_id(self) -> str:
        return f"e{next(self._expr_counter)}"

    def mark_entry_point(self, method_id: str):
        self._entry_points.add(method_id)

    def build(self) -> IdRegistry:
        return IdRegistry(
            methods=frozenset(self._methods.values()),
            classes=frozenset(self._classes.values()),
            fields=frozenset(self._fields.values()),
            entry_points=frozenset(self._entry_points),
            types=self._type_internalizer.types,
            type_args=self._type_internalizer.type_args,
        )


# === CFG Extraction ===


def _label_to_edge_type(label: str) -> EdgeType:
    if label == "T":
        return EdgeType.TRUE
    if label == "F":
        return EdgeType.FALSE
    return EdgeType.UNCONDITIONAL


def _walk_cfg_trace(
    trace: dict, ep: str, method_id: str, builder: _IdBuilder
) -> tuple[list, list, list, list, list, list, list, list]:
    """Recursively walk an expanded CFG trace, collecting blocks, edges, traps, calls, stmts."""
    blocks = [
        CfgBlock(entry_point=ep, method_id=method_id, block_id=block["id"])
        for block in trace.get("blocks", [])
    ]

    edges = [
        CfgEdge(
            entry_point=ep,
            method_id=method_id,
            from_block=edge["fromBlock"],
            to_block=edge["toBlock"],
            edge_type=_label_to_edge_type(edge.get("label", "")),
        )
        for edge in trace.get("edges", [])
        if edge.get("kind") != "drilldown"
    ]

    traps = [
        CfgTrap(
            entry_point=ep,
            method_id=method_id,
            handler_block=trap["handler"],
            exception_type=trap["type"],
            covered_blocks=frozenset(trap.get("coveredBlocks", [])),
        )
        for trap in trace.get("traps", [])
    ]

    cfg_stmts: list[CfgStmt] = []
    cfg_stmt_calls: list[CfgStmtCall] = []
    cfg_stmt_assigns: list[CfgStmtAssign] = []
    cfg_branches: list[CfgBranch] = []

    for block in trace.get("blocks", []):
        bid = block["id"]
        for idx, s in enumerate(block.get("stmts", [])):
            cfg_stmts.append(
                CfgStmt(
                    entry_point=ep,
                    method_id=method_id,
                    block_id=bid,
                    stmt_index=idx,
                    line=s.get("line", -1),
                )
            )
            if "call" in s:
                cfg_stmt_calls.append(
                    CfgStmtCall(
                        entry_point=ep,
                        method_id=method_id,
                        block_id=bid,
                        stmt_index=idx,
                        call_target=s["call"],
                    )
                )
            if "assign" in s:
                cfg_stmt_assigns.append(
                    CfgStmtAssign(
                        entry_point=ep,
                        method_id=method_id,
                        block_id=bid,
                        stmt_index=idx,
                        assign_text=s["assign"],
                    )
                )
            if "branch" in s:
                cfg_branches.append(
                    CfgBranch(
                        entry_point=ep,
                        method_id=method_id,
                        block_id=bid,
                        condition=s["branch"],
                    )
                )

    calls = []
    for child in trace.get("children", []):
        child_sig = child["methodSignature"]
        child_mid = builder.register_method(child_sig)
        calls.append(
            CallFact(
                entry_point=ep,
                caller_method_id=method_id,
                callee_method_id=child_mid,
                call_site_line=child.get("callSiteLine", -1),
            )
        )
        cb, ce, ct, cc, cs, csc, csa, cbr = _walk_cfg_trace(
            child, ep, child_mid, builder
        )
        blocks.extend(cb)
        edges.extend(ce)
        traps.extend(ct)
        calls.extend(cc)
        cfg_stmts.extend(cs)
        cfg_stmt_calls.extend(csc)
        cfg_stmt_assigns.extend(csa)
        cfg_branches.extend(cbr)

    return (
        blocks,
        edges,
        traps,
        calls,
        cfg_stmts,
        cfg_stmt_calls,
        cfg_stmt_assigns,
        cfg_branches,
    )


def extract_cfg(cfg_json: dict) -> CfgExtractResult:
    """Extract expanded CFG trace into intermediate model."""
    builder = _IdBuilder()
    trace = cfg_json["trace"]

    root_sig = trace["methodSignature"]
    _log.info("  CFG root: %s", root_sig)
    root_mid = builder.register_method(root_sig)
    builder.mark_entry_point(root_mid)

    blocks, edges, traps, calls, stmts, stmt_calls, stmt_assigns, branches = (
        _walk_cfg_trace(trace, root_mid, root_mid, builder)
    )

    _log.info(
        "  CFG extracted: %d blocks, %d edges, %d traps, %d stmts, %d calls",
        len(blocks),
        len(edges),
        len(traps),
        len(stmts),
        len(calls),
    )

    return CfgExtractResult(
        cfg=CfgFacts(
            blocks=tuple(blocks),
            edges=tuple(edges),
            traps=tuple(traps),
            stmts=tuple(stmts),
            stmt_calls=tuple(stmt_calls),
            stmt_assigns=tuple(stmt_assigns),
            branches=tuple(branches),
        ),
        registry=builder.build(),
        calls=tuple(calls),
    )


# === DDG Statement Parsing ===

# Identity stmt patterns
_IDENTITY_THIS = re.compile(r"^(\S+)\s*:=\s*@this:\s*(.+)$")
_IDENTITY_PARAM = re.compile(r"^(\S+)\s*:=\s*@parameter(\d+):\s*(.+)$")
_IDENTITY_CAUGHT = re.compile(r"^(\S+)\s*:=\s*@caughtexception$")


def _parsed_expr_to_model(
    ep: str, method_id: str, expr_id: str, parsed, builder: _IdBuilder
):
    """Convert a ParsedExpr into the appropriate model expression dataclass."""
    if parsed is None:
        return None
    match parsed.kind:
        case "const_string":
            return ExprConst(
                entry_point=ep,
                method_id=method_id,
                expr_id=expr_id,
                const_type="string",
                value=parsed.value,
            )
        case "const_int":
            return ExprConst(
                entry_point=ep,
                method_id=method_id,
                expr_id=expr_id,
                const_type="int",
                value=parsed.value,
            )
        case "const_null":
            return ExprConstNull(
                entry_point=ep,
                method_id=method_id,
                expr_id=expr_id,
            )
        case "var":
            return ExprVar(
                entry_point=ep,
                method_id=method_id,
                expr_id=expr_id,
                var=parsed.var,
            )
        case "field_read":
            field_id = builder.register_field(parsed.field_sig)
            return ExprFieldRead(
                entry_point=ep,
                method_id=method_id,
                expr_id=expr_id,
                object_var=parsed.object_var,
                field_id=field_id,
            )
        case "static_field_read":
            field_id = builder.register_field(parsed.field_sig)
            return ExprStaticFieldRead(
                entry_point=ep,
                method_id=method_id,
                expr_id=expr_id,
                field_id=field_id,
            )
        case "new":
            return ExprNew(
                entry_point=ep,
                method_id=method_id,
                expr_id=expr_id,
                type_name=parsed.type_name,
            )
        case "new_array":
            return ExprNewArray(
                entry_point=ep,
                method_id=method_id,
                expr_id=expr_id,
                type_name=parsed.type_name,
                size_var=parsed.size_var,
            )
        case "cast":
            return ExprCast(
                entry_point=ep,
                method_id=method_id,
                expr_id=expr_id,
                var=parsed.var,
                target_type=parsed.type_name,
            )
        case "instanceof":
            return ExprInstanceof(
                entry_point=ep,
                method_id=method_id,
                expr_id=expr_id,
                var=parsed.var,
                type_name=parsed.type_name,
            )
        case "length":
            return ExprLength(
                entry_point=ep,
                method_id=method_id,
                expr_id=expr_id,
                array_var=parsed.var,
            )
        case "neg":
            return ExprNeg(
                entry_point=ep,
                method_id=method_id,
                expr_id=expr_id,
                var=parsed.var,
            )
        case "binop":
            return ExprBinop(
                entry_point=ep,
                method_id=method_id,
                expr_id=expr_id,
                left=parsed.left,
                op=parsed.op,
                right=parsed.right,
            )
        case "array_read":
            return ExprArrayRead(
                entry_point=ep,
                method_id=method_id,
                expr_id=expr_id,
                array_var=parsed.var,
                index_var=parsed.index_var,
            )
        case "caught_exception":
            return ExprCaughtException(
                entry_point=ep,
                method_id=method_id,
                expr_id=expr_id,
                exception_type="java.lang.Throwable",
            )
    return None


def _parse_identity_stmt(
    ep: str, method_id: str, stmt_id: str, line: int, node: dict
) -> IdentityStmt:
    """Parse IDENTITY stmt from the stmt text field."""
    stmt_text = node.get("stmt", "")

    # this := @this: ClassName
    m = _IDENTITY_THIS.match(stmt_text)
    if m:
        return IdentityStmt(
            entry_point=ep,
            method_id=method_id,
            stmt_id=stmt_id,
            line=line,
            var=m.group(1),
            param_index=-1,
        )

    # var := @parameterN: Type
    m = _IDENTITY_PARAM.match(stmt_text)
    if m:
        return IdentityStmt(
            entry_point=ep,
            method_id=method_id,
            stmt_id=stmt_id,
            line=line,
            var=m.group(1),
            param_index=int(m.group(2)),
        )

    # var := @caughtexception
    m = _IDENTITY_CAUGHT.match(stmt_text)
    if m:
        return IdentityStmt(
            entry_point=ep,
            method_id=method_id,
            stmt_id=stmt_id,
            line=line,
            var=m.group(1),
            param_index=-2,
        )

    # Fallback to old structured fields
    left_op = node.get("leftOp", {})
    right_op = node.get("rightOp", {})
    var = left_op.get("name", "")
    right_kind = right_op.get("kind", "")
    param_index = (
        right_op.get("index", 0)
        if right_kind == "parameter_ref"
        else (-1 if right_kind == "this_ref" else -2)
    )
    return IdentityStmt(
        entry_point=ep,
        method_id=method_id,
        stmt_id=stmt_id,
        line=line,
        var=var,
        param_index=param_index,
    )


def _parse_invoke_from_stmt(
    ep: str,
    method_id: str,
    stmt_id: str,
    line: int,
    node: dict,
    call_info: dict,
    builder: _IdBuilder,
    is_assign: bool,
) -> tuple:
    """Parse INVOKE or ASSIGN_INVOKE from stmt text. Returns (stmt_obj, expressions, auxiliaries)."""
    stmt_text = node.get("stmt", "")
    target_sig = call_info.get("targetMethodSignature", "") or call_info.get(
        "target", ""
    )
    target_mid = builder.register_method(target_sig) if target_sig else ""

    expressions = []
    auxiliaries = []

    # Parse invoke expression from stmt text
    # For ASSIGN_INVOKE: "$lhs = <invoke_expr>"
    invoke_text = stmt_text
    lhs_var = ""
    if is_assign and " = " in stmt_text:
        eq_pos = stmt_text.index(" = ")
        lhs_var = stmt_text[:eq_pos].strip()
        invoke_text = stmt_text[eq_pos + 3 :].strip()

    parsed = parse_invoke_expr(invoke_text)
    if parsed:
        receiver = parsed.receiver
        # Emit InvokeType auxiliary
        try:
            kind = InvokeKind(parsed.invoke_kind)
            auxiliaries.append(
                InvokeType(
                    entry_point=ep,
                    method_id=method_id,
                    stmt_id=stmt_id,
                    kind=kind,
                )
            )
        except ValueError:
            pass

        # Emit InvokeArgExpr for each argument
        for i, arg_str in enumerate(parsed.args):
            arg_expr_id = builder.next_expr_id()
            arg_parsed = parse_rhs(arg_str)
            arg_model = _parsed_expr_to_model(
                ep, method_id, arg_expr_id, arg_parsed, builder
            )
            if arg_model:
                expressions.append(arg_model)
                auxiliaries.append(
                    InvokeArgExpr(
                        entry_point=ep,
                        method_id=method_id,
                        stmt_id=stmt_id,
                        arg_index=i,
                        expr_id=arg_expr_id,
                    )
                )
    else:
        # Fallback
        invoke_expr = node.get("invokeExpr", {})
        base = invoke_expr.get("base", {})
        receiver = base.get("name", "no_receiver") if base else "no_receiver"

    if is_assign:
        stmt_obj = AssignInvokeStmt(
            entry_point=ep,
            method_id=method_id,
            stmt_id=stmt_id,
            line=line,
            lhs_var=lhs_var,
            target_method_id=target_mid,
            receiver_var=receiver,
        )
    else:
        stmt_obj = InvokeStmt(
            entry_point=ep,
            method_id=method_id,
            stmt_id=stmt_id,
            line=line,
            target_method_id=target_mid,
            receiver_var=receiver,
        )

    return stmt_obj, expressions, auxiliaries


def _parse_return_stmt(
    ep: str,
    method_id: str,
    stmt_id: str,
    line: int,
    node: dict,
    builder: _IdBuilder,
) -> tuple:
    """Parse RETURN stmt. Returns (stmt_obj, expressions)."""
    stmt_text = node.get("stmt", "")
    expressions = []

    if stmt_text.startswith("return "):
        rhs_text = stmt_text[7:].strip()
        expr_id = builder.next_expr_id()
        parsed = parse_rhs(rhs_text)
        expr_model = _parsed_expr_to_model(ep, method_id, expr_id, parsed, builder)
        if expr_model:
            expressions.append(expr_model)
        return (
            ReturnExprStmt(
                entry_point=ep,
                method_id=method_id,
                stmt_id=stmt_id,
                line=line,
                expr_id=expr_id,
            ),
            expressions,
        )
    elif stmt_text == "return":
        return (
            ReturnVoidStmt(
                entry_point=ep,
                method_id=method_id,
                stmt_id=stmt_id,
                line=line,
            ),
            expressions,
        )

    # Fallback to old approach
    return_op = node.get("returnOp")
    if return_op:
        return (
            ReturnExprStmt(
                entry_point=ep,
                method_id=method_id,
                stmt_id=stmt_id,
                line=line,
                expr_id=builder.next_expr_id(),
            ),
            expressions,
        )
    return (
        ReturnVoidStmt(
            entry_point=ep,
            method_id=method_id,
            stmt_id=stmt_id,
            line=line,
        ),
        expressions,
    )


def _is_field_write(lhs: str) -> bool:
    """Check if LHS of assignment is a field write (contains angle bracket sig)."""
    return ".<" in lhs and lhs.endswith(">")


def _parse_assign_stmt(
    ep: str,
    method_id: str,
    stmt_id: str,
    line: int,
    node: dict,
    builder: _IdBuilder,
) -> tuple:
    """Parse ASSIGN stmt from stmt text. Returns (stmt_obj, expressions)."""
    stmt_text = node.get("stmt", "")
    expressions = []

    if stmt_text in ("goto", "nop") or not stmt_text:
        # Non-assignment control flow — emit basic assign with no expression
        left_op = node.get("leftOp", {})
        lhs_var = left_op.get("name", "")
        return (
            AssignExprStmt(
                entry_point=ep,
                method_id=method_id,
                stmt_id=stmt_id,
                line=line,
                lhs_var=lhs_var,
                expr_id=builder.next_expr_id(),
            ),
            expressions,
        )

    # Split "lhs = rhs" handling nested angle brackets
    lhs = ""
    rhs_text = ""
    depth = 0
    for i, ch in enumerate(stmt_text):
        if ch == "<":
            depth += 1
        elif ch == ">":
            depth -= 1
        elif ch == "=" and depth == 0 and i > 0 and stmt_text[i - 1] == " ":
            if i + 1 < len(stmt_text) and stmt_text[i + 1] == " ":
                lhs = stmt_text[: i - 1].strip()
                rhs_text = stmt_text[i + 2 :].strip()
                break

    if not rhs_text:
        # Could be "if ..." branch stmt tagged as ASSIGN
        left_op = node.get("leftOp", {})
        lhs_var = left_op.get("name", "")
        return (
            AssignExprStmt(
                entry_point=ep,
                method_id=method_id,
                stmt_id=stmt_id,
                line=line,
                lhs_var=lhs_var,
                expr_id=builder.next_expr_id(),
            ),
            expressions,
        )

    expr_id = builder.next_expr_id()
    parsed = parse_rhs(rhs_text)
    expr_model = _parsed_expr_to_model(ep, method_id, expr_id, parsed, builder)
    if expr_model:
        expressions.append(expr_model)

    # Check if LHS is a field write
    if _is_field_write(lhs):
        # instance field write: "obj.<C: T f> = rhs"
        dot_pos = lhs.index(".<")
        obj_var = lhs[:dot_pos]
        field_sig = lhs[dot_pos + 1 :]
        field_id = builder.register_field(field_sig)
        return (
            AssignFieldStmt(
                entry_point=ep,
                method_id=method_id,
                stmt_id=stmt_id,
                line=line,
                object_var=obj_var,
                field_id=field_id,
                expr_id=expr_id,
            ),
            expressions,
        )
    elif lhs.startswith("<") and lhs.endswith(">"):
        # static field write: "<C: T f> = rhs"
        field_id = builder.register_field(lhs)
        return (
            AssignStaticFieldStmt(
                entry_point=ep,
                method_id=method_id,
                stmt_id=stmt_id,
                line=line,
                field_id=field_id,
                expr_id=expr_id,
            ),
            expressions,
        )
    else:
        return (
            AssignExprStmt(
                entry_point=ep,
                method_id=method_id,
                stmt_id=stmt_id,
                line=line,
                lhs_var=lhs,
                expr_id=expr_id,
            ),
            expressions,
        )


def _parse_ddg_stmt(
    ep: str,
    method_id: str,
    stmt_id: str,
    line: int,
    kind: str,
    node: dict,
    call_info: dict,
    builder: _IdBuilder,
) -> tuple:
    """Dispatch DDG statement parsing by kind.

    Returns (statement, expressions_list, auxiliaries_list).
    """
    match kind:
        case "IDENTITY":
            return _parse_identity_stmt(ep, method_id, stmt_id, line, node), [], []
        case "INVOKE":
            return _parse_invoke_from_stmt(
                ep,
                method_id,
                stmt_id,
                line,
                node,
                call_info,
                builder,
                is_assign=False,
            )
        case "RETURN":
            stmt_obj, exprs = _parse_return_stmt(
                ep, method_id, stmt_id, line, node, builder
            )
            return stmt_obj, exprs, []
        case "ASSIGN":
            stmt_obj, exprs = _parse_assign_stmt(
                ep, method_id, stmt_id, line, node, builder
            )
            return stmt_obj, exprs, []
        case "ASSIGN_INVOKE":
            return _parse_invoke_from_stmt(
                ep,
                method_id,
                stmt_id,
                line,
                node,
                call_info,
                builder,
                is_assign=True,
            )
    return None, [], []


# === DDG Extraction ===


def extract_ddg(ddg_json: dict) -> DdgExtractResult:
    """Extract DDG JSON into intermediate model."""
    builder = _IdBuilder()

    # Set field type trees if available
    builder.set_field_type_trees(ddg_json.get("field_types", {}))

    root_sig = ddg_json["metadata"]["root"]
    _log.info("  DDG root: %s", root_sig)
    for node in ddg_json["calltree"]["nodes"]:
        builder.register_method(node["id"], calltree_node=node)

    root_mid = builder.register_method(root_sig)
    builder.mark_entry_point(root_mid)
    ep = root_mid

    statements = []
    all_expressions = []
    all_auxiliaries = []

    for node in ddg_json["ddg"]["nodes"]:
        stmt_obj, exprs, auxs = _parse_ddg_stmt(
            ep,
            builder.register_method(node["method"]),
            node["stmt_id"],
            node["line"],
            node["kind"],
            node,
            node.get("call", {}),
            builder,
        )
        if stmt_obj is not None:
            statements.append(stmt_obj)
        all_expressions.extend(exprs)
        all_auxiliaries.extend(auxs)

    dataflow_edges = []
    heap_flow_edges = []

    for edge in ddg_json["ddg"]["edges"]:
        edge_info = edge["edge_info"]
        from_method_sig, from_stmt = edge["from"].rsplit("#", 1)
        to_method_sig, to_stmt = edge["to"].rsplit("#", 1)
        from_method = builder.register_method(from_method_sig)
        to_method = builder.register_method(to_method_sig)

        kind = edge_info["kind"]
        if kind == "HEAP":
            field_id = builder.register_field(edge_info["field"])
            heap_flow_edges.append(
                HeapFlowEdge(
                    entry_point=ep,
                    from_method=from_method,
                    from_stmt=from_stmt,
                    to_method=to_method,
                    to_stmt=to_stmt,
                    field_id=field_id,
                )
            )
        else:
            dataflow_edges.append(
                DataFlowEdge(
                    entry_point=ep,
                    from_method=from_method,
                    from_stmt=from_stmt,
                    to_method=to_method,
                    to_stmt=to_stmt,
                    kind=FlowKind(kind.lower()),
                )
            )

    _log.info(
        "  DDG extracted: %d stmts, %d exprs, %d dataflow edges, %d heap edges",
        len(statements),
        len(all_expressions),
        len(dataflow_edges),
        len(heap_flow_edges),
    )

    return DdgExtractResult(
        ddg=DdgFacts(
            statements=tuple(statements),
            expressions=tuple(all_expressions),
            dataflow_edges=tuple(dataflow_edges),
            heap_flow_edges=tuple(heap_flow_edges),
        ),
        registry=builder.build(),
        auxiliaries=tuple(all_auxiliaries),
    )


# === Combined Extraction ===


def _merge_registries(a: IdRegistry, b: IdRegistry) -> IdRegistry:
    """Merge two registries, deduplicating by signature/fqcn."""
    methods_by_sig = {m.signature: m for m in a.methods}
    methods_by_sig.update({m.signature: m for m in b.methods})

    classes_by_fqcn = {c.fqcn: c for c in a.classes}
    classes_by_fqcn.update({c.fqcn: c for c in b.classes})

    fields_by_sig = {f.signature: f for f in a.fields}
    fields_by_sig.update({f.signature: f for f in b.fields})

    types_by_id = {t.id: t for t in a.types}
    types_by_id.update({t.id: t for t in b.types})

    type_args_combined = a.type_args | b.type_args

    _log.info(
        "  Merged registry: %d methods, %d classes, %d fields, %d types",
        len(methods_by_sig),
        len(classes_by_fqcn),
        len(fields_by_sig),
        len(types_by_id),
    )

    return IdRegistry(
        methods=frozenset(methods_by_sig.values()),
        classes=frozenset(classes_by_fqcn.values()),
        fields=frozenset(fields_by_sig.values()),
        entry_points=a.entry_points | b.entry_points,
        types=frozenset(types_by_id.values()),
        type_args=type_args_combined,
    )


def extract_ast_facts(ast_json: dict) -> AstFacts:
    """Extract AST JSON into AstFacts with a-prefixed IDs."""
    if not ast_json or "classes" not in ast_json:
        _log.info("  AST: no classes found, skipping")
        return AstFacts(
            nodes=(),
            node_texts=(),
            children=(),
            in_methods=(),
            in_classes=(),
            class_decls=(),
            method_decls=(),
            field_decls=(),
            param_decls=(),
            local_var_decls=(),
            imports=(),
            modifiers=(),
            annotations=(),
        )

    ast_counter = count(1)

    node_facts = []
    node_text_facts = []
    child_facts = []
    class_decl_facts = []
    method_decl_facts = []
    field_decl_facts = []
    param_decl_facts = []
    local_var_decl_facts = []
    import_facts = []

    for cls in ast_json.get("classes", []):
        class_name = cls.get("class_name", "")

        # Map AST JSON node IDs to a-prefixed IDs per class
        id_map = {}

        # First: create all node facts and build id_map
        for node in cls.get("nodes", []):
            node_json_id = node.get("id", "")
            node_kind = node.get("kind", "")
            parent_json_id = node.get("parent", "")
            start_line = node.get("start_line", 0)
            end_line = node.get("end_line", 0)
            text = node.get("text", "")

            # Assign a-prefixed ID
            a_id = f"a{next(ast_counter)}"
            id_map[node_json_id] = a_id

            # Parent remapped
            parent_a_id = id_map.get(parent_json_id, "")

            node_fact = AstNodeFact(
                node_id=a_id,
                kind=node_kind,
                parent_id=parent_a_id,
                start_line=start_line,
                end_line=end_line,
            )
            node_facts.append(node_fact)

            if text:
                node_text_facts.append(AstNodeTextFact(node_id=a_id, text=text))

        # Second: create child facts (need id_map complete)
        for node in cls.get("nodes", []):
            node_json_id = node.get("id", "")
            parent_a_id = id_map[node_json_id]
            for idx, child_json_id in enumerate(node.get("children", [])):
                child_a_id = id_map.get(child_json_id, "")
                if child_a_id:
                    child_facts.append(
                        AstChildFact(
                            parent_id=parent_a_id, child_id=child_a_id, index=idx
                        )
                    )

        # Extract class declaration
        class_node = next(
            (n for n in cls.get("nodes", []) if n.get("kind") == "class"),
            {},
        )
        class_a_id = id_map.get(class_node.get("id", ""), "")
        if class_node:
            class_decl_facts.append(
                AstClassDeclFact(
                    node_id=class_a_id,
                    class_id=class_a_id,
                    kind="class",
                    name=class_name.split(".")[-1],
                    start_line=class_node.get("start_line", 0),
                    end_line=class_node.get("end_line", 0),
                )
            )

        # Extract method declarations
        for method_decl in cls.get("declarations", {}).get("methods", []):
            method_name = method_decl.get("name", "")
            return_type = method_decl.get("return_type", "")
            start_line = method_decl.get("start_line", 0)
            end_line = method_decl.get("end_line", 0)

            # Find matching node by start_line
            method_node = next(
                (
                    n
                    for n in cls.get("nodes", [])
                    if n.get("start_line") == start_line
                    and n.get("kind") == "method_declaration"
                ),
                None,
            )
            if method_node:
                method_a_id = id_map[method_node.get("id", "")]
                method_decl_facts.append(
                    AstMethodDeclFact(
                        node_id=method_a_id,
                        method_id=method_a_id,
                        name=method_name,
                        return_type=return_type,
                        start_line=start_line,
                        end_line=end_line,
                    )
                )

                # Extract parameter declarations
                for param in method_decl.get("params", []):
                    param_idx = param.get("index", 0)
                    param_name = param.get("name", "")
                    param_type = param.get("type", "")
                    param_line = param.get("line", 0)

                    param_a_id = f"a{next(ast_counter)}"
                    param_decl_facts.append(
                        AstParamDeclFact(
                            node_id=param_a_id,
                            method_id=method_a_id,
                            index=param_idx,
                            param_name=param_name,
                            type_name=param_type,
                            line=param_line,
                        )
                    )

        # Extract field declarations
        class_a_id: str = ""
        if class_node:
            class_node_id = class_node.get("id", "")
            class_a_id = id_map.get(class_node_id, "")
        for field_decl in cls.get("declarations", {}).get("fields", []):
            field_name = field_decl.get("name", "")
            field_type = field_decl.get("type", "")
            field_line = field_decl.get("line", 0)

            field_a_id = f"a{next(ast_counter)}"
            field_decl_facts.append(
                AstFieldDeclFact(
                    node_id=field_a_id,
                    class_id=class_a_id,
                    field_name=field_name,
                    type_name=field_type,
                    line=field_line,
                )
            )

        # Extract local variable declarations
        for local_var in cls.get("declarations", {}).get("local_vars", []):
            method_name = local_var.get("method", "")
            var_name = local_var.get("name", "")
            var_type = local_var.get("type", "")
            var_line = local_var.get("line", 0)

            # Find matching method by name
            method_decl = next(
                (
                    m
                    for m in cls.get("declarations", {}).get("methods", [])
                    if m.get("name") == method_name
                ),
                None,
            )
            if method_decl:
                method_start_line = method_decl.get("start_line", 0)
                method_node = next(
                    (
                        n
                        for n in cls.get("nodes", [])
                        if n.get("start_line") == method_start_line
                        and n.get("kind") == "method_declaration"
                    ),
                    None,
                )
                if method_node:
                    method_a_id = id_map[method_node.get("id", "")]
                    local_var_a_id = f"a{next(ast_counter)}"
                    local_var_decl_facts.append(
                        AstLocalVarDeclFact(
                            node_id=local_var_a_id,
                            method_id=method_a_id,
                            var_name=var_name,
                            type_name=var_type,
                            line=var_line,
                        )
                    )

        # Extract imports
        for import_decl in cls.get("imports", []):
            import_name = import_decl.get("name", "")
            is_static = import_decl.get("static", False)

            import_facts.append(
                AstImportFact(
                    class_id=class_a_id,
                    imported_name=import_name,
                    is_static=is_static,
                )
            )

    num_classes = len(ast_json.get("classes", []))
    _log.info(
        "  AST extracted: %d classes, %d nodes, %d methods, %d fields, %d imports",
        num_classes,
        len(node_facts),
        len(method_decl_facts),
        len(field_decl_facts),
        len(import_facts),
    )

    return AstFacts(
        nodes=tuple(node_facts),
        node_texts=tuple(node_text_facts),
        children=tuple(child_facts),
        in_methods=(),
        in_classes=(),
        class_decls=tuple(class_decl_facts),
        method_decls=tuple(method_decl_facts),
        field_decls=tuple(field_decl_facts),
        param_decls=tuple(param_decl_facts),
        local_var_decls=tuple(local_var_decl_facts),
        imports=tuple(import_facts),
        modifiers=(),
        annotations=(),
    )


def extract_combined(
    cfg_json: dict, ddg_json: dict, ast_json: dict = {}
) -> PrologFactBase:
    """Extract both CFG and DDG JSON, merge into a single fact base."""
    cfg_result = extract_cfg(cfg_json)
    ddg_result = extract_ddg(ddg_json)

    ast_facts = (
        extract_ast_facts(ast_json)
        if ast_json
        else AstFacts(
            nodes=(),
            node_texts=(),
            children=(),
            in_methods=(),
            in_classes=(),
            class_decls=(),
            method_decls=(),
            field_decls=(),
            param_decls=(),
            local_var_decls=(),
            imports=(),
            modifiers=(),
            annotations=(),
        )
    )

    return PrologFactBase(
        registry=_merge_registries(cfg_result.registry, ddg_result.registry),
        cfg=cfg_result.cfg,
        ddg=ddg_result.ddg,
        auxiliary=ddg_result.auxiliaries,
        calls=cfg_result.calls,
        ast=ast_facts,
    )
