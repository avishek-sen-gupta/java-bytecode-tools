"""Intermediate model → Prolog text rendering (pure functions).

Renders a PrologFactBase into a string of Prolog/Datalog facts.
"""

from prolog_model import (
    AssignArrayStmt,
    AssignExprStmt,
    AssignFieldStmt,
    AssignInvokeStmt,
    AssignStaticFieldStmt,
    BranchExpr,
    CfgBlock,
    CfgEdge,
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

# === Prolog Atom Quoting ===


def _quote(value: str) -> str:
    """Quote a Prolog atom if it needs quoting."""
    escaped = value.replace("'", "''")
    return f"'{escaped}'"


def _atom(value: str) -> str:
    """Render an unquoted atom (for IDs, enum values)."""
    return str(value)


def _fact(name: str, *args: str) -> str:
    """Render a Prolog fact."""
    return f"{name}({', '.join(args)})."


# === Registry Rendering ===


def _render_method(m: MethodEntry) -> list[str]:
    lines = [
        _fact("method_id", _atom(m.id), _quote(m.signature)),
        _fact("method_class", _atom(m.id), _atom(m.class_id)),
        _fact("method_name", _atom(m.id), _quote(m.name)),
        _fact("method_return_type", _atom(m.id), _quote(m.return_type)),
    ]
    lines.extend(
        _fact("method_param", _atom(m.id), str(i), _quote(pt))
        for i, pt in enumerate(m.param_types)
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
        _fact("field_type", _atom(f.id), _quote(f.field_type)),
    ]


def _render_registry(fb: PrologFactBase) -> list[str]:
    lines = []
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


def _render_cfg(fb: PrologFactBase) -> list[str]:
    lines = [_render_block(b) for b in fb.cfg.blocks]
    lines.extend(_render_edge(e) for e in fb.cfg.edges)
    for t in fb.cfg.traps:
        lines.extend(_render_trap(t))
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
        _atom(s.var),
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
        _atom(s.lhs_var),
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
        _atom(s.object_var),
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
        _atom(s.array_var),
        _atom(s.index_var),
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
        _atom(s.receiver_var),
    )


@_stmt_renderer(AssignInvokeStmt)
def _render_assign_invoke_stmt(s: AssignInvokeStmt) -> str:
    return _fact(
        "assign_invokes",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _atom(s.lhs_var),
        _atom(s.target_method_id),
        _atom(s.receiver_var),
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
        _atom(s.var),
    )


@_stmt_renderer(SwitchStmt)
def _render_switch_stmt(s: SwitchStmt) -> str:
    return _fact(
        "switch_stmt",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _atom(s.key_var),
    )


@_stmt_renderer(MonitorEnterStmt)
def _render_monitor_enter_stmt(s: MonitorEnterStmt) -> str:
    return _fact(
        "monitor_enter",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _atom(s.var),
    )


@_stmt_renderer(MonitorExitStmt)
def _render_monitor_exit_stmt(s: MonitorExitStmt) -> str:
    return _fact(
        "monitor_exit",
        _atom(s.entry_point),
        _atom(s.method_id),
        _atom(s.stmt_id),
        str(s.line),
        _atom(s.var),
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
        _atom(e.var),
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
        _atom(e.value),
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
        _atom(e.left),
        _atom(e.op),
        _atom(e.right),
    )


@_expr_renderer(ExprCmp)
def _render_expr_cmp(e: ExprCmp) -> str:
    return _fact(
        "expr_cmp",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _atom(e.lhs_var),
        _atom(e.op),
        _atom(e.rhs_var),
    )


@_expr_renderer(ExprCmpConst)
def _render_expr_cmp_const(e: ExprCmpConst) -> str:
    return _fact(
        "expr_cmp_const",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _atom(e.lhs_var),
        _atom(e.op),
        _atom(e.value),
    )


@_expr_renderer(ExprInstanceof)
def _render_expr_instanceof(e: ExprInstanceof) -> str:
    return _fact(
        "expr_instanceof",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _atom(e.var),
        _quote(e.type_name),
    )


@_expr_renderer(ExprCast)
def _render_expr_cast(e: ExprCast) -> str:
    return _fact(
        "expr_cast",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _atom(e.var),
        _quote(e.target_type),
    )


@_expr_renderer(ExprNullCheck)
def _render_expr_null_check(e: ExprNullCheck) -> str:
    return _fact(
        "expr_null_check",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _atom(e.var),
        _atom(e.op),
    )


@_expr_renderer(ExprNeg)
def _render_expr_neg(e: ExprNeg) -> str:
    return _fact(
        "expr_neg",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _atom(e.var),
    )


@_expr_renderer(ExprLength)
def _render_expr_length(e: ExprLength) -> str:
    return _fact(
        "expr_length",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _atom(e.array_var),
    )


@_expr_renderer(ExprFieldRead)
def _render_expr_field_read(e: ExprFieldRead) -> str:
    return _fact(
        "expr_field_read",
        _atom(e.entry_point),
        _atom(e.method_id),
        _atom(e.expr_id),
        _atom(e.object_var),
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
        _atom(e.array_var),
        _atom(e.index_var),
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
        _atom(e.size_var),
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
        _atom(a.var),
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


# === Top-Level Rendering ===


def render_fact_base(fb: PrologFactBase) -> str:
    """Render a complete PrologFactBase into Prolog text."""
    lines = []

    lines.extend(_render_registry(fb))
    lines.extend(_render_cfg(fb))

    lines.extend(
        rendered for s in fb.ddg.statements if (rendered := _render_statement(s))
    )

    lines.extend(
        rendered for e in fb.ddg.expressions if (rendered := _render_expression(e))
    )

    lines.extend(rendered for a in fb.auxiliary if (rendered := _render_auxiliary(a)))

    lines.extend(_render_dataflow_edge(e) for e in fb.ddg.dataflow_edges)
    lines.extend(_render_heap_flow_edge(e) for e in fb.ddg.heap_flow_edges)

    return "\n".join(lines) + "\n"
