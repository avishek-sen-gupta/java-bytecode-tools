"""Control-flow constructs read straight from Java source.

Replaces the source CFG as the structural side of trace projection. A CFG introduces blocks, whose
identity the trace cannot name -- every heuristic that used to live in the projection existed to
bridge that gap. Constructs carry what a trace event can actually be matched against: a line, a
source order, and the line range of each arm.
"""

from dataclasses import dataclass

import tree_sitter_java as tsjava
from tree_sitter import Language, Node, Parser

JAVA_LANGUAGE = Language(tsjava.language())

NO_RANGE: tuple[int, ...] = ()

_LOOPS = {
    "while_statement": "loop:while",
    "for_statement": "loop:for",
    "enhanced_for_statement": "loop:for-each",
    "do_statement": "loop:do",
}
_SWITCHES = ("switch_statement", "switch_expression")
_METHODS = ("method_declaration", "constructor_declaration")
_TRIES = ("try_statement", "try_with_resources_statement")
_SHORT_CIRCUIT = ("&&", "||")
# Constructs entered by exception dispatch or by falling off the try body: no condition is
# evaluated, so nothing branches and their execution is read from the lines that ran.
_NO_CONDITION = ("try", "catch", "finally")


@dataclass(frozen=True)
class Construct:
    """One source construct: what it tests, where its arms are, and what nests inside it.

    `column` orders constructs that share a line -- Java evaluates left to right, so it is also the
    order their branch probes fire in. `operands` counts short-circuit terms, because `a || b` is
    one construct but two branch events.
    """

    kind: str
    line: int
    column: int
    text: str
    first: tuple[int, ...]
    second: tuple[int, ...]
    operands: int
    children: tuple["Construct", ...]


def _field(node: Node, name: str) -> Node:
    """A field the grammar guarantees. Absence is a parser bug, not an input case."""
    child = node.child_by_field_name(name)
    assert child is not None, f"{node.type} has no {name}"
    return child


def _optional(node: Node, name: str) -> tuple[Node, ...]:
    """A field that may legitimately be absent -- an `else`, a `for` with no condition."""
    child = node.child_by_field_name(name)
    return (child,) if child is not None else ()


def _text(node: Node, source: bytes) -> str:
    """A node's source, collapsed onto one line -- real code wraps long conditions."""
    raw = source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")
    return " ".join(raw.split())


def _range(node: Node) -> tuple[int, ...]:
    return (node.start_point[0] + 1, node.end_point[0] + 1)


def _statements(block: Node) -> tuple[int, ...]:
    """The lines a block's statements occupy, excluding its braces.

    javac attributes the normal path's `goto` past a catch to the catch's closing brace, so a range
    that included the braces reported every catch as having run.
    """
    inner = [c for c in block.named_children]
    if not inner:
        return NO_RANGE
    return (inner[0].start_point[0] + 1, inner[-1].end_point[0] + 1)


def _arm(node: Node) -> tuple[int, ...]:
    """The lines an arm occupies. A braced arm spans its statements, not its braces.

    javac attributes a jump past a block to that block's closing brace, so a brace-inclusive range
    makes leaving an arm look like entering it.
    """
    return _statements(node) if node.type == "block" else _range(node)


def _unwrap(node: Node) -> Node:
    """A condition minus its parentheses: `(x > 0)` reads better as `x > 0`."""
    if node.type == "parenthesized_expression":
        inner = [c for c in node.named_children]
        return inner[0] if inner else node
    return node


def _operands(node: Node) -> int:
    """Short-circuit terms in a condition, each of which compiles to its own branch."""
    if node.type == "binary_expression":
        op = node.child_by_field_name("operator")
        if op is not None and op.type in _SHORT_CIRCUIT:
            return _operands(_field(node, "left")) + _operands(_field(node, "right"))
    if node.type == "parenthesized_expression":
        return _operands(_unwrap(node))
    return 1


def _caught_type(clause: Node) -> str:
    """The exception type a catch clause names, as written."""
    for child in clause.named_children:
        if child.type == "catch_formal_parameter":
            for grandchild in child.named_children:
                if grandchild.type in ("type_identifier", "scoped_type_identifier"):
                    return grandchild.text.decode() if grandchild.text else ""
                if grandchild.type == "catch_type":
                    return grandchild.text.decode() if grandchild.text else ""
    return ""


def _construct(node: Node, source: bytes) -> dict:
    """The kind, condition and arms of a control-flow node, or {} if it is not one."""
    if node.type == "if_statement":
        alt = _optional(node, "alternative")
        return dict(
            kind="if",
            cond=_unwrap(_field(node, "condition")),
            first=_arm(_field(node, "consequence")),
            second=_arm(alt[0]) if alt else NO_RANGE,
        )
    if node.type in _LOOPS:
        # A `for` may omit its condition; a for-each tests the iterable instead.
        cond = _optional(node, "condition") or _optional(node, "value")
        return dict(
            kind=_LOOPS[node.type],
            cond=_unwrap(cond[0]) if cond else node,
            first=_arm(_field(node, "body")),
            second=NO_RANGE,
        )
    if node.type in _SWITCHES:
        return dict(
            kind="switch",
            cond=_unwrap(_field(node, "condition")),
            first=_range(node),
            second=NO_RANGE,
        )
    if node.type in _TRIES:
        return dict(
            kind="try",
            cond=node,
            first=_statements(_field(node, "body")),
            second=NO_RANGE,
        )
    if node.type == "catch_clause":
        return dict(
            kind=f"catch:{_caught_type(node)}",
            cond=node,
            first=_statements(_field(node, "body")),
            second=NO_RANGE,
        )
    if node.type == "finally_clause":
        # A finally_clause holds its block as a plain child, not under a `body` field.
        blocks = [c for c in node.named_children if c.type == "block"]
        return dict(
            kind="finally",
            cond=node,
            first=_statements(blocks[0]) if blocks else NO_RANGE,
            second=NO_RANGE,
        )
    if node.type == "ternary_expression":
        return dict(
            kind="ternary",
            cond=_unwrap(_field(node, "condition")),
            first=_arm(_field(node, "consequence")),
            second=_range(_field(node, "alternative")),
        )
    return {}


def _walk(node: Node, source: bytes) -> tuple[Construct, ...]:
    """Constructs directly beneath `node`, each carrying its own nested constructs."""
    found = _construct(node, source)
    if found:
        cond = found["cond"]
        return (
            Construct(
                kind=found["kind"],
                line=cond.start_point[0] + 1,
                column=cond.start_point[1] + 1,
                text=(
                    ""
                    if found["kind"].startswith(_NO_CONDITION)
                    else _text(cond, source)
                ),
                first=found["first"],
                second=found["second"],
                operands=_operands(cond),
                children=tuple(
                    c for child in node.children for c in _walk(child, source)
                ),
            ),
        )
    return tuple(c for child in node.children for c in _walk(child, source))


def _param_types(method: Node, source: bytes) -> tuple[str, ...]:
    params = _optional(method, "parameters")
    if not params:
        return ()
    return tuple(
        _text(declared, source)
        .split("<")[0]
        .replace("[", "")
        .replace("]", "")
        .strip()
        .rsplit(".", 1)[-1]
        for child in params[0].named_children
        if child.type in ("formal_parameter", "spread_parameter")
        for declared in _optional(child, "type")
    )


def _find_method(
    node: Node, name: str, source: bytes, params: tuple[str, ...]
) -> tuple[Node, ...]:
    """The declaration of `name`, or nothing when overloads cannot be told apart.

    Overloads are separated by parameter type names against the bytecode descriptor. Returning
    nothing beats returning the wrong method's constructs.
    """
    matches = []
    stack = [node]
    while stack:
        current = stack.pop()
        if current.type in _METHODS:
            ident = _optional(current, "name")
            if ident and _text(ident[0], source) == name:
                matches.append(current)
        stack.extend(current.children)
    if len(matches) == 1:
        return (matches[0],)
    exact = [m for m in matches if _param_types(m, source) == params]
    return (exact[0],) if len(exact) == 1 else ()


def constructs_of(
    source: bytes, class_name: str, method: str, params: tuple[str, ...]
) -> tuple[Construct, ...]:
    """Control-flow constructs of one method, nested, in source order.

    `params` are simple type names from the bytecode descriptor; they pick between overloads. An
    unresolvable name yields no constructs rather than the wrong method's.
    """
    root = Parser(JAVA_LANGUAGE).parse(source).root_node
    declaration = _find_method(root, method, source, params)
    if not declaration:
        return ()
    body = _optional(declaration[0], "body")
    if not body:
        return ()
    return tuple(c for child in body[0].children for c in _walk(child, source))
