"""Tests for prolog_model: frozen dataclasses and ID registry."""

import copy

import pytest

from org.mojo.tools.prolog_model import (
    AssignArrayStmt,
    AssignExprStmt,
    AssignFieldStmt,
    AssignInvokeStmt,
    AssignStaticFieldStmt,
    BranchExpr,
    CfgBlock,
    CfgEdge,
    CfgFacts,
    CfgTrap,
    ClassEntry,
    DataFlowEdge,
    DdgFacts,
    EdgeType,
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
    ExprNullCheck,
    ExprPhi,
    ExprStaticFieldRead,
    ExprVar,
    FieldEntry,
    FlowKind,
    HeapFlowEdge,
    IdRegistry,
    IdentityBinding,
    IdentityStmt,
    InvokeArgExpr,
    InvokeKind,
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
    StmtKind,
    SwitchCase,
    SwitchDefault,
    SwitchStmt,
    ThrowStmt,
    TypeArg,
    TypeKind,
    TypeNode,
    AstNodeFact,
    AstNodeTextFact,
    AstChildFact,
    AstInMethodFact,
    AstInClassFact,
    AstClassDeclFact,
    AstMethodDeclFact,
    AstFieldDeclFact,
    AstParamDeclFact,
    AstLocalVarDeclFact,
    AstImportFact,
    AstModifierFact,
    AstAnnotationFact,
    AstFacts,
)

# --- ClassEntry ---


class TestClassEntry:
    def test_construction(self):
        c = ClassEntry(
            id="c1",
            fqcn="com.example.OrderService",
            package="com.example",
            short_name="OrderService",
        )
        assert c.id == "c1"
        assert c.fqcn == "com.example.OrderService"
        assert c.package == "com.example"
        assert c.short_name == "OrderService"

    def test_frozen(self):
        c = ClassEntry(
            id="c1", fqcn="com.example.Foo", package="com.example", short_name="Foo"
        )
        with pytest.raises(AttributeError):
            c.id = "c2"


# --- MethodEntry ---


class TestMethodEntry:
    def test_construction(self):
        m = MethodEntry(
            id="m1",
            signature="<com.example.Svc: void handle()>",
            class_id="c1",
            name="handle",
            return_type_id="t1",
            param_type_ids=("t2", "t3"),
        )
        assert m.id == "m1"
        assert m.name == "handle"
        assert m.param_type_ids == ("t2", "t3")

    def test_frozen(self):
        m = MethodEntry(
            id="m1",
            signature="<com.example.Svc: void handle()>",
            class_id="c1",
            name="handle",
            return_type_id="t1",
            param_type_ids=(),
        )
        with pytest.raises(AttributeError):
            m.name = "other"

    def test_empty_params(self):
        m = MethodEntry(
            id="m1",
            signature="<com.example.Svc: void handle()>",
            class_id="c1",
            name="handle",
            return_type_id="t1",
            param_type_ids=(),
        )
        assert m.param_type_ids == ()


# --- FieldEntry ---


class TestFieldEntry:
    def test_construction(self):
        f = FieldEntry(
            id="f1",
            signature="<com.example.Order: int amount>",
            class_id="c1",
            name="amount",
            field_type_id="t1",
        )
        assert f.id == "f1"
        assert f.name == "amount"
        assert f.field_type_id == "t1"

    def test_frozen(self):
        f = FieldEntry(
            id="f1",
            signature="<com.example.Order: int amount>",
            class_id="c1",
            name="amount",
            field_type_id="t1",
        )
        with pytest.raises(AttributeError):
            f.name = "other"


# --- IdRegistry ---


class TestIdRegistry:
    def test_construction_empty(self):
        reg = IdRegistry(
            methods=frozenset(),
            classes=frozenset(),
            fields=frozenset(),
            entry_points=frozenset(),
            types=frozenset(),
            type_args=frozenset(),
        )
        assert len(reg.methods) == 0
        assert len(reg.classes) == 0
        assert len(reg.fields) == 0

    def test_construction_with_entries(self):
        c = ClassEntry(
            id="c1", fqcn="com.example.Svc", package="com.example", short_name="Svc"
        )
        m = MethodEntry(
            id="m1",
            signature="<com.example.Svc: void handle()>",
            class_id="c1",
            name="handle",
            return_type_id="t1",
            param_type_ids=(),
        )
        reg = IdRegistry(
            methods=frozenset([m]),
            classes=frozenset([c]),
            fields=frozenset(),
            entry_points=frozenset(["m1"]),
            types=frozenset(),
            type_args=frozenset(),
        )
        assert len(reg.methods) == 1
        assert len(reg.classes) == 1
        assert "m1" in reg.entry_points

    def test_frozen(self):
        reg = IdRegistry(
            methods=frozenset(),
            classes=frozenset(),
            fields=frozenset(),
            entry_points=frozenset(),
            types=frozenset(),
            type_args=frozenset(),
        )
        with pytest.raises(AttributeError):
            reg.methods = frozenset()


# --- TypeNode / TypeArg ---


class TestTypeNode:
    def test_construction(self):
        t = TypeNode(id="t1", kind=TypeKind.PARAMETERIZED, raw_name="java.util.List")
        assert t.id == "t1"
        assert t.kind == TypeKind.PARAMETERIZED
        assert t.raw_name == "java.util.List"

    def test_frozen(self):
        t = TypeNode(id="t1", kind=TypeKind.CLASS, raw_name="int")
        with pytest.raises(AttributeError):
            t.id = "t2"


class TestTypeArg:
    def test_construction(self):
        a = TypeArg(parent_type_id="t1", index=0, child_type_id="t2")
        assert a.parent_type_id == "t1"
        assert a.index == 0
        assert a.child_type_id == "t2"

    def test_frozen(self):
        a = TypeArg(parent_type_id="t1", index=0, child_type_id="t2")
        with pytest.raises(AttributeError):
            a.index = 1


class TestTypeKind:
    def test_values(self):
        assert TypeKind.CLASS == "class"
        assert TypeKind.PARAMETERIZED == "parameterized"
        assert TypeKind.ARRAY == "array"
        assert TypeKind.WILDCARD == "wildcard"
        assert TypeKind.TYPE_VAR == "type_var"


# --- StrEnums ---


class TestEnums:
    def test_edge_type_values(self):
        assert EdgeType.UNCONDITIONAL == "unconditional"
        assert EdgeType.TRUE == "true"
        assert EdgeType.FALSE == "false"

    def test_stmt_kind_values(self):
        assert StmtKind.IDENTITY == "identity"
        assert StmtKind.ASSIGN == "assign"
        assert StmtKind.ASSIGN_INVOKE == "assign_invoke"
        assert StmtKind.INVOKE == "invoke"
        assert StmtKind.RETURN == "return"

    def test_flow_kind_values(self):
        assert FlowKind.LOCAL == "local"
        assert FlowKind.PARAM == "param"
        assert FlowKind.RETURN == "return"
        assert FlowKind.HEAP == "heap"

    def test_invoke_kind_values(self):
        assert InvokeKind.VIRTUAL == "virtual"
        assert InvokeKind.INTERFACE == "interface"
        assert InvokeKind.SPECIAL == "special"
        assert InvokeKind.STATIC == "static"
        assert InvokeKind.DYNAMIC == "dynamic"

    def test_identity_binding_values(self):
        assert IdentityBinding.PARAMETER == "parameter"
        assert IdentityBinding.THIS == "this"
        assert IdentityBinding.CAUGHT_EXCEPTION == "caught_exception"


# --- CFG facts ---


class TestCfgFacts:
    def test_cfg_block(self):
        b = CfgBlock(entry_point="m1", method_id="m2", block_id="B0")
        assert b.block_id == "B0"

    def test_cfg_edge(self):
        e = CfgEdge(
            entry_point="m1",
            method_id="m2",
            from_block="B0",
            to_block="B1",
            edge_type=EdgeType.TRUE,
        )
        assert e.edge_type == EdgeType.TRUE

    def test_cfg_trap(self):
        t = CfgTrap(
            entry_point="m1",
            method_id="m2",
            handler_block="B3",
            exception_type="RuntimeException",
            covered_blocks=frozenset(["B0", "B1"]),
        )
        assert "B0" in t.covered_blocks

    def test_cfg_facts_container(self):
        facts = CfgFacts(blocks=(), edges=(), traps=())
        assert len(facts.blocks) == 0

    def test_cfg_facts_frozen(self):
        facts = CfgFacts(blocks=(), edges=(), traps=())
        with pytest.raises(AttributeError):
            facts.blocks = ()


# --- Statement facts ---


class TestStatementFacts:
    def test_identity_stmt(self):
        s = IdentityStmt(
            entry_point="m1",
            method_id="m2",
            stmt_id="s0",
            line=10,
            var="x",
            param_index=0,
        )
        assert s.var == "x"
        assert s.param_index == 0

    def test_assign_expr_stmt(self):
        s = AssignExprStmt(
            entry_point="m1",
            method_id="m2",
            stmt_id="s1",
            line=11,
            lhs_var="x",
            expr_id="e1",
        )
        assert s.lhs_var == "x"
        assert s.expr_id == "e1"

    def test_assign_field_stmt(self):
        s = AssignFieldStmt(
            entry_point="m1",
            method_id="m2",
            stmt_id="s1",
            line=11,
            object_var="this",
            field_id="f1",
            expr_id="e1",
        )
        assert s.field_id == "f1"

    def test_assign_static_field_stmt(self):
        s = AssignStaticFieldStmt(
            entry_point="m1",
            method_id="m2",
            stmt_id="s1",
            line=11,
            field_id="f1",
            expr_id="e1",
        )
        assert s.field_id == "f1"

    def test_assign_array_stmt(self):
        s = AssignArrayStmt(
            entry_point="m1",
            method_id="m2",
            stmt_id="s1",
            line=11,
            array_var="arr",
            index_var="i",
            expr_id="e1",
        )
        assert s.array_var == "arr"

    def test_invoke_stmt(self):
        s = InvokeStmt(
            entry_point="m1",
            method_id="m2",
            stmt_id="s3",
            line=15,
            target_method_id="m3",
            receiver_var="obj",
        )
        assert s.target_method_id == "m3"

    def test_assign_invoke_stmt(self):
        s = AssignInvokeStmt(
            entry_point="m1",
            method_id="m2",
            stmt_id="s3",
            line=15,
            lhs_var="result",
            target_method_id="m3",
            receiver_var="obj",
        )
        assert s.lhs_var == "result"

    def test_return_expr_stmt(self):
        s = ReturnExprStmt(
            entry_point="m1", method_id="m2", stmt_id="s5", line=20, expr_id="e2"
        )
        assert s.expr_id == "e2"

    def test_return_void_stmt(self):
        s = ReturnVoidStmt(entry_point="m1", method_id="m2", stmt_id="s5", line=20)
        assert s.line == 20

    def test_throw_stmt(self):
        s = ThrowStmt(entry_point="m1", method_id="m2", stmt_id="s4", line=18, var="ex")
        assert s.var == "ex"

    def test_switch_stmt(self):
        s = SwitchStmt(
            entry_point="m1", method_id="m2", stmt_id="s6", line=25, key_var="k"
        )
        assert s.key_var == "k"

    def test_monitor_enter(self):
        s = MonitorEnterStmt(
            entry_point="m1", method_id="m2", stmt_id="s7", line=30, var="lock"
        )
        assert s.var == "lock"

    def test_nop_stmt(self):
        s = NopStmt(entry_point="m1", method_id="m2", stmt_id="s8", line=0)
        assert s.line == 0


# --- Expression facts ---


class TestExpressionFacts:
    def test_expr_cmp(self):
        e = ExprCmp(
            entry_point="m1",
            method_id="m2",
            expr_id="e1",
            lhs_var="x",
            op="gt",
            rhs_var="y",
        )
        assert e.op == "gt"

    def test_expr_cmp_const(self):
        e = ExprCmpConst(
            entry_point="m1",
            method_id="m2",
            expr_id="e1",
            lhs_var="x",
            op="ge",
            value="650",
        )
        assert e.value == "650"

    def test_expr_instanceof(self):
        e = ExprInstanceof(
            entry_point="m1",
            method_id="m2",
            expr_id="e1",
            var="obj",
            type_name="java.lang.String",
        )
        assert e.type_name == "java.lang.String"

    def test_expr_cast(self):
        e = ExprCast(
            entry_point="m1",
            method_id="m2",
            expr_id="e1",
            var="obj",
            target_type="java.lang.String",
        )
        assert e.target_type == "java.lang.String"

    def test_expr_null_check(self):
        e = ExprNullCheck(
            entry_point="m1", method_id="m2", expr_id="e1", var="x", op="eq"
        )
        assert e.op == "eq"

    def test_expr_binop(self):
        e = ExprBinop(
            entry_point="m1",
            method_id="m2",
            expr_id="e1",
            left="x",
            op="add",
            right="y",
        )
        assert e.op == "add"

    def test_expr_neg(self):
        e = ExprNeg(entry_point="m1", method_id="m2", expr_id="e1", var="x")
        assert e.var == "x"

    def test_expr_length(self):
        e = ExprLength(entry_point="m1", method_id="m2", expr_id="e1", array_var="arr")
        assert e.array_var == "arr"

    def test_expr_field_read(self):
        e = ExprFieldRead(
            entry_point="m1",
            method_id="m2",
            expr_id="e1",
            object_var="this",
            field_id="f1",
        )
        assert e.field_id == "f1"

    def test_expr_static_field_read(self):
        e = ExprStaticFieldRead(
            entry_point="m1", method_id="m2", expr_id="e1", field_id="f1"
        )
        assert e.field_id == "f1"

    def test_expr_array_read(self):
        e = ExprArrayRead(
            entry_point="m1",
            method_id="m2",
            expr_id="e1",
            array_var="arr",
            index_var="i",
        )
        assert e.index_var == "i"

    def test_expr_new(self):
        e = ExprNew(
            entry_point="m1",
            method_id="m2",
            expr_id="e1",
            type_name="com.example.Order",
        )
        assert e.type_name == "com.example.Order"

    def test_expr_new_array(self):
        e = ExprNewArray(
            entry_point="m1",
            method_id="m2",
            expr_id="e1",
            type_name="int",
            size_var="n",
        )
        assert e.size_var == "n"

    def test_expr_new_multi_array(self):
        e = ExprNewMultiArray(
            entry_point="m1",
            method_id="m2",
            expr_id="e1",
            type_name="int",
            num_dimensions=3,
        )
        assert e.num_dimensions == 3

    def test_expr_var(self):
        e = ExprVar(entry_point="m1", method_id="m2", expr_id="e1", var="x")
        assert e.var == "x"

    def test_expr_const_int(self):
        e = ExprConst(
            entry_point="m1", method_id="m2", expr_id="e1", const_type="int", value="42"
        )
        assert e.const_type == "int"
        assert e.value == "42"

    def test_expr_const_null(self):
        e = ExprConstNull(entry_point="m1", method_id="m2", expr_id="e1")
        assert e.expr_id == "e1"

    def test_expr_const_string(self):
        e = ExprConst(
            entry_point="m1",
            method_id="m2",
            expr_id="e1",
            const_type="string",
            value="hello",
        )
        assert e.value == "hello"

    def test_expr_caught_exception(self):
        e = ExprCaughtException(
            entry_point="m1",
            method_id="m2",
            expr_id="e1",
            exception_type="java.lang.Exception",
        )
        assert e.exception_type == "java.lang.Exception"

    def test_expr_phi(self):
        e = ExprPhi(entry_point="m1", method_id="m2", expr_id="e1")
        assert e.expr_id == "e1"

    def test_phi_input(self):
        p = PhiInput(entry_point="m1", method_id="m2", expr_id="e1", index=0, var="x")
        assert p.index == 0


# --- Dataflow facts ---


class TestDataflowFacts:
    def test_data_flow_edge(self):
        e = DataFlowEdge(
            entry_point="m1",
            from_method="m2",
            from_stmt="s1",
            to_method="m3",
            to_stmt="s2",
            kind=FlowKind.PARAM,
        )
        assert e.kind == FlowKind.PARAM

    def test_heap_flow_edge(self):
        e = HeapFlowEdge(
            entry_point="m1",
            from_method="m2",
            from_stmt="s1",
            to_method="m2",
            to_stmt="s3",
            field_id="f1",
        )
        assert e.field_id == "f1"


# --- Auxiliary facts ---


class TestAuxiliaryFacts:
    def test_stmt_in_block(self):
        s = StmtInBlock(
            entry_point="m1", method_id="m2", stmt_id="s1", block_id="B0", stmt_index=0
        )
        assert s.stmt_index == 0

    def test_branch_expr(self):
        b = BranchExpr(entry_point="m1", method_id="m2", block_id="B0", expr_id="e1")
        assert b.expr_id == "e1"

    def test_invoke_arg_expr(self):
        a = InvokeArgExpr(
            entry_point="m1", method_id="m2", stmt_id="s3", arg_index=0, expr_id="e1"
        )
        assert a.arg_index == 0

    def test_invoke_type(self):
        t = InvokeType(
            entry_point="m1", method_id="m2", stmt_id="s3", kind=InvokeKind.VIRTUAL
        )
        assert t.kind == InvokeKind.VIRTUAL

    def test_switch_case(self):
        s = SwitchCase(
            entry_point="m1",
            method_id="m2",
            stmt_id="s6",
            case_value=42,
            target_block="B5",
        )
        assert s.case_value == 42

    def test_switch_default(self):
        s = SwitchDefault(
            entry_point="m1", method_id="m2", stmt_id="s6", target_block="B10"
        )
        assert s.target_block == "B10"


# --- PrologFactBase ---


class TestPrologFactBase:
    def test_construction_empty(self):
        reg = IdRegistry(
            methods=frozenset(),
            classes=frozenset(),
            fields=frozenset(),
            entry_points=frozenset(),
            types=frozenset(),
            type_args=frozenset(),
        )
        cfg = CfgFacts(blocks=(), edges=(), traps=())
        ddg = DdgFacts(
            statements=(),
            expressions=(),
            dataflow_edges=(),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(registry=reg, cfg=cfg, ddg=ddg, auxiliary=())
        assert fb.registry == reg
        assert fb.cfg == cfg
        assert fb.ddg == ddg

    def test_frozen(self):
        reg = IdRegistry(
            methods=frozenset(),
            classes=frozenset(),
            fields=frozenset(),
            entry_points=frozenset(),
            types=frozenset(),
            type_args=frozenset(),
        )
        cfg = CfgFacts(blocks=(), edges=(), traps=())
        ddg = DdgFacts(
            statements=(),
            expressions=(),
            dataflow_edges=(),
            heap_flow_edges=(),
        )
        fb = PrologFactBase(registry=reg, cfg=cfg, ddg=ddg, auxiliary=())
        with pytest.raises(AttributeError):
            fb.registry = reg


# --- Immutability of nested structures ---


class TestDoesNotMutateInput:
    def test_cfg_trap_covered_blocks_frozen(self):
        t = CfgTrap(
            entry_point="m1",
            method_id="m2",
            handler_block="B3",
            exception_type="Exception",
            covered_blocks=frozenset(["B0"]),
        )
        with pytest.raises(AttributeError):
            t.covered_blocks.add("B1")


# --- AST Facts ---


class TestAstNodeFact:
    def test_construction(self):
        f = AstNodeFact(
            node_id="a1",
            kind="for_loop",
            parent_id="a0",
            start_line=10,
            end_line=20,
        )
        assert f.node_id == "a1"
        assert f.kind == "for_loop"

    def test_frozen(self):
        f = AstNodeFact(
            node_id="a1",
            kind="if",
            parent_id="a0",
            start_line=1,
            end_line=5,
        )
        with pytest.raises(AttributeError):
            f.kind = "while_loop"


class TestAstChildFact:
    def test_construction(self):
        f = AstChildFact(parent_id="a0", child_id="a1", index=0)
        assert f.index == 0

    def test_frozen(self):
        f = AstChildFact(parent_id="a0", child_id="a1", index=0)
        with pytest.raises(AttributeError):
            f.index = 1


class TestAstClassDeclFact:
    def test_construction(self):
        f = AstClassDeclFact(
            node_id="a0",
            class_id="c1",
            kind="class",
            name="OrderService",
            start_line=5,
            end_line=120,
        )
        assert f.name == "OrderService"


class TestAstMethodDeclFact:
    def test_construction(self):
        f = AstMethodDeclFact(
            node_id="a1",
            method_id="m1",
            name="process",
            return_type="String",
            start_line=10,
            end_line=45,
        )
        assert f.method_id == "m1"


class TestAstFacts:
    def test_construction(self):
        facts = AstFacts(
            nodes=(
                AstNodeFact(
                    node_id="a1", kind="class", parent_id="", start_line=1, end_line=10
                ),
            ),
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
        assert len(facts.nodes) == 1

    def test_frozen(self):
        facts = AstFacts(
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
        with pytest.raises(AttributeError):
            facts.nodes = ()
