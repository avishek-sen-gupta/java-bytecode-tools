"""Intraprocedural CFG builder for Java source using tree-sitter.

Usage (CLI):
    java-src-cfg --source-file Foo.java --class com.example.Foo --method bar
    java-src-cfg --source-file Foo.java --class com.example.Foo --method bar --output /tmp/cfg.json
"""

import argparse
import json
import sys
from dataclasses import dataclass, replace
from itertools import accumulate
from pathlib import Path

import tree_sitter_java as tsjava
from tree_sitter import Language, Node, Parser

JAVA_LANGUAGE = Language(tsjava.language())

_TEXT_LIMIT = 80

# tree-sitter node types that are real statements in a method body
_STMT_TYPES = frozenset(
    {
        "expression_statement",
        "local_variable_declaration",
        "if_statement",
        "while_statement",
        "for_statement",
        "enhanced_for_statement",
        "do_statement",
        "try_statement",
        "try_with_resources_statement",
        "return_statement",
        "throw_statement",
        "break_statement",
        "continue_statement",
        "labeled_statement",
        "synchronized_statement",
        "switch_statement",
        "switch_expression",
        "assert_statement",
        "yield_statement",
    }
)

# ── Frozen model ──────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class CfgBlock:
    id: str
    stmts: tuple[dict, ...]  # each: {"line": int, "text": str}


@dataclass(frozen=True)
class CfgEdge:
    from_id: str
    to_id: str
    label: str  # "", "T", "F", "catch:<Type>"


@dataclass(frozen=True)
class CfgRegion:
    kind: str  # "try", "catch:<Type>", "finally"
    block_ids: tuple[str, ...]


@dataclass(frozen=True)
class CfgConstruct:
    """A source control-flow construct and its nesting.

    Separate from CfgRegion because the two answer different questions. A region is a flat,
    non-overlapping claim used to tag a block with one kind; constructs nest, so one block sits
    inside a loop and an if at once. Merging them would make add_region's exclusive claim drop the
    outer construct.
    """

    kind: str  # "method", "if", "switch", "loop:while", "loop:for", "loop:do"
    line: int
    text: str = ""  # the condition or selector source, so a reader sees what was tested
    parts: tuple[tuple[str, str], ...] = ()  # role -> entry block id
    children: tuple["CfgConstruct", ...] = ()


@dataclass(frozen=True)
class MethodCfg:
    class_name: str
    method_name: str
    blocks: tuple[CfgBlock, ...]
    edges: tuple[CfgEdge, ...]
    regions: tuple[CfgRegion, ...] = ()
    structure: CfgConstruct = CfgConstruct("method", 0)


# ── Build context ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Target:
    """Where a jump lands, and the pending finallys it must NOT unwind.

    `stack` is the finally_stack as it stood when this target was established.
    Anything pushed since sits between the jump and the target, so it runs; the
    finallys in `stack` enclose the target itself and run later, not now.
    """

    block: str = ""
    stack: tuple[Node, ...] = ()


@dataclass(frozen=True)
class _BuildContext:
    builder: "_Builder"
    source: bytes
    break_target: _Target = _Target()
    continue_target: _Target = _Target()
    # Where a `yield` lands: the join block of the nearest enclosing switch
    # EXPRESSION. Distinct from break_target because a `yield` supplies the
    # switch's value and continues after it, whereas `break` leaves a switch
    # STATEMENT (and yield is illegal in one).
    yield_target: _Target = _Target()
    # (label, break_target, continue_target), innermost binding first
    label_targets: tuple[tuple[str, _Target, _Target], ...] = ()
    # finally clauses enclosing the current statement, innermost first
    finally_stack: tuple[Node, ...] = ()


# ── Mutable builder (imperative shell) ───────────────────────────────────────


class _Builder:
    def __init__(self) -> None:
        self._counter = 0
        self._block_stmts: dict[str, list[dict]] = {}
        self._block_order: list[str] = []
        self._edges: list[CfgEdge] = []
        self._regions: list[CfgRegion] = []
        self._throwing: set[str] = set()
        self._claimed: set[str] = set()
        self._construct_stack: list[dict] = []
        self._structure = CfgConstruct("method", 0)

    def new_block(self) -> str:
        bid = f"B{self._counter}"
        self._counter += 1
        self._block_stmts[bid] = []
        self._block_order.append(bid)
        return bid

    def reserve_block(self) -> str:
        """Allocate a block ID without adding it to the block order yet."""
        bid = f"B{self._counter}"
        self._counter += 1
        self._block_stmts[bid] = []
        return bid

    def register_block(self, bid: str) -> None:
        """Add a previously reserved block to the block order."""
        self._block_order.append(bid)

    def add_stmt(self, block_id: str, line: int, text: str, end_line: int = 0) -> None:
        self._block_stmts[block_id].append(
            {"line": line, "endLine": end_line or line, "text": text}
        )

    def mark_throwing(self, block_id: str) -> None:
        """Record that this block holds a statement that can raise."""
        self._throwing.add(block_id)

    def is_throwing(self, block_id: str) -> bool:
        return block_id in self._throwing

    def add_edge(self, from_id: str, to_id: str, label: str = "") -> None:
        self._edges.append(CfgEdge(from_id, to_id, label))

    def block_count(self) -> int:
        return len(self._block_order)

    def blocks_from(self, snapshot: int) -> list[str]:
        return list(self._block_order[snapshot:])

    def add_region(self, kind: str, block_ids: list[str]) -> None:
        """Claim blocks for a region, skipping any already claimed.

        Regions are added innermost-first: a nested try, and the finally copies
        that _unwind emits while walking a try body, both land before the
        enclosing try claims its span. Letting the outer region re-claim them
        would put one block in two regions -- and cfg-ui renders each region as a
        Graphviz cluster, where a node in two clusters makes dot abort with
        "trouble in init_rank".
        """
        fresh = [bid for bid in block_ids if bid not in self._claimed]
        if not fresh:
            return
        self._claimed.update(fresh)
        self._regions.append(CfgRegion(kind, tuple(fresh)))

    def open_construct(self, kind: str, line: int, text: str = "") -> None:
        self._construct_stack.append(
            {"kind": kind, "line": line, "text": text, "parts": [], "children": []}
        )

    def set_part(self, role: str, block_id: str) -> None:
        """Bind a role to its entry block on the innermost open construct."""
        self._construct_stack[-1]["parts"].append((role, block_id))

    def close_construct(self) -> None:
        frame = self._construct_stack.pop()
        node = CfgConstruct(
            frame["kind"],
            frame["line"],
            frame["text"],
            tuple(frame["parts"]),
            tuple(frame["children"]),
        )
        if self._construct_stack:
            self._construct_stack[-1]["children"].append(node)
        else:
            self._structure = node

    def to_cfg(self, class_name: str, method_name: str) -> MethodCfg:
        blocks = tuple(
            CfgBlock(bid, tuple(self._block_stmts[bid])) for bid in self._block_order
        )
        return MethodCfg(
            class_name,
            method_name,
            blocks,
            tuple(self._edges),
            tuple(self._regions),
            self._structure,
        )


# ── Tree-sitter helpers ───────────────────────────────────────────────────────


# Class-like declarations that contribute a name to a method's enclosing chain.
_CLASS_LIKE = frozenset(
    {
        "class_declaration",
        "record_declaration",
        "enum_declaration",
        "interface_declaration",
    }
)


def _package_segments(root: Node) -> list[str]:
    """The file's package as dotted segments, e.g. `["com","example","app"]`.

    The `package_declaration` is a CHILD of the root `program` (a sibling of the top-level
    classes), not an ancestor -- so it is found by scanning the root's children, not by walking
    `.parent`. A file with no package declaration yields `[]`.
    """
    pkg = next((c for c in root.children if c.type == "package_declaration"), None)
    if pkg is None:
        return []
    name_node = next(
        (c for c in pkg.children if c.type in ("scoped_identifier", "identifier")),
        None,
    )
    if name_node is None or not name_node.text:
        return []
    return name_node.text.decode().split(".")


def _class_chain(node: Node) -> list[str]:
    """The file's package segments followed by the simple names of `node`'s enclosing
    classes, outermost-first.

    `["com","example","Outer","Inner"]` for a method/constructor in `com.example.Outer.Inner`.
    A method inside an ANONYMOUS class (`new Runnable(){ void run(){} }`) is not addressable by
    a class name; its chain carries the empty-string sentinel `""`, which `_class_matches` can
    never match -- walking UP from a method, an `object_creation_expression` ancestor always
    means such a body. That walk breaks before reaching the root, so no package is prepended;
    the `""` sentinel already makes the chain unmatchable regardless.
    """
    chain: list[str] = []
    parent = node.parent
    while parent is not None:
        if parent.type == "object_creation_expression":
            chain.insert(
                0, ""
            )  # anonymous boundary: unaddressable, nothing above can name it
            return chain
        if parent.type in _CLASS_LIKE:
            name_node = parent.child_by_field_name("name")
            chain.insert(
                0, name_node.text.decode() if name_node and name_node.text else ""
            )
        if parent.type == "program" or parent.parent is None:
            return _package_segments(parent) + chain
        parent = parent.parent
    return chain


def _class_matches(requested: str, chain: list[str]) -> bool:
    """True iff `chain`'s tail equals `requested`'s simple-name tail.

    Separator-agnostic (`.` == `$`), exact-suffix: `chain` includes the file's package, so a
    NESTED class's chain (`["com","example","Outer","Inner"]`) and an unrelated TOP-LEVEL class
    sharing its simple name (`["com","example","Inner"]`) are distinguishable -- `Outer.Inner`
    matches only the former. The `""` anonymous sentinel matches nothing (a real class name is
    never empty).
    """
    if "" in chain:
        return False
    wanted = [seg for seg in requested.replace("$", ".").split(".") if seg]
    return 0 < len(wanted) <= len(chain) and chain[-len(wanted) :] == wanted


def _find_all_methods(root: Node, method_name: str, class_name: str = "") -> list[Node]:
    """DFS for all declarations selectable as `method_name`.

    Synthetic names mirror the JVM's: `<init>` matches constructor_declaration nodes AND
    instance-initializer blocks (a bare `block` directly in a class_body, which the JLS folds
    into every constructor); `<clinit>` matches static_initializer nodes; `<lambda>` matches
    lambda_expression nodes (which carry no name, so callers disambiguate the one they want with
    a line_hint). Any other name matches method_declaration by name. When class_name is non-empty,
    a match is kept only if its enclosing-class chain matches it (see _class_matches);
    class_name="" keeps every match (unscoped -- the default preserves every existing caller).
    """
    results = []
    for child in root.children:
        matched = False
        if method_name == "<clinit>":
            matched = child.type == "static_initializer"
        elif method_name == "<lambda>":
            matched = child.type == "lambda_expression"
        elif method_name == "<init>":
            matched = child.type == "constructor_declaration" or (
                child.type == "block" and root.type == "class_body"
            )
        elif child.type == "method_declaration":
            name_node = child.child_by_field_name("name")
            if name_node and name_node.text and name_node.text.decode() == method_name:
                matched = True
        if matched and (
            not class_name or _class_matches(class_name, _class_chain(child))
        ):
            results.append(child)
        results.extend(_find_all_methods(child, method_name, class_name))
    return results


def _method_body(node: Node) -> Node | None:
    """The node whose statements (or value) form `node`'s CFG.

    A static_initializer wraps its body in a `block` child; an instance-initializer node IS
    that block; a lambda and a method/constructor both expose the body as the `body` field --
    but a lambda's may be a bare expression (`x -> x + 1`) rather than a block, which
    build_method_cfg handles as an implicit return.
    """
    if node.type == "static_initializer":
        return next((c for c in node.children if c.type == "block"), None)
    if node.type == "block":
        return node
    return node.child_by_field_name("body")


def _find_method(root: Node, method_name: str, class_name: str = "") -> Node | None:
    """DFS for the first method/constructor named method_name (test-only helper)."""
    matches = _find_all_methods(root, method_name, class_name)
    return matches[0] if matches else None


def find_method_overload_lines(
    root: Node, method_name: str, class_name: str = ""
) -> list[int]:
    """Sorted declaration start lines for all overloads of class_name.method_name."""
    return sorted(
        m.start_point[0] + 1 for m in _find_all_methods(root, method_name, class_name)
    )


def _base_type_name(text: str) -> str:
    """`Optional<Integer>` -> `Optional`, `long[]` -> `long`, `java.util.List` -> `List`."""
    bare = text.split("<")[0].replace("[", "").replace("]", "").strip()
    return bare.rsplit(".", 1)[-1]


def find_method_param_types(
    root: Node, method_name: str, class_name: str = ""
) -> dict[int, tuple[str, ...]]:
    """Declaration line -> parameter type names, for every overload of class_name.method_name.

    Base names only, so they can be compared with the simple names a bytecode descriptor yields.
    Two overloads distinguished solely by a generic argument are indistinguishable here -- and are
    also indistinguishable in bytecode, which erases them.
    """
    return {
        m.start_point[0]
        + 1: tuple(
            _base_type_name(_stmt_text(t, root.text or b""))
            for p in (m.child_by_field_name("parameters"),)
            if p is not None
            for c in p.named_children
            if c.type in ("formal_parameter", "spread_parameter")
            for t in (c.child_by_field_name("type"),)
            if t is not None
        )
        for m in _find_all_methods(root, method_name, class_name)
    }


def _stmt_text(node: Node, source: bytes) -> str:
    """First line of node source, truncated to _TEXT_LIMIT chars."""
    raw = source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")
    first = raw.split("\n")[0].strip()
    return first[:_TEXT_LIMIT] if len(first) > _TEXT_LIMIT else first


def _first_line(raw: str) -> str:
    """First line of a string, truncated to _TEXT_LIMIT chars."""
    first = raw.split("\n")[0].strip()
    return first[:_TEXT_LIMIT] if len(first) > _TEXT_LIMIT else first


def _branching_spans(node: Node) -> list[tuple[int, int]]:
    """Byte spans of `node`'s top-level branching subexpressions (ternary /
    switch-expression / short-circuit `&&`/`||`), in source order.

    Stops descending once it finds one -- a nested ternary inside an arm is
    covered by the outer span, so it does not need its own entry. Does not
    descend into a `lambda_expression` body or an anonymous `class_body`: both
    are DEFERRED (see `_expand_value`), so nothing inside them branched *here*.
    """
    spans: list[tuple[int, int]] = []

    def walk(n: Node) -> None:
        if n.type in ("ternary_expression", "switch_expression"):
            spans.append((n.start_byte, n.end_byte))
            return
        if n.type == "binary_expression" and _op_text(n) in _SHORT_CIRCUIT_OPS:
            spans.append((n.start_byte, n.end_byte))
            return
        if n.type == "lambda_expression":
            return
        for child in n.children:
            if n.type == "object_creation_expression" and child.type == "class_body":
                continue
            walk(child)

    walk(node)
    return spans


def _elided_stmt_text(node: Node, source: bytes) -> str:
    """`node`'s text with each branching subexpression replaced by `...`.

    Used for the wrapper text placed on a join block: the arms already carry
    their own calls on their own blocks, so the wrapper only needs to show the
    surrounding statement (call target, assignment LHS) -- not restate which
    arm ran.
    """
    spans = _branching_spans(node)
    if not spans:
        return _stmt_text(node, source)
    pieces: list[bytes] = []
    pos = node.start_byte
    for start, end in spans:
        pieces.append(source[pos:start])
        pieces.append(b"...")
        pos = end
    pieces.append(source[pos : node.end_byte])
    return _first_line(b"".join(pieces).decode("utf-8", errors="replace"))


def _emit_wrapper(before: str, after: str, node: Node, ctx: _BuildContext) -> None:
    """Attach `node`'s text to wherever control lands after expanding its value.

    No branching happened: `after` is still the block `node` entered on
    (`before == after`), so `node`'s own text is safe there in full.

    Branching happened: `after` is a join block downstream of the arms.
    Echoing the full text there would restate every arm's call on one block --
    the false-path bug this guard exists to prevent. Instead the wrapper is
    attached with its branching subexpression(s) elided to `...`, so e.g.
    `foo(n>0?pos():neg())` becomes `foo(...)` on the join while `pos()` and
    `neg()` stay on their own (already-built) blocks. This still surfaces real
    content -- the call target / assignment LHS -- that would otherwise vanish
    entirely.
    """
    if after == before:
        _add_stmt(after, node, ctx)
        return
    _add_stmt(after, node, ctx, _elided_stmt_text(node, ctx.source))


def _block_children(node: Node) -> list[Node]:
    """Direct statement children of a block node."""
    return [c for c in node.children if c.type in _STMT_TYPES]


def _body_stmts(node: Node) -> list[Node]:
    """Statements of a body that may or may not be braced.

    Java allows any single statement as the body of a loop or `if` without
    braces (`while (x) foo();`, `for (;;) try { ... } catch ...`). Such a body
    is not a `block` node, so descending into its children would walk the wrong
    level -- yielding nothing, or worse, yielding an `if`'s consequence while
    discarding its condition.
    """
    return _block_children(node) if node.type == "block" else [node]


# Nodes that transfer control somewhere that could raise. Implicit runtime
# exceptions (NPE on a field deref, divide-by-zero, array index) are not modelled
# -- a block of pure arithmetic gets no catch edge.
_THROWING_TYPES = frozenset(
    {
        "method_invocation",
        "object_creation_expression",
        "explicit_constructor_invocation",
        "throw_statement",
    }
)


def _can_throw(node: Node) -> bool:
    """Whether this statement contains a call or an explicit throw."""
    if node.type in _THROWING_TYPES:
        return True
    return any(_can_throw(c) for c in node.children)


_SHORT_CIRCUIT_OPS = frozenset({"&&", "||"})


def _paren_inner(node: Node) -> Node | None:
    """The expression inside a `parenthesized_expression`.

    It has NO named field, so this digs it out of `children`. Without this,
    `(a && b) || c` would never see the `&&`.
    """
    return next((c for c in node.children if c.is_named), None)


# ── Label resolution ──────────────────────────────────────────────────────────


def _with_label(
    label_targets: tuple[tuple[str, _Target, _Target], ...],
    label: str,
    break_target: _Target,
    continue_target: _Target,
) -> tuple[tuple[str, _Target, _Target], ...]:
    """Bind a label to its jump targets, innermost first.

    Prepending means a shadowed label resolves to the nearest enclosing binding.
    An empty label leaves the bindings untouched.
    """
    if not label:
        return label_targets
    return ((label, break_target, continue_target),) + label_targets


def _label_name(node: Node, source: bytes) -> str:
    """Untruncated text of the `identifier` child; '' when there is none.

    Declaration sites and jump sites must agree exactly, so this deliberately
    avoids _stmt_text's 80-char truncation.
    """
    ident = next((c for c in node.children if c.type == "identifier"), None)
    if ident is None:
        return ""
    return source[ident.start_byte : ident.end_byte].decode("utf-8", errors="replace")


def _break_target(node: Node, ctx: _BuildContext) -> _Target:
    """Where a break jumps; an empty target when it resolves to nothing."""
    label = _label_name(node, ctx.source)
    if not label:
        return ctx.break_target
    return next((brk for lbl, brk, _ in ctx.label_targets if lbl == label), _Target())


def _continue_target(node: Node, ctx: _BuildContext) -> _Target:
    """Where a continue jumps; an empty target when it resolves to nothing."""
    label = _label_name(node, ctx.source)
    if not label:
        return ctx.continue_target
    return next((cont for lbl, _, cont in ctx.label_targets if lbl == label), _Target())


# ── Statement emission ────────────────────────────────────────────────────────


def _condition_text(node, source: bytes) -> str:
    """Source of a condition or selector, parentheses stripped; "" when there is none.

    A `for` may omit its condition, and a synthetic construct has no node at all.
    """
    if node is None:
        return ""
    # Only an if/while/switch wraps its condition in parentheses; a for's is a bare expression,
    # and _paren_inner would reduce `i < n` to its first child.
    inner = _paren_inner(node) if node.type == "parenthesized_expression" else None
    return _stmt_text(inner if inner is not None else node, source)


def _add_stmt(block_id: str, node: Node, ctx: _BuildContext, text: str = "") -> None:
    """Append node's text to a block, flagging the block if the node can raise.

    The flag is what lets _build_try draw catch edges from every throwing block
    in the try, rather than only from its entry block.
    """
    ctx.builder.add_stmt(
        block_id,
        node.start_point[0] + 1,
        text or _stmt_text(node, ctx.source),
        node.end_point[0] + 1,
    )
    if _can_throw(node):
        ctx.builder.mark_throwing(block_id)


# ── finally unwinding ─────────────────────────────────────────────────────────


def _finally_body(clause: Node) -> Node:
    body = clause.child_by_field_name("body") or next(
        (c for c in clause.children if c.type == "block"), None
    )
    assert body is not None, "finally_clause must have body"
    return body


def _pending_finallys(ctx: _BuildContext, target: _Target) -> tuple[Node, ...]:
    """The finallys sitting between the current statement and `target`.

    finally_stack grows innermost-first, so anything pushed since the target was
    established is a prefix of it.
    """
    return ctx.finally_stack[: len(ctx.finally_stack) - len(target.stack)]


def _unwind(current: str, finallys: tuple[Node, ...], ctx: _BuildContext) -> str:
    """Emit a fresh copy of each finally body, innermost first.

    A plain CFG cannot share one finally block between paths that continue to
    different places -- the block would need a different successor per
    predecessor. That is the jsr/ret problem the JVM abandoned, so like javac we
    duplicate the body onto each path instead.

    Returns the block control lands in afterwards, or '' when one of the copies
    completes abruptly and the original jump therefore never happens.
    """
    for i, clause in enumerate(finallys):
        snapshot = ctx.builder.block_count()
        fin = ctx.builder.new_block()
        ctx.builder.add_edge(current, fin)
        ctx.builder.add_stmt(fin, clause.start_point[0] + 1, "finally {")
        # An abrupt exit inside this copy still unwinds the finallys outside it.
        inner = replace(ctx, finally_stack=ctx.finally_stack[i + 1 :])
        exits = _build_stmts(_block_children(_finally_body(clause)), fin, inner)
        ctx.builder.add_region("finally", ctx.builder.blocks_from(snapshot))
        if not exits:
            return ""
        current = _join(exits, inner)
    return current


def _jump(current: str, target: _Target, ctx: _BuildContext) -> None:
    """Unwind any intervening finallys, then wire the jump to its target."""
    landing = _unwind(current, _pending_finallys(ctx, target), ctx)
    if landing and target.block:
        ctx.builder.add_edge(landing, target.block)


# ── CFG construction ──────────────────────────────────────────────────────────


def _join(exits: list[str], ctx: _BuildContext) -> str:
    """Return the single continuation block.

    When there is exactly one exit we reuse it directly (no new block needed).
    When there are multiple exits we create a join block and wire all exits to it.
    """
    if len(exits) == 1:
        return exits[0]
    join = ctx.builder.new_block()
    for ex in exits:
        ctx.builder.add_edge(ex, join)
    return join


def _build_condition(
    node: Node, entry: str, true_target: str, false_target: str, ctx: _BuildContext
) -> None:
    """Build `node` as a CONDITION: wire its true outcome to `true_target` and its false
    outcome to `false_target`.

    `true_target` and `false_target` must already be RESERVED by the caller (they are
    typically registered after the condition's blocks, to keep block order readable).

    Leaf form: expand any branching subexpression the condition itself contains (so
    `if (c ? a : b)` becomes a diamond, then a test on its result), then emit the test.
    """
    if node.type == "parenthesized_expression":
        inner = _paren_inner(node)
        if inner is not None:
            _build_condition(inner, entry, true_target, false_target, ctx)
            return

    if node.type == "unary_expression" and _op_text(node) == "!":
        operand = node.child_by_field_name("operand")
        if operand is not None:
            # Negation just swaps the outcomes. No block of its own.
            _build_condition(operand, entry, false_target, true_target, ctx)
            return

    if node.type == "binary_expression" and _op_text(node) in _SHORT_CIRCUIT_OPS:
        left = node.child_by_field_name("left")
        right = node.child_by_field_name("right")
        assert left is not None and right is not None
        rhs = ctx.builder.reserve_block()
        if _op_text(node) == "&&":
            # a FALSE short-circuits STRAIGHT to false_target: no value is materialised
            # and no redundant test block is emitted. This is the shape javac produces.
            _build_condition(left, entry, rhs, false_target, ctx)
        else:  # ||
            _build_condition(left, entry, true_target, rhs, ctx)
        ctx.builder.register_block(rhs)
        _build_condition(right, rhs, true_target, false_target, ctx)
        return

    test = _expand_value(node, entry, ctx)
    _emit_wrapper(entry, test, node, ctx)
    ctx.builder.add_edge(test, true_target, "T")
    ctx.builder.add_edge(test, false_target, "F")


def _expand_ternary(node: Node, entry: str, ctx: _BuildContext) -> str:
    """`c ? a : b` -- a diamond. The two arms are on OPPOSITE branches and rejoin.

    Collapsing them into one block is what made the CFG assert that both arms run.
    """
    cond = node.child_by_field_name("condition")
    cons = node.child_by_field_name("consequence")
    alt = node.child_by_field_name("alternative")
    assert cond is not None and cons is not None and alt is not None

    t_blk = ctx.builder.reserve_block()
    f_blk = ctx.builder.reserve_block()
    _build_condition(cond, entry, t_blk, f_blk, ctx)

    ctx.builder.register_block(t_blk)
    t_end = _expand_value(cons, t_blk, ctx)
    _emit_wrapper(t_blk, t_end, cons, ctx)

    ctx.builder.register_block(f_blk)
    f_end = _expand_value(alt, f_blk, ctx)
    _emit_wrapper(f_blk, f_end, alt, ctx)

    return _join([t_end, f_end], ctx)


def _op_text(node: Node) -> str:
    """The operator of a binary/unary expression.

    `binary_expression` covers EVERY binary operator: `a > b` and `a && b` are the same node
    type. Only the operator text tells them apart.
    """
    op = node.child_by_field_name("operator")
    return op.text.decode() if op is not None and op.text is not None else ""


def _expand_short_circuit(node: Node, entry: str, ctx: _BuildContext) -> str:
    """`a && b` / `a || b` in VALUE position -- a diamond whose skip edge is the point.

    For `&&`: a TRUE -> evaluate b; a FALSE -> SKIP b, straight to the join.
    For `||`: mirrored.

    The edge that SKIPS the right-hand side is exactly the fact being recorded: b may not
    run. Collapsing both operands into one block asserted that it always does.
    """
    left = node.child_by_field_name("left")
    right = node.child_by_field_name("right")
    assert left is not None and right is not None

    rhs = ctx.builder.reserve_block()
    join = ctx.builder.reserve_block()

    if _op_text(node) == "&&":
        _build_condition(left, entry, rhs, join, ctx)  # F skips the rhs
    else:  # ||
        _build_condition(left, entry, join, rhs, ctx)  # T skips the rhs

    ctx.builder.register_block(rhs)
    rhs_end = _expand_value(right, rhs, ctx)
    _emit_wrapper(rhs, rhs_end, right, ctx)
    ctx.builder.add_edge(rhs_end, join)

    ctx.builder.register_block(join)
    return join


def _expand_value(node: Node, entry: str, ctx: _BuildContext) -> str:
    """Expand every branching subexpression of `node` that lives in VALUE position.

    Returns the block where evaluation of `node` completes -- `entry` itself when there is
    nothing to expand, so callers can use it unconditionally.

    Children are walked in source order, which is Java's evaluation order: `f(a) + g(b)`
    evaluates `f(a)` first, so its blocks must come first.
    """
    if node.type == "parenthesized_expression":
        inner = _paren_inner(node)
        return _expand_value(inner, entry, ctx) if inner is not None else entry

    if node.type == "switch_expression":
        return _join(_build_switch(node, entry, ctx), ctx)

    if node.type == "ternary_expression":
        return _expand_ternary(node, entry, ctx)

    if node.type == "binary_expression" and _op_text(node) in _SHORT_CIRCUIT_OPS:
        return _expand_short_circuit(node, entry, ctx)

    if node.type == "lambda_expression":
        # A lambda's body is DEFERRED -- it runs when the lambda is invoked, not where it
        # appears, possibly zero or many times. Inlining it here would assert a branch that
        # does not happen at this point in the method's CFG.
        return entry

    current = entry
    for child in node.children:
        if node.type == "object_creation_expression" and child.type == "class_body":
            # An anonymous inner class body is likewise DEFERRED -- its methods run only when
            # invoked later. Constructor arguments (the other children) are NOT deferred and
            # must still be walked.
            continue
        current = _expand_value(child, current, ctx)
    return current


def _build_stmts(
    stmts: list[Node],
    current: str,
    ctx: _BuildContext,
) -> list[str]:
    """Walk a statement list, returning dangling exit block IDs.

    Returns [] if all paths terminated (return/throw/break/continue).
    """
    for stmt in stmts:
        t = stmt.type
        if t == "if_statement":
            exits = _build_if(stmt, current, ctx)
            if not exits:
                return []
            current = _join(exits, ctx)
        elif t == "while_statement":
            exits = _build_while(stmt, current, ctx)
            if not exits:
                return []
            current = _join(exits, ctx)
        elif t in ("for_statement", "enhanced_for_statement"):
            exits = _build_for(stmt, current, ctx)
            if not exits:
                return []
            current = _join(exits, ctx)
        elif t == "do_statement":
            exits = _build_do_while(stmt, current, ctx)
            if not exits:
                return []
            current = _join(exits, ctx)
        elif t in ("try_statement", "try_with_resources_statement"):
            exits = _build_try(stmt, current, ctx)
            if not exits:
                return []
            current = _join(exits, ctx)
        elif t in ("switch_statement", "switch_expression"):
            exits = _build_switch(stmt, current, ctx)
            if not exits:
                return []
            current = _join(exits, ctx)
        elif t == "labeled_statement":
            exits = _build_labeled(stmt, current, ctx)
            if not exits:
                return []
            current = _join(exits, ctx)
        elif t == "synchronized_statement":
            exits = _build_synchronized(stmt, current, ctx)
            if not exits:
                return []
            current = _join(exits, ctx)
        elif t == "assert_statement":
            exits = _build_assert(stmt, current, ctx)
            if not exits:
                return []
            current = _join(exits, ctx)
        elif t in ("return_statement", "throw_statement"):
            # Expand any branching subexpression FIRST: `return switch (o) {...}` and
            # `return c ? a : b` carry real control flow, and this branch is dispatched
            # BEFORE the fall-through `else` where the expansion otherwise happens.
            before = current
            current = _expand_value(stmt, current, ctx)
            _emit_wrapper(before, current, stmt, ctx)
            # Leaving the method unwinds every pending finally.
            _jump(current, _Target(), ctx)
            return []
        elif t == "yield_statement":
            # `yield v` supplies the enclosing switch expression's value and jumps
            # to its join -- it TERMINATES this arm, exactly like return/break do
            # for their targets. Without this it fell to the generic `else` below,
            # which kept walking, so `{ if (c) { yield a; } yield b; }` wired a
            # false edge from `yield a` straight into `yield b`. Expand any
            # branching value first (`yield c ? x : y`), same as return.
            before = current
            current = _expand_value(stmt, current, ctx)
            _emit_wrapper(before, current, stmt, ctx)
            _jump(current, ctx.yield_target, ctx)
            return []
        elif t == "break_statement":
            _add_stmt(current, stmt, ctx)
            _jump(current, _break_target(stmt, ctx), ctx)
            return []
        elif t == "continue_statement":
            _add_stmt(current, stmt, ctx)
            _jump(current, _continue_target(stmt, ctx), ctx)
            return []
        else:
            before = current
            current = _expand_value(stmt, current, ctx)
            _emit_wrapper(before, current, stmt, ctx)
    return [current]


def _build_if(node: Node, entry: str, ctx: _BuildContext) -> list[str]:
    cond = node.child_by_field_name("condition")
    assert cond is not None, "if_statement must have condition"

    ctx.builder.open_construct(
        "if", node.start_point[0] + 1, _condition_text(cond, ctx.source)
    )

    t_block = ctx.builder.reserve_block()
    f_block = ctx.builder.reserve_block()
    # The condition may itself branch (`a && b`, a ternary, a switch expression). This emits
    # its blocks and wires the T/F outcomes to the reserved targets.
    _build_condition(cond, entry, t_block, f_block, ctx)

    ctx.builder.register_block(t_block)
    consequence = node.child_by_field_name("consequence")
    assert consequence is not None, "if_statement must have consequence"
    ctx.builder.set_part("then", t_block)
    t_exits = _build_stmts(_body_stmts(consequence), t_block, ctx)

    ctx.builder.register_block(f_block)
    alternative = node.child_by_field_name("alternative")
    if alternative is None:
        ctx.builder.close_construct()
        return t_exits + [f_block]
    alt_stmts = _body_stmts(alternative)
    ctx.builder.set_part("else", f_block)
    f_exits = _build_stmts(alt_stmts, f_block, ctx)
    ctx.builder.close_construct()
    return t_exits + f_exits


def _build_while(
    node: Node, entry: str, ctx: _BuildContext, label: str = ""
) -> list[str]:
    ctx.builder.open_construct(
        "loop:while",
        node.start_point[0] + 1,
        _condition_text(node.child_by_field_name("condition"), ctx.source),
    )
    after = ctx.builder.reserve_block()  # reserve before body so break_target is valid
    body_block = ctx.builder.reserve_block()

    # `header` is the FIRST block of the condition's expansion, and it stays the target of the
    # back edge and of `continue`. A loop condition is re-evaluated EVERY iteration: if the
    # expansion were hoisted before `header`, the CFG would say it runs once. That graph is
    # well-formed and WRONG.
    header = ctx.builder.new_block()
    ctx.builder.add_edge(entry, header)
    ctx.builder.set_part("header", header)

    cond = node.child_by_field_name("condition")
    assert cond is not None, "while_statement must have condition"
    _build_condition(cond, header, body_block, after, ctx)

    ctx.builder.register_block(body_block)
    ctx.builder.set_part("body", body_block)
    body = node.child_by_field_name("body")
    assert body is not None, "while_statement must have body"
    brk, cont = _Target(after, ctx.finally_stack), _Target(header, ctx.finally_stack)
    body_ctx = replace(
        ctx,
        break_target=brk,
        continue_target=cont,
        label_targets=_with_label(ctx.label_targets, label, brk, cont),
    )
    body_exits = _build_stmts(_body_stmts(body), body_block, body_ctx)
    for ex in body_exits:
        ctx.builder.add_edge(ex, header)
    ctx.builder.register_block(after)  # after block appears after all body blocks
    ctx.builder.set_part("exit", after)
    ctx.builder.close_construct()
    return [after]


def _build_for(
    node: Node, entry: str, ctx: _BuildContext, label: str = ""
) -> list[str]:
    ctx.builder.open_construct(
        "loop:for",
        node.start_point[0] + 1,
        _condition_text(node.child_by_field_name("condition"), ctx.source),
    )
    after = ctx.builder.reserve_block()  # reserve before body so break_target is valid
    body_block = ctx.builder.reserve_block()

    # `header` is the FIRST block of the condition's expansion (see `_build_while` for why: a
    # loop condition is re-evaluated EVERY iteration, so its expansion must live INSIDE the loop,
    # not before the header). A `for(;;)` with no condition -- or an `enhanced_for_statement`,
    # which has none -- keeps the plain unconditional edge into the body.
    header = ctx.builder.new_block()
    ctx.builder.add_edge(entry, header)
    ctx.builder.set_part("header", header)

    cond = node.child_by_field_name("condition")
    if cond is not None:
        _build_condition(cond, header, body_block, after, ctx)
    else:
        # enhanced_for: use the whole node first line as header label. There is no boolean to
        # evaluate (hasNext() is implicit), so both edges are unconditional -- same shape as
        # before this change, just no _build_condition involved.
        _add_stmt(header, node, ctx)
        ctx.builder.add_edge(header, body_block, "T")
        ctx.builder.add_edge(header, after, "F")

    ctx.builder.register_block(body_block)
    ctx.builder.set_part("body", body_block)
    for_body = node.child_by_field_name("body")
    assert for_body is not None, "for_statement must have body"
    brk, cont = _Target(after, ctx.finally_stack), _Target(header, ctx.finally_stack)
    body_ctx = replace(
        ctx,
        break_target=brk,
        continue_target=cont,
        label_targets=_with_label(ctx.label_targets, label, brk, cont),
    )
    body_exits = _build_stmts(_body_stmts(for_body), body_block, body_ctx)
    for ex in body_exits:
        ctx.builder.add_edge(ex, header)
    ctx.builder.register_block(after)  # after block appears after all body blocks
    ctx.builder.set_part("exit", after)
    ctx.builder.close_construct()
    return [after]


def _catch_exc_type(clause: Node, source: bytes) -> str:
    """Extract the exception type name from a catch_clause node."""
    param = next(
        (c for c in clause.children if c.type == "catch_formal_parameter"),
        clause.child_by_field_name("parameter"),
    )
    if not param:
        return "Exception"
    type_node = next(
        (
            c
            for c in param.children
            if c.type in ("type_identifier", "scoped_type_identifier", "catch_type")
        ),
        None,
    )
    if type_node is None:
        return "Exception"
    return (
        source[type_node.start_byte : type_node.end_byte]
        .decode("utf-8", errors="replace")
        .split("|")[0]
        .strip()
    )


def _resource_name(resource: Node, source: bytes) -> str:
    """The variable a `resource` binds, for labelling its implicit close().

    A declared resource (`Foo a = open()`) has an `identifier` child naming it; a
    bare-variable resource (`try (existing) {}`, Java 9+) has none, so fall back to
    the whole resource text.
    """
    name = next((c for c in resource.children if c.type == "identifier"), None)
    if name is not None and name.text:
        return name.text.decode()
    return _stmt_text(resource, source)


def _build_try(node: Node, entry: str, ctx: _BuildContext) -> list[str]:
    finally_clause = next(
        (c for c in node.children if c.type == "finally_clause"), None
    )
    # Inside the try and its handlers, this finally is pending: an abrupt exit
    # from either must run it before jumping. It is not pending inside itself.
    inner = (
        ctx
        if finally_clause is None
        else replace(ctx, finally_stack=(finally_clause,) + ctx.finally_stack)
    )

    # ── try region ────────────────────────────────────────────────────────────
    snap_try = ctx.builder.block_count()
    try_entry = ctx.builder.new_block()
    ctx.builder.add_edge(entry, try_entry)
    ctx.builder.add_stmt(try_entry, node.start_point[0] + 1, "try {")

    # try-with-resources: the resource declarations run FIRST, inside the try
    # region -- opening a resource can throw, so they belong on try_entry (which is
    # already covered by the catch edges below). Implicit close() is emitted on the
    # normal-completion block further down. Simplified vs. the JLS: reverse-order
    # close on the EXCEPTIONAL path and suppressed-exception chaining are not
    # modelled, consistent with this builder's "no implicit runtime exceptions" line.
    resource_spec = next(
        (c for c in node.children if c.type == "resource_specification"), None
    )
    resources = (
        [c for c in resource_spec.children if c.type == "resource"]
        if resource_spec is not None
        else []
    )
    for res in resources:
        _add_stmt(try_entry, res, ctx)

    try_body = node.child_by_field_name("body")
    assert try_body is not None, "try_statement must have body"
    # Reserved, not created: a try body that always completes abruptly (every
    # path breaks/returns/throws) has no normal exit, and registering the block
    # anyway would strand it -- along with any finally copy hung off it.
    try_exit = ctx.builder.reserve_block()
    body_exits = _build_stmts(_block_children(try_body), try_entry, inner)
    if body_exits:
        ctx.builder.register_block(try_exit)
        for ex in body_exits:
            ctx.builder.add_edge(ex, try_exit)
        # Implicit close() on normal completion, reverse declaration order. close()
        # can throw, so try_exit joins the throwing set and feeds the catch edges.
        for res in reversed(resources):
            ctx.builder.add_stmt(
                try_exit,
                res.start_point[0] + 1,
                f"{_resource_name(res, ctx.source)}.close()",
            )
        if resources:
            ctx.builder.mark_throwing(try_exit)
    try_blocks = ctx.builder.blocks_from(snap_try)
    ctx.builder.add_region("try", try_blocks)

    # An exception can be raised by any block in the try that makes a call or
    # throws -- not just the entry block. If nothing in the try can raise, keep
    # the handler wired to the entry so it does not dangle.
    throwing = [b for b in try_blocks if ctx.builder.is_throwing(b)] or [try_entry]

    all_exits: list[str] = [try_exit] if body_exits else []

    # ── catch regions ─────────────────────────────────────────────────────────
    catch_clauses = [c for c in node.children if c.type == "catch_clause"]
    for clause in catch_clauses:
        snap_catch = ctx.builder.block_count()
        exc_type = _catch_exc_type(clause, ctx.source)
        catch_entry = ctx.builder.new_block()
        for source_block in throwing:
            ctx.builder.add_edge(source_block, catch_entry, f"catch:{exc_type}")
        ctx.builder.add_stmt(
            catch_entry, clause.start_point[0] + 1, _stmt_text(clause, ctx.source)
        )
        catch_body = next((c for c in clause.children if c.type == "block"), None)
        assert catch_body is not None
        catch_exits = _build_stmts(_block_children(catch_body), catch_entry, inner)
        all_exits.extend(catch_exits)
        ctx.builder.add_region(f"catch:{exc_type}", ctx.builder.blocks_from(snap_catch))

    # ── finally region (the normal-completion copy) ───────────────────────────
    # Abrupt exits out of the try/catch bodies emit their own copies via _unwind.
    if finally_clause is not None:
        if not all_exits:
            return []  # nothing completes normally; only the unwind copies exist
        landing = _unwind(_join(all_exits, ctx), (finally_clause,), ctx)
        if not landing:
            return []
        # Dedicated exit block keeps post-finally stmts out of the finally region
        after = ctx.builder.reserve_block()
        ctx.builder.add_edge(landing, after)
        ctx.builder.register_block(after)
        return [after]

    return all_exits


def _switch_label_text(label_node: Node, source: bytes) -> str:
    """Return display text for a switch_label node, e.g. 'case 1', 'default'."""
    return (
        source[label_node.start_byte : label_node.end_byte]
        .decode("utf-8", errors="replace")
        .strip()
    )


def _switch_label_guard(label_node: Node) -> Node | None:
    """The `guard` child (`when <expr>`) of a switch_label, or None if unguarded."""
    return next((c for c in label_node.children if c.type == "guard"), None)


def _switch_pattern_text(label_node: Node, guard: Node, source: bytes) -> str:
    """A guarded label's text with the `when <expr>` clause stripped off.

    The dispatch edge carries only the pattern (`case Integer i`); the guard becomes a
    separate test block, so its text does not belong on the edge too.
    """
    raw = source[label_node.start_byte : guard.start_byte].decode(
        "utf-8", errors="replace"
    )
    return _first_line(raw)


def _is_default_label(label_node: Node) -> bool:
    return any(c.type == "default" for c in label_node.children)


def _switch_arm_roles(arm_labels: list[list[Node]]) -> list[str]:
    """One structure-tree role per switch arm, in source order.

    An arm carrying a default label is `default`; the rest are `arm:<n>` numbered among the
    non-default arms only, so a `default` in the middle -- which Java permits -- does not shift
    the numbering of the arms after it.
    """
    defaults = [any(_is_default_label(lbl) for lbl in labels) for labels in arm_labels]
    ranks = accumulate((0 if d else 1 for d in defaults), initial=0)
    return ["default" if d else f"arm:{n}" for d, n in zip(defaults, ranks)]


def _guard_condition(guard: Node) -> Node | None:
    """The boolean expression of a `when` guard (its first named child)."""
    return next((c for c in guard.children if c.is_named), None)


def _build_do_while(
    node: Node, entry: str, ctx: _BuildContext, label: str = ""
) -> list[str]:
    ctx.builder.open_construct(
        "loop:do",
        node.start_point[0] + 1,
        _condition_text(node.child_by_field_name("condition"), ctx.source),
    )
    after = ctx.builder.reserve_block()
    # Reserve condition block now so continue_target can reference it,
    # but register it only after the body blocks are built.
    cond_block = ctx.builder.reserve_block()
    # The back edge re-enters at the condition, so `cond_block` is this loop's header even
    # though it is emitted after the body.
    ctx.builder.set_part("header", cond_block)

    body_block = ctx.builder.new_block()
    ctx.builder.add_edge(entry, body_block)
    ctx.builder.set_part("body", body_block)

    body = node.child_by_field_name("body")
    assert body is not None, "do_statement must have body"
    brk = _Target(after, ctx.finally_stack)
    cont = _Target(cond_block, ctx.finally_stack)
    body_ctx = replace(
        ctx,
        break_target=brk,
        continue_target=cont,
        label_targets=_with_label(ctx.label_targets, label, brk, cont),
    )
    body_exits = _build_stmts(_body_stmts(body), body_block, body_ctx)

    ctx.builder.register_block(cond_block)
    cond = node.child_by_field_name("condition")
    assert cond is not None, "do_statement must have condition"
    # `cond_block` is the FIRST block of the condition's expansion, and stays the re-entry
    # point for both the body's fall-through and `continue` -- the condition is re-evaluated
    # every iteration, so its expansion must sit INSIDE the loop, not after it.
    _build_condition(cond, cond_block, body_block, after, ctx)

    for ex in body_exits:
        ctx.builder.add_edge(ex, cond_block)  # re-enter at the START of the condition

    ctx.builder.register_block(after)
    ctx.builder.set_part("exit", after)
    ctx.builder.close_construct()
    return [after]


def _build_switch(node: Node, entry: str, ctx: _BuildContext) -> list[str]:
    ctx.builder.open_construct(
        "switch",
        node.start_point[0] + 1,
        _condition_text(node.child_by_field_name("condition"), ctx.source),
    )
    after = ctx.builder.reserve_block()

    # Condition block: switch (expr)
    cond = node.child_by_field_name("condition")
    assert cond is not None, "switch_statement must have condition"
    cond_block = ctx.builder.new_block()
    ctx.builder.add_edge(entry, cond_block)
    _add_stmt(cond_block, cond, ctx, "switch " + _stmt_text(cond, ctx.source))

    switch_body = next((c for c in node.children if c.type == "switch_block"), None)
    if switch_body is None:
        ctx.builder.register_block(after)
        ctx.builder.close_construct()
        return [after]

    groups = [
        c for c in switch_body.children if c.type == "switch_block_statement_group"
    ]
    rules = [c for c in switch_body.children if c.type == "switch_rule"]

    if not groups and not rules:
        ctx.builder.register_block(after)
        ctx.builder.close_construct()
        return [after]

    all_exits: list[str] = []

    # ── traditional colon-style cases (with fall-through) ─────────────────────
    if groups:
        # Reserve all case-entry blocks up front so fall-through wiring is possible
        group_entries = [ctx.builder.reserve_block() for _ in groups]
        group_labels = [
            [c for c in group.children if c.type == "switch_label"] for group in groups
        ]
        group_roles = _switch_arm_roles(group_labels)

        for i, (group, case_entry) in enumerate(zip(groups, group_entries)):
            ctx.builder.register_block(case_entry)
            ctx.builder.set_part(group_roles[i], case_entry)

            labels = group_labels[i]
            for label in labels:
                ctx.builder.add_edge(
                    cond_block, case_entry, _switch_label_text(label, ctx.source)
                )

            stmts = [c for c in group.children if c.type in _STMT_TYPES]
            case_ctx = replace(
                ctx,
                break_target=_Target(after, ctx.finally_stack),
                yield_target=_Target(after, ctx.finally_stack),
            )
            exits = _build_stmts(stmts, case_entry, case_ctx)

            if exits:
                if i + 1 < len(group_entries):
                    for ex in exits:
                        ctx.builder.add_edge(ex, group_entries[i + 1])
                else:
                    all_exits.extend(exits)

    # ── arrow-style rules (fall-through only when a guard is false) ───────────
    # Reserve every rule's entry and (if guarded) its guard-test block up front, so a
    # false guard can jump to the NEXT case's dispatch point. `dispatch_entries[i]` is
    # where control lands when case i is being considered: its guard test if guarded,
    # otherwise its body entry.
    rule_entries = [ctx.builder.reserve_block() for _ in rules]
    rule_labels = [
        [c for c in rule.children if c.type == "switch_label"] for rule in rules
    ]
    guard_blocks = [
        (
            ctx.builder.reserve_block()
            if any(_switch_label_guard(lbl) for lbl in labels)
            else ""
        )
        for labels in rule_labels
    ]
    dispatch_entries = [guard_blocks[i] or rule_entries[i] for i in range(len(rules))]
    rule_roles = _switch_arm_roles(rule_labels)

    for i, rule in enumerate(rules):
        rule_entry = rule_entries[i]
        next_target = dispatch_entries[i + 1] if i + 1 < len(rules) else after

        for label in rule_labels[i]:
            guard = _switch_label_guard(label)
            if guard is None:
                ctx.builder.add_edge(
                    cond_block, rule_entry, _switch_label_text(label, ctx.source)
                )
                continue
            # Guarded case: pattern-match into the guard block, which branches on the
            # guard -- T to this case's body, F onward to the next case's test. Nested
            # branching inside the guard (`when a && b`) is expanded by _build_condition.
            guard_block = guard_blocks[i]
            ctx.builder.add_edge(
                cond_block, guard_block, _switch_pattern_text(label, guard, ctx.source)
            )
            ctx.builder.register_block(guard_block)
            guard_cond = _guard_condition(guard)
            assert guard_cond is not None, "guard must have a condition"
            _build_condition(guard_cond, guard_block, rule_entry, next_target, ctx)

        ctx.builder.register_block(rule_entry)
        ctx.builder.set_part(rule_roles[i], rule_entry)
        body_node = next(
            (c for c in rule.children if c.type == "block" or c.type in _STMT_TYPES),
            None,
        )
        rule_ctx = replace(
            ctx,
            break_target=_Target(after, ctx.finally_stack),
            yield_target=_Target(after, ctx.finally_stack),
        )
        if body_node is None:
            all_exits.append(rule_entry)
        elif body_node.type == "block":
            all_exits.extend(
                _build_stmts(_block_children(body_node), rule_entry, rule_ctx)
            )
        else:
            all_exits.extend(_build_stmts([body_node], rule_entry, rule_ctx))

    for ex in all_exits:
        ctx.builder.add_edge(ex, after)
    ctx.builder.register_block(after)
    ctx.builder.close_construct()
    return [after]


_LOOP_BUILDERS = {
    "while_statement": _build_while,
    "for_statement": _build_for,
    "enhanced_for_statement": _build_for,
    "do_statement": _build_do_while,
}


def _build_labeled(node: Node, entry: str, ctx: _BuildContext) -> list[str]:
    """`lbl: <stmt>` — bind the label to the statement's jump targets.

    A labelled loop delegates to the loop builder, which already owns the blocks
    the label must bind to. Any other labelled statement gets a dedicated exit
    block so `break lbl;` has somewhere to land. `continue lbl;` is only legal on
    a loop, so non-loop labels bind an empty continue target.
    """
    label = _label_name(node, ctx.source)
    inner = next(
        (c for c in node.children if c.type in _STMT_TYPES or c.type == "block"), None
    )
    if inner is None:
        ctx.builder.add_stmt(
            entry, node.start_point[0] + 1, _stmt_text(node, ctx.source)
        )
        return [entry]

    if inner.type in _LOOP_BUILDERS:
        return _LOOP_BUILDERS[inner.type](inner, entry, ctx, label)

    after = ctx.builder.reserve_block()  # reserve before body so break_target is valid
    inner_ctx = replace(
        ctx,
        label_targets=_with_label(
            ctx.label_targets, label, _Target(after, ctx.finally_stack), _Target()
        ),
    )
    stmts = _body_stmts(inner)
    for ex in _build_stmts(stmts, entry, inner_ctx):
        ctx.builder.add_edge(ex, after)
    ctx.builder.register_block(after)  # after block appears after all body blocks
    return [after]


def _build_assert(node: Node, entry: str, ctx: _BuildContext) -> list[str]:
    """`assert cond : msg;` -- a conditional throw, so a branch.

    When assertions are enabled and `cond` is false, an `AssertionError` is raised;
    otherwise control continues. Modelled as a two-way branch off the assert: the T
    edge continues (assertion held, or assertions were disabled), the F edge reaches a
    throw block that unwinds pending finallys and feeds an enclosing catch -- exactly
    like an explicit `throw`. Before this, `assert` fell to the generic statement
    branch and produced a single straight-line edge, hiding the failure path entirely.
    """
    cond = next((c for c in node.children if c.is_named), None)
    if cond is None:
        _add_stmt(entry, node, ctx)
        return [entry]

    fail = ctx.builder.reserve_block()
    cont = ctx.builder.reserve_block()
    # The condition may itself branch (`assert a && b`); expand it, then carry the
    # assert's own text on the block the test lands in and wire the two outcomes.
    test = _expand_value(cond, entry, ctx)
    _emit_wrapper(entry, test, node, ctx)
    ctx.builder.add_edge(test, cont, "T")
    ctx.builder.add_edge(test, fail, "F")

    ctx.builder.register_block(fail)
    ctx.builder.add_stmt(fail, node.start_point[0] + 1, "throw AssertionError")
    ctx.builder.mark_throwing(fail)
    _jump(fail, _Target(), ctx)

    ctx.builder.register_block(cont)
    return [cont]


def _build_synchronized(node: Node, entry: str, ctx: _BuildContext) -> list[str]:
    """`synchronized (x) { ... }` — acquiring the monitor is not a branch, so the
    body continues in the entry block rather than opening a new one."""
    _add_stmt(entry, node, ctx)
    body = next((c for c in node.children if c.type == "block"), None)
    if body is None:
        return [entry]
    return _build_stmts(_block_children(body), entry, ctx)


# ── Public API ────────────────────────────────────────────────────────────────


def build_method_cfg(
    root: Node, source: bytes, class_name: str, method_name: str, line_hint: int = 0
) -> MethodCfg:
    """Build an intraprocedural CFG for class_name.method_name.

    Selection is scoped to class_name (see _class_matches): a same-named method in a different
    class -- nested, sibling, anonymous -- is not a candidate. With multiple candidates remaining
    (real overloads) and no line_hint, raises rather than silently picking the first: a plausible
    wrong CFG is worse than an error. line_hint selects the declaration at that line precisely.
    """
    matches = _find_all_methods(root, method_name, class_name)
    if not matches:
        raise ValueError(f"Method not found: {class_name}.{method_name}")
    if line_hint > 0:
        method_node = next(
            (m for m in matches if m.start_point[0] + 1 == line_hint), None
        )
        if method_node is None:
            raise ValueError(
                f"No {class_name}.{method_name} declaration starts at line {line_hint}"
            )
    elif len(matches) == 1:
        method_node = matches[0]
    else:
        lines = ", ".join(f"line {m.start_point[0] + 1}" for m in matches)
        raise ValueError(
            f"{class_name}.{method_name} is ambiguous: candidates at {lines}; "
            f"pass --line <n> to select one"
        )
    body = _method_body(method_node)
    assert body is not None, f"Method {method_name} has no body"
    builder = _Builder()
    entry = builder.new_block()
    ctx = _BuildContext(builder=builder, source=source)
    ctx.builder.open_construct("method", method_node.start_point[0] + 1)
    if method_node.type == "lambda_expression" and body.type != "block":
        # Expression-bodied lambda (`x -> expr`): the expression is an implicit return.
        # Expand any branching it contains, then attach its text where evaluation lands.
        landing = _expand_value(body, entry, ctx)
        _emit_wrapper(entry, landing, body, ctx)
    else:
        # Everything else exposes a statement container -- a `block`, or a
        # `constructor_body` (whose statement children `_block_children` filters the same
        # way). A block-bodied lambda lands here too.
        _build_stmts(_block_children(body), entry, ctx)
    ctx.builder.close_construct()
    return builder.to_cfg(class_name, method_name)


def _edge_dict(e: CfgEdge) -> dict:
    d: dict = {"fromBlock": e.from_id, "toBlock": e.to_id}
    if e.label:
        d["label"] = e.label
    return d


def _construct_json(c: CfgConstruct) -> dict:
    return {
        "kind": c.kind,
        "line": c.line,
        "text": c.text,
        "parts": dict(c.parts),
        "children": [_construct_json(child) for child in c.children],
    }


def cfg_to_json(cfg: MethodCfg) -> dict:
    """Convert MethodCfg to xtrace-compatible JSON dict."""
    blocks = [{"id": b.id, "stmts": list(b.stmts)} for b in cfg.blocks]
    edges = [_edge_dict(e) for e in cfg.edges]
    regions = [{"kind": r.kind, "blocks": list(r.block_ids)} for r in cfg.regions]
    return {
        "trace": {
            "class": cfg.class_name,
            "method": cfg.method_name,
            "blocks": blocks,
            "edges": edges,
            "regions": regions,
            "structure": _construct_json(cfg.structure),
            "traps": [],
            "children": [],
        }
    }


# ── CLI ───────────────────────────────────────────────────────────────────────


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build intraprocedural CFG from Java source using tree-sitter"
    )
    parser.add_argument(
        "--source-file", required=True, type=Path, help=".java source file"
    )
    parser.add_argument(
        "--class",
        required=True,
        dest="class_name",
        help="Simple name matches by trailing segments; a fully-qualified name must match "
        "the source's declared package and nesting.",
    )
    parser.add_argument(
        "--method",
        required=True,
        help="Method name; scoped to --class. If overloaded, pass --line to disambiguate.",
    )
    parser.add_argument(
        "--line",
        type=int,
        default=0,
        help="Select the declaration starting at this line; without it, an unambiguous "
        "method is built and an overloaded one errors asking for --line",
    )
    parser.add_argument(
        "--output", type=Path, default=None, help="Output JSON file (default: stdout)"
    )
    args = parser.parse_args()

    source = args.source_file.read_bytes()
    tree = Parser(JAVA_LANGUAGE).parse(source)
    cfg = build_method_cfg(
        tree.root_node, source, args.class_name, args.method, args.line
    )
    payload = json.dumps(cfg_to_json(cfg), indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload)
        print(f"[java-src-cfg] Written to {args.output}", file=sys.stderr)
    else:
        print(payload)


if __name__ == "__main__":
    main()
