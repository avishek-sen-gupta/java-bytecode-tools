# ftrace-to-dot Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Python CLI (`ftrace-to-dot`) that reads raw `/ftrace` API JSON and emits Graphviz DOT (or SVG/PNG), rendering methods as subgraph clusters, blocks as nodes, control-flow edges within clusters, and cross-cluster call edges.

**Architecture:** Single new file `python/ftrace_to_dot.py` with pure functions following the project's FP style. Reuses `short_class` from `ftrace_types`. Registered as `ftrace-to-dot` in `python/pyproject.toml`. Tests in `python/tests/test_ftrace_to_dot.py`.

**Tech Stack:** Python 3.13+, graphviz `dot` CLI (subprocess), `ftrace_types.short_class`.

---

## File Map

| File | Action | Responsibility |
|---|---|---|
| `python/ftrace_to_dot.py` | Create | All rendering logic + CLI `main()` |
| `python/tests/test_ftrace_to_dot.py` | Create | All unit tests |
| `python/pyproject.toml` | Modify (line 12) | Register `ftrace-to-dot` CLI entry point |

---

## Background: Input Shape

The tool reads the `/ftrace` API envelope and extracts `data["trace"]`. A trace node looks like:

```json
{
  "class": "com.example.OrderService",
  "method": "processOrder",
  "methodSignature": "<com.example.OrderService: void processOrder(int)>",
  "lineStart": 18,
  "lineEnd": 30,
  "blocks": [
    {"id": "B0", "stmts": [{"line": 18, "text": "x = arg0"}], "branchCondition": "x > 0"},
    {"id": "B1", "stmts": [{"line": 20, "text": "return x"}]}
  ],
  "edges": [
    {"fromBlock": "B0", "toBlock": "B1", "label": "T"},
    {"fromBlock": "B0", "toBlock": "B2", "label": "F"}
  ],
  "traps": [],
  "children": [
    {
      "class": "com.example.PaymentService",
      "method": "charge",
      "methodSignature": "<com.example.PaymentService: void charge()>",
      "callSiteLine": 22,
      "ref": true
    }
  ]
}
```

Children with `"ref": true` are unexpanded callees — rendered as plain leaf nodes, not clusters.

---

## Task 1: Helper Functions

**Files:**
- Create: `python/ftrace_to_dot.py`
- Create: `python/tests/test_ftrace_to_dot.py`

- [ ] **Step 1: Write failing tests for `short_label`, `block_label`, `find_block_for_line`**

```python
# python/tests/test_ftrace_to_dot.py


class TestShortLabel:
    def test_extracts_short_class_and_method(self):
        from ftrace_to_dot import short_label
        node = {"class": "com.example.OrderService", "method": "processOrder"}
        assert short_label(node) == "OrderService.processOrder"

    def test_handles_missing_fields(self):
        from ftrace_to_dot import short_label
        assert short_label({}) == "?.?"


class TestBlockLabel:
    def test_includes_stmt_lines(self):
        from ftrace_to_dot import block_label
        block = {"id": "B0", "stmts": [{"line": 18, "text": "x = arg0"}]}
        label = block_label(block)
        assert "18" in label
        assert "x = arg0" in label

    def test_includes_branch_condition(self):
        from ftrace_to_dot import block_label
        block = {
            "id": "B0",
            "stmts": [{"line": 18, "text": "if (x > 0)"}],
            "branchCondition": "x > 0",
        }
        label = block_label(block)
        assert "x > 0" in label

    def test_truncates_at_five_stmts(self):
        from ftrace_to_dot import block_label
        stmts = [{"line": i, "text": f"stmt{i}"} for i in range(8)]
        block = {"id": "B0", "stmts": stmts}
        label = block_label(block)
        assert "stmt7" not in label
        assert "stmt4" in label

    def test_falls_back_to_block_id_when_empty(self):
        from ftrace_to_dot import block_label
        block = {"id": "B0", "stmts": []}
        assert block_label(block) == "B0"


class TestFindBlockForLine:
    def test_returns_block_id_when_line_present(self):
        from ftrace_to_dot import find_block_for_line
        blocks = [
            {"id": "B0", "stmts": [{"line": 18, "text": "x = 1"}]},
            {"id": "B1", "stmts": [{"line": 22, "text": "y = 2"}]},
        ]
        assert find_block_for_line(blocks, 22) == "B1"

    def test_returns_empty_string_when_no_match(self):
        from ftrace_to_dot import find_block_for_line
        blocks = [{"id": "B0", "stmts": [{"line": 18, "text": "x = 1"}]}]
        assert find_block_for_line(blocks, 99) == ""

    def test_returns_empty_string_for_empty_blocks(self):
        from ftrace_to_dot import find_block_for_line
        assert find_block_for_line([], 18) == ""
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
cd python && uv run pytest tests/test_ftrace_to_dot.py -v 2>&1 | head -20
```

Expected: `ModuleNotFoundError: No module named 'ftrace_to_dot'`

- [ ] **Step 3: Create `python/ftrace_to_dot.py` with the helper functions**

```python
"""Render raw /ftrace API JSON as a Graphviz DOT graph.

Pipeline:
  curl .../ftrace ... > out.json
  ftrace-to-dot --input out.json --svg -o out.svg
  ftrace-to-dot --input out.json        # DOT to stdout
"""

import re
from ftrace_types import short_class


def short_label(node: dict) -> str:
    """Return 'ShortClass.method' label for a method node."""
    return short_class(node.get("class", "?")) + "." + node.get("method", "?")


def block_label(block: dict) -> str:
    """Formatted label for a block: up to 5 stmt lines + branch condition."""
    stmts = block.get("stmts", [])[:5]
    lines = [f'{s.get("line", "?")}: {_escape(s.get("text", ""))}' for s in stmts]
    if branch := block.get("branchCondition", ""):
        lines.append(f"[{_escape(branch)}]")
    return r"\n".join(lines) or block.get("id", "?")


def find_block_for_line(blocks: list[dict], line: int) -> str:
    """Return the ID of the first block whose stmts contain `line`, or ''."""
    return next(
        (
            block["id"]
            for block in blocks
            if any(s.get("line") == line for s in block.get("stmts", []))
        ),
        "",
    )


def _escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
```

- [ ] **Step 4: Run tests to confirm they pass**

```bash
cd python && uv run pytest tests/test_ftrace_to_dot.py -v
```

Expected: 8 tests pass.

- [ ] **Step 5: Commit**

```bash
git add python/ftrace_to_dot.py python/tests/test_ftrace_to_dot.py
git commit -m "feat(ftrace-to-dot): add helper functions short_label, block_label, find_block_for_line"
```

---

## Task 2: ID Helpers and Block/CF-Edge Rendering

**Files:**
- Modify: `python/ftrace_to_dot.py`
- Modify: `python/tests/test_ftrace_to_dot.py`

- [ ] **Step 1: Write failing tests**

Append to `python/tests/test_ftrace_to_dot.py`:

```python
class TestNodeId:
    def test_produces_stable_id(self):
        from ftrace_to_dot import _node_id
        assert _node_id(3, "B0") == "b_3_B0"

    def test_sanitizes_special_chars(self):
        from ftrace_to_dot import _node_id
        # Block IDs with special characters are sanitised
        assert _node_id(0, "B-0") == "b_0_B_0"


class TestRenderBlock:
    def test_plain_block_uses_box_shape(self):
        from ftrace_to_dot import _render_block
        block = {"id": "B0", "stmts": [{"line": 10, "text": "x = 1"}]}
        line = _render_block(block, 0)
        assert "shape=box" in line
        assert "b_0_B0" in line

    def test_branch_block_uses_diamond_shape(self):
        from ftrace_to_dot import _render_block
        block = {
            "id": "B0",
            "stmts": [{"line": 10, "text": "if x"}],
            "branchCondition": "x > 0",
        }
        line = _render_block(block, 0)
        assert "shape=diamond" in line

    def test_does_not_mutate_input(self):
        from ftrace_to_dot import _render_block
        block = {"id": "B0", "stmts": [{"line": 1, "text": "x"}]}
        original = dict(block)
        _render_block(block, 0)
        assert block == original


class TestRenderCfEdges:
    def test_true_branch_edge_is_green(self):
        from ftrace_to_dot import _render_cf_edges
        edges = [{"fromBlock": "B0", "toBlock": "B1", "label": "T"}]
        lines = _render_cf_edges(edges, 0)
        assert len(lines) == 1
        assert "#28a745" in lines[0]
        assert 'label="T"' in lines[0]

    def test_false_branch_edge_is_red(self):
        from ftrace_to_dot import _render_cf_edges
        edges = [{"fromBlock": "B0", "toBlock": "B1", "label": "F"}]
        lines = _render_cf_edges(edges, 0)
        assert "#dc3545" in lines[0]

    def test_unconditional_edge_has_no_label(self):
        from ftrace_to_dot import _render_cf_edges
        edges = [{"fromBlock": "B0", "toBlock": "B1"}]
        lines = _render_cf_edges(edges, 0)
        assert "label" not in lines[0]

    def test_returns_empty_list_for_no_edges(self):
        from ftrace_to_dot import _render_cf_edges
        assert _render_cf_edges([], 0) == []
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
cd python && uv run pytest tests/test_ftrace_to_dot.py::TestNodeId tests/test_ftrace_to_dot.py::TestRenderBlock tests/test_ftrace_to_dot.py::TestRenderCfEdges -v 2>&1 | head -20
```

Expected: `ImportError` (functions not yet defined).

- [ ] **Step 3: Add to `python/ftrace_to_dot.py`** (after `_escape`):

```python
_BRANCH_COLORS: dict[str, str] = {"T": "#28a745", "F": "#dc3545"}
_CALL_EDGE_STYLE = 'color="#e05050", style=bold, penwidth=1.5'


def _sanitize_id(s: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_]", "_", s)


def _node_id(counter: int, block_id: str) -> str:
    return f"b_{counter}_{_sanitize_id(block_id)}"


def _render_block(block: dict, counter: int) -> str:
    nid = _node_id(counter, block["id"])
    label = block_label(block)
    if block.get("branchCondition", ""):
        attrs = f'label="{label}", shape=diamond, fillcolor="#cce5ff", style="filled"'
    else:
        attrs = f'label="{label}", shape=box, fillcolor="white", style="filled,rounded"'
    return f"    {nid} [{attrs}];"


def _render_cf_edges(edges: list[dict], counter: int) -> list[str]:
    def _render_one(e: dict) -> str:
        src = _node_id(counter, e["fromBlock"])
        dst = _node_id(counter, e["toBlock"])
        label = e.get("label", "")
        if label in _BRANCH_COLORS:
            color = _BRANCH_COLORS[label]
            return (
                f'    {src} -> {dst} '
                f'[label="{label}", color="{color}", fontcolor="{color}"];'
            )
        return f"    {src} -> {dst};"

    return [_render_one(e) for e in edges]
```

- [ ] **Step 4: Run tests to confirm they pass**

```bash
cd python && uv run pytest tests/test_ftrace_to_dot.py -v
```

Expected: all 16 tests pass.

- [ ] **Step 5: Commit**

```bash
git add python/ftrace_to_dot.py python/tests/test_ftrace_to_dot.py
git commit -m "feat(ftrace-to-dot): add ID helpers and block/CF-edge rendering"
```

---

## Task 3: Ref Leaf and Single-Method `render_method`

**Files:**
- Modify: `python/ftrace_to_dot.py`
- Modify: `python/tests/test_ftrace_to_dot.py`

- [ ] **Step 1: Write failing tests**

Append to `python/tests/test_ftrace_to_dot.py`:

```python
class TestRenderRefLeaf:
    def test_label_includes_ref_suffix(self):
        from ftrace_to_dot import _render_ref_leaf
        node = {
            "class": "com.example.PaymentService",
            "method": "charge",
            "methodSignature": "<com.example.PaymentService: void charge()>",
            "ref": True,
        }
        lines, nid, next_counter = _render_ref_leaf(node, 5)
        full = "\n".join(lines)
        assert "(ref)" in full
        assert "PaymentService.charge" in full

    def test_uses_dashed_grey_style(self):
        from ftrace_to_dot import _render_ref_leaf
        node = {"class": "com.example.X", "method": "m", "ref": True}
        lines, _, _ = _render_ref_leaf(node, 0)
        full = "\n".join(lines)
        assert "dashed" in full
        assert "#e8e8e8" in full
        assert "#999999" in full

    def test_returns_incremented_counter(self):
        from ftrace_to_dot import _render_ref_leaf
        node = {"class": "X", "method": "m", "ref": True}
        _, _, next_counter = _render_ref_leaf(node, 7)
        assert next_counter == 8


class TestRenderMethodSingleNoChildren:
    def _method(self) -> dict:
        return {
            "class": "com.example.OrderService",
            "method": "processOrder",
            "lineStart": 18,
            "lineEnd": 30,
            "blocks": [
                {
                    "id": "B0",
                    "stmts": [{"line": 18, "text": "x = arg0"}],
                    "branchCondition": "x > 0",
                },
                {"id": "B1", "stmts": [{"line": 20, "text": "return x"}]},
            ],
            "edges": [
                {"fromBlock": "B0", "toBlock": "B1", "label": "T"},
                {"fromBlock": "B0", "toBlock": "B2", "label": "F"},
            ],
            "traps": [],
            "children": [],
        }

    def test_returns_cluster_subgraph(self):
        from ftrace_to_dot import render_method
        lines, cross, entry, next_c = render_method(self._method(), 0)
        full = "\n".join(lines)
        assert "subgraph cluster_0" in full
        assert "OrderService.processOrder" in full

    def test_entry_block_id_is_first_block(self):
        from ftrace_to_dot import render_method
        _, _, entry, _ = render_method(self._method(), 0)
        assert entry == "b_0_B0"

    def test_blocks_are_rendered(self):
        from ftrace_to_dot import render_method
        lines, _, _, _ = render_method(self._method(), 0)
        full = "\n".join(lines)
        assert "b_0_B0" in full
        assert "b_0_B1" in full

    def test_cf_edges_are_rendered(self):
        from ftrace_to_dot import render_method
        lines, _, _, _ = render_method(self._method(), 0)
        full = "\n".join(lines)
        assert "#28a745" in full  # T edge green
        assert "#dc3545" in full  # F edge red

    def test_no_cross_edges_for_no_children(self):
        from ftrace_to_dot import render_method
        _, cross, _, _ = render_method(self._method(), 0)
        assert cross == []

    def test_counter_advances(self):
        from ftrace_to_dot import render_method
        _, _, _, next_c = render_method(self._method(), 0)
        assert next_c == 1  # no children consumed extra counters

    def test_ref_node_dispatches_to_leaf(self):
        from ftrace_to_dot import render_method
        node = {
            "class": "com.example.PaymentService",
            "method": "charge",
            "ref": True,
        }
        lines, cross, entry, next_c = render_method(node, 3)
        full = "\n".join(lines)
        assert "(ref)" in full
        assert "subgraph" not in full
        assert next_c == 4

    def test_does_not_mutate_input(self):
        from ftrace_to_dot import render_method
        import copy
        node = self._method()
        original = copy.deepcopy(node)
        render_method(node, 0)
        assert node == original
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
cd python && uv run pytest tests/test_ftrace_to_dot.py::TestRenderRefLeaf tests/test_ftrace_to_dot.py::TestRenderMethodSingleNoChildren -v 2>&1 | head -20
```

Expected: `ImportError` for `_render_ref_leaf`, `render_method`.

- [ ] **Step 3: Add to `python/ftrace_to_dot.py`** (after `_render_cf_edges`):

```python
def _render_ref_leaf(node: dict, counter: int) -> tuple[list[str], str, int]:
    sig = node.get("methodSignature") or node.get("method", str(counter))
    nid = f"ref_{counter}_{_sanitize_id(sig)}"
    label = _escape(short_label(node)) + r"\n(ref)"
    line = (
        f'  {nid} [label="{label}", shape=box, fillcolor="#e8e8e8", '
        f'style="filled,rounded,dashed", color="#999999"];'
    )
    return [line], nid, counter + 1


def render_method(node: dict, counter: int) -> tuple[list[str], list[str], str, int]:
    """Recursively render a method node.

    Returns: (dot_lines, cross_edges, entry_node_id, next_counter)
    """
    if node.get("ref"):
        leaf_lines, leaf_nid, next_counter = _render_ref_leaf(node, counter)
        return leaf_lines, [], leaf_nid, next_counter

    blocks = node.get("blocks", [])
    cf_edges = node.get("edges", [])
    children = node.get("children", [])
    cls_short = short_class(node.get("class", "?"))
    method_name = node.get("method", "?")
    line_start = node.get("lineStart", "?")
    line_end = node.get("lineEnd", "?")

    cluster_id = f"cluster_{counter}"
    entry_block_nid = _node_id(counter, blocks[0]["id"]) if blocks else f"b_{counter}_empty"

    subgraph_lines = [
        f"  subgraph {cluster_id} {{",
        f'    label="{_escape(cls_short)}.{_escape(method_name)} [{line_start}-{line_end}]";',
        '    style="rounded,filled"; fillcolor="#f0f0f0"; color="#4a86c8";',
        "",
        *[_render_block(b, counter) for b in blocks],
        *_render_cf_edges(cf_edges, counter),
        "  }",
        "",
    ]

    return [*subgraph_lines], [], entry_block_nid, counter + 1
```

Note: children are not handled yet — that's Task 4.

- [ ] **Step 4: Run tests to confirm they pass**

```bash
cd python && uv run pytest tests/test_ftrace_to_dot.py -v
```

Expected: all tests pass (children tests not yet written).

- [ ] **Step 5: Commit**

```bash
git add python/ftrace_to_dot.py python/tests/test_ftrace_to_dot.py
git commit -m "feat(ftrace-to-dot): add ref leaf rendering and single-method render_method"
```

---

## Task 4: `render_method` with Children (Recursive + Cross Edges)

**Files:**
- Modify: `python/ftrace_to_dot.py`
- Modify: `python/tests/test_ftrace_to_dot.py`

- [ ] **Step 1: Write failing tests**

Append to `python/tests/test_ftrace_to_dot.py`:

```python
class TestRenderMethodWithChildren:
    def _parent(self, child: dict) -> dict:
        return {
            "class": "com.example.OrderService",
            "method": "processOrder",
            "lineStart": 18,
            "lineEnd": 30,
            "blocks": [
                {"id": "B0", "stmts": [{"line": 22, "text": "charge(x)"}]},
            ],
            "edges": [],
            "traps": [],
            "children": [child],
        }

    def _ref_child(self) -> dict:
        return {
            "class": "com.example.PaymentService",
            "method": "charge",
            "methodSignature": "<com.example.PaymentService: void charge()>",
            "callSiteLine": 22,
            "ref": True,
        }

    def _concrete_child(self) -> dict:
        return {
            "class": "com.example.InventoryService",
            "method": "reserve",
            "lineStart": 40,
            "lineEnd": 50,
            "callSiteLine": 22,
            "blocks": [{"id": "B0", "stmts": [{"line": 40, "text": "reserve()"}]}],
            "edges": [],
            "traps": [],
            "children": [],
        }

    def test_ref_child_rendered_as_leaf(self):
        from ftrace_to_dot import render_method
        lines, cross, _, _ = render_method(self._parent(self._ref_child()), 0)
        full = "\n".join(lines)
        assert "(ref)" in full
        assert "PaymentService.charge" in full

    def test_ref_child_has_cross_edge(self):
        from ftrace_to_dot import render_method
        _, cross, _, _ = render_method(self._parent(self._ref_child()), 0)
        assert len(cross) == 1
        assert "#e05050" in cross[0]

    def test_ref_child_cross_edge_from_call_site_block(self):
        from ftrace_to_dot import render_method
        # Parent B0 contains line 22 (callSiteLine) → source of cross edge
        _, cross, _, _ = render_method(self._parent(self._ref_child()), 0)
        assert "b_0_B0" in cross[0]  # source is parent's B0

    def test_concrete_child_rendered_as_cluster(self):
        from ftrace_to_dot import render_method
        lines, _, _, _ = render_method(self._parent(self._concrete_child()), 0)
        full = "\n".join(lines)
        assert "subgraph cluster_1" in full
        assert "InventoryService.reserve" in full

    def test_concrete_child_cross_edge_uses_lhead_ltail(self):
        from ftrace_to_dot import render_method
        _, cross, _, _ = render_method(self._parent(self._concrete_child()), 0)
        assert any("lhead" in e and "ltail" in e for e in cross)

    def test_counter_advances_past_children(self):
        from ftrace_to_dot import render_method
        _, _, _, next_c = render_method(self._parent(self._concrete_child()), 0)
        assert next_c == 2  # parent=0, child=1

    def test_call_site_fallback_to_entry_block(self):
        from ftrace_to_dot import render_method
        # child with callSiteLine not matching any block
        child = dict(self._ref_child())
        child["callSiteLine"] = 999
        _, cross, _, _ = render_method(self._parent(child), 0)
        # Falls back to entry block of parent (b_0_B0)
        assert "b_0_B0" in cross[0]

    def test_does_not_mutate_input(self):
        from ftrace_to_dot import render_method
        import copy
        parent = self._parent(self._concrete_child())
        original = copy.deepcopy(parent)
        render_method(parent, 0)
        assert parent == original
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
cd python && uv run pytest tests/test_ftrace_to_dot.py::TestRenderMethodWithChildren -v 2>&1 | head -30
```

Expected: failures because children are not yet processed.

- [ ] **Step 3: Replace `render_method` in `python/ftrace_to_dot.py`** with the full recursive version:

```python
def render_method(node: dict, counter: int) -> tuple[list[str], list[str], str, int]:
    """Recursively render a method node.

    Returns: (dot_lines, cross_edges, entry_node_id, next_counter)
    """
    if node.get("ref"):
        leaf_lines, leaf_nid, next_counter = _render_ref_leaf(node, counter)
        return leaf_lines, [], leaf_nid, next_counter

    blocks = node.get("blocks", [])
    cf_edges = node.get("edges", [])
    children = node.get("children", [])
    cls_short = short_class(node.get("class", "?"))
    method_name = node.get("method", "?")
    line_start = node.get("lineStart", "?")
    line_end = node.get("lineEnd", "?")

    cluster_id = f"cluster_{counter}"
    entry_block_nid = _node_id(counter, blocks[0]["id"]) if blocks else f"b_{counter}_empty"

    subgraph_lines = [
        f"  subgraph {cluster_id} {{",
        f'    label="{_escape(cls_short)}.{_escape(method_name)} [{line_start}-{line_end}]";',
        '    style="rounded,filled"; fillcolor="#f0f0f0"; color="#4a86c8";',
        "",
        *[_render_block(b, counter) for b in blocks],
        *_render_cf_edges(cf_edges, counter),
        "  }",
        "",
    ]

    all_child_lines: list[str] = []
    all_cross_edges: list[str] = []
    next_counter = counter + 1

    for child in children:
        child_counter = next_counter
        child_lines, child_cross, child_entry_nid, next_counter = render_method(
            child, child_counter
        )
        all_child_lines.extend(child_lines)
        all_cross_edges.extend(child_cross)

        call_site_line = child.get("callSiteLine") or -1
        src_block_id = (
            find_block_for_line(blocks, call_site_line)
            if call_site_line > 0
            else ""
        )
        src_nid = _node_id(counter, src_block_id) if src_block_id else entry_block_nid

        if child.get("ref"):
            all_cross_edges.append(
                f"  {src_nid} -> {child_entry_nid} [{_CALL_EDGE_STYLE}];"
            )
        else:
            child_cluster_id = f"cluster_{child_counter}"
            all_cross_edges.append(
                f'  {src_nid} -> {child_entry_nid} '
                f'[{_CALL_EDGE_STYLE}, ltail="{cluster_id}", lhead="{child_cluster_id}"];'
            )

    return (
        [*subgraph_lines, *all_child_lines],
        all_cross_edges,
        entry_block_nid,
        next_counter,
    )
```

- [ ] **Step 4: Run all tests to confirm they pass**

```bash
cd python && uv run pytest tests/test_ftrace_to_dot.py -v
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add python/ftrace_to_dot.py python/tests/test_ftrace_to_dot.py
git commit -m "feat(ftrace-to-dot): recursive render_method with cross edges for children"
```

---

## Task 5: `build_dot`

**Files:**
- Modify: `python/ftrace_to_dot.py`
- Modify: `python/tests/test_ftrace_to_dot.py`

- [ ] **Step 1: Write failing tests**

Append to `python/tests/test_ftrace_to_dot.py`:

```python
class TestBuildDot:
    def _root(self) -> dict:
        return {
            "class": "com.example.OrderService",
            "method": "processOrder",
            "lineStart": 18,
            "lineEnd": 30,
            "blocks": [{"id": "B0", "stmts": [{"line": 18, "text": "x = 1"}]}],
            "edges": [],
            "traps": [],
            "children": [
                {
                    "class": "com.example.PaymentService",
                    "method": "charge",
                    "ref": True,
                    "callSiteLine": 18,
                }
            ],
        }

    def test_starts_with_digraph(self):
        from ftrace_to_dot import build_dot
        dot = build_dot(self._root())
        assert dot.startswith("digraph ftrace {")

    def test_ends_with_closing_brace(self):
        from ftrace_to_dot import build_dot
        dot = build_dot(self._root())
        assert dot.strip().endswith("}")

    def test_contains_compound_true(self):
        from ftrace_to_dot import build_dot
        dot = build_dot(self._root())
        assert "compound=true" in dot

    def test_cross_edges_at_top_level(self):
        from ftrace_to_dot import build_dot
        dot = build_dot(self._root())
        # Cross edge must appear after all subgraphs (outside any subgraph block)
        last_brace = dot.rfind("}")
        cross_edge_pos = dot.find("#e05050")
        assert cross_edge_pos < last_brace

    def test_does_not_mutate_input(self):
        from ftrace_to_dot import build_dot
        import copy
        root = self._root()
        original = copy.deepcopy(root)
        build_dot(root)
        assert root == original
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
cd python && uv run pytest tests/test_ftrace_to_dot.py::TestBuildDot -v 2>&1 | head -20
```

Expected: `ImportError` for `build_dot`.

- [ ] **Step 3: Add `build_dot` to `python/ftrace_to_dot.py`** (after `render_method`):

```python
def build_dot(root: dict) -> str:
    """Build a complete DOT string from a raw /ftrace trace root node."""
    header = [
        "digraph ftrace {",
        "  rankdir=TB;",
        "  compound=true;",
        '  node [fontname="Helvetica", fontsize=10];',
        '  edge [fontname="Helvetica", fontsize=9];',
        "",
    ]
    lines, cross_edges, _, _ = render_method(root, 0)
    footer = ["  // call edges", *cross_edges, "}"]
    return "\n".join([*header, *lines, *footer])
```

- [ ] **Step 4: Run all tests to confirm they pass**

```bash
cd python && uv run pytest tests/test_ftrace_to_dot.py -v
```

Expected: all tests pass.

- [ ] **Step 5: Commit**

```bash
git add python/ftrace_to_dot.py python/tests/test_ftrace_to_dot.py
git commit -m "feat(ftrace-to-dot): add build_dot assembling full DOT string"
```

---

## Task 6: `main()` CLI and Registration

**Files:**
- Modify: `python/ftrace_to_dot.py`
- Modify: `python/pyproject.toml`

- [ ] **Step 1: Add `main()` to `python/ftrace_to_dot.py`** (at the end of the file):

```python
def main() -> None:
    import argparse
    import json
    import subprocess
    import sys
    from pathlib import Path

    parser = argparse.ArgumentParser(
        description="Render raw /ftrace API JSON as Graphviz DOT or SVG/PNG."
    )
    parser.add_argument("--input", type=Path, help="Input JSON file (default: stdin)")
    parser.add_argument(
        "-o", "--output", type=Path, help="Output file (default: stdout as DOT)"
    )
    fmt = parser.add_mutually_exclusive_group()
    fmt.add_argument("--svg", action="store_true", help="Render to SVG via dot -Tsvg")
    fmt.add_argument("--png", action="store_true", help="Render to PNG via dot -Tpng")
    args = parser.parse_args()

    data = (
        json.loads(Path(args.input).read_text()) if args.input else json.load(sys.stdin)
    )
    dot = build_dot(data["trace"])

    use_svg = args.svg
    use_png = args.png
    if args.output and not use_svg and not use_png:
        ext = args.output.suffix.lower()
        use_svg = ext == ".svg"
        use_png = ext == ".png"

    if not use_svg and not use_png:
        if args.output:
            args.output.write_text(dot)
        else:
            print(dot, end="")
        return

    fmt_flag = "-Tsvg" if use_svg else "-Tpng"
    cmd = ["dot", fmt_flag]
    if args.output:
        cmd += ["-o", str(args.output)]
    result = subprocess.run(
        cmd,
        input=dot,
        capture_output=True,
        text=(fmt_flag == "-Tsvg"),
    )
    if result.returncode != 0:
        print(result.stderr, file=sys.stderr)
        sys.exit(result.returncode)
    if not args.output:
        if fmt_flag == "-Tsvg":
            print(result.stdout, end="")
        else:
            sys.stdout.buffer.write(result.stdout)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Register in `python/pyproject.toml`**

Add after line 12 (`ftrace-semantic-to-dot = "ftrace_semantic_to_dot:main"`):

```toml
ftrace-to-dot = "ftrace_to_dot:main"
```

- [ ] **Step 3: Reinstall the package so the script is available**

```bash
cd python && uv sync
```

Expected: no errors.

- [ ] **Step 4: Smoke-test the CLI with a real fixture**

The test-fixtures classes directory is at `test-fixtures/classes`. Run the API server separately if available, or use a saved JSON. If no server is available, verify the CLI loads correctly:

```bash
cd python && echo '{"trace":{"class":"X","method":"m","lineStart":1,"lineEnd":2,"blocks":[{"id":"B0","stmts":[{"line":1,"text":"x=1"}]}],"edges":[],"traps":[],"children":[]}}' | uv run ftrace-to-dot
```

Expected: DOT output starting with `digraph ftrace {` printed to stdout.

- [ ] **Step 5: Run full Python test suite to confirm nothing is broken**

```bash
cd python && uv run pytest tests/ -v 2>&1 | tail -20
```

Expected: all tests pass, no regressions.

- [ ] **Step 6: Commit**

```bash
git add python/ftrace_to_dot.py python/pyproject.toml
git commit -m "feat(ftrace-to-dot): add main() CLI and register ftrace-to-dot entry point"
```
