"""Tests for flow_explain.conditions: compound conditions as minimised decision tables."""

from org.mojo.tools.flow_explain.conditions import (
    And,
    Cell,
    Not,
    Or,
    Var,
    decision_table,
    parse_condition,
)

GOLD = "(order.customer().isGold() && order.total() > GOLD_EXPRESS_THRESHOLD\n            || order.hasManualOverride())"


def test_parses_boolean_structure_and_keeps_everything_else_as_operands():
    condition = parse_condition("(backOrdered > 0 && !order.acceptsBackOrder())")

    assert condition.operands == ["backOrdered > 0", "order.acceptsBackOrder()"]
    assert condition.expression == And([Var(0), Not(Var(1))])


def test_nested_or_and_are_flattened_and_repeated_operands_shared():
    condition = parse_condition("(a && (b || c) || a)")

    assert condition.operands == ["a", "b", "c"]
    assert condition.expression == Or([And([Var(0), Or([Var(1), Var(2)])]), Var(0)])


def test_table_rows_are_prime_implicants_in_a_stable_order():
    table = decision_table(parse_condition(GOLD))

    assert table.operands == [
        "order.customer().isGold()",
        "order.total() > GOLD_EXPRESS_THRESHOLD",
        "order.hasManualOverride()",
    ]
    assert [([c.value for c in r.cells], r.outcome) for r in table.rows] == [
        (["yes", "yes", "any"], True),
        (["no", "any", "no"], False),
        (["any", "no", "no"], False),
        (["any", "any", "yes"], True),
    ]


def test_a_single_operand_or_more_than_six_gets_no_table():
    assert decision_table(parse_condition("(x > 0)")).rows == []
    many = decision_table(parse_condition("(a && b && c && d && e && f && g)"))
    assert (many.rows, len(many.operands), many.too_many) == ([], 7, True)
    assert Cell.ANY.value == "any"
