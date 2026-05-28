"""Intraprocedural CFG builder for Java source using tree-sitter.

Usage (CLI):
    java-src-cfg --source-file Foo.java --class com.example.Foo --method bar
    java-src-cfg --source-file Foo.java --class com.example.Foo --method bar --output /tmp/cfg.json
"""

import argparse
import json
import sys
from dataclasses import dataclass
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
class MethodCfg:
    class_name: str
    method_name: str
    blocks: tuple[CfgBlock, ...]
    edges: tuple[CfgEdge, ...]


# ── Mutable builder (imperative shell) ───────────────────────────────────────


class _Builder:
    def __init__(self) -> None:
        self._counter = 0
        self._block_stmts: dict[str, list[dict]] = {}
        self._block_order: list[str] = []
        self._edges: list[CfgEdge] = []

    def new_block(self) -> str:
        bid = f"B{self._counter}"
        self._counter += 1
        self._block_stmts[bid] = []
        self._block_order.append(bid)
        return bid

    def add_stmt(self, block_id: str, line: int, text: str) -> None:
        self._block_stmts[block_id].append({"line": line, "text": text})

    def add_edge(self, from_id: str, to_id: str, label: str = "") -> None:
        self._edges.append(CfgEdge(from_id, to_id, label))

    def to_cfg(self, class_name: str, method_name: str) -> MethodCfg:
        blocks = tuple(
            CfgBlock(bid, tuple(self._block_stmts[bid])) for bid in self._block_order
        )
        return MethodCfg(class_name, method_name, blocks, tuple(self._edges))


# ── Tree-sitter helpers ───────────────────────────────────────────────────────


def _find_method(root: Node, method_name: str) -> Node | None:
    """DFS search for a method_declaration with the given name."""
    for child in root.children:
        if child.type in ("method_declaration", "constructor_declaration"):
            name_node = child.child_by_field_name("name")
            if name_node and name_node.text and name_node.text.decode() == method_name:
                return child
        result = _find_method(child, method_name)
        if result is not None:
            return result
    return None


def _stmt_text(node: Node, source: bytes) -> str:
    """First line of node source, truncated to _TEXT_LIMIT chars."""
    raw = source[node.start_byte : node.end_byte].decode("utf-8", errors="replace")
    first = raw.split("\n")[0].strip()
    return first[:_TEXT_LIMIT] if len(first) > _TEXT_LIMIT else first


def _block_children(node: Node) -> list[Node]:
    """Direct statement children of a block node."""
    return [c for c in node.children if c.type in _STMT_TYPES]


# ── CFG construction ──────────────────────────────────────────────────────────


def _build_stmts(
    stmts: list[Node],
    builder: _Builder,
    current: str,
    source: bytes,
    break_target: str,
    continue_target: str,
) -> list[str]:
    """Walk a statement list, returning dangling exit block IDs.

    Returns [] if all paths terminated (return/throw/break/continue).
    """
    for stmt in stmts:
        t = stmt.type
        if t == "if_statement":
            exits = _build_if(
                stmt, builder, current, source, break_target, continue_target
            )
            if not exits:
                return []
            join = builder.new_block()
            for ex in exits:
                builder.add_edge(ex, join)
            current = join
        elif t == "while_statement":
            exits = _build_while(stmt, builder, current, source)
            if not exits:
                return []
            join = builder.new_block()
            for ex in exits:
                builder.add_edge(ex, join)
            current = join
        elif t in ("for_statement", "enhanced_for_statement"):
            exits = _build_for(stmt, builder, current, source)
            if not exits:
                return []
            join = builder.new_block()
            for ex in exits:
                builder.add_edge(ex, join)
            current = join
        elif t in ("try_statement", "try_with_resources_statement"):
            exits = _build_try(
                stmt, builder, current, source, break_target, continue_target
            )
            if not exits:
                return []
            join = builder.new_block()
            for ex in exits:
                builder.add_edge(ex, join)
            current = join
        elif t in ("return_statement", "throw_statement"):
            builder.add_stmt(current, stmt.start_point[0] + 1, _stmt_text(stmt, source))
            return []
        elif t == "break_statement":
            builder.add_stmt(current, stmt.start_point[0] + 1, _stmt_text(stmt, source))
            if break_target:
                builder.add_edge(current, break_target)
            return []
        elif t == "continue_statement":
            builder.add_stmt(current, stmt.start_point[0] + 1, _stmt_text(stmt, source))
            if continue_target:
                builder.add_edge(current, continue_target)
            return []
        else:
            builder.add_stmt(current, stmt.start_point[0] + 1, _stmt_text(stmt, source))
    return [current]


def _build_if(
    node: Node,
    builder: _Builder,
    entry: str,
    source: bytes,
    break_target: str,
    continue_target: str,
) -> list[str]:
    cond = node.child_by_field_name("condition")
    assert cond is not None, "if_statement must have condition"
    builder.add_stmt(entry, cond.start_point[0] + 1, _stmt_text(cond, source))

    t_block = builder.new_block()
    builder.add_edge(entry, t_block, "T")
    consequence = node.child_by_field_name("consequence")
    assert consequence is not None, "if_statement must have consequence"
    t_exits = _build_stmts(
        _block_children(consequence) if consequence.type == "block" else [consequence],
        builder,
        t_block,
        source,
        break_target,
        continue_target,
    )

    alternative = node.child_by_field_name("alternative")
    f_block = builder.new_block()
    builder.add_edge(entry, f_block, "F")
    if alternative is None:
        return t_exits + [f_block]
    alt_stmts = (
        _block_children(alternative) if alternative.type == "block" else [alternative]
    )
    f_exits = _build_stmts(
        alt_stmts, builder, f_block, source, break_target, continue_target
    )
    return t_exits + f_exits


def _build_while(node: Node, builder: _Builder, entry: str, source: bytes) -> list[str]:
    after = builder.new_block()
    header = builder.new_block()
    builder.add_edge(entry, header)

    cond = node.child_by_field_name("condition")
    assert cond is not None, "while_statement must have condition"
    builder.add_stmt(header, cond.start_point[0] + 1, _stmt_text(cond, source))

    body_block = builder.new_block()
    builder.add_edge(header, body_block, "T")
    builder.add_edge(header, after, "F")

    body = node.child_by_field_name("body")
    assert body is not None, "while_statement must have body"
    body_exits = _build_stmts(
        _block_children(body),
        builder,
        body_block,
        source,
        break_target=after,
        continue_target=header,
    )
    for ex in body_exits:
        builder.add_edge(ex, header)
    return [after]


def _build_for(node: Node, builder: _Builder, entry: str, source: bytes) -> list[str]:
    after = builder.new_block()
    header = builder.new_block()
    builder.add_edge(entry, header)

    cond = node.child_by_field_name("condition")
    if cond is not None:
        builder.add_stmt(header, cond.start_point[0] + 1, _stmt_text(cond, source))
    else:
        # enhanced_for: use the whole node first line as header label
        builder.add_stmt(header, node.start_point[0] + 1, _stmt_text(node, source))

    body_block = builder.new_block()
    builder.add_edge(header, body_block, "T")
    builder.add_edge(header, after, "F")

    for_body = node.child_by_field_name("body")
    assert for_body is not None, "for_statement must have body"
    body_exits = _build_stmts(
        _block_children(for_body),
        builder,
        body_block,
        source,
        break_target=after,
        continue_target=header,
    )
    for ex in body_exits:
        builder.add_edge(ex, header)
    return [after]


def _build_try(
    node: Node,
    builder: _Builder,
    entry: str,
    source: bytes,
    break_target: str,
    continue_target: str,
) -> list[str]:
    # Normal-exit block for the try body
    try_exit = builder.new_block()
    try_body = node.child_by_field_name("body")
    assert try_body is not None, "try_statement must have body"
    body_exits = _build_stmts(
        _block_children(try_body),
        builder,
        entry,
        source,
        break_target,
        continue_target,
    )
    for ex in body_exits:
        builder.add_edge(ex, try_exit)

    all_exits: list[str] = [try_exit]

    for child in node.children:
        if child.type == "catch_clause":
            param = next(
                (c for c in child.children if c.type == "catch_formal_parameter"),
                child.child_by_field_name("parameter"),
            )
            # catch type: first type_identifier inside param
            exc_type = "Exception"
            if param:
                for c in param.children:
                    if c.type in (
                        "type_identifier",
                        "scoped_type_identifier",
                        "catch_type",
                    ):
                        exc_type = (
                            source[c.start_byte : c.end_byte]
                            .decode("utf-8", errors="replace")
                            .split("|")[0]
                            .strip()
                        )
                        break
            catch_block = builder.new_block()
            builder.add_edge(entry, catch_block, f"catch:{exc_type}")
            catch_body = child.child_by_field_name("body")
            assert catch_body is not None, "catch_clause must have body"
            catch_exits = _build_stmts(
                _block_children(catch_body),
                builder,
                catch_block,
                source,
                break_target,
                continue_target,
            )
            all_exits.extend(catch_exits)

    finally_clause = next(
        (c for c in node.children if c.type == "finally_clause"), None
    )
    if finally_clause is not None:
        finally_block = builder.new_block()
        for ex in all_exits:
            builder.add_edge(ex, finally_block)
        finally_body = finally_clause.child_by_field_name("body") or next(
            (c for c in finally_clause.children if c.type == "block"), None
        )
        assert finally_body is not None, "finally_clause must have body"
        finally_exits = _build_stmts(
            _block_children(finally_body),
            builder,
            finally_block,
            source,
            break_target,
            continue_target,
        )
        return finally_exits

    return all_exits


# ── Public API ────────────────────────────────────────────────────────────────


def build_method_cfg(
    root: Node, source: bytes, class_name: str, method_name: str
) -> MethodCfg:
    """Build an intraprocedural CFG for the named method."""
    method_node = _find_method(root, method_name)
    if method_node is None:
        raise ValueError(f"Method not found: {method_name}")
    body = method_node.child_by_field_name("body")
    assert body is not None, f"Method {method_name} has no body"
    builder = _Builder()
    entry = builder.new_block()
    _build_stmts(
        _block_children(body),
        builder,
        entry,
        source,
        break_target="",
        continue_target="",
    )
    return builder.to_cfg(class_name, method_name)


def cfg_to_json(cfg: MethodCfg) -> dict:
    """Convert MethodCfg to xtrace-compatible JSON dict."""
    blocks = [{"id": b.id, "stmts": list(b.stmts)} for b in cfg.blocks]
    edges = [
        {
            k: v
            for k, v in [
                ("fromBlock", e.from_id),
                ("toBlock", e.to_id),
                *([("label", e.label)] if e.label else []),
            ]
        }
        for e in cfg.edges
    ]
    return {
        "trace": {
            "class": cfg.class_name,
            "method": cfg.method_name,
            "blocks": blocks,
            "edges": edges,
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
        help="Simple or fully-qualified class name",
    )
    parser.add_argument("--method", required=True, help="Method name (first match)")
    parser.add_argument(
        "--output", type=Path, default=None, help="Output JSON file (default: stdout)"
    )
    args = parser.parse_args()

    source = args.source_file.read_bytes()
    tree = Parser(JAVA_LANGUAGE).parse(source)
    cfg = build_method_cfg(tree.root_node, source, args.class_name, args.method)
    payload = json.dumps(cfg_to_json(cfg), indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload)
        print(f"[java-src-cfg] Written to {args.output}", file=sys.stderr)
    else:
        print(payload)


if __name__ == "__main__":
    main()
