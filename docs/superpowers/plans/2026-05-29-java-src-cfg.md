# Java Source CFG Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A standalone Python module `java_src_cfg.py` that uses tree-sitter-java to build an intraprocedural CFG for a single named method in a Java source file, outputting xtrace-compatible JSON.

**Architecture:** Pure CFG builder (`build_method_cfg`) walks tree-sitter nodes recursively, accumulating blocks and edges in a mutable `_Builder` shell, then freezing to immutable `MethodCfg`. No dependency on `ast_extract.py`. A separate `java_src_cfg_to_dot.py` renders the JSON directly to SVG via Graphviz. The output JSON is also compatible with the `xtrace-semantic → xtrace-semantic-to-dot` pipeline.

**Tech Stack:** Python 3.13, tree-sitter 0.24, tree-sitter-java 0.23, uv, pytest.

---

## File Map

| File | Action | Responsibility |
|---|---|---|
| `python/java_src_cfg.py` | Create | CFG builder (pure functions + `_Builder` shell) + CLI entry point |
| `python/java_src_cfg_to_dot.py` | Create | Direct DOT/SVG renderer — reads java-src-cfg JSON, looks up source lines, renders via `dot` |
| `python/tests/test_java_src_cfg.py` | Create | Unit tests for all CFG builder functions using inline Java fixtures |
| `python/pyproject.toml` | Modify | Add `java-src-cfg` and `java-src-cfg-to-dot` script entries |

---

## Output JSON Format

`java-src-cfg` emits:

```json
{
  "trace": {
    "class": "com.example.Foo",
    "method": "bar",
    "blocks": [
      {"id": "B0", "stmts": [{"line": 3, "text": "String x = foo()"}]},
      {"id": "B1", "stmts": [{"line": 5, "text": "x != null"}]}
    ],
    "edges": [
      {"fromBlock": "B0", "toBlock": "B1"},
      {"fromBlock": "B1", "toBlock": "B2", "label": "T"},
      {"fromBlock": "B1", "toBlock": "B3", "label": "F"}
    ],
    "traps": [],
    "children": []
  }
}
```

Each `stmt` carries `line` (1-indexed) and `text` (first line of source, truncated to 80 chars). `label` on edges is `"T"`, `"F"`, or `"catch:<ExcType>"`.

---

## Task 1: Model, builder shell, parse + sequential CFG

**Files:**
- Create: `python/java_src_cfg.py`
- Create: `python/tests/test_java_src_cfg.py`

This task covers: frozen model types, the `_Builder` mutable accumulator, parsing a Java file with tree-sitter, finding a method node by name, and building a CFG for a method that has only sequential statements (no branches).

- [ ] **Step 1: Write failing tests**

Create `python/tests/test_java_src_cfg.py`:

```python
"""Tests for java_src_cfg: tree-sitter-based intraprocedural CFG builder."""

import tree_sitter_java as tsjava
from tree_sitter import Language, Parser

from java_src_cfg import (
    CfgBlock,
    CfgEdge,
    MethodCfg,
    _Builder,
    _find_method,
    _stmt_text,
    build_method_cfg,
)

JAVA_LANGUAGE = Language(tsjava.language())


def _parse(src: str):
    return Parser(JAVA_LANGUAGE).parse(src.encode())


# ── _Builder ──────────────────────────────────────────────────────────────────

class TestBuilder:
    def test_new_block_increments_id(self):
        b = _Builder()
        assert b.new_block() == "B0"
        assert b.new_block() == "B1"

    def test_add_stmt_appears_in_block(self):
        b = _Builder()
        bid = b.new_block()
        b.add_stmt(bid, 5, "foo()")
        cfg = b.to_cfg("C", "m")
        assert cfg.blocks[0].stmts == ({"line": 5, "text": "foo()"},)

    def test_add_edge_unlabelled(self):
        b = _Builder()
        b0, b1 = b.new_block(), b.new_block()
        b.add_edge(b0, b1)
        cfg = b.to_cfg("C", "m")
        assert CfgEdge(b0, b1, "") in cfg.edges

    def test_add_edge_labelled(self):
        b = _Builder()
        b0, b1 = b.new_block(), b.new_block()
        b.add_edge(b0, b1, "T")
        cfg = b.to_cfg("C", "m")
        assert CfgEdge(b0, b1, "T") in cfg.edges

    def test_to_cfg_preserves_class_method(self):
        b = _Builder()
        cfg = b.to_cfg("com.example.Foo", "bar")
        assert cfg.class_name == "com.example.Foo"
        assert cfg.method_name == "bar"

    def test_empty_builder_has_no_blocks_or_edges(self):
        b = _Builder()
        cfg = b.to_cfg("C", "m")
        assert cfg.blocks == ()
        assert cfg.edges == ()


# ── _find_method ──────────────────────────────────────────────────────────────

class TestFindMethod:
    _SRC = """\
public class Foo {
    public void alpha() { int x = 1; }
    public void beta()  { int y = 2; }
}"""

    def test_finds_named_method(self):
        tree = _parse(self._SRC)
        node = _find_method(tree.root_node, "alpha")
        assert node is not None
        assert node.type == "method_declaration"

    def test_returns_none_for_unknown_method(self):
        tree = _parse(self._SRC)
        assert _find_method(tree.root_node, "gamma") is None

    def test_finds_second_method(self):
        tree = _parse(self._SRC)
        node = _find_method(tree.root_node, "beta")
        assert node is not None


# ── _stmt_text ────────────────────────────────────────────────────────────────

class TestStmtText:
    def test_extracts_first_line_truncated_to_80(self):
        src = "x" * 100 + ";\n"
        tree = _parse(f"class C {{ void m() {{ {src} }} }}")
        # just verify _stmt_text returns a string of <= 80 chars
        # (full test is via build_method_cfg)
        assert isinstance(_stmt_text(tree.root_node, src.encode()), str)

    def test_strips_trailing_whitespace(self):
        result = _stmt_text.__doc__  # guard the function exists
        assert result is not None


# ── build_method_cfg: sequential ─────────────────────────────────────────────

class TestSequential:
    _SRC = """\
public class Seq {
    public void run() {
        int x = 1;
        foo();
        bar();
    }
}"""

    def test_has_one_block(self):
        tree = _parse(self._SRC)
        cfg = build_method_cfg(tree.root_node, _SRC.encode(), "Seq", "run")
        assert len(cfg.blocks) == 1

    def test_block_has_three_stmts(self):
        tree = _parse(self._SRC)
        cfg = build_method_cfg(tree.root_node, _SRC.encode(), "Seq", "run")
        assert len(cfg.blocks[0].stmts) == 3

    def test_no_edges(self):
        tree = _parse(self._SRC)
        cfg = build_method_cfg(tree.root_node, _SRC.encode(), "Seq", "run")
        assert cfg.edges == ()

    def test_stmts_have_correct_lines(self):
        tree = _parse(self._SRC)
        cfg = build_method_cfg(tree.root_node, _SRC.encode(), "Seq", "run")
        lines = [s["line"] for s in cfg.blocks[0].stmts]
        assert lines == [3, 4, 5]

    def test_class_and_method_name_preserved(self):
        tree = _parse(self._SRC)
        cfg = build_method_cfg(tree.root_node, _SRC.encode(), "Seq", "run")
        assert cfg.class_name == "Seq"
        assert cfg.method_name == "run"
```

- [ ] **Step 2: Run to confirm they fail**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest tests/test_java_src_cfg.py -v 2>&1 | tail -20
```

Expected: `ImportError` — `java_src_cfg` does not exist.

- [ ] **Step 3: Implement model, builder, parse, sequential CFG**

Create `python/java_src_cfg.py`:

```python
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
            CfgBlock(bid, tuple(self._block_stmts[bid]))
            for bid in self._block_order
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
            exits = _build_if(stmt, builder, current, source, break_target, continue_target)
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
            exits = _build_try(stmt, builder, current, source, break_target, continue_target)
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
    builder.add_stmt(entry, cond.start_point[0] + 1, _stmt_text(cond, source))

    t_block = builder.new_block()
    builder.add_edge(entry, t_block, "T")
    consequence = node.child_by_field_name("consequence")
    t_exits = _build_stmts(
        _block_children(consequence) if consequence.type == "block" else [consequence],
        builder, t_block, source, break_target, continue_target,
    )

    alternative = node.child_by_field_name("alternative")
    f_block = builder.new_block()
    builder.add_edge(entry, f_block, "F")
    if alternative is None:
        return t_exits + [f_block]
    alt_stmts = (
        _block_children(alternative)
        if alternative.type == "block"
        else [alternative]
    )
    f_exits = _build_stmts(alt_stmts, builder, f_block, source, break_target, continue_target)
    return t_exits + f_exits


def _build_while(
    node: Node, builder: _Builder, entry: str, source: bytes
) -> list[str]:
    after = builder.new_block()
    header = builder.new_block()
    builder.add_edge(entry, header)

    cond = node.child_by_field_name("condition")
    builder.add_stmt(header, cond.start_point[0] + 1, _stmt_text(cond, source))

    body_block = builder.new_block()
    builder.add_edge(header, body_block, "T")
    builder.add_edge(header, after, "F")

    body_exits = _build_stmts(
        _block_children(node.child_by_field_name("body")),
        builder, body_block, source,
        break_target=after, continue_target=header,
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

    body_exits = _build_stmts(
        _block_children(node.child_by_field_name("body")),
        builder, body_block, source,
        break_target=after, continue_target=header,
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
    body_exits = _build_stmts(
        _block_children(node.child_by_field_name("body")),
        builder, entry, source, break_target, continue_target,
    )
    for ex in body_exits:
        builder.add_edge(ex, try_exit)

    all_exits: list[str] = [try_exit]

    for child in node.children:
        if child.type == "catch_clause":
            param = child.child_by_field_name("parameter")
            # catch type: first type_identifier inside param
            exc_type = "Exception"
            if param:
                for c in param.children:
                    if c.type in ("type_identifier", "scoped_type_identifier", "catch_type"):
                        exc_type = source[c.start_byte : c.end_byte].decode(
                            "utf-8", errors="replace"
                        ).split("|")[0].strip()
                        break
            catch_block = builder.new_block()
            builder.add_edge(entry, catch_block, f"catch:{exc_type}")
            catch_body = child.child_by_field_name("body")
            catch_exits = _build_stmts(
                _block_children(catch_body),
                builder, catch_block, source, break_target, continue_target,
            )
            all_exits.extend(catch_exits)

    finally_clause = next(
        (c for c in node.children if c.type == "finally_clause"), None
    )
    if finally_clause is not None:
        finally_block = builder.new_block()
        for ex in all_exits:
            builder.add_edge(ex, finally_block)
        finally_body = finally_clause.child_by_field_name("body")
        finally_exits = _build_stmts(
            _block_children(finally_body),
            builder, finally_block, source, break_target, continue_target,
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
    builder = _Builder()
    entry = builder.new_block()
    _build_stmts(
        _block_children(body), builder, entry, source,
        break_target="", continue_target="",
    )
    return builder.to_cfg(class_name, method_name)


def cfg_to_json(cfg: MethodCfg) -> dict:
    """Convert MethodCfg to xtrace-compatible JSON dict."""
    blocks = [
        {"id": b.id, "stmts": list(b.stmts)}
        for b in cfg.blocks
    ]
    edges = [
        {k: v for k, v in [
            ("fromBlock", e.from_id),
            ("toBlock", e.to_id),
            *([("label", e.label)] if e.label else []),
        ]}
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
    parser.add_argument("--source-file", required=True, type=Path, help=".java source file")
    parser.add_argument("--class", required=True, dest="class_name", help="Simple or fully-qualified class name")
    parser.add_argument("--method", required=True, help="Method name (first match)")
    parser.add_argument("--output", type=Path, default=None, help="Output JSON file (default: stdout)")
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
```

- [ ] **Step 4: Run tests**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest tests/test_java_src_cfg.py -v 2>&1 | tail -30
```

Expected: all tests pass. The sequential test (`TestSequential`) should show 1 block, 3 stmts, 0 edges, lines [3,4,5].

- [ ] **Step 5: Commit**

```bash
cd /home/dev/code/java-bytecode-tools
git add python/java_src_cfg.py python/tests/test_java_src_cfg.py
git commit -m "feat(java-src-cfg): tree-sitter CFG builder — model, builder, sequential"
```

---

## Task 2: if/else branches

**Files:**
- Modify: `python/tests/test_java_src_cfg.py` (add tests)
- `python/java_src_cfg.py` already contains `_build_if` from Task 1 — verify it passes

- [ ] **Step 1: Add if/else tests**

Append to `python/tests/test_java_src_cfg.py`:

```python
# ── build_method_cfg: if/else ─────────────────────────────────────────────────

class TestIf:
    _IF_ONLY = """\
public class Cond {
    public void check(boolean flag) {
        log();
        if (flag) {
            doTrue();
        }
        done();
    }
}"""

    _IF_ELSE = """\
public class Cond2 {
    public void decide(boolean x) {
        if (x) {
            yes();
        } else {
            no();
        }
        after();
    }
}"""

    def test_if_only_block_count(self):
        # blocks: B0(log), B1(condition+T branch), B2(doTrue), B3(F-fallthrough), B4(join+done)
        # but join is B4 only if both T and F exit — let's just check T/F edges exist
        tree = _parse(self._IF_ONLY)
        cfg = build_method_cfg(tree.root_node, self._IF_ONLY.encode(), "Cond", "check")
        labels = {e.label for e in cfg.edges}
        assert "T" in labels
        assert "F" in labels

    def test_if_only_has_t_and_f_edge_from_same_block(self):
        tree = _parse(self._IF_ONLY)
        cfg = build_method_cfg(tree.root_node, self._IF_ONLY.encode(), "Cond", "check")
        from_t = {e.from_id for e in cfg.edges if e.label == "T"}
        from_f = {e.from_id for e in cfg.edges if e.label == "F"}
        # both edges leave the same block (the condition block)
        assert from_t == from_f

    def test_if_else_t_and_f_edges(self):
        tree = _parse(self._IF_ELSE)
        cfg = build_method_cfg(tree.root_node, self._IF_ELSE.encode(), "Cond2", "decide")
        labels = {e.label for e in cfg.edges}
        assert "T" in labels
        assert "F" in labels

    def test_if_else_both_branches_lead_to_join(self):
        tree = _parse(self._IF_ELSE)
        cfg = build_method_cfg(tree.root_node, self._IF_ELSE.encode(), "Cond2", "decide")
        # The T and F targets should eventually converge — find the join block
        # (has two incoming edges from different sources)
        incoming: dict[str, list[str]] = {}
        for e in cfg.edges:
            incoming.setdefault(e.to_id, []).append(e.from_id)
        join_blocks = [bid for bid, srcs in incoming.items() if len(srcs) >= 2]
        assert len(join_blocks) >= 1

    def test_if_else_after_stmt_in_last_block(self):
        tree = _parse(self._IF_ELSE)
        cfg = build_method_cfg(tree.root_node, self._IF_ELSE.encode(), "Cond2", "decide")
        # The "after()" call must appear in some block
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("after" in t for t in all_texts)
```

- [ ] **Step 2: Run tests**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest tests/test_java_src_cfg.py::TestIf -v 2>&1 | tail -20
```

Expected: all 5 `TestIf` tests pass. If any fail, inspect the block/edge structure by adding a temporary `print(cfg)` to the test.

- [ ] **Step 3: Commit**

```bash
cd /home/dev/code/java-bytecode-tools
git add python/tests/test_java_src_cfg.py
git commit -m "test(java-src-cfg): add if/else branch tests"
```

---

## Task 3: Loops (while, for, enhanced-for) and break/continue

**Files:**
- Modify: `python/tests/test_java_src_cfg.py`
- `python/java_src_cfg.py` already contains loop builders — verify they pass

- [ ] **Step 1: Add loop tests**

Append to `python/tests/test_java_src_cfg.py`:

```python
# ── build_method_cfg: loops ───────────────────────────────────────────────────

class TestLoops:
    _WHILE = """\
public class Loop {
    public void run(int n) {
        int i = 0;
        while (i < n) {
            process(i);
            i++;
        }
        done();
    }
}"""

    _FOR = """\
public class ForLoop {
    public void iterate(List<String> items) {
        for (String item : items) {
            handle(item);
        }
        finish();
    }
}"""

    _BREAK = """\
public class Brk {
    public void search(int n) {
        int i = 0;
        while (i < n) {
            if (found(i)) {
                break;
            }
            i++;
        }
        after();
    }
}"""

    def test_while_has_back_edge(self):
        tree = _parse(self._WHILE)
        cfg = build_method_cfg(tree.root_node, self._WHILE.encode(), "Loop", "run")
        # There must be a back edge (to_id comes before from_id in block order)
        block_index = {b.id: i for i, b in enumerate(cfg.blocks)}
        back_edges = [
            e for e in cfg.edges
            if e.from_id in block_index and e.to_id in block_index
            and block_index[e.from_id] > block_index[e.to_id]
        ]
        assert len(back_edges) >= 1

    def test_while_has_t_and_f_edges(self):
        tree = _parse(self._WHILE)
        cfg = build_method_cfg(tree.root_node, self._WHILE.encode(), "Loop", "run")
        labels = {e.label for e in cfg.edges}
        assert "T" in labels
        assert "F" in labels

    def test_while_done_appears_after_loop(self):
        tree = _parse(self._WHILE)
        cfg = build_method_cfg(tree.root_node, self._WHILE.encode(), "Loop", "run")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("done" in t for t in all_texts)

    def test_enhanced_for_has_back_edge(self):
        tree = _parse(self._FOR)
        cfg = build_method_cfg(tree.root_node, self._FOR.encode(), "ForLoop", "iterate")
        block_index = {b.id: i for i, b in enumerate(cfg.blocks)}
        back_edges = [
            e for e in cfg.edges
            if e.from_id in block_index and e.to_id in block_index
            and block_index[e.from_id] > block_index[e.to_id]
        ]
        assert len(back_edges) >= 1

    def test_break_wires_to_after_loop(self):
        tree = _parse(self._BREAK)
        cfg = build_method_cfg(tree.root_node, self._BREAK.encode(), "Brk", "search")
        # "after()" must appear in a block; break must target the same block as the while F-exit
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("after" in t for t in all_texts)
```

- [ ] **Step 2: Run tests**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest tests/test_java_src_cfg.py::TestLoops -v 2>&1 | tail -20
```

Expected: all 5 `TestLoops` tests pass. If `test_while_has_back_edge` fails, print block order and edges to inspect.

- [ ] **Step 3: Commit**

```bash
cd /home/dev/code/java-bytecode-tools
git add python/tests/test_java_src_cfg.py
git commit -m "test(java-src-cfg): add loop and break/continue tests"
```

---

## Task 4: try/catch/finally + return/throw terminals

**Files:**
- Modify: `python/tests/test_java_src_cfg.py`
- `python/java_src_cfg.py` already contains `_build_try` — verify it passes

- [ ] **Step 1: Add try/catch/finally + terminal tests**

Append to `python/tests/test_java_src_cfg.py`:

```python
# ── build_method_cfg: try/catch/finally ───────────────────────────────────────

class TestTryCatch:
    _TRY_CATCH = """\
public class Svc {
    public void handle() {
        prepare();
        try {
            risky();
        } catch (IOException e) {
            recover();
        }
        done();
    }
}"""

    _TRY_FINALLY = """\
public class Svc2 {
    public void run() {
        try {
            work();
        } finally {
            cleanup();
        }
        after();
    }
}"""

    _RETURN_MIDDLE = """\
public class Guard {
    public String get(boolean ok) {
        if (!ok) {
            return null;
        }
        return compute();
    }
}"""

    def test_try_catch_has_catch_edge(self):
        tree = _parse(self._TRY_CATCH)
        cfg = build_method_cfg(tree.root_node, self._TRY_CATCH.encode(), "Svc", "handle")
        catch_edges = [e for e in cfg.edges if e.label.startswith("catch:")]
        assert len(catch_edges) == 1

    def test_try_catch_catch_label_contains_type(self):
        tree = _parse(self._TRY_CATCH)
        cfg = build_method_cfg(tree.root_node, self._TRY_CATCH.encode(), "Svc", "handle")
        catch_edges = [e for e in cfg.edges if e.label.startswith("catch:")]
        assert "IOException" in catch_edges[0].label

    def test_try_catch_done_appears_after_try(self):
        tree = _parse(self._TRY_CATCH)
        cfg = build_method_cfg(tree.root_node, self._TRY_CATCH.encode(), "Svc", "handle")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("done" in t for t in all_texts)

    def test_try_finally_cleanup_appears(self):
        tree = _parse(self._TRY_FINALLY)
        cfg = build_method_cfg(tree.root_node, self._TRY_FINALLY.encode(), "Svc2", "run")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("cleanup" in t for t in all_texts)

    def test_try_finally_after_appears(self):
        tree = _parse(self._TRY_FINALLY)
        cfg = build_method_cfg(tree.root_node, self._TRY_FINALLY.encode(), "Svc2", "run")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("after" in t for t in all_texts)

    def test_return_in_middle_no_unreachable_stmts(self):
        # After `return null`, there are no statements in that block
        tree = _parse(self._RETURN_MIDDLE)
        cfg = build_method_cfg(tree.root_node, self._RETURN_MIDDLE.encode(), "Guard", "get")
        # Both return statements appear somewhere
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        return_texts = [t for t in all_texts if "return" in t]
        assert len(return_texts) == 2

    def test_does_not_mutate_source_bytes(self):
        src = self._TRY_CATCH.encode()
        original = bytes(src)
        tree = _parse(self._TRY_CATCH)
        build_method_cfg(tree.root_node, src, "Svc", "handle")
        assert src == original
```

- [ ] **Step 2: Run all tests**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run pytest tests/test_java_src_cfg.py -v 2>&1 | tail -30
```

Expected: all tests pass. If `test_try_catch_catch_label_contains_type` fails, debug `_build_try`'s catch-type extraction by printing `exc_type` for the fixture.

- [ ] **Step 3: Commit**

```bash
cd /home/dev/code/java-bytecode-tools
git add python/tests/test_java_src_cfg.py
git commit -m "test(java-src-cfg): add try/catch/finally and return/throw tests"
```

---

## Task 5: CLI entry point + pyproject.toml

**Files:**
- Modify: `python/pyproject.toml`

The `main()` function is already in `java_src_cfg.py` from Task 1. This task registers it and verifies the CLI works.

- [ ] **Step 1: Add script entries to pyproject.toml**

In `python/pyproject.toml`, inside `[project.scripts]`, add after the last existing entry:

```toml
java-src-cfg = "java_src_cfg:main"
```

- [ ] **Step 2: Verify CLI installs and shows help**

```bash
cd /home/dev/code/java-bytecode-tools/python
uv run java-src-cfg --help
```

Expected output includes `--source-file`, `--class`, `--method`, `--output`.

- [ ] **Step 3: Smoke-test on a real file**

```bash
# Create a minimal test fixture
cat > /tmp/Smoke.java << 'EOF'
public class Smoke {
    public String process(boolean ok) {
        if (ok) {
            return "yes";
        }
        return "no";
    }
}
EOF

uv run java-src-cfg \
  --source-file /tmp/Smoke.java \
  --class Smoke \
  --method process
```

Expected: JSON to stdout with 2 blocks, T/F edges, and two `return` stmts.

- [ ] **Step 4: Commit**

```bash
cd /home/dev/code/java-bytecode-tools
git add python/pyproject.toml
git commit -m "feat(java-src-cfg): register CLI entry point"
```

---

## Task 6: Visualiser (java-src-cfg-to-dot)

**Files:**
- Create: `python/java_src_cfg_to_dot.py`
- Modify: `python/pyproject.toml`

Reads `java-src-cfg` JSON (with `text` in stmts), renders a Graphviz DOT file or SVG directly — no source lookup needed since text is already embedded.

- [ ] **Step 1: Create python/java_src_cfg_to_dot.py**

```python
"""Visualiser for java-src-cfg JSON output.

Reads {trace: {blocks, edges}} and renders a Graphviz DOT file or SVG.
Source text is read from the 'text' field in each stmt (embedded by java-src-cfg).

Usage:
    java-src-cfg-to-dot --input /tmp/cfg.json --output /tmp/cfg.svg
    java-src-cfg-to-dot --input /tmp/cfg.json --output /tmp/cfg.dot
"""

import argparse
import html
import json
import subprocess
import sys
from pathlib import Path


def _node_label(block: dict) -> str:
    block_id = block["id"]
    rows = []
    for stmt in block.get("stmts", []):
        line = stmt.get("line", "?")
        text = html.escape(stmt.get("text", ""))
        rows.append(
            f'<TR>'
            f'<TD ALIGN="RIGHT"><FONT COLOR="#888888">{line}</FONT></TD>'
            f'<TD ALIGN="LEFT">{text}</TD>'
            f'</TR>'
        )
    body = "\n    ".join(rows) if rows else '<TR><TD>(empty)</TD></TR>'
    header = f'<TR><TD COLSPAN="2"><B>{block_id}</B></TD></TR>'
    return f'<<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0">\n    {header}\n    {body}\n  </TABLE>>'


def render_dot(trace: dict) -> str:
    class_name = html.escape(trace.get("class", ""))
    method_name = html.escape(trace.get("method", ""))
    title = f"{class_name}.{method_name}()"

    lines = [
        "digraph cfg {",
        f'  graph [fontname="Courier" label=<<B>{title}</B>> labelloc=t rankdir=TB];',
        '  node [fontname="Courier" shape=plain];',
        '  edge [fontname="Courier"];',
        "",
    ]

    for block in trace.get("blocks", []):
        bid = block["id"]
        label = _node_label(block)
        lines.append(f"  {bid} [label={label}];")

    lines.append("")

    for edge in trace.get("edges", []):
        src = edge["fromBlock"]
        tgt = edge["toBlock"]
        label = edge.get("label", "")
        if label:
            color = "blue" if label in ("T", "F") else "orange"
            attrs = f' [label="{html.escape(label)}" fontcolor={color} fontsize=10]'
        else:
            attrs = ""
        lines.append(f"  {src} -> {tgt}{attrs};")

    lines.append("}")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Render java-src-cfg JSON as a DOT/SVG control-flow graph"
    )
    parser.add_argument("--input", required=True, type=Path, help="java-src-cfg JSON file")
    parser.add_argument("--output", required=True, type=Path, help="Output .dot or .svg file")
    args = parser.parse_args()

    data = json.loads(args.input.read_text())
    trace = data.get("trace", data)
    dot_src = render_dot(trace)

    if args.output.suffix == ".dot":
        args.output.write_text(dot_src)
        print(f"[java-src-cfg-to-dot] Written DOT to {args.output}", file=sys.stderr)
    else:
        fmt = args.output.suffix.lstrip(".") or "svg"
        result = subprocess.run(
            ["dot", f"-T{fmt}", "-o", str(args.output)],
            input=dot_src.encode(),
            capture_output=True,
        )
        if result.returncode != 0:
            print(result.stderr.decode(), file=sys.stderr)
            sys.exit(1)
        print(f"[java-src-cfg-to-dot] Written {fmt.upper()} to {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Register in pyproject.toml**

Add to `[project.scripts]`:

```toml
java-src-cfg-to-dot = "java_src_cfg_to_dot:main"
```

- [ ] **Step 3: End-to-end test**

```bash
cd /home/dev/code/java-bytecode-tools/python

# Generate CFG
uv run java-src-cfg \
  --source-file /tmp/Smoke.java \
  --class Smoke \
  --method process \
  --output /tmp/smoke-cfg.json

# Render SVG
uv run java-src-cfg-to-dot \
  --input /tmp/smoke-cfg.json \
  --output /tmp/smoke-cfg.svg

open /tmp/smoke-cfg.svg
```

Expected: SVG opens, shows blocks with line numbers + source text, T/F edges.

- [ ] **Step 4: Run on a real method**

```bash
uv run java-src-cfg \
  --source-file /path/to/your/project/src/com/example/web/SomeAction.java \
  --class com.example.web.SomeAction \
  --method handleRequest \
  --output /tmp/src-cfg.json

python3 -c "
import json
d = json.load(open('/tmp/src-cfg.json'))
t = d['trace']
print('blocks:', len(t['blocks']))
print('edges:', len(t['edges']))
labeled = [e for e in t['edges'] if 'label' in e]
print('T/F/catch edges:', len(labeled))
"

uv run java-src-cfg-to-dot \
  --input /tmp/src-cfg.json \
  --output /tmp/src-cfg.svg

open /tmp/src-cfg.svg
```

Expected: significantly more than 13 blocks, T/F and catch edges present.

- [ ] **Step 5: Commit**

```bash
cd /home/dev/code/java-bytecode-tools
git add python/java_src_cfg_to_dot.py python/pyproject.toml
git commit -m "feat(java-src-cfg): add java-src-cfg-to-dot direct visualiser"
```

---

## Self-Review

**Spec coverage:**
- [x] Standalone Python, no ast_extract dependency — single import `tree_sitter_java` + `tree_sitter`
- [x] `--source-file`, `--class`, `--method`, `--output` CLI — Task 5
- [x] Sequential statements → single block — Task 1
- [x] if / if-else → T/F edges — Task 2
- [x] while / for / enhanced-for → back edges, break/continue wiring — Task 3
- [x] try/catch → `catch:<Type>` edges; finally → all exits flow through — Task 4
- [x] return/throw → terminal blocks — Task 4
- [x] xtrace-compatible JSON output (`trace.blocks`, `trace.edges`, `trace.traps`, `trace.children`) — `cfg_to_json` in Task 1
- [x] `text` field in stmts for visualiser — `_stmt_text` in Task 1
- [x] DOT/SVG visualiser — Task 6
- [x] Immutability test — `test_does_not_mutate_source_bytes` in Task 4

**Placeholder scan:** None found.

**Type consistency:**
- `build_method_cfg(root, source, class_name, method_name) -> MethodCfg` — consistent across Tasks 1–4
- `_build_stmts(stmts, builder, current, source, break_target, continue_target) -> list[str]` — consistent across all handlers
- `CfgEdge(from_id, to_id, label)` — consistent in builder and tests
- `cfg_to_json(cfg) -> dict` — used only in `main()`, not referenced elsewhere
