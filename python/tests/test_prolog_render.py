"""Tests for prolog_render: intermediate model → Prolog text."""

from org.mojo.tools.prolog_model import (
    AssignExprStmt,
    AssignInvokeStmt,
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
    BranchExpr,
    CallFact,
    CfgBlock,
    CfgEdge,
    CfgFacts,
    CfgTrap,
    ClassEntry,
    DataFlowEdge,
    DdgFacts,
    EdgeType,
    ExprBinop,
    ExprCmpConst,
    ExprConst,
    ExprFieldRead,
    ExprVar,
    FieldEntry,
    FlowKind,
    HeapFlowEdge,
    IdentityStmt,
    IdRegistry,
    InvokeStmt,
    InvokeType,
    InvokeKind,
    MethodEntry,
    PrologFactBase,
    ReturnExprStmt,
    ReturnVoidStmt,
    StmtInBlock,
    TypeArg,
    TypeKind,
    TypeNode,
)
from org.mojo.tools.prolog_render import render_fact_base

# === Helpers ===


def _make_registry(
    methods=frozenset(),
    classes=frozenset(),
    fields=frozenset(),
    entry_points=frozenset(),
    types=frozenset(),
    type_args=frozenset(),
):
    return IdRegistry(
        methods=methods,
        classes=classes,
        fields=fields,
        entry_points=entry_points,
        types=types,
        type_args=type_args,
    )


def _make_method(
    mid="m1",
    sig="<com.example.Svc: void handle()>",
    class_id="c1",
    return_type_id="t1",
    param_type_ids=(),
):
    return MethodEntry(
        id=mid,
        signature=sig,
        class_id=class_id,
        name="handle",
        return_type_id=return_type_id,
        param_type_ids=param_type_ids,
    )


def _make_class(cid="c1", fqcn="com.example.Svc"):
    return ClassEntry(
        id=cid,
        fqcn=fqcn,
        package="com.example",
        short_name="Svc",
    )


def _make_field(
    fid="f1", sig="<com.example.Svc: int count>", class_id="c1", field_type_id="t2"
):
    return FieldEntry(
        id=fid,
        signature=sig,
        class_id=class_id,
        name="count",
        field_type_id=field_type_id,
    )


EMPTY_CFG = CfgFacts(blocks=(), edges=(), traps=())
EMPTY_DDG = DdgFacts(
    statements=(), expressions=(), dataflow_edges=(), heap_flow_edges=()
)


# === Registry Rendering ===


class TestRenderRegistry:
    def test_renders_method_id(self):
        method = _make_method()
        registry = _make_registry(methods=frozenset({method}))
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "method_id(m1, '<com.example.Svc: void handle()>')." in text

    def test_renders_method_class(self):
        method = _make_method()
        registry = _make_registry(methods=frozenset({method}))
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "method_class(m1, c1)." in text

    def test_renders_method_name(self):
        method = _make_method()
        registry = _make_registry(methods=frozenset({method}))
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "method_name(m1, 'handle')." in text

    def test_renders_method_return_type(self):
        method = _make_method()
        registry = _make_registry(methods=frozenset({method}))
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "method_return_type(m1, t1)." in text

    def test_renders_method_params(self):
        method = MethodEntry(
            id="m1",
            signature="<com.example.Svc: void process(int, java.lang.String)>",
            class_id="c1",
            name="process",
            return_type_id="t1",
            param_type_ids=("t2", "t3"),
        )
        registry = _make_registry(methods=frozenset({method}))
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "method_param_type(m1, 0, t2)." in text
        assert "method_param_type(m1, 1, t3)." in text

    def test_renders_class_id(self):
        cls = _make_class()
        registry = _make_registry(classes=frozenset({cls}))
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "class_id(c1, 'com.example.Svc')." in text

    def test_renders_class_package(self):
        cls = _make_class()
        registry = _make_registry(classes=frozenset({cls}))
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "class_package(c1, 'com.example')." in text

    def test_renders_class_short_name(self):
        cls = _make_class()
        registry = _make_registry(classes=frozenset({cls}))
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "class_short_name(c1, 'Svc')." in text

    def test_renders_field_facts(self):
        field = _make_field()
        registry = _make_registry(fields=frozenset({field}))
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "field_id(f1, '<com.example.Svc: int count>')." in text
        assert "field_class(f1, c1)." in text
        assert "field_name(f1, 'count')." in text
        assert "field_type(f1, t2)." in text

    def test_renders_entry_point(self):
        registry = _make_registry(entry_points=frozenset({"m1"}))
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "entry_point(m1)." in text


# === CFG Rendering ===


class TestRenderCfg:
    def test_renders_block(self):
        cfg = CfgFacts(
            blocks=(CfgBlock(entry_point="m1", method_id="m1", block_id="B0"),),
            edges=(),
            traps=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=cfg, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "cfg_block(m1, m1, 'B0')." in text

    def test_renders_edge(self):
        cfg = CfgFacts(
            blocks=(),
            edges=(
                CfgEdge(
                    entry_point="m1",
                    method_id="m1",
                    from_block="B0",
                    to_block="B1",
                    edge_type=EdgeType.TRUE,
                ),
            ),
            traps=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=cfg, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "cfg_edge(m1, m1, 'B0', 'B1', true)." in text

    def test_renders_trap(self):
        cfg = CfgFacts(
            blocks=(),
            edges=(),
            traps=(
                CfgTrap(
                    entry_point="m1",
                    method_id="m1",
                    handler_block="B3",
                    exception_type="java.lang.Exception",
                    covered_blocks=frozenset({"B0", "B1"}),
                ),
            ),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=cfg, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "cfg_trap(m1, m1, 'B3', 'java.lang.Exception')." in text
        assert "cfg_trap_covers(m1, m1, 'B3', 'B0')." in text
        assert "cfg_trap_covers(m1, m1, 'B3', 'B1')." in text


# === Statement Rendering ===


class TestRenderStatements:
    def test_renders_identity_stmt(self):
        ddg = DdgFacts(
            statements=(
                IdentityStmt(
                    entry_point="m1",
                    method_id="m1",
                    stmt_id="s0",
                    line=10,
                    var="i0",
                    param_index=0,
                ),
            ),
            expressions=(),
            dataflow_edges=(),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=EMPTY_CFG, ddg=ddg, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "identity_stmt(m1, m1, s0, 10, 'i0', 0)." in text

    def test_renders_assigns_expr(self):
        ddg = DdgFacts(
            statements=(
                AssignExprStmt(
                    entry_point="m1",
                    method_id="m1",
                    stmt_id="s1",
                    line=12,
                    lhs_var="x",
                    expr_id="e1",
                ),
            ),
            expressions=(),
            dataflow_edges=(),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=EMPTY_CFG, ddg=ddg, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "assigns_expr(m1, m1, s1, 12, 'x', e1)." in text

    def test_renders_invokes(self):
        ddg = DdgFacts(
            statements=(
                InvokeStmt(
                    entry_point="m1",
                    method_id="m1",
                    stmt_id="s2",
                    line=15,
                    target_method_id="m2",
                    receiver_var="r0",
                ),
            ),
            expressions=(),
            dataflow_edges=(),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=EMPTY_CFG, ddg=ddg, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "invokes(m1, m1, s2, 15, m2, 'r0')." in text

    def test_renders_assign_invokes(self):
        ddg = DdgFacts(
            statements=(
                AssignInvokeStmt(
                    entry_point="m1",
                    method_id="m1",
                    stmt_id="s2",
                    line=15,
                    lhs_var="result",
                    target_method_id="m2",
                    receiver_var="r0",
                ),
            ),
            expressions=(),
            dataflow_edges=(),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=EMPTY_CFG, ddg=ddg, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "assign_invokes(m1, m1, s2, 15, 'result', m2, 'r0')." in text

    def test_renders_returns_expr(self):
        ddg = DdgFacts(
            statements=(
                ReturnExprStmt(
                    entry_point="m1",
                    method_id="m1",
                    stmt_id="s3",
                    line=20,
                    expr_id="e2",
                ),
            ),
            expressions=(),
            dataflow_edges=(),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=EMPTY_CFG, ddg=ddg, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "returns_expr(m1, m1, s3, 20, e2)." in text

    def test_renders_return_void(self):
        ddg = DdgFacts(
            statements=(
                ReturnVoidStmt(
                    entry_point="m1",
                    method_id="m1",
                    stmt_id="s3",
                    line=20,
                ),
            ),
            expressions=(),
            dataflow_edges=(),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=EMPTY_CFG, ddg=ddg, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "return_void(m1, m1, s3, 20)." in text


# === Expression Rendering ===


class TestRenderExpressions:
    def test_renders_expr_var(self):
        ddg = DdgFacts(
            statements=(),
            expressions=(
                ExprVar(entry_point="m1", method_id="m1", expr_id="e1", var="x"),
            ),
            dataflow_edges=(),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=EMPTY_CFG, ddg=ddg, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "expr_var(m1, m1, e1, 'x')." in text

    def test_renders_expr_const(self):
        ddg = DdgFacts(
            statements=(),
            expressions=(
                ExprConst(
                    entry_point="m1",
                    method_id="m1",
                    expr_id="e1",
                    const_type="int",
                    value="42",
                ),
            ),
            dataflow_edges=(),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=EMPTY_CFG, ddg=ddg, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "expr_const_int(m1, m1, e1, '42')." in text

    def test_renders_expr_const_string_quoted(self):
        ddg = DdgFacts(
            statements=(),
            expressions=(
                ExprConst(
                    entry_point="m1",
                    method_id="m1",
                    expr_id="e1",
                    const_type="string",
                    value="hello world",
                ),
            ),
            dataflow_edges=(),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=EMPTY_CFG, ddg=ddg, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "expr_const_string(m1, m1, e1, 'hello world')." in text

    def test_renders_expr_binop(self):
        ddg = DdgFacts(
            statements=(),
            expressions=(
                ExprBinop(
                    entry_point="m1",
                    method_id="m1",
                    expr_id="e1",
                    left="x",
                    op="add",
                    right="y",
                ),
            ),
            dataflow_edges=(),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=EMPTY_CFG, ddg=ddg, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "expr_binop(m1, m1, e1, 'x', 'add', 'y')." in text

    def test_renders_expr_cmp_const(self):
        ddg = DdgFacts(
            statements=(),
            expressions=(
                ExprCmpConst(
                    entry_point="m1",
                    method_id="m1",
                    expr_id="e1",
                    lhs_var="x",
                    op="gt",
                    value="0",
                ),
            ),
            dataflow_edges=(),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=EMPTY_CFG, ddg=ddg, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "expr_cmp_const(m1, m1, e1, 'x', 'gt', '0')." in text

    def test_renders_expr_field_read(self):
        ddg = DdgFacts(
            statements=(),
            expressions=(
                ExprFieldRead(
                    entry_point="m1",
                    method_id="m1",
                    expr_id="e1",
                    object_var="r0",
                    field_id="f1",
                ),
            ),
            dataflow_edges=(),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=EMPTY_CFG, ddg=ddg, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "expr_field_read(m1, m1, e1, 'r0', f1)." in text


# === Auxiliary Rendering ===


class TestRenderAuxiliary:
    def test_renders_stmt_in_block(self):
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(
                StmtInBlock(
                    entry_point="m1",
                    method_id="m1",
                    stmt_id="s0",
                    block_id="B0",
                    stmt_index=0,
                ),
            ),
        )
        text = render_fact_base(fb)
        assert "stmt_in_block(m1, m1, s0, 'B0', 0)." in text

    def test_renders_branch_expr(self):
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(
                BranchExpr(
                    entry_point="m1",
                    method_id="m1",
                    block_id="B1",
                    expr_id="e1",
                ),
            ),
        )
        text = render_fact_base(fb)
        assert "branch_expr(m1, m1, 'B1', e1)." in text

    def test_renders_invoke_type(self):
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(
                InvokeType(
                    entry_point="m1",
                    method_id="m1",
                    stmt_id="s2",
                    kind=InvokeKind.VIRTUAL,
                ),
            ),
        )
        text = render_fact_base(fb)
        assert "invoke_type(m1, m1, s2, virtual)." in text


# === Dataflow Rendering ===


class TestRenderDataflow:
    def test_renders_data_flows(self):
        ddg = DdgFacts(
            statements=(),
            expressions=(),
            dataflow_edges=(
                DataFlowEdge(
                    entry_point="m1",
                    from_method="m1",
                    from_stmt="s0",
                    to_method="m1",
                    to_stmt="s1",
                    kind=FlowKind.LOCAL,
                ),
            ),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=EMPTY_CFG, ddg=ddg, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "data_flows(m1, m1, s0, m1, s1, local)." in text

    def test_renders_heap_flow(self):
        ddg = DdgFacts(
            statements=(),
            expressions=(),
            dataflow_edges=(),
            heap_flow_edges=(
                HeapFlowEdge(
                    entry_point="m1",
                    from_method="m1",
                    from_stmt="s0",
                    to_method="m1",
                    to_stmt="s1",
                    field_id="f1",
                ),
            ),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=EMPTY_CFG, ddg=ddg, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "heap_flow(m1, m1, s0, m1, s1, f1)." in text


# === Quoting ===


class TestPrologQuoting:
    def test_quotes_string_with_special_chars(self):
        cls = ClassEntry(
            id="c1",
            fqcn="com.example.Svc$Inner",
            package="com.example",
            short_name="Svc$Inner",
        )
        registry = _make_registry(classes=frozenset({cls}))
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "class_id(c1, 'com.example.Svc$Inner')." in text

    def test_escapes_single_quotes_in_strings(self):
        ddg = DdgFacts(
            statements=(),
            expressions=(
                ExprConst(
                    entry_point="m1",
                    method_id="m1",
                    expr_id="e1",
                    const_type="string",
                    value="it's",
                ),
            ),
            dataflow_edges=(),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(), cfg=EMPTY_CFG, ddg=ddg, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "expr_const_string(m1, m1, e1, 'it''s')." in text


# === Type Registry Rendering ===


class TestRenderTypeRegistry:
    def test_renders_type_node(self):
        tn = TypeNode(id="t1", kind=TypeKind.CLASS, raw_name="void")
        registry = _make_registry(types=frozenset({tn}))
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "type(t1, class, 'void')." in text

    def test_renders_parameterized_type_node(self):
        tn = TypeNode(id="t1", kind=TypeKind.PARAMETERIZED, raw_name="java.util.List")
        registry = _make_registry(types=frozenset({tn}))
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "type(t1, parameterized, 'java.util.List')." in text

    def test_renders_type_arg(self):
        ta = TypeArg(parent_type_id="t1", index=0, child_type_id="t2")
        registry = _make_registry(type_args=frozenset({ta}))
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "type_arg(t1, 0, t2)." in text

    def test_renders_method_with_type_ids(self):
        tn_void = TypeNode(id="t1", kind=TypeKind.CLASS, raw_name="void")
        tn_int = TypeNode(id="t2", kind=TypeKind.CLASS, raw_name="int")
        method = _make_method(return_type_id="t1", param_type_ids=("t2",))
        registry = _make_registry(
            methods=frozenset({method}),
            types=frozenset({tn_void, tn_int}),
        )
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "method_return_type(m1, t1)." in text
        assert "method_param_type(m1, 0, t2)." in text

    def test_renders_field_with_type_id(self):
        tn = TypeNode(id="t2", kind=TypeKind.CLASS, raw_name="int")
        field = _make_field(field_type_id="t2")
        registry = _make_registry(
            fields=frozenset({field}),
            types=frozenset({tn}),
        )
        fb = PrologFactBase(
            registry=registry, cfg=EMPTY_CFG, ddg=EMPTY_DDG, auxiliary=()
        )
        text = render_fact_base(fb)
        assert "field_type(f1, t2)." in text


# === AST Rendering ===


class TestRenderAstFacts:
    def test_renders_ast_node(self):
        node = AstNodeFact(
            node_id="a1", kind="class", parent_id="", start_line=1, end_line=10
        )
        ast = AstFacts(
            nodes=(node,),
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
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert "ast_node(a1, class, '', 1, 10)." in text

    def test_renders_ast_node_text(self):
        node_text = AstNodeTextFact(node_id="a1", text="MyClass")
        ast = AstFacts(
            nodes=(),
            node_texts=(node_text,),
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
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert "ast_node_text(a1, 'MyClass')." in text

    def test_renders_ast_child(self):
        child = AstChildFact(parent_id="a1", child_id="a2", index=0)
        ast = AstFacts(
            nodes=(),
            node_texts=(),
            children=(child,),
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
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert "ast_child(a1, a2, 0)." in text

    def test_renders_ast_in_method(self):
        in_method = AstInMethodFact(node_id="a1", method_id="m1")
        ast = AstFacts(
            nodes=(),
            node_texts=(),
            children=(),
            in_methods=(in_method,),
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
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert "ast_in_method(a1, m1)." in text

    def test_renders_ast_in_class(self):
        in_class = AstInClassFact(node_id="a1", class_id="c1")
        ast = AstFacts(
            nodes=(),
            node_texts=(),
            children=(),
            in_methods=(),
            in_classes=(in_class,),
            class_decls=(),
            method_decls=(),
            field_decls=(),
            param_decls=(),
            local_var_decls=(),
            imports=(),
            modifiers=(),
            annotations=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert "ast_in_class(a1, c1)." in text

    def test_renders_ast_class_decl(self):
        class_decl = AstClassDeclFact(
            node_id="a1",
            class_id="c1",
            kind="class",
            name="MyClass",
            start_line=1,
            end_line=10,
        )
        ast = AstFacts(
            nodes=(),
            node_texts=(),
            children=(),
            in_methods=(),
            in_classes=(),
            class_decls=(class_decl,),
            method_decls=(),
            field_decls=(),
            param_decls=(),
            local_var_decls=(),
            imports=(),
            modifiers=(),
            annotations=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert "ast_class_decl(a1, c1, class, 'MyClass', 1, 10)." in text

    def test_renders_ast_method_decl(self):
        method_decl = AstMethodDeclFact(
            node_id="a1",
            method_id="m1",
            name="handle",
            return_type="void",
            start_line=5,
            end_line=8,
        )
        ast = AstFacts(
            nodes=(),
            node_texts=(),
            children=(),
            in_methods=(),
            in_classes=(),
            class_decls=(),
            method_decls=(method_decl,),
            field_decls=(),
            param_decls=(),
            local_var_decls=(),
            imports=(),
            modifiers=(),
            annotations=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert "ast_method_decl(a1, m1, 'handle', 'void', 5, 8)." in text

    def test_renders_ast_field_decl(self):
        field_decl = AstFieldDeclFact(
            node_id="a1", class_id="c1", field_name="count", type_name="int", line=3
        )
        ast = AstFacts(
            nodes=(),
            node_texts=(),
            children=(),
            in_methods=(),
            in_classes=(),
            class_decls=(),
            method_decls=(),
            field_decls=(field_decl,),
            param_decls=(),
            local_var_decls=(),
            imports=(),
            modifiers=(),
            annotations=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert "ast_field_decl(a1, c1, 'count', 'int', 3)." in text

    def test_renders_ast_param_decl(self):
        param_decl = AstParamDeclFact(
            node_id="a1",
            method_id="m1",
            index=0,
            param_name="arg",
            type_name="int",
            line=5,
        )
        ast = AstFacts(
            nodes=(),
            node_texts=(),
            children=(),
            in_methods=(),
            in_classes=(),
            class_decls=(),
            method_decls=(),
            field_decls=(),
            param_decls=(param_decl,),
            local_var_decls=(),
            imports=(),
            modifiers=(),
            annotations=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert "ast_param_decl(a1, m1, 0, 'arg', 'int', 5)." in text

    def test_renders_ast_local_var_decl(self):
        local_var_decl = AstLocalVarDeclFact(
            node_id="a1", method_id="m1", var_name="i", type_name="int", line=6
        )
        ast = AstFacts(
            nodes=(),
            node_texts=(),
            children=(),
            in_methods=(),
            in_classes=(),
            class_decls=(),
            method_decls=(),
            field_decls=(),
            param_decls=(),
            local_var_decls=(local_var_decl,),
            imports=(),
            modifiers=(),
            annotations=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert "ast_local_var_decl(a1, m1, 'i', 'int', 6)." in text

    def test_renders_ast_import_non_static(self):
        import_fact = AstImportFact(
            class_id="c1", imported_name="java.util.List", is_static=False
        )
        ast = AstFacts(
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
            imports=(import_fact,),
            modifiers=(),
            annotations=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert "ast_import(c1, 'java.util.List', false)." in text

    def test_renders_ast_import_static(self):
        import_fact = AstImportFact(
            class_id="c1",
            imported_name="java.util.Objects.requireNonNull",
            is_static=True,
        )
        ast = AstFacts(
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
            imports=(import_fact,),
            modifiers=(),
            annotations=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert "ast_import(c1, 'java.util.Objects.requireNonNull', true)." in text

    def test_renders_ast_modifier(self):
        modifier = AstModifierFact(node_id="a1", modifier="public")
        ast = AstFacts(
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
            modifiers=(modifier,),
            annotations=(),
        )
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert "ast_modifier(a1, 'public')." in text

    def test_renders_ast_annotation(self):
        annotation = AstAnnotationFact(node_id="a1", annotation_name="Override")
        ast = AstFacts(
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
            annotations=(annotation,),
        )
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert "ast_annotation(a1, 'Override')." in text

    def test_renders_all_ast_facts_together(self):
        node = AstNodeFact(
            node_id="a1", kind="class", parent_id="", start_line=1, end_line=10
        )
        node_text = AstNodeTextFact(node_id="a1", text="MyClass")
        child = AstChildFact(parent_id="a1", child_id="a2", index=0)
        in_method = AstInMethodFact(node_id="a1", method_id="m1")
        in_class = AstInClassFact(node_id="a1", class_id="c1")
        class_decl = AstClassDeclFact(
            node_id="a1",
            class_id="c1",
            kind="class",
            name="MyClass",
            start_line=1,
            end_line=10,
        )
        method_decl = AstMethodDeclFact(
            node_id="a2",
            method_id="m1",
            name="handle",
            return_type="void",
            start_line=5,
            end_line=8,
        )
        field_decl = AstFieldDeclFact(
            node_id="a3", class_id="c1", field_name="count", type_name="int", line=3
        )
        param_decl = AstParamDeclFact(
            node_id="a4",
            method_id="m1",
            index=0,
            param_name="arg",
            type_name="int",
            line=5,
        )
        local_var_decl = AstLocalVarDeclFact(
            node_id="a5", method_id="m1", var_name="i", type_name="int", line=6
        )
        import_fact = AstImportFact(
            class_id="c1", imported_name="java.util.List", is_static=False
        )
        modifier = AstModifierFact(node_id="a1", modifier="public")
        annotation = AstAnnotationFact(node_id="a1", annotation_name="Override")
        ast = AstFacts(
            nodes=(node,),
            node_texts=(node_text,),
            children=(child,),
            in_methods=(in_method,),
            in_classes=(in_class,),
            class_decls=(class_decl,),
            method_decls=(method_decl,),
            field_decls=(field_decl,),
            param_decls=(param_decl,),
            local_var_decls=(local_var_decl,),
            imports=(import_fact,),
            modifiers=(modifier,),
            annotations=(annotation,),
        )
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert "ast_node(a1, class, '', 1, 10)." in text
        assert "ast_node_text(a1, 'MyClass')." in text
        assert "ast_child(a1, a2, 0)." in text
        assert "ast_in_method(a1, m1)." in text
        assert "ast_in_class(a1, c1)." in text
        assert "ast_class_decl(a1, c1, class, 'MyClass', 1, 10)." in text
        assert "ast_method_decl(a2, m1, 'handle', 'void', 5, 8)." in text
        assert "ast_field_decl(a3, c1, 'count', 'int', 3)." in text
        assert "ast_param_decl(a4, m1, 0, 'arg', 'int', 5)." in text
        assert "ast_local_var_decl(a5, m1, 'i', 'int', 6)." in text
        assert "ast_import(c1, 'java.util.List', false)." in text
        assert "ast_modifier(a1, 'public')." in text
        assert "ast_annotation(a1, 'Override')." in text

    def test_renders_empty_ast(self):
        ast = AstFacts(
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
        fb = PrologFactBase(
            registry=_make_registry(),
            cfg=EMPTY_CFG,
            ddg=EMPTY_DDG,
            auxiliary=(),
            ast=ast,
        )
        text = render_fact_base(fb)
        assert ":- discontiguous" in text
