"""Intermediate model → Prolog text rendering (pure functions).

Renders a PrologFactBase into a string of Prolog/Datalog facts.
"""

import logging

from org.mojo.tools.prolog_model import (
    AssignArrayStmt,
    AssignExprStmt,
    AssignFieldStmt,
    AssignInvokeStmt,
    AssignStaticFieldStmt,
    AstAnnotationFact,
    AstChildFact,
    AstClassDeclFact,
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
    BranchExpr,
    CallFact,
    CfgBlock,
    CfgBranch,
    CfgEdge,
    CfgStmt,
    CfgStmtAssign,
    CfgStmtCall,
    CfgTrap,
    ClassEntry,
    DataFlowEdge,
    ExprArrayRead,
    ExprBinop,
    ExprCast,
    ExprCaughtException,
    ExprCmp,
    ExprCmpConst,
    ExprConst,
    ExprConstNull,
    ExprFieldRead,
    ExprInstanceof,
    ExprLength,
    ExprNeg,
    ExprNew,
    ExprNewArray,
    ExprNewMultiArray,
    ExprPhi,
    ExprStaticFieldRead,
    ExprNullCheck,
    ExprVar,
    FieldEntry,
    HeapFlowEdge,
    TypeArg,
    TypeNode,
    IdentityStmt,
    InvokeArgExpr,
    InvokeStmt,
    InvokeType,
    MethodEntry,
    MonitorEnterStmt,
    MonitorExitStmt,
    NopStmt,
    PhiInput,
    PrologFactBase,
    ReturnExprStmt,
    ReturnVoidStmt,
    StmtInBlock,
    SwitchCase,
    SwitchDefault,
    SwitchStmt,
    ThrowStmt,
)

_log = logging.getLogger(__name__)

# === Prolog Atom Quoting ===


def _quote(value: str) -> str:
    """Quote a Prolog atom if it needs quoting."""
    escaped = value.replace("'", "''")
    return f"'{escaped}'"


def _atom(value: str) -> str:
    """Render an unquoted atom (for IDs, enum values)."""
    return str(value) if value else "''"


def _fact(name: str, *args: str) -> str:
    """Render a Prolog fact."""
    return f"{name}({', '.join(args)})."


# === Registry Rendering ===


def _render_method(m: MethodEntry) -> list[str]:
    lines = [
        _fact("method_id", _atom(m.id), _quote(m.signature)),
        _fact("method_class", _atom(m.id), _atom(m.class_id)),
        _fact("method_name", _atom(m.id), _quote(m.name)),
        _fact("method_return_type", _atom(m.id), _atom(m.return_type_id)),
    ]
    lines.extend(
        _fact("method_param_type", _atom(m.id), str(i), _atom(pt))
        for i, pt in enumerate(m.param_type_ids)
    )
    return lines


def _render_class(c: ClassEntry) -> list[str]:
    return [
        _fact("class_id", _atom(c.id), _quote(c.fqcn)),
        _fact("class_package", _atom(c.id), _quote(c.package)),
        _fact("class_short_name", _atom(c.id), _quote(c.short_name)),
    ]


def _render_field(f: FieldEntry) -> list[str]:
    return [
        _fact("field_id", _atom(f.id), _quote(f.signature)),
        _fact("field_class", _atom(f.id), _atom(f.class_id)),
        _fact("field_name", _atom(f.id), _quote(f.name)),
        _fact("field_type", _atom(f.id), _atom(f.field_type_id)),
    ]


def _render_type_node(t: TypeNode) -> str:
    return _fact("type", _atom(t.id), _atom(t.kind.value), _quote(t.raw_name))


def _render_type_arg(a: TypeArg) -> str:
    return _fact(
        "type_arg", _atom(a.parent_type_id), str(a.index), _atom(a.child_type_id)
    )


def _render_registry(fb: PrologFactBase) -> list[str]:
    lines = []
    for t in sorted(fb.registry.types, key=lambda x: x.id):
        lines.append(_render_type_node(t))
    for a in sorted(fb.registry.type_args, key=lambda x: (x.parent_type_id, x.index)):
        lines.append(_render_type_arg(a))
    for m in sorted(fb.registry.methods, key=lambda x: x.id):
        lines.extend(_render_method(m))
    for c in sorted(fb.registry.classes, key=lambda x: x.id):
        lines.extend(_render_class(c))
    for f in sorted(fb.registry.fields, key=lambda x: x.id):
        lines.extend(_render_field(f))
    for ep in sorted(fb.registry.entry_points):
        lines.append(_fact("entry_point", _atom(ep)))
    return lines


# === CFG Rendering ===


def _render_block(b: CfgBlock) -> str:
    return _fact(
        "cfg_block", _atom(b.entry_point), _atom(b.method_id), _quote(b.block_id)
    )


def _render_edge(e: CfgEdge) -> str:
    return _fact(
        "cfg_edge",
        _atom(e.entry_point),
        _atom(e.method_id),
        _quote(e.from_block),
        _quote(e.to_block),
        _atom(e.edge_type.value),
    )


def _render_trap(t: CfgTrap) -> list[str]:
    lines = [
        _fact(
            "cfg_trap",
            _atom(t.entry_point),
            _atom(t.method_id),
            _quote(t.handler_block),
            _quote(t.exception_type),
        )
    ]
    lines.extend(
        _fact(
            "cfg_trap_covers",
            _atom(t.entry_point),
            _atom(t.method_id),
            _quote(t.handler_block),
            _quote(cb),
        )
        for cb in sorted(t.covered_blocks)
    )
    return lines


def _render_cfg_stmt(s: CfgStmt) -> str:
    return _fact(
        "cfg_stmt",
        _atom(s.entry_point),
        _atom(s.method_id),
        _quote(s.block_id),
        str(s.stmt_index),
        str(s.line),
    )


def _render_cfg_stmt_call(s: CfgStmtCall) -> str:
    return _fact(
        "cfg_stmt_call",
        _atom(s.entry_point),
        _atom(s.method_id),
        _quote(s.block_id),
        str(s.stmt_index),
        _quote(s.call_target),
    )


def _render_cfg_stmt_assign(s: CfgStmtAssign) -> str:
    return _fact(
        "cfg_stmt_assign",
        _atom(s.entry_point),
        _atom(s.method_id),
        _quote(s.block_id),
        str(s.stmt_index),
        _quote(s.assign_text),
    )


def _render_cfg_branch(b: CfgBranch) -> str:
    return _fact(
        "cfg_branch",
        _atom(b.entry_point),
        _atom(b.method_id),
        _quote(b.block_id),
        _quote(b.condition),
    )


def _render_cfg(fb: PrologFactBase) -> list[str]:
    lines = [_render_block(b) for b in fb.cfg.blocks]
    lines.extend(_render_edge(e) for e in fb.cfg.edges)
    for t in fb.cfg.traps:
        lines.extend(_render_trap(t))
    lines.extend(_render_cfg_stmt(s) for s in fb.cfg.stmts)
    lines.extend(_render_cfg_stmt_call(s) for s in fb.cfg.stmt_calls)
    lines.extend(_render_cfg_stmt_assign(s) for s in fb.cfg.stmt_assigns)
    lines.extend(_render_cfg_branch(b) for b in fb.cfg.branches)
    return lines


# === Statement Rendering ===

_STMT_RENDERERS = {}


def _stmt_renderer(cls):
    """Decorator to register a statement renderer."""

    def decorator(fn):
        _STMT_RENDERERS[cls] = fn
        return fn

    return decorator


@_stmt_renderer(IdentityStmt)
def _render_identity_stmt(s: IdentityStmt) -> str:
    return _fact(
        "identity_stmt",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _quote(s.var),
        str(s.param_index),
    )


@_stmt_renderer(AssignExprStmt)
def _render_assign_expr_stmt(s: AssignExprStmt) -> str:
    return _fact(
        "assigns_expr",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _quote(s.lhs_var),
        _atom(s.expr_id),
    )


@_stmt_renderer(AssignFieldStmt)
def _render_assign_field_stmt(s: AssignFieldStmt) -> str:
    return _fact(
        "assigns_field",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _quote(s.object_var),
        _atom(s.field_id),
        _atom(s.expr_id),
    )


@_stmt_renderer(AssignStaticFieldStmt)
def _render_assign_static_field_stmt(s: AssignStaticFieldStmt) -> str:
    return _fact(
        "assigns_static_field",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _atom(s.field_id),
        _atom(s.expr_id),
    )


@_stmt_renderer(AssignArrayStmt)
def _render_assign_array_stmt(s: AssignArrayStmt) -> str:
    return _fact(
        "assigns_array",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _quote(s.array_var),
        _quote(s.index_var),
        _atom(s.expr_id),
    )


@_stmt_renderer(InvokeStmt)
def _render_invoke_stmt(s: InvokeStmt) -> str:
    return _fact(
        "invokes",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _atom(s.target_method_id),
        _quote(s.receiver_var),
    )


@_stmt_renderer(AssignInvokeStmt)
def _render_assign_invoke_stmt(s: AssignInvokeStmt) -> str:
    return _fact(
        "assign_invokes",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _quote(s.lhs_var),
        _atom(s.target_method_id),
        _quote(s.receiver_var),
    )


@_stmt_renderer(ReturnExprStmt)
def _render_return_expr_stmt(s: ReturnExprStmt) -> str:
    return _fact(
        "returns_expr",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _atom(s.expr_id),
    )


@_stmt_renderer(ReturnVoidStmt)
def _render_return_void_stmt(s: ReturnVoidStmt) -> str:
    return _fact(
        "return_void",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
    )


@_stmt_renderer(ThrowStmt)
def _render_throw_stmt(s: ThrowStmt) -> str:
    return _fact(
        "throw_stmt",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _quote(s.var),
    )


@_stmt_renderer(SwitchStmt)
def _render_switch_stmt(s: SwitchStmt) -> str:
    return _fact(
        "switch_stmt",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _quote(s.key_var),
    )


@_stmt_renderer(MonitorEnterStmt)
def _render_monitor_enter_stmt(s: MonitorEnterStmt) -> str:
    return _fact(
        "monitor_enter",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _quote(s.var),
    )


@_stmt_renderer(MonitorExitStmt)
def _render_monitor_exit_stmt(s: MonitorExitStmt) -> str:
    return _fact(
        "monitor_exit",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _quote(s.var),
    )


@_stmt_renderer(NopStmt)
def _render_nop_stmt(s: NopStmt) -> str:
    return _fact(
        "nop_stmt",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
    )


def _render_statement(s) -> str:
    renderer = _STMT_RENDERERS.get(type(s))
    return renderer(s) if renderer else ""


# === Expression Rendering ===

_EXPR_RENDERERS = {}


def _expr_renderer(cls):
    """Decorator to register an expression renderer."""

    def decorator(fn):
        _EXPR_RENDERERS[cls] = fn
        return fn

    return decorator


@_expr_renderer(ExprVar)
def _render_expr_var(e: ExprVar) -> str:
    return _fact(
        "expr_var",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.var),
    )


@_expr_renderer(ExprConst)
def _render_expr_const(e: ExprConst) -> str:
    fact_name = f"expr_const_{e.const_type}"
    if e.const_type == "string":
        return _fact(
            fact_name,
            _atom(e.entry_point),
            _atom(e.method_id),
            _atom(e.expr_id),
            _quote(e.value),
        )
    return _fact(
        fact_name,
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.value),
    )


@_expr_renderer(ExprConstNull)
def _render_expr_const_null(e: ExprConstNull) -> str:
    return _fact(
        "expr_const_null",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
    )


@_expr_renderer(ExprBinop)
def _render_expr_binop(e: ExprBinop) -> str:
    return _fact(
        "expr_binop",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.left),
        _quote(e.op),
        _quote(e.right),
    )


@_expr_renderer(ExprCmp)
def _render_expr_cmp(e: ExprCmp) -> str:
    return _fact(
        "expr_cmp",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.lhs_var),
        _quote(e.op),
        _quote(e.rhs_var),
    )


@_expr_renderer(ExprCmpConst)
def _render_expr_cmp_const(e: ExprCmpConst) -> str:
    return _fact(
        "expr_cmp_const",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.lhs_var),
        _quote(e.op),
        _quote(e.value),
    )


@_expr_renderer(ExprInstanceof)
def _render_expr_instanceof(e: ExprInstanceof) -> str:
    return _fact(
        "expr_instanceof",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.var),
        _quote(e.type_name),
    )


@_expr_renderer(ExprCast)
def _render_expr_cast(e: ExprCast) -> str:
    return _fact(
        "expr_cast",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.var),
        _quote(e.target_type),
    )


@_expr_renderer(ExprNullCheck)
def _render_expr_null_check(e: ExprNullCheck) -> str:
    return _fact(
        "expr_null_check",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.var),
        _quote(e.op),
    )


@_expr_renderer(ExprNeg)
def _render_expr_neg(e: ExprNeg) -> str:
    return _fact(
        "expr_neg",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.var),
    )


@_expr_renderer(ExprLength)
def _render_expr_length(e: ExprLength) -> str:
    return _fact(
        "expr_length",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.array_var),
    )


@_expr_renderer(ExprFieldRead)
def _render_expr_field_read(e: ExprFieldRead) -> str:
    return _fact(
        "expr_field_read",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.object_var),
        _atom(e.field_id),
    )


@_expr_renderer(ExprStaticFieldRead)
def _render_expr_static_field_read(e: ExprStaticFieldRead) -> str:
    return _fact(
        "expr_static_field_read",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _atom(e.field_id),
    )


@_expr_renderer(ExprArrayRead)
def _render_expr_array_read(e: ExprArrayRead) -> str:
    return _fact(
        "expr_array_read",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.array_var),
        _quote(e.index_var),
    )


@_expr_renderer(ExprNew)
def _render_expr_new(e: ExprNew) -> str:
    return _fact(
        "expr_new",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.type_name),
    )


@_expr_renderer(ExprNewArray)
def _render_expr_new_array(e: ExprNewArray) -> str:
    return _fact(
        "expr_new_array",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.type_name),
        _quote(e.size_var),
    )


@_expr_renderer(ExprNewMultiArray)
def _render_expr_new_multi_array(e: ExprNewMultiArray) -> str:
    return _fact(
        "expr_new_multi_array",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.type_name),
        str(e.num_dimensions),
    )


@_expr_renderer(ExprCaughtException)
def _render_expr_caught_exception(e: ExprCaughtException) -> str:
    return _fact(
        "expr_caught_exception",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _quote(e.exception_type),
    )


@_expr_renderer(ExprPhi)
def _render_expr_phi(e: ExprPhi) -> str:
    return _fact(
        "expr_phi",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
    )


def _render_expression(e) -> str:
    renderer = _EXPR_RENDERERS.get(type(e))
    return renderer(e) if renderer else ""


# === Auxiliary Rendering ===

_AUX_RENDERERS = {}


def _aux_renderer(cls):
    """Decorator to register an auxiliary renderer."""

    def decorator(fn):
        _AUX_RENDERERS[cls] = fn
        return fn

    return decorator


@_aux_renderer(StmtInBlock)
def _render_stmt_in_block(a: StmtInBlock) -> str:
    return _fact(
        "stmt_in_block",
        _atom(a.entry_point),
        _atom(a.method_id),
        _atom(a.stmt_id),
        _quote(a.block_id),
        str(a.stmt_index),
    )


@_aux_renderer(BranchExpr)
def _render_branch_expr(a: BranchExpr) -> str:
    return _fact(
        "branch_expr",
        _atom(a.entry_point),
        _atom(a.method_id),
        _quote(a.block_id),
        _atom(a.expr_id),
    )


@_aux_renderer(InvokeArgExpr)
def _render_invoke_arg_expr(a: InvokeArgExpr) -> str:
    return _fact(
        "invoke_arg_expr",
        _atom(a.entry_point),
        _atom(a.method_id),
        _atom(a.stmt_id),
        str(a.arg_index),
        _atom(a.expr_id),
    )


@_aux_renderer(InvokeType)
def _render_invoke_type(a: InvokeType) -> str:
    return _fact(
        "invoke_type",
        _atom(a.entry_point),
        _atom(a.method_id),
        _atom(a.stmt_id),
        _atom(a.kind.value),
    )


@_aux_renderer(SwitchCase)
def _render_switch_case(a: SwitchCase) -> str:
    return _fact(
        "switch_case",
        _atom(a.entry_point),
        _atom(a.method_id),
        _atom(a.stmt_id),
        str(a.case_value),
        _quote(a.target_block),
    )


@_aux_renderer(SwitchDefault)
def _render_switch_default(a: SwitchDefault) -> str:
    return _fact(
        "switch_default",
        _atom(a.entry_point),
        _atom(a.method_id),
        _atom(a.stmt_id),
        _quote(a.target_block),
    )


@_aux_renderer(PhiInput)
def _render_phi_input(a: PhiInput) -> str:
    return _fact(
        "phi_input",
        _atom(a.entry_point),
        _atom(a.method_id),
        _atom(a.expr_id),
        str(a.index),
        _quote(a.var),
    )


def _render_auxiliary(a) -> str:
    renderer = _AUX_RENDERERS.get(type(a))
    return renderer(a) if renderer else ""


# === Dataflow Rendering ===


def _render_dataflow_edge(e: DataFlowEdge) -> str:
    return _fact(
        "data_flows",
        _atom(e.entry_point),
        _atom(e.from_method),
        _atom(e.from_stmt),
        _atom(e.to_method),
        _atom(e.to_stmt),
        _atom(e.kind.value),
    )


def _render_heap_flow_edge(e: HeapFlowEdge) -> str:
    return _fact(
        "heap_flow",
        _atom(e.entry_point),
        _atom(e.from_method),
        _atom(e.from_stmt),
        _atom(e.to_method),
        _atom(e.to_stmt),
        _atom(e.field_id),
    )


# === Call Fact Rendering ===


def _render_call_fact(c: CallFact) -> str:
    return _fact(
        "calls",
        _atom(c.entry_point),
        _atom(c.caller_method_id),
        _atom(c.callee_method_id),
        str(c.call_site_line),
    )


# === AST Rendering ===


def _render_ast_node(n: AstNodeFact) -> str:
    return _fact(
        "ast_node",
        _atom(n.node_id),
        _atom(n.kind),
        _atom(n.parent_id),
        str(n.start_line),
        str(n.end_line),
    )


def _render_ast_node_text(nt: AstNodeTextFact) -> str:
    return _fact(
        "ast_node_text",
        _atom(nt.node_id),
        _quote(nt.text),
    )


def _render_ast_child(c: AstChildFact) -> str:
    return _fact(
        "ast_child",
        _atom(c.parent_id),
        _atom(c.child_id),
        str(c.index),
    )


def _render_ast_in_method(im: AstInMethodFact) -> str:
    return _fact(
        "ast_in_method",
        _atom(im.node_id),
        _atom(im.method_id),
    )


def _render_ast_in_class(ic: AstInClassFact) -> str:
    return _fact(
        "ast_in_class",
        _atom(ic.node_id),
        _atom(ic.class_id),
    )


def _render_ast_class_decl(cd: AstClassDeclFact) -> str:
    return _fact(
        "ast_class_decl",
        _atom(cd.node_id),
        _atom(cd.class_id),
        _atom(cd.kind),
        _quote(cd.name),
        str(cd.start_line),
        str(cd.end_line),
    )


def _render_ast_method_decl(md: AstMethodDeclFact) -> str:
    return _fact(
        "ast_method_decl",
        _atom(md.node_id),
        _atom(md.method_id),
        _quote(md.name),
        _quote(md.return_type),
        str(md.start_line),
        str(md.end_line),
    )


def _render_ast_field_decl(fd: AstFieldDeclFact) -> str:
    return _fact(
        "ast_field_decl",
        _atom(fd.node_id),
        _atom(fd.class_id),
        _quote(fd.field_name),
        _quote(fd.type_name),
        str(fd.line),
    )


def _render_ast_param_decl(pd: AstParamDeclFact) -> str:
    return _fact(
        "ast_param_decl",
        _atom(pd.node_id),
        _atom(pd.method_id),
        str(pd.index),
        _quote(pd.param_name),
        _quote(pd.type_name),
        str(pd.line),
    )


def _render_ast_local_var_decl(lvd: AstLocalVarDeclFact) -> str:
    return _fact(
        "ast_local_var_decl",
        _atom(lvd.node_id),
        _atom(lvd.method_id),
        _quote(lvd.var_name),
        _quote(lvd.type_name),
        str(lvd.line),
    )


def _render_ast_import(imp: AstImportFact) -> str:
    is_static_str = "true" if imp.is_static else "false"
    return _fact(
        "ast_import",
        _atom(imp.class_id),
        _quote(imp.imported_name),
        is_static_str,
    )


def _render_ast_modifier(mod: AstModifierFact) -> str:
    return _fact(
        "ast_modifier",
        _atom(mod.node_id),
        _quote(mod.modifier),
    )


def _render_ast_annotation(ann: AstAnnotationFact) -> str:
    return _fact(
        "ast_annotation",
        _atom(ann.node_id),
        _quote(ann.annotation_name),
    )


# === Top-Level Rendering ===


_DISCONTIGUOUS_PREDICATES = [
    "type/3",
    "type_arg/3",
    "method_id/2",
    "method_class/2",
    "method_name/2",
    "method_return_type/2",
    "method_param_type/3",
    "class_id/2",
    "class_package/2",
    "class_short_name/2",
    "field_id/2",
    "field_class/2",
    "field_name/2",
    "field_type/2",
    "entry_point/1",
    "cfg_block/3",
    "cfg_edge/5",
    "cfg_trap/4",
    "cfg_trap_covers/4",
    "cfg_stmt/5",
    "cfg_stmt_call/5",
    "cfg_stmt_assign/5",
    "cfg_branch/3",
    "identity_stmt/6",
    "assigns_expr/6",
    "assigns_field/7",
    "assigns_static_field/6",
    "assigns_array/7",
    "invokes/6",
    "assign_invokes/7",
    "returns_expr/5",
    "return_void/4",
    "throw_stmt/5",
    "switch_stmt/5",
    "monitor_enter/5",
    "monitor_exit/5",
    "nop_stmt/4",
    "expr_var/4",
    "expr_const_int/4",
    "expr_const_string/4",
    "expr_const_null/3",
    "expr_binop/6",
    "expr_cmp/6",
    "expr_cmp_const/6",
    "expr_instanceof/5",
    "expr_cast/5",
    "expr_null_check/5",
    "expr_neg/4",
    "expr_length/4",
    "expr_field_read/5",
    "expr_static_field_read/4",
    "expr_array_read/5",
    "expr_new/4",
    "expr_new_array/5",
    "expr_new_multi_array/5",
    "expr_caught_exception/4",
    "expr_phi/3",
    "stmt_in_block/5",
    "branch_expr/4",
    "invoke_arg_expr/5",
    "invoke_type/4",
    "switch_case/5",
    "switch_default/4",
    "phi_input/5",
    "calls/4",
    "data_flows/6",
    "heap_flow/6",
    "ast_node/5",
    "ast_node_text/2",
    "ast_child/3",
    "ast_in_method/2",
    "ast_in_class/2",
    "ast_class_decl/6",
    "ast_method_decl/6",
    "ast_field_decl/5",
    "ast_param_decl/6",
    "ast_local_var_decl/5",
    "ast_import/3",
    "ast_modifier/2",
    "ast_annotation/2",
]


def render_fact_base(fb: PrologFactBase) -> str:
    """Render a complete PrologFactBase into Prolog text."""
    lines = [f":- discontiguous {p}." for p in _DISCONTIGUOUS_PREDICATES]
    lines.append("")

    before = len(lines)
    lines.extend(_render_registry(fb))
    _log.info("  Rendered registry: %d lines", len(lines) - before)

    before = len(lines)
    lines.extend(_render_cfg(fb))
    _log.info("  Rendered CFG: %d lines", len(lines) - before)

    before = len(lines)
    lines.extend(
        rendered for s in fb.ddg.statements if (rendered := _render_statement(s))
    )
    _log.info("  Rendered DDG statements: %d lines", len(lines) - before)

    before = len(lines)
    lines.extend(
        rendered for e in fb.ddg.expressions if (rendered := _render_expression(e))
    )
    _log.info("  Rendered DDG expressions: %d lines", len(lines) - before)

    before = len(lines)
    lines.extend(rendered for a in fb.auxiliary if (rendered := _render_auxiliary(a)))
    _log.info("  Rendered auxiliaries: %d lines", len(lines) - before)

    before = len(lines)
    lines.extend(_render_call_fact(c) for c in fb.calls)
    _log.info("  Rendered calls: %d lines", len(lines) - before)

    before = len(lines)
    lines.extend(_render_dataflow_edge(e) for e in fb.ddg.dataflow_edges)
    lines.extend(_render_heap_flow_edge(e) for e in fb.ddg.heap_flow_edges)
    _log.info("  Rendered dataflow/heap edges: %d lines", len(lines) - before)

    before = len(lines)
    lines.extend(_render_ast_node(n) for n in fb.ast.nodes)
    lines.extend(_render_ast_node_text(nt) for nt in fb.ast.node_texts)
    lines.extend(_render_ast_child(c) for c in fb.ast.children)
    lines.extend(_render_ast_in_method(im) for im in fb.ast.in_methods)
    lines.extend(_render_ast_in_class(ic) for ic in fb.ast.in_classes)
    lines.extend(_render_ast_class_decl(cd) for cd in fb.ast.class_decls)
    lines.extend(_render_ast_method_decl(md) for md in fb.ast.method_decls)
    lines.extend(_render_ast_field_decl(fd) for fd in fb.ast.field_decls)
    lines.extend(_render_ast_param_decl(pd) for pd in fb.ast.param_decls)
    lines.extend(_render_ast_local_var_decl(lvd) for lvd in fb.ast.local_var_decls)
    lines.extend(_render_ast_import(imp) for imp in fb.ast.imports)
    lines.extend(_render_ast_modifier(mod) for mod in fb.ast.modifiers)
    lines.extend(_render_ast_annotation(ann) for ann in fb.ast.annotations)
    _log.info("  Rendered AST facts: %d lines", len(lines) - before)

    _log.info("  Total: %d lines", len(lines))
    return "\n".join(lines) + "\n"
