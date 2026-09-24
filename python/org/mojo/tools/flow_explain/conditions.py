"""Compound conditions as decision tables.

A condition's source is parsed with tree-sitter; `&&`, `||`, `!` and parentheses are its boolean
structure and every other subexpression is an operand. The truth table is evaluated, then each
outcome's rows are reduced to prime implicants (Quine-McCluskey) with a greedy cover. Rows are
computed from the expression, never generated.
"""

from dataclasses import dataclass
from enum import Enum
from itertools import product

import tree_sitter_java as tsjava
from tree_sitter import Language, Node, Parser

JAVA = Language(tsjava.language())
MAX_OPERANDS = 6
WRAPPER_PREFIX = "class _Condition { boolean _test() { return ("
WRAPPER_SUFFIX = "); } }"
TRUE_BIT, FALSE_BIT, ANY_BIT = "1", "0", "-"
ROW_ORDER = {TRUE_BIT: 0, FALSE_BIT: 1, ANY_BIT: 2}


@dataclass(frozen=True)
class Var:
    index: int


@dataclass(frozen=True)
class Not:
    operand: "Expression"


@dataclass(frozen=True)
class And:
    operands: list["Expression"]


@dataclass(frozen=True)
class Or:
    operands: list["Expression"]


type Expression = Var | Not | And | Or


@dataclass(frozen=True)
class Condition:
    expression: Expression
    operands: list[str]


class Cell(Enum):
    YES = "yes"
    NO = "no"
    ANY = "any"


@dataclass(frozen=True)
class TableRow:
    cells: list[Cell]
    outcome: bool


@dataclass(frozen=True)
class DecisionTable:
    operands: list[str]
    rows: list[TableRow]
    too_many: bool = False


BIT_CELLS = {TRUE_BIT: Cell.YES, FALSE_BIT: Cell.NO, ANY_BIT: Cell.ANY}


def _text(node: Node) -> str:
    return (node.text or b"").decode("utf-8")


def _condition_node(source: str) -> Node:
    tree = Parser(JAVA).parse(
        f"{WRAPPER_PREFIX}{source}{WRAPPER_SUFFIX}".encode("utf-8")
    )
    ret = next(n for n in _descendants(tree.root_node) if n.type == "return_statement")
    return ret.named_children[0]


def _descendants(node: Node) -> list[Node]:
    return [node] + [d for c in node.children for d in _descendants(c)]


def _operator(node: Node) -> str:
    operator = node.child_by_field_name("operator")
    return _text(operator) if operator else ""


def _structure(node: Node, operands: list[str]) -> tuple[Expression, list[str]]:
    """Returns the expression and the operand list extended with any new operands, in source order."""
    if node.type == "parenthesized_expression":
        return _structure(node.named_children[0], operands)
    if node.type == "unary_expression" and _operator(node) == "!":
        inner, seen = _structure(node.named_children[0], operands)
        return Not(inner), seen
    if node.type == "binary_expression" and _operator(node) in ("&&", "||"):
        left, after_left = _structure(
            node.child_by_field_name("left") or node.named_children[0], operands
        )
        right, after_right = _structure(
            node.child_by_field_name("right") or node.named_children[-1], after_left
        )
        kind = And if _operator(node) == "&&" else Or
        return kind(_flatten(kind, left) + _flatten(kind, right)), after_right
    text = " ".join(_text(node).split())
    seen = operands if text in operands else operands + [text]
    return Var(seen.index(text)), seen


def _flatten(kind: type[And] | type[Or], expression: Expression) -> list[Expression]:
    return list(expression.operands) if isinstance(expression, kind) else [expression]


def parse_condition(source: str) -> Condition:
    expression, operands = _structure(_condition_node(source), [])
    return Condition(expression, operands)


def evaluate(expression: Expression, values: tuple[bool, ...]) -> bool:
    match expression:
        case Var(index):
            return values[index]
        case Not(operand):
            return not evaluate(operand, values)
        case And(operands):
            return all(evaluate(o, values) for o in operands)
        case Or(operands):
            return any(evaluate(o, values) for o in operands)


def _combine(a: str, b: str) -> str:
    """The merged pattern when a and b differ in exactly one fixed position, else ''."""
    differing = [i for i, (x, y) in enumerate(zip(a, b)) if x != y]
    if len(differing) != 1 or ANY_BIT in (a[differing[0]], b[differing[0]]):
        return ""
    i = differing[0]
    return a[:i] + ANY_BIT + a[i + 1 :]


def _prime_implicants(minterms: frozenset[str]) -> frozenset[str]:
    def round_(patterns: frozenset[str]) -> frozenset[str]:
        merged = {(a, b, _combine(a, b)) for a in patterns for b in patterns if a < b}
        produced = frozenset(m for _, _, m in merged if m)
        used = frozenset(p for a, b, m in merged if m for p in (a, b))
        return (patterns - used) | (round_(produced) if produced else frozenset())

    return round_(minterms)


def _covers(pattern: str, minterm: str) -> bool:
    return all(p in (ANY_BIT, m) for p, m in zip(pattern, minterm))


def _cover(primes: frozenset[str], minterms: frozenset[str]) -> list[str]:
    ordered = sorted(primes, key=_row_key)
    essential = frozenset(
        only[0]
        for m in minterms
        if len(only := [p for p in ordered if _covers(p, m)]) == 1
    )

    def pick(chosen: frozenset[str]) -> frozenset[str]:
        uncovered = [m for m in minterms if not any(_covers(p, m) for p in chosen)]
        if not uncovered:
            return chosen
        best = max(
            ordered,
            key=lambda p: (sum(_covers(p, m) for m in uncovered), -ordered.index(p)),
        )
        return pick(chosen | {best})

    return sorted(pick(essential), key=_row_key)


def _row_key(pattern: str) -> list[int]:
    return [ROW_ORDER[b] for b in pattern]


def decision_table(condition: Condition) -> DecisionTable:
    count = len(condition.operands)
    if count < 2 or count > MAX_OPERANDS:
        return DecisionTable(condition.operands, [], too_many=count > MAX_OPERANDS)
    assignments = list(product([True, False], repeat=count))

    def bits(values: tuple[bool, ...]) -> str:
        return "".join(TRUE_BIT if v else FALSE_BIT for v in values)

    def rows_for(outcome: bool) -> list[tuple[str, bool]]:
        minterms = frozenset(
            bits(v) for v in assignments if evaluate(condition.expression, v) == outcome
        )
        return (
            [(p, outcome) for p in _cover(_prime_implicants(minterms), minterms)]
            if minterms
            else []
        )

    rows = sorted(rows_for(True) + rows_for(False), key=lambda r: _row_key(r[0]))
    return DecisionTable(
        condition.operands,
        [TableRow([BIT_CELLS[b] for b in p], outcome) for p, outcome in rows],
    )
