"""Tests for jimple_parse — Jimple IR expression parser."""

import pytest

from org.mojo.tools.jimple_parse import (
    parse_rhs,
    parse_invoke_expr,
    parse_branch_condition,
    ParsedExpr,
)


class TestParseRhsStringConst:
    def test_simple_string(self):
        result = parse_rhs('"hello"')
        assert result == ParsedExpr(kind="const_string", value="hello")

    def test_empty_string(self):
        result = parse_rhs('""')
        assert result == ParsedExpr(kind="const_string", value="")

    def test_string_with_special_chars(self):
        result = parse_rhs('"newResBusGovActBa"')
        assert result == ParsedExpr(kind="const_string", value="newResBusGovActBa")


class TestParseRhsIntConst:
    def test_zero(self):
        result = parse_rhs("0")
        assert result == ParsedExpr(kind="const_int", value="0")

    def test_positive(self):
        result = parse_rhs("42")
        assert result == ParsedExpr(kind="const_int", value="42")

    def test_negative(self):
        result = parse_rhs("-1")
        assert result == ParsedExpr(kind="const_int", value="-1")


class TestParseRhsNull:
    def test_null(self):
        result = parse_rhs("null")
        assert result == ParsedExpr(kind="const_null")


class TestParseRhsVar:
    def test_stack_var(self):
        result = parse_rhs("$stack10")
        assert result == ParsedExpr(kind="var", var="$stack10")

    def test_named_var(self):
        result = parse_rhs("tmpPostalCode")
        assert result == ParsedExpr(kind="var", var="tmpPostalCode")

    def test_this(self):
        result = parse_rhs("this")
        assert result == ParsedExpr(kind="var", var="this")


class TestParseRhsFieldRead:
    def test_instance_field(self):
        result = parse_rhs(
            "this.<com.example.web.LookupAction: java.util.List itemList>"
        )
        assert result == ParsedExpr(
            kind="field_read",
            object_var="this",
            field_sig="<com.example.web.LookupAction: java.util.List itemList>",
        )

    def test_stack_var_field(self):
        result = parse_rhs("$stack5.<com.example.Foo: int bar>")
        assert result == ParsedExpr(
            kind="field_read",
            object_var="$stack5",
            field_sig="<com.example.Foo: int bar>",
        )


class TestParseRhsStaticField:
    def test_static_field(self):
        result = parse_rhs("<com.example.Config: java.lang.String DEFAULT>")
        assert result == ParsedExpr(
            kind="static_field_read",
            field_sig="<com.example.Config: java.lang.String DEFAULT>",
        )


class TestParseRhsNew:
    def test_new_object(self):
        result = parse_rhs("new com.example.domain.Address")
        assert result == ParsedExpr(kind="new", type_name="com.example.domain.Address")


class TestParseRhsNewArray:
    def test_new_array(self):
        result = parse_rhs("newarray (java.lang.String)[$stack5]")
        assert result == ParsedExpr(
            kind="new_array", type_name="java.lang.String", size_var="$stack5"
        )


class TestParseRhsCast:
    def test_cast(self):
        result = parse_rhs("(com.example.ejb.IServiceFacade) $stack9")
        assert result == ParsedExpr(
            kind="cast",
            var="$stack9",
            type_name="com.example.ejb.IServiceFacade",
        )


class TestParseRhsInstanceof:
    def test_instanceof(self):
        result = parse_rhs("$stack5 instanceof java.lang.String")
        assert result == ParsedExpr(
            kind="instanceof", var="$stack5", type_name="java.lang.String"
        )


class TestParseRhsLengthof:
    def test_lengthof(self):
        result = parse_rhs("lengthof $stack5")
        assert result == ParsedExpr(kind="length", var="$stack5")


class TestParseRhsNeg:
    def test_neg(self):
        result = parse_rhs("neg $x")
        assert result == ParsedExpr(kind="neg", var="$x")


class TestParseRhsBinop:
    def test_add(self):
        result = parse_rhs("$stack1 + 1")
        assert result == ParsedExpr(kind="binop", left="$stack1", op="+", right="1")

    def test_sub(self):
        result = parse_rhs("i#1 - 1")
        assert result == ParsedExpr(kind="binop", left="i#1", op="-", right="1")

    def test_cmp(self):
        result = parse_rhs("$stack1 cmp $stack2")
        assert result == ParsedExpr(
            kind="binop", left="$stack1", op="cmp", right="$stack2"
        )


class TestParseRhsArrayRead:
    def test_array_read(self):
        result = parse_rhs("$stack5[$stack6]")
        assert result == ParsedExpr(
            kind="array_read", var="$stack5", index_var="$stack6"
        )


class TestParseRhsCaughtException:
    def test_caught_exception(self):
        result = parse_rhs("@caughtexception")
        assert result == ParsedExpr(kind="caught_exception")


class TestParseInvokeExpr:
    def test_static_invoke(self):
        stmt = "staticinvoke <com.example.web.AppContext: com.example.web.AppContext getInstance()>()"
        result = parse_invoke_expr(stmt)
        assert result.invoke_kind == "static"
        assert result.receiver == "no_receiver"
        assert result.args == []

    def test_virtual_invoke_with_string_arg(self):
        stmt = 'virtualinvoke $stack35.<com.example.domain.Address: void setFlag(java.lang.String)>("Y")'
        result = parse_invoke_expr(stmt)
        assert result.invoke_kind == "virtual"
        assert result.receiver == "$stack35"
        assert result.args == ['"Y"']

    def test_virtual_invoke_with_var_arg(self):
        stmt = "virtualinvoke $stack51.<com.example.domain.Address: void setProvinceName(java.lang.String)>($stack50)"
        result = parse_invoke_expr(stmt)
        assert result.invoke_kind == "virtual"
        assert result.receiver == "$stack51"
        assert result.args == ["$stack50"]

    def test_interface_invoke(self):
        stmt = 'interfaceinvoke $stack11.<javax.servlet.http.HttpServletRequest: java.lang.String getParameter(java.lang.String)>("engFlag")'
        result = parse_invoke_expr(stmt)
        assert result.invoke_kind == "interface"
        assert result.receiver == "$stack11"
        assert result.args == ['"engFlag"']

    def test_special_invoke(self):
        stmt = "specialinvoke this.<java.lang.Object: void <init>()>()"
        result = parse_invoke_expr(stmt)
        assert result.invoke_kind == "special"
        assert result.receiver == "this"
        assert result.args == []

    def test_multiple_args(self):
        stmt = "virtualinvoke $stack29.<com.example.service.AccountManager: java.util.List searchByCriteria(com.example.domain.Address,int,int)>($stack27, $stack28, $stack30)"
        result = parse_invoke_expr(stmt)
        assert result.invoke_kind == "virtual"
        assert result.receiver == "$stack29"
        assert result.args == ["$stack27", "$stack28", "$stack30"]


class TestParseBranchCondition:
    def test_neq_zero(self):
        result = parse_branch_condition("$stack20 != 0")
        assert result == ParsedExpr(
            kind="cmp_const", var="$stack20", op="!=", value="0"
        )

    def test_eq_zero(self):
        result = parse_branch_condition("$stack38 == 0")
        assert result == ParsedExpr(
            kind="cmp_const", var="$stack38", op="==", value="0"
        )

    def test_le_zero(self):
        result = parse_branch_condition("$stack34 <= 0")
        assert result == ParsedExpr(
            kind="cmp_const", var="$stack34", op="<=", value="0"
        )

    def test_null_check(self):
        result = parse_branch_condition("$stack5 == null")
        assert result == ParsedExpr(
            kind="cmp_const", var="$stack5", op="==", value="null"
        )


class TestParseFullAssignStmt:
    """Test parsing full 'lhs = rhs' statements as they appear in DDG stmt field."""

    def test_string_assign(self):
        result = parse_rhs('"newResBusGovActBa"')
        assert result.kind == "const_string"
        assert result.value == "newResBusGovActBa"

    def test_field_read_from_this(self):
        result = parse_rhs("this.<com.example.web.LookupAction: int maxResults>")
        assert result.kind == "field_read"
        assert result.object_var == "this"

    def test_field_write_lhs(self):
        # Field write: "this.<C: T f> = $stack41" — the LHS is a field write
        # parse_rhs should handle the RHS ($stack41)
        result = parse_rhs("$stack41")
        assert result.kind == "var"
        assert result.var == "$stack41"
