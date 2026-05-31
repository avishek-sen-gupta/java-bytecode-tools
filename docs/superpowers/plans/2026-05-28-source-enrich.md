# xtrace-source-enrich Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Java source text to semantic graph nodes so DOT diagrams show the full statement (possibly multi-line, collapsed to one line) alongside the line number.

**Architecture:** Four-step pipeline change — (1) add `className`/`source` fields to `SemanticNode`, (2) thread `className` from `MethodCFG` through the semantic pass so every node knows its class, (3) new `xtrace-source-enrich` script that lazily parses referenced `.java` files with Tree-sitter and adds `source` to each node, (4) `_render_node` appends `source` to the label when present.

**Tech Stack:** Python 3.13, Tree-sitter (`tree_sitter_java`), existing `JAVA_LANGUAGE` from `ast_extract.py`, pytest.

---

## File structure

```
python/
  xtrace_types.py                    ← SemanticNode: split required/optional, add className + source
  xtrace_semantic.py                 ← thread className through _process_block_stmts + _build_nodes
  xtrace_source_enrich.py            ← new: find_java_file, find_statement_at_line, enrich_graph, main
  xtrace_semantic_to_dot.py          ← _render_node: append source to label when present
  pyproject.toml                     ← add xtrace-source-enrich entry point
  tests/
    test_xtrace_semantic_to_dot.py   ← update _semantic_node helper; add source-rendering test
    test_xtrace_semantic2_to_dot.py  ← update _node helper to include className
    test_xtrace_source_enrich.py     ← new: all enrich tests
```

---

### Task 1: SemanticNode type update

**Files:**
- Modify: `python/xtrace_types.py:181-191`
- Modify: `python/tests/test_xtrace_semantic_to_dot.py:28-34`
- Modify: `python/tests/test_xtrace_semantic2_to_dot.py:17-18`

- [ ] **Step 1: Write a failing test that asserts `className` is on a node built by `build_semantic_graph_pass`**

Add to `python/tests/test_xtrace_semantic.py` in an appropriate existing test class (e.g. after `test_blocks_method`):

```python
def test_nodes_carry_class_name(self):
    tree = {
        "class": "com.example.Foo",
        "method": "bar",
        "blocks": [{"id": "b0", "stmts": [{"line": 10}]}],
        "edges": [],
        "traps": [],
    }
    enriched = merge_stmts_pass(tree)
    enriched = assign_clusters_pass(enriched)
    result, _ = build_semantic_graph_pass(enriched)
    assert result["nodes"][0]["className"] == "com.example.Foo"
```

- [ ] **Step 2: Run to verify failure**

```bash
cd /path/to/java-bytecode-tools/python && uv run pytest tests/test_xtrace_semantic.py::TestBuildSemanticGraphPass::test_nodes_carry_class_name -v
```

Expected: `KeyError: 'className'` or `AssertionError`.

- [ ] **Step 3: Update `SemanticNode` in `xtrace_types.py`**

Replace lines 181–191:

```python
class _SemanticNodeRequired(TypedDict):
    id: str
    lines: list[int]
    kind: NodeKind
    label: list[str]
    className: str


class SemanticNode(_SemanticNodeRequired, total=False):
    """Node in the semantic graph.

    Required: id, lines, kind, label, className.
    Optional: source (added by xtrace-source-enrich).
    """

    source: str
```

- [ ] **Step 4: Fix `_semantic_node` helper in `test_xtrace_semantic_to_dot.py:28-34`**

```python
def _semantic_node(
    nid: str = "n0",
    lines: list[int] = [],
    kind: NodeKind = NodeKind.PLAIN,
    label: list[str] = ["L10"],
) -> SemanticNode:
    return {
        "id": nid,
        "lines": list(lines),
        "kind": kind,
        "label": list(label),
        "className": "com.example.Foo",
    }
```

- [ ] **Step 5: Fix `_node` helper in `test_xtrace_semantic2_to_dot.py:17-18`**

```python
def _node(nid: str, kind: NodeKind = NodeKind.PLAIN, label=None):
    return {"id": nid, "lines": [1], "kind": kind, "label": label or [nid], "className": "com.example.Foo"}
```

- [ ] **Step 6: Run all existing tests to confirm nothing broke**

```bash
cd python && uv run pytest tests/test_xtrace_semantic_to_dot.py tests/test_xtrace_semantic2_to_dot.py -v
```

Expected: all pass (type change is runtime-transparent for existing tests).

- [ ] **Step 7: Commit**

```bash
git add python/xtrace_types.py python/tests/test_xtrace_semantic_to_dot.py python/tests/test_xtrace_semantic2_to_dot.py python/tests/test_xtrace_semantic.py
git commit -m "feat(source-enrich): add className and source fields to SemanticNode"
```

---

### Task 2: Thread `className` through the semantic pass

**Files:**
- Modify: `python/xtrace_semantic.py:223-302`

The test from Task 1 (`test_nodes_carry_class_name`) should pass after this task.

- [ ] **Step 1: Update `_process_block_stmts` (lines 223–242)**

Replace the function:

```python
def _process_block_stmts(
    merged: list[MergedStmt],
    start_id: int,
    class_name: str,
    is_branch_block: bool = False,
) -> list[SemanticNode]:
    """Build semantic nodes for one block's merged statements."""
    last_idx = len(merged) - 1
    return [
        {
            "id": f"n{start_id + idx}",
            "lines": [entry["line"]],
            "kind": (
                NodeKind.BRANCH
                if (idx == last_idx and is_branch_block)
                else NodeKind.PLAIN
            ),
            "label": [f"L{entry['line']}"],
            "className": class_name,
        }
        for idx, entry in enumerate(merged)
    ]
```

- [ ] **Step 2: Update `_build_nodes` (lines 245–302)**

Replace the function signature and its `fold_block` closure to accept and thread `class_name`:

```python
def _build_nodes(
    blocks: list[RawBlock],
    next_id: int,
    class_name: str,
    branch_block_ids: frozenset[str] = frozenset(),
) -> _NodeBuildResult:
    """Build semantic nodes from blocks. Pure function using reduce fold.

    branch_block_ids: precomputed set of block IDs that have T/F outgoing edges,
    used as ground truth for branch classification when mergedStmts.branches is absent.
    """

    def fold_block(acc, block):
        nodes, first, last, bid_nids, counter = acc
        bid = block["id"]

        merged = block.get("mergedStmts", [])

        is_branch = bid in branch_block_ids

        # Empty block: placeholder node
        if not merged:
            nid = f"n{counter}"
            placeholder: SemanticNode = {
                "id": nid,
                "lines": [],
                "kind": NodeKind.BRANCH if is_branch else NodeKind.PLAIN,
                "label": [bid],
                "className": class_name,
            }
            return (
                [*nodes, placeholder],
                {**first, bid: nid},
                {**last, bid: nid},
                {**bid_nids, bid: [nid]},
                counter + 1,
            )

        # Normal block: build nodes from merged statements
        block_nodes = _process_block_stmts(merged, counter, class_name, is_branch)
        nids = [n["id"] for n in block_nodes]
        return (
            [*nodes, *block_nodes],
            {**first, bid: nids[0]},
            {**last, bid: nids[-1]},
            {**bid_nids, bid: nids},
            counter + len(block_nodes),
        )

    all_nodes, block_first, block_last, bid_to_nids, node_counter = reduce(
        fold_block, blocks, ([], {}, {}, {}, next_id)
    )

    return {
        "nodes": all_nodes,
        "block_first": block_first,
        "block_last": block_last,
        "bid_to_nids": bid_to_nids,
        "node_counter": node_counter,
    }
```

- [ ] **Step 3: Update `_build_from_blocks` call site (around line 539)**

Find this line inside `_build_from_blocks`:
```python
node_build = _build_nodes(resolved["blocks"], next_id, branch_block_ids)
```

Replace with:
```python
class_name = tree.get("class", "")
node_build = _build_nodes(resolved["blocks"], next_id, class_name, branch_block_ids)
```

- [ ] **Step 4: Run the new test plus the full semantic test suite**

```bash
cd python && uv run pytest tests/test_xtrace_semantic.py -v
```

Expected: all pass including `test_nodes_carry_class_name`.

- [ ] **Step 5: Commit**

```bash
git add python/xtrace_semantic.py
git commit -m "feat(source-enrich): thread className through semantic graph node construction"
```

---

### Task 3: `find_java_file` and `find_statement_at_line`

**Files:**
- Create: `python/xtrace_source_enrich.py`
- Create: `python/tests/test_xtrace_source_enrich.py`

- [ ] **Step 1: Write failing tests**

Create `python/tests/test_xtrace_source_enrich.py`:

```python
"""Tests for xtrace_source_enrich: Java source text enrichment for semantic graph nodes."""

from pathlib import Path

import pytest

from xtrace_source_enrich import find_java_file, find_statement_at_line, PARSER

# A small Java fixture used by find_statement_at_line tests
FIXTURE_SRC = """\
package com.example;
public class Fixture {
    public void method() {
        int x = 1;
        if (x > 0
                && x < 10) {
            System.out.println(x);
        }
        return;
    }
}
""".encode()


class TestFindJavaFile:
    def test_returns_path_when_found(self, tmp_path):
        pkg = tmp_path / "com" / "example"
        pkg.mkdir(parents=True)
        (pkg / "Foo.java").write_bytes(b"class Foo {}")
        result = find_java_file("com.example.Foo", (tmp_path,))
        assert result == tmp_path / "com" / "example" / "Foo.java"

    def test_returns_empty_path_when_missing(self, tmp_path):
        result = find_java_file("com.example.Missing", (tmp_path,))
        assert result == Path("")

    def test_searches_multiple_source_dirs(self, tmp_path):
        dir_a = tmp_path / "a"
        dir_b = tmp_path / "b"
        dir_a.mkdir()
        dir_b.mkdir()
        pkg = dir_b / "com" / "example"
        pkg.mkdir(parents=True)
        (pkg / "Bar.java").write_bytes(b"class Bar {}")
        result = find_java_file("com.example.Bar", (dir_a, dir_b))
        assert result == dir_b / "com" / "example" / "Bar.java"


class TestFindStatementAtLine:
    def _parse(self):
        return PARSER.parse(FIXTURE_SRC)

    def test_single_line_statement(self):
        # line 4: "        int x = 1;"
        tree = self._parse()
        result = find_statement_at_line(tree.root_node, FIXTURE_SRC, 4)
        assert result == "int x = 1;"

    def test_multiline_statement_collapsed(self):
        # line 5: "        if (x > 0" spans to line 8 including body
        tree = self._parse()
        result = find_statement_at_line(tree.root_node, FIXTURE_SRC, 5)
        assert result.startswith("if")
        assert "\n" not in result
        assert "x > 0" in result
        assert "x < 10" in result

    def test_return_statement(self):
        # line 9: "        return;"
        tree = self._parse()
        result = find_statement_at_line(tree.root_node, FIXTURE_SRC, 9)
        assert result == "return;"

    def test_unknown_line_returns_empty(self):
        tree = self._parse()
        result = find_statement_at_line(tree.root_node, FIXTURE_SRC, 999)
        assert result == ""

    def test_whitespace_normalized(self):
        src = b"class F { void m() { int x =\n    1; } }"
        tree = PARSER.parse(src)
        result = find_statement_at_line(tree.root_node, src, 1)
        assert "  " not in result  # no double spaces
```

- [ ] **Step 2: Run to verify failure**

```bash
cd python && uv run pytest tests/test_xtrace_source_enrich.py -v 2>&1 | head -20
```

Expected: `ModuleNotFoundError: No module named 'xtrace_source_enrich'`.

- [ ] **Step 3: Implement `find_java_file` and `find_statement_at_line` in new file**

Create `python/xtrace_source_enrich.py`:

```python
"""xtrace-source-enrich: enriches semantic graph nodes with Java source text.

Reads a FlatSemanticGraph JSON, lazily parses each referenced .java file using
Tree-sitter, and adds a 'source' field to every node containing the collapsed
single-line text of the Java statement that starts at that node's source line.
"""

import argparse
import json
import logging
import sys
from pathlib import Path

import tree_sitter_java as tsjava
from tree_sitter import Language, Parser

from xtrace_types import FlatSemanticGraph, SemanticNode

_log = logging.getLogger(__name__)

JAVA_LANGUAGE = Language(tsjava.language())
PARSER = Parser(JAVA_LANGUAGE)

# Tree-sitter node types that represent Java statements (not expressions or declarations)
_STATEMENT_TYPES: frozenset[str] = frozenset(
    {
        "expression_statement",
        "local_variable_declaration",
        "return_statement",
        "if_statement",
        "for_statement",
        "enhanced_for_statement",
        "while_statement",
        "do_statement",
        "switch_statement",
        "switch_expression",
        "try_statement",
        "try_with_resources_statement",
        "throw_statement",
        "break_statement",
        "continue_statement",
        "yield_statement",
        "assert_statement",
        "synchronized_statement",
        "labeled_statement",
    }
)


def find_java_file(class_name: str, source_dirs: tuple[Path, ...]) -> Path:
    """Return path to the .java file for class_name, or Path('') if not found.

    Searches each source_dir in order for com/example/Foo.java.
    """
    rel = Path(class_name.replace(".", "/") + ".java")
    return next((d / rel for d in source_dirs if (d / rel).exists()), Path(""))


def find_statement_at_line(root_node, source_bytes: bytes, line: int) -> str:
    """Return collapsed single-line source text of the statement starting at `line`.

    `line` is 1-indexed. Uses pre-order traversal to find the outermost
    statement-type node whose start row matches. Returns "" if not found.
    """
    node = _first_statement_at(root_node, line - 1)
    if node is None:
        return ""
    text = source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")
    return " ".join(text.split())


def _first_statement_at(node, target_row: int):
    """Pre-order walk; return first statement-type node starting at target_row."""
    if node.start_point[0] == target_row and node.type in _STATEMENT_TYPES:
        return node
    for child in node.children:
        if child.start_point[0] > target_row:
            break
        if child.end_point[0] < target_row:
            continue
        found = _first_statement_at(child, target_row)
        if found is not None:
            return found
    return None
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd python && uv run pytest tests/test_xtrace_source_enrich.py::TestFindJavaFile tests/test_xtrace_source_enrich.py::TestFindStatementAtLine -v
```

Expected: all 8 tests pass.

- [ ] **Step 5: Commit**

```bash
git add python/xtrace_source_enrich.py python/tests/test_xtrace_source_enrich.py
git commit -m "feat(source-enrich): add find_java_file and find_statement_at_line"
```

---

### Task 4: `enrich_graph`, `main`, and entry point

**Files:**
- Modify: `python/xtrace_source_enrich.py` (append to existing file)
- Modify: `python/pyproject.toml`

- [ ] **Step 1: Write failing tests for `enrich_graph`**

Append to `python/tests/test_xtrace_source_enrich.py`:

```python
from xtrace_source_enrich import enrich_graph


def _make_graph(nodes) -> FlatSemanticGraph:
    return {
        "nodes": nodes,
        "edges": [],
        "clusters": [],
        "exceptionEdges": [],
        "entryNodeId": nodes[0]["id"] if nodes else "",
    }


def _make_node(nid="n0", line=10, class_name="com.example.Foo") -> SemanticNode:
    return {
        "id": nid,
        "lines": [line],
        "kind": "PLAIN",
        "label": [f"L{line}"],
        "className": class_name,
    }


class TestEnrichGraph:
    def _write_java(self, tmp_path, pkg_class, content):
        parts = pkg_class.replace(".", "/")
        path = tmp_path / (parts + ".java")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def test_adds_source_to_node(self, tmp_path):
        self._write_java(
            tmp_path,
            "com/example/Foo",
            "package com.example;\npublic class Foo {\n    void bar() {\n        int x = 1;\n    }\n}",
        )
        graph = _make_graph([_make_node(line=4)])
        result = enrich_graph(graph, (tmp_path,))
        assert result["nodes"][0]["source"] == "int x = 1;"

    def test_skips_node_with_no_lines(self, tmp_path):
        node = {**_make_node(), "lines": []}
        graph = _make_graph([node])
        result = enrich_graph(graph, (tmp_path,))
        assert "source" not in result["nodes"][0]

    def test_skips_node_when_file_not_found(self, tmp_path):
        graph = _make_graph([_make_node(class_name="com.example.Missing")])
        result = enrich_graph(graph, (tmp_path,))
        assert "source" not in result["nodes"][0]

    def test_skips_node_when_no_statement_at_line(self, tmp_path):
        self._write_java(tmp_path, "com/example/Foo", "package com.example;\npublic class Foo {}")
        graph = _make_graph([_make_node(line=999)])
        result = enrich_graph(graph, (tmp_path,))
        assert "source" not in result["nodes"][0]

    def test_parses_each_file_once(self, tmp_path):
        self._write_java(
            tmp_path,
            "com/example/Foo",
            "package com.example;\npublic class Foo {\n    void bar() {\n        int x = 1;\n    }\n}",
        )
        nodes = [_make_node("n0", 4), _make_node("n1", 4)]
        graph = _make_graph(nodes)
        # Should not raise and both nodes get source
        result = enrich_graph(graph, (tmp_path,))
        assert result["nodes"][0].get("source") == "int x = 1;"
        assert result["nodes"][1].get("source") == "int x = 1;"

    def test_does_not_mutate_input(self, tmp_path):
        self._write_java(
            tmp_path,
            "com/example/Foo",
            "package com.example;\npublic class Foo {\n    void bar() {\n        int x = 1;\n    }\n}",
        )
        node = _make_node(line=4)
        graph = _make_graph([node])
        original_node_keys = set(node.keys())
        enrich_graph(graph, (tmp_path,))
        assert set(node.keys()) == original_node_keys
```

- [ ] **Step 2: Run to verify failure**

```bash
cd python && uv run pytest tests/test_xtrace_source_enrich.py::TestEnrichGraph -v 2>&1 | head -10
```

Expected: `ImportError: cannot import name 'enrich_graph'`.

- [ ] **Step 3: Implement `enrich_graph` and `main` — append to `xtrace_source_enrich.py`**

```python
def enrich_graph(
    graph: FlatSemanticGraph,
    source_dirs: tuple[Path, ...],
) -> FlatSemanticGraph:
    """Add 'source' field to each node. Parses each .java file at most once."""
    file_cache: dict[str, tuple | None] = {}

    def _enriched(node: SemanticNode) -> SemanticNode:
        class_name = node.get("className", "")
        lines = node.get("lines", [])
        if not class_name or not lines:
            return node
        if class_name not in file_cache:
            path = find_java_file(class_name, source_dirs)
            if not path.name:
                file_cache[class_name] = None
            else:
                src = path.read_bytes()
                tree = PARSER.parse(src)
                file_cache[class_name] = (tree.root_node, src)
        cached = file_cache[class_name]
        if cached is None:
            return node
        root_node, src_bytes = cached
        source = find_statement_at_line(root_node, src_bytes, lines[0])
        if not source:
            return node
        return {**node, "source": source}

    return {**graph, "nodes": [_enriched(n) for n in graph.get("nodes", [])]}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Enrich semantic graph nodes with Java source text."
    )
    parser.add_argument("--input", type=Path, help="Input semantic graph JSON (default: stdin)")
    parser.add_argument("--output", type=Path, help="Output JSON (default: stdout)")
    parser.add_argument(
        "--source-dir",
        action="append",
        dest="source_dirs",
        required=True,
        metavar="DIR",
        help="Root of Java source tree (repeatable for multi-module projects)",
    )
    args = parser.parse_args()

    raw = args.input.read_text() if args.input else sys.stdin.read()
    data = json.loads(raw)
    source_dirs = tuple(Path(d) for d in args.source_dirs)

    # Accept either bare FlatSemanticGraph or wrapped {"trace": ...} envelope
    if "nodes" in data:
        enriched_graph = enrich_graph(data, source_dirs)
        result = enriched_graph
    else:
        graph: FlatSemanticGraph = data.get("trace", data)
        enriched_graph = enrich_graph(graph, source_dirs)
        result = {**data, "trace": enriched_graph}

    out = json.dumps(result, indent=2)
    if args.output:
        args.output.write_text(out)
    else:
        print(out)
```

- [ ] **Step 4: Run all `TestEnrichGraph` tests**

```bash
cd python && uv run pytest tests/test_xtrace_source_enrich.py -v
```

Expected: all tests pass.

- [ ] **Step 5: Add entry point to `pyproject.toml`**

In the `[project.scripts]` block (after `xtrace-semantic-to-dot`), add:

```toml
xtrace-source-enrich = "xtrace_source_enrich:main"
```

- [ ] **Step 6: Verify entry point installs**

```bash
cd python && uv sync && uv run xtrace-source-enrich --help
```

Expected: prints usage with `--source-dir` and `--input`/`--output` options.

- [ ] **Step 7: Commit**

```bash
git add python/xtrace_source_enrich.py python/tests/test_xtrace_source_enrich.py python/pyproject.toml
git commit -m "feat(source-enrich): add enrich_graph, main, and CLI entry point"
```

---

### Task 5: Render `source` in `_render_node`

**Files:**
- Modify: `python/xtrace_semantic_to_dot.py:61-69`
- Modify: `python/tests/test_xtrace_semantic_to_dot.py` (add test)

`xtrace_semantic2_to_dot.py` imports `_render_node` from `xtrace_semantic_to_dot`, so this change applies to both renderers automatically.

- [ ] **Step 1: Write a failing test**

Append to `TestRenderNode` in `python/tests/test_xtrace_semantic_to_dot.py`:

```python
def test_source_appended_to_label_when_present(self):
    node = _semantic_node(nid="n0", label=["L42"])
    node["source"] = "int x = result.compute();"
    result = _render_node("n0", node)
    assert "L42" in result
    assert "int x = result.compute();" in result

def test_no_source_field_renders_normally(self):
    node = _semantic_node(nid="n0", label=["L42"])
    result = _render_node("n0", node)
    assert "L42" in result
    assert "source" not in result
```

- [ ] **Step 2: Run to verify failure**

```bash
cd python && uv run pytest tests/test_xtrace_semantic_to_dot.py::TestRenderNode::test_source_appended_to_label_when_present -v
```

Expected: `AssertionError` — source text not in DOT output.

- [ ] **Step 3: Update `_render_node` in `xtrace_semantic_to_dot.py:61-69`**

```python
def _render_node(nid: str, node: SemanticNode) -> str:
    """Render a single semantic node as a DOT node statement."""
    parts = list(node["label"])
    if node.get("source"):
        parts.append(node["source"])
    label = r"\n".join(escape(p) for p in parts)
    kind = NodeKind(node["kind"])
    style = NODE_STYLE.get(kind, NODE_STYLE[NodeKind.PLAIN])
    attrs = f'label="{label}"'
    for k, v in style.items():
        attrs += f', {k}="{v}"'
    return f"    {nid} [" + attrs + "];"
```

- [ ] **Step 4: Run all DOT renderer tests**

```bash
cd python && uv run pytest tests/test_xtrace_semantic_to_dot.py tests/test_xtrace_semantic2_to_dot.py -v
```

Expected: all pass.

- [ ] **Step 5: Run full test suite**

```bash
cd python && uv run pytest -v 2>&1 | tail -10
```

Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
git add python/xtrace_semantic_to_dot.py python/tests/test_xtrace_semantic_to_dot.py
git commit -m "feat(source-enrich): render source text in DOT node labels"
```

---

## Verification

```bash
# Full test suite
cd python && uv run pytest

# End-to-end smoke test (requires a sliced graph and source dir)
xtrace-source-enrich \
  --input /tmp/sliced.json \
  --source-dir ./src/main/java \
  | xtrace-semantic2-to-dot \
  | dot -Tsvg -o /tmp/enriched.svg
```
