# xtrace_slice Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Create `xtrace_slice.py` — a single Python CLI that consolidates `ftrace_inter_slice`, `ftrace_intra_slice`, and `ftrace_expand_refs` into one command with a unified `--from`/`--from-line`/`--to`/`--to-line`/`--expand-refs` interface, then delete the three replaced scripts and their tests.

**Architecture:** `xtrace_slice.py` contains all pure functions (ported verbatim from the three source files) plus a new `main()` that wires them in execution order: expand-refs → navigate to `--from` → prune/slice to `--to`. Tests import from `xtrace_slice` instead of the old modules. The new CLI is invokable as `python -m xtrace_slice`.

**Tech Stack:** Python 3.13+, pytest, argparse, `xtrace_types` (unchanged)

---

### Task 1: Create `xtrace_slice.py` with all pure functions

**Files:**
- Create: `python/xtrace_slice.py`
- Test: `python/tests/test_xtrace_slice.py`

The pure functions are ported verbatim from the three existing files. No logic changes — only the module they live in changes.

- [ ] **Step 1: Write the failing import test**

```python
# python/tests/test_xtrace_slice.py
"""Tests for xtrace_slice — consolidates ftrace_inter_slice, ftrace_intra_slice, ftrace_expand_refs."""

import copy

from xtrace_slice import (
    backward_reachable,
    blocks_containing_line,
    collect_ref_signatures,
    expand_refs,
    find_subtree,
    forward_reachable,
    index_full_tree,
    intra_slice,
    lines_in_kept_blocks,
    matches,
    prune_to_target,
    slice_blocks,
    slice_children,
    slice_edges,
    slice_source_trace,
    slice_traps,
)
```

- [ ] **Step 2: Run to verify it fails**

```bash
cd python && uv run pytest tests/test_xtrace_slice.py -v 2>&1 | head -20
```
Expected: `ModuleNotFoundError: No module named 'xtrace_slice'`

- [ ] **Step 3: Create `python/xtrace_slice.py` with all pure functions**

```python
"""Slice an xtrace CFG envelope: expand refs, inter-slice to a sink, intra-slice by lines.

Consolidates ftrace_inter_slice, ftrace_intra_slice, and ftrace_expand_refs into one command.

Usage:
    xtrace ... > trace.json
    xtrace_slice [--from FQCN] [--from-line N] [--to FQCN] [--to-line N] [--expand-refs]
                 [--input trace.json] [--output sliced.json]

Execution order (when applicable):
    1. Expand refs  (--expand-refs)
    2. Navigate to --from subtree
    3. Prune / intra-slice to --to
"""

import argparse
import json
import sys
from pathlib import Path
from typing import cast

from xtrace_types import MethodCFG


# ---------------------------------------------------------------------------
# Ref-expansion  (from ftrace_expand_refs)
# ---------------------------------------------------------------------------

def expand_refs(
    node: MethodCFG, index: dict[str, MethodCFG], path: frozenset[str] = frozenset()
) -> MethodCFG:
    """Return a copy of node with ref nodes replaced by their full expansion."""
    if node.get("ref", False):
        return _expand_ref_node(node, index, path)
    sig = node.get("methodSignature", "")
    new_path = path | {sig} if sig else path
    if "children" not in node:
        return cast(MethodCFG, dict(node))
    return cast(
        MethodCFG,
        {**node, "children": [expand_refs(c, index, new_path) for c in node["children"]]},
    )


def _expand_ref_node(
    node: MethodCFG, index: dict[str, MethodCFG], path: frozenset[str]
) -> MethodCFG:
    sig = node.get("methodSignature", "")
    if not sig or sig not in index or sig in path:
        return cast(MethodCFG, dict(node))
    full = index[sig]
    return cast(
        MethodCFG,
        {
            **{k: v for k, v in full.items() if k != "ref" and k != "children"},
            **({"callSiteLine": node["callSiteLine"]} if "callSiteLine" in node else {}),
            "children": [
                expand_refs(c, index, path | {sig}) for c in full.get("children", [])
            ],
        },
    )


# ---------------------------------------------------------------------------
# Inter-slice pure functions  (from ftrace_inter_slice)
# ---------------------------------------------------------------------------

def collect_ref_signatures(node: MethodCFG) -> frozenset[str]:
    """Walk a subtree and return all methodSignature values where ref is true."""
    sig = node.get("methodSignature", "")
    refs = frozenset({sig}) if node.get("ref", False) and sig else frozenset()
    return refs | frozenset(
        s for child in node.get("children", []) for s in collect_ref_signatures(child)
    )


def index_full_tree(
    node: MethodCFG, signatures: frozenset[str]
) -> dict[str, MethodCFG]:
    """Walk the full tree, return {sig -> node} for signatures in the given set."""
    acc: dict[str, MethodCFG] = {}
    _index_walk(node, signatures, acc)
    return acc


def _index_walk(
    node: MethodCFG, signatures: frozenset[str], acc: dict[str, MethodCFG]
) -> None:
    sig = node.get("methodSignature", "")
    if (
        sig
        and sig in signatures
        and sig not in acc
        and not node.get("ref", False)
        and not node.get("cycle", False)
        and not node.get("filtered", False)
    ):
        acc[sig] = node
    for child in node.get("children", []):
        _index_walk(child, signatures, acc)


def matches(node: MethodCFG, class_name: str, line: int) -> bool:
    """Return True if node matches the given class name and (if line > 0) contains that line."""
    class_match = node.get("class", "") == class_name
    if line == 0:
        return class_match
    return class_match and node.get("lineStart", 0) <= line <= node.get("lineEnd", 0)


def find_subtree(tree: MethodCFG, class_name: str, line: int) -> list[MethodCFG]:
    """DFS search for first node matching class_name (+line). Returns [node] or []."""
    if matches(tree, class_name, line):
        return [tree]
    return next(
        (
            result
            for child in tree.get("children", [])
            for result in [find_subtree(child, class_name, line)]
            if result
        ),
        [],
    )


def prune_to_target(node: MethodCFG, class_name: str, line: int) -> list[MethodCFG]:
    """Return [node_with_pruned_children] if target is reachable, [] otherwise."""
    if matches(node, class_name, line):
        return [{**node, "children": []}]
    pruned_children = [
        pruned
        for child in node.get("children", [])
        for pruned in prune_to_target(child, class_name, line)
    ]
    if not pruned_children:
        return []
    return [{**node, "children": pruned_children}]


# ---------------------------------------------------------------------------
# Intra-slice pure functions  (from ftrace_intra_slice)
# ---------------------------------------------------------------------------

def class_from_signature(method_sig: str) -> str:
    """Extract the owning class from a method signature like '<pkg.Class: RetType method(args)>'."""
    return method_sig.split(":")[0].lstrip("<").strip()


def blocks_containing_line(blocks: list[dict], line: int) -> frozenset[str]:
    """Return block IDs whose stmts contain the given source line."""
    return frozenset(
        block["id"]
        for block in blocks
        if any(stmt["line"] == line for stmt in block.get("stmts", []))
    )


def forward_reachable(start_blocks: frozenset[str], edges: list[dict]) -> frozenset[str]:
    """BFS forward from start_blocks through edges; return all reachable block IDs."""
    visited: set[str] = set(start_blocks)
    queue = list(start_blocks)
    while queue:
        current = queue.pop()
        for edge in edges:
            if edge["fromBlock"] == current and edge["toBlock"] not in visited:
                visited.add(edge["toBlock"])
                queue.append(edge["toBlock"])
    return frozenset(visited)


def backward_reachable(start_blocks: frozenset[str], edges: list[dict]) -> frozenset[str]:
    """BFS backward from start_blocks through reversed edges; return all reaching block IDs."""
    visited: set[str] = set(start_blocks)
    queue = list(start_blocks)
    while queue:
        current = queue.pop()
        for edge in edges:
            if edge["toBlock"] == current and edge["fromBlock"] not in visited:
                visited.add(edge["fromBlock"])
                queue.append(edge["fromBlock"])
    return frozenset(visited)


def slice_blocks(blocks: list[dict], kept: frozenset[str]) -> list[dict]:
    """Return blocks whose id is in kept, preserving order."""
    return [block for block in blocks if block["id"] in kept]


def slice_edges(edges: list[dict], kept: frozenset[str]) -> list[dict]:
    """Return edges where both fromBlock and toBlock are in kept."""
    return [
        edge for edge in edges if edge["fromBlock"] in kept and edge["toBlock"] in kept
    ]


def slice_traps(traps: list[dict], kept: frozenset[str]) -> list[dict]:
    """Return traps with any block overlap with kept, trimming block lists to intersection."""
    result = []
    for trap in traps:
        covered = [b for b in trap["coveredBlocks"] if b in kept]
        handler_blocks = [b for b in trap["handlerBlocks"] if b in kept]
        if covered or handler_blocks:
            result.append({**trap, "coveredBlocks": covered, "handlerBlocks": handler_blocks})
    return result


def lines_in_kept_blocks(blocks: list[dict], kept: frozenset[str]) -> frozenset[int]:
    """Collect all source line numbers from blocks whose id is in kept."""
    return frozenset(
        stmt["line"]
        for block in blocks
        if block["id"] in kept
        for stmt in block.get("stmts", [])
    )


def slice_source_trace(source_trace: list[dict], kept_lines: frozenset[int]) -> list[dict]:
    """Return source trace entries whose line is in kept_lines."""
    return [entry for entry in source_trace if entry["line"] in kept_lines]


def slice_children(children: list[MethodCFG], kept_lines: frozenset[int]) -> list[MethodCFG]:
    """Return children whose callSiteLine is in kept_lines."""
    return [child for child in children if child.get("callSiteLine", -1) in kept_lines]


def intra_slice(cfg: MethodCFG, from_line: int, to_line: int) -> MethodCFG:
    """Slice a MethodCFG to blocks on paths between from_line and to_line."""
    blocks: list[dict] = cfg.get("blocks", [])
    edges: list[dict] = [e for e in cfg.get("edges", []) if e.get("kind") != "drilldown"]

    from_blocks = blocks_containing_line(blocks, from_line)
    to_blocks = blocks_containing_line(blocks, to_line)

    if not from_blocks:
        from_blocks = frozenset({blocks[0]["id"]}) if blocks else frozenset()
    if not to_blocks:
        to_blocks = frozenset({blocks[-1]["id"]}) if blocks else frozenset()

    kept = forward_reachable(from_blocks, edges) & backward_reachable(to_blocks, edges)
    if not kept:
        kept = from_blocks

    sliced_blocks = slice_blocks(blocks, kept)
    sliced_edges = slice_edges(cfg.get("edges", []), kept)
    sliced_traps = slice_traps(cfg.get("traps", []), kept)
    kept_lines = lines_in_kept_blocks(blocks, kept)
    sliced_source_trace = slice_source_trace(cfg.get("sourceTrace", []), kept_lines)
    sliced_children = slice_children(cfg.get("children", []), kept_lines)

    return {
        **cfg,
        "blocks": sliced_blocks,
        "edges": sliced_edges,
        "traps": sliced_traps,
        "sourceTrace": sliced_source_trace,
        "children": sliced_children,
    }


def _find_method_by_class_and_line(envelope: dict, class_name: str, line: int) -> MethodCFG:
    """DFS the trace tree for a method node matching class + line containment."""
    trace = cast(MethodCFG, envelope.get("trace", {}))
    return _search_tree(trace, class_name, line)


def _search_tree(node: MethodCFG, class_name: str, line: int) -> MethodCFG:
    if node.get("class", "") == class_name and node.get("lineStart", 0) <= line <= node.get("lineEnd", 0):
        return node
    return next(
        (
            result
            for child in node.get("children", [])
            for result in [_search_tree(child, class_name, line)]
            if result
        ),
        cast(MethodCFG, {}),
    )


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--input", type=Path, help="xtrace JSON file (default: stdin)")
    parser.add_argument("--output", type=Path, help="Output file (default: stdout)")
    parser.add_argument("--from", dest="from_class", metavar="FQCN", help="Start class FQCN")
    parser.add_argument("--from-line", dest="from_line", type=int, default=0, metavar="N",
                        help="Line within --from class (0 = method entry)")
    parser.add_argument("--to", dest="to_class", metavar="FQCN", help="Sink class FQCN")
    parser.add_argument("--to-line", dest="to_line", type=int, default=0, metavar="N",
                        help="Line within --to class (0 = method entry)")
    parser.add_argument("--expand-refs", dest="expand_refs", action="store_true",
                        help="Expand ref nodes before slicing")
    args = parser.parse_args()

    if args.to_line and not args.to_class:
        print("Error: --to-line requires --to", file=sys.stderr)
        sys.exit(1)

    raw = args.input.read_text() if args.input else sys.stdin.read()
    envelope = json.loads(raw)
    trace = cast(MethodCFG, envelope["trace"])
    ref_index: dict[str, MethodCFG] = envelope.get("refIndex", {})

    # Step 1: expand refs
    if args.expand_refs:
        trace = expand_refs(trace, ref_index)
        ref_index = {}

    # Step 2: navigate to --from subtree
    if args.from_class:
        results = find_subtree(trace, args.from_class, args.from_line)
        if not results:
            print(
                f"Error: --from {args.from_class} (line {args.from_line}) not found in trace",
                file=sys.stderr,
            )
            sys.exit(1)
        trace = results[0]

    # Step 3: prune/slice to --to
    if args.to_class:
        from_cls = args.from_class or cast(str, trace.get("class", ""))
        if from_cls == args.to_class:
            # Same class: intra-slice directly on the current trace node
            trace = intra_slice(trace, args.from_line, args.to_line)
            if not trace.get("blocks"):
                print(
                    f"Error: no path between line {args.from_line} and {args.to_line}",
                    file=sys.stderr,
                )
                sys.exit(1)
        else:
            # Different class: inter-slice, then optional intra-slice within --to
            pruned = prune_to_target(trace, args.to_class, args.to_line)
            if not pruned:
                print(
                    f"Error: no path from {from_cls} to {args.to_class}", file=sys.stderr
                )
                sys.exit(1)
            trace = pruned[0]
            if args.to_line:
                to_nodes = find_subtree(trace, args.to_class, 0)
                if to_nodes:
                    trace = intra_slice(to_nodes[0], 0, args.to_line)

    # Rebuild scoped refIndex
    ref_sigs = collect_ref_signatures(trace)
    scoped_ref_index = {sig: ref_index[sig] for sig in ref_sigs if sig in ref_index}

    # Build sliceParams (only include supplied/non-zero fields)
    slice_params: dict[str, str | int] = {}
    if args.from_class:
        slice_params["fromClass"] = args.from_class
    if args.from_line:
        slice_params["fromLine"] = args.from_line
    if args.to_class:
        slice_params["toClass"] = args.to_class
    if args.to_line:
        slice_params["toLine"] = args.to_line

    out: dict = {"trace": trace, "refIndex": scoped_ref_index}
    if slice_params:
        out = {"sliceParams": slice_params, **out}

    text = json.dumps(out, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text)
        print(f"Wrote to {args.output}", file=sys.stderr)
    else:
        print(text)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run the import test to verify it passes**

```bash
cd python && uv run pytest tests/test_xtrace_slice.py::test_imports -v 2>&1 | tail -5
```
Expected: PASS (or just no import error when the file is loaded)

---

### Task 2: Add unit tests covering all pure functions

**Files:**
- Modify: `python/tests/test_xtrace_slice.py`

These tests are the same assertions as the three deleted test files, with imports updated to `xtrace_slice`.

- [ ] **Step 1: Write all unit tests**

```python
# Append to python/tests/test_xtrace_slice.py (replace placeholder content from Task 1)

def _block(block_id: str, lines: list[int]) -> dict:
    return {"id": block_id, "stmts": [{"line": line} for line in lines]}


def _edge(from_block: str, to_block: str, label: str = "") -> dict:
    e = {"fromBlock": from_block, "toBlock": to_block}
    if label:
        e["label"] = label
    return e


def _trap_edge(from_block: str, to_block: str, trap_type: str = "java.lang.Exception") -> dict:
    return {"fromBlock": from_block, "toBlock": to_block, "kind": "trap", "trapType": trap_type}


def _make_full_node(sig: str) -> dict:
    return {
        "class": "com.example.Svc",
        "method": "doWork",
        "methodSignature": sig,
        "lineStart": 10,
        "lineEnd": 20,
        "sourceLineCount": 11,
        "sourceTrace": [{"line": 10, "code": "int x = 1;"}],
        "blocks": [{"id": "B0", "stmts": []}],
        "traps": [{"handler": "B2", "type": "RuntimeException", "coveredBlocks": ["B0"]}],
        "children": [],
    }


def _make_ref_node(sig: str, call_site_line: int = 5) -> dict:
    return {
        "class": "com.example.Svc",
        "method": "doWork",
        "methodSignature": sig,
        "ref": True,
        "callSiteLine": call_site_line,
    }


# --- expand_refs ---

class TestExpandRefs:
    def test_callsiteline_preserved_from_ref_node(self):
        sig = "<com.example.Svc: void doWork()>"
        full = _make_full_node(sig)
        full["callSiteLine"] = 99
        ref = _make_ref_node(sig, call_site_line=42)
        expanded = expand_refs(ref, {sig: full}, frozenset())
        assert expanded["callSiteLine"] == 42

    def test_ref_flag_removed(self):
        sig = "<com.example.Svc: void doWork()>"
        expanded = expand_refs(_make_ref_node(sig), {sig: _make_full_node(sig)}, frozenset())
        assert "ref" not in expanded

    def test_cycle_detection(self):
        sig = "<com.example.Svc: void doWork()>"
        expanded = expand_refs(_make_ref_node(sig), {sig: _make_full_node(sig)}, frozenset({sig}))
        assert expanded.get("ref", False) is True

    def test_ref_not_in_index_returned_as_is(self):
        ref = _make_ref_node("<com.example.Svc: void missing()>")
        assert expand_refs(ref, {}, frozenset()).get("ref", False) is True

    def test_children_recursively_expanded(self):
        parent_sig = "<com.example.Svc: void parent()>"
        child_sig = "<com.example.Svc: void child()>"
        child_full = _make_full_node(child_sig)
        parent_full = _make_full_node(parent_sig)
        parent_full["children"] = [_make_ref_node(child_sig, call_site_line=15)]
        expanded = expand_refs(_make_ref_node(parent_sig, 1), {parent_sig: parent_full, child_sig: child_full}, frozenset())
        assert expanded["children"][0]["callSiteLine"] == 15
        assert expanded["children"][0]["blocks"] == child_full["blocks"]

    def test_non_ref_children_recursed(self):
        child_sig = "<com.example.Svc: void child()>"
        child_full = _make_full_node(child_sig)
        parent = {"methodSignature": "<com.example.Svc: void parent()>", "children": [_make_ref_node(child_sig)]}
        expanded = expand_refs(parent, {child_sig: child_full}, frozenset())
        assert "ref" not in expanded["children"][0]

    def test_does_not_mutate_input(self):
        sig = "<com.example.Svc: void doWork()>"
        ref = _make_ref_node(sig)
        index = {sig: _make_full_node(sig)}
        original_ref = copy.deepcopy(ref)
        original_index = copy.deepcopy(index)
        expand_refs(ref, index, frozenset())
        assert ref == original_ref
        assert index == original_index


# --- collect_ref_signatures ---

class TestCollectRefSignatures:
    def test_empty_node(self):
        assert collect_ref_signatures({"children": []}) == frozenset()

    def test_single_ref(self):
        node = {"children": [{"methodSignature": "<Svc: void a()>", "ref": True}]}
        assert collect_ref_signatures(node) == frozenset({"<Svc: void a()>"})

    def test_non_ref_ignored(self):
        node = {"children": [{"methodSignature": "<Svc: void a()>"}]}
        assert collect_ref_signatures(node) == frozenset()

    def test_nested_refs(self):
        node = {
            "methodSignature": "<Svc: void parent()>",
            "children": [
                {"methodSignature": "<Svc: void child()>", "children": [
                    {"methodSignature": "<Svc: void grandchild()>", "ref": True}
                ]},
                {"methodSignature": "<Svc: void sibling()>", "ref": True},
            ],
        }
        assert collect_ref_signatures(node) == frozenset({"<Svc: void grandchild()>", "<Svc: void sibling()>"})

    def test_ref_without_signature_ignored(self):
        assert collect_ref_signatures({"children": [{"ref": True}]}) == frozenset()

    def test_does_not_mutate_input(self):
        node = {"children": [{"methodSignature": "<Svc: void a()>", "ref": True}]}
        original = copy.deepcopy(node)
        collect_ref_signatures(node)
        assert node == original


# --- index_full_tree ---

class TestIndexFullTree:
    def test_empty_signatures(self):
        assert index_full_tree({"methodSignature": "<Svc: void a()>", "children": []}, frozenset()) == {}

    def test_indexes_matching_signature(self):
        sig = "<Svc: void a()>"
        tree = {"methodSignature": sig, "children": []}
        result = index_full_tree(tree, frozenset({sig}))
        assert result[sig] is tree

    def test_skips_ref_nodes(self):
        sig = "<Svc: void a()>"
        assert index_full_tree({"methodSignature": sig, "ref": True, "children": []}, frozenset({sig})) == {}

    def test_skips_cycle_nodes(self):
        sig = "<Svc: void a()>"
        assert index_full_tree({"methodSignature": sig, "cycle": True, "children": []}, frozenset({sig})) == {}

    def test_first_occurrence_wins(self):
        sig = "<Svc: void a()>"
        first = {"methodSignature": sig, "children": [], "marker": "first"}
        second = {"methodSignature": sig, "children": [], "marker": "second"}
        result = index_full_tree({"children": [first, second]}, frozenset({sig}))
        assert result[sig]["marker"] == "first"

    def test_does_not_mutate_input(self):
        sig = "<Svc: void a()>"
        tree = {"methodSignature": sig, "children": []}
        original = copy.deepcopy(tree)
        index_full_tree(tree, frozenset({sig}))
        assert tree == original


# --- matches ---

class TestMatches:
    def _node(self, class_name: str, line_start: int = 0, line_end: int = 0) -> dict:
        return {"class": class_name, "lineStart": line_start, "lineEnd": line_end, "children": []}

    def test_matches_by_class_only(self):
        assert matches(self._node("com.example.Service"), "com.example.Service", 0) is True

    def test_rejects_class_mismatch(self):
        assert matches(self._node("com.example.Service"), "com.example.Other", 0) is False

    def test_matches_line_within_range(self):
        assert matches(self._node("com.example.Service", 10, 50), "com.example.Service", 30) is True

    def test_rejects_line_out_of_range(self):
        assert matches(self._node("com.example.Service", 10, 50), "com.example.Service", 60) is False

    def test_line_zero_skips_range_check(self):
        assert matches({"class": "com.example.Service", "children": []}, "com.example.Service", 0) is True

    def test_missing_line_fields_no_match_when_line_given(self):
        assert matches({"class": "com.example.Service", "children": []}, "com.example.Service", 42) is False


# --- find_subtree ---

class TestFindSubtree:
    def test_finds_node_at_root(self):
        node = {"class": "com.example.A", "lineStart": 1, "lineEnd": 10, "children": []}
        assert find_subtree(node, "com.example.A", 0) == [node]

    def test_finds_node_in_children(self):
        child = {"class": "com.example.B", "lineStart": 5, "lineEnd": 20, "children": []}
        root = {"class": "com.example.A", "children": [child]}
        assert find_subtree(root, "com.example.B", 0) == [child]

    def test_returns_empty_when_not_found(self):
        assert find_subtree({"class": "com.example.A", "children": []}, "com.example.Z", 0) == []

    def test_returns_first_match_dfs_order(self):
        first = {"class": "com.example.B", "lineStart": 1, "lineEnd": 10, "children": [], "marker": "first"}
        second = {"class": "com.example.B", "lineStart": 1, "lineEnd": 10, "children": [], "marker": "second"}
        result = find_subtree({"class": "com.example.A", "children": [first, second]}, "com.example.B", 0)
        assert result[0].get("marker") == "first"

    def test_does_not_mutate_input(self):
        node = {"class": "com.example.A", "children": [{"class": "com.example.B", "children": []}]}
        original = copy.deepcopy(node)
        find_subtree(node, "com.example.B", 0)
        assert node == original


# --- prune_to_target ---

class TestPruneToTarget:
    def test_returns_empty_when_not_reachable(self):
        assert prune_to_target({"class": "com.example.A", "children": []}, "com.example.Z", 0) == []

    def test_strips_children_of_target(self):
        target = {"class": "com.example.C", "lineStart": 1, "lineEnd": 5,
                  "children": [{"class": "com.example.D", "children": []}]}
        root = {"class": "com.example.A", "children": [target]}
        result = prune_to_target(root, "com.example.C", 0)
        assert result[0]["children"][0]["children"] == []

    def test_preserves_both_paths(self):
        target1 = {"class": "com.example.C", "lineStart": 1, "lineEnd": 5, "children": []}
        target2 = {"class": "com.example.C", "lineStart": 1, "lineEnd": 5, "children": []}
        root = {"class": "com.example.A", "children": [
            {"class": "com.example.B1", "children": [target1]},
            {"class": "com.example.B2", "children": [target2]},
            {"class": "com.example.X", "children": []},
        ]}
        result = prune_to_target(root, "com.example.C", 0)
        assert len(result[0]["children"]) == 2

    def test_does_not_mutate_input(self):
        target = {"class": "com.example.C", "lineStart": 1, "lineEnd": 5, "children": []}
        root = {"class": "com.example.A", "children": [target]}
        original = copy.deepcopy(root)
        prune_to_target(root, "com.example.C", 0)
        assert root == original


# --- intra-slice helpers ---

class TestBlocksContainingLine:
    def test_returns_block_id_when_line_present(self):
        assert blocks_containing_line([_block("b0", [10, 11, 12])], 11) == frozenset({"b0"})

    def test_returns_empty_when_line_absent(self):
        assert blocks_containing_line([_block("b0", [10, 11])], 99) == frozenset()

    def test_does_not_mutate_input(self):
        blocks = [_block("b0", [10])]
        original = copy.deepcopy(blocks)
        blocks_containing_line(blocks, 10)
        assert blocks == original


class TestForwardReachable:
    def test_follows_chain(self):
        edges = [_edge("b0", "b1"), _edge("b1", "b2")]
        assert forward_reachable(frozenset({"b0"}), edges) == frozenset({"b0", "b1", "b2"})

    def test_does_not_follow_cycle_infinitely(self):
        edges = [_edge("b0", "b1"), _edge("b1", "b0")]
        assert forward_reachable(frozenset({"b0"}), edges) == frozenset({"b0", "b1"})

    def test_does_not_mutate_input(self):
        edges = [_edge("b0", "b1")]
        original = copy.deepcopy(edges)
        forward_reachable(frozenset({"b0"}), edges)
        assert edges == original


class TestBackwardReachable:
    def test_follows_chain_backwards(self):
        edges = [_edge("b0", "b1"), _edge("b1", "b2")]
        assert backward_reachable(frozenset({"b2"}), edges) == frozenset({"b0", "b1", "b2"})

    def test_does_not_follow_cycle_infinitely(self):
        edges = [_edge("b0", "b1"), _edge("b1", "b0")]
        assert backward_reachable(frozenset({"b1"}), edges) == frozenset({"b0", "b1"})

    def test_does_not_mutate_input(self):
        edges = [_edge("b0", "b1")]
        original = copy.deepcopy(edges)
        backward_reachable(frozenset({"b1"}), edges)
        assert edges == original


class TestSliceBlocks:
    def test_keeps_blocks_in_kept(self):
        blocks = [_block("b0", [10]), _block("b1", [20]), _block("b2", [30])]
        assert [b["id"] for b in slice_blocks(blocks, frozenset({"b0", "b2"}))] == ["b0", "b2"]

    def test_does_not_mutate_input(self):
        blocks = [_block("b0", [10])]
        original = copy.deepcopy(blocks)
        slice_blocks(blocks, frozenset({"b0"}))
        assert blocks == original


class TestSliceEdges:
    def test_drops_edge_with_missing_endpoint(self):
        edges = [_edge("b0", "b1"), _edge("b1", "b2")]
        assert slice_edges(edges, frozenset({"b0", "b1"})) == [edges[0]]

    def test_does_not_mutate_input(self):
        edges = [_edge("b0", "b1")]
        original = copy.deepcopy(edges)
        slice_edges(edges, frozenset({"b0", "b1"}))
        assert edges == original


class TestSliceTraps:
    def _trap(self, handler: str, covered: list[str], handler_blocks: list[str]) -> dict:
        return {"handler": handler, "type": "java.lang.Exception",
                "coveredBlocks": covered, "handlerBlocks": handler_blocks}

    def test_drops_trap_with_no_intersection(self):
        trap = self._trap("h0", ["b5", "b6"], ["h0"])
        assert slice_traps([trap], frozenset({"b0", "b1"})) == []

    def test_trims_covered_blocks(self):
        trap = self._trap("h0", ["b0", "b1", "b2"], ["h0"])
        result = slice_traps([trap], frozenset({"b0", "b2"}))
        assert frozenset(result[0]["coveredBlocks"]) == frozenset({"b0", "b2"})

    def test_does_not_mutate_input(self):
        trap = self._trap("h0", ["b0"], ["h0"])
        original = copy.deepcopy([trap])
        slice_traps([trap], frozenset({"b0"}))
        assert [trap] == original


class TestLinesInKeptBlocks:
    def test_collects_lines_from_kept_blocks(self):
        blocks = [_block("b0", [10, 11]), _block("b1", [20]), _block("b2", [30])]
        assert lines_in_kept_blocks(blocks, frozenset({"b0", "b2"})) == frozenset({10, 11, 30})

    def test_does_not_mutate_input(self):
        blocks = [_block("b0", [10])]
        original = copy.deepcopy(blocks)
        lines_in_kept_blocks(blocks, frozenset({"b0"}))
        assert blocks == original


class TestSliceSourceTrace:
    def test_keeps_entries_in_kept_lines(self):
        trace = [{"line": 10}, {"line": 20}, {"line": 30}]
        assert [e["line"] for e in slice_source_trace(trace, frozenset({10, 30}))] == [10, 30]

    def test_does_not_mutate_input(self):
        trace = [{"line": 10}]
        original = copy.deepcopy(trace)
        slice_source_trace(trace, frozenset({10}))
        assert trace == original


class TestSliceChildren:
    def _child(self, call_site_line: int) -> dict:
        return {"class": "com.example.Svc", "method": "m",
                "methodSignature": f"<Svc: void m{call_site_line}()>",
                "ref": True, "callSiteLine": call_site_line}

    def test_keeps_children_in_kept_lines(self):
        children = [self._child(10), self._child(20), self._child(30)]
        assert [c["callSiteLine"] for c in slice_children(children, frozenset({10, 30}))] == [10, 30]

    def test_does_not_mutate_input(self):
        children = [self._child(10)]
        original = copy.deepcopy(children)
        slice_children(children, frozenset({10}))
        assert children == original


class TestIntraSlice:
    def _cfg(self, blocks, edges, source_trace=None, children=None) -> dict:
        return {
            "class": "com.example.Svc", "method": "process",
            "methodSignature": "<Svc: void process()>",
            "blocks": blocks, "edges": edges, "traps": [],
            "sourceTrace": source_trace or [], "children": children or [],
        }

    def test_linear_path_kept_in_full(self):
        blocks = [_block("b0", [10]), _block("b1", [20]), _block("b2", [30])]
        edges = [_edge("b0", "b1"), _edge("b1", "b2")]
        result = intra_slice(self._cfg(blocks, edges), 10, 30)
        assert frozenset(b["id"] for b in result["blocks"]) == frozenset({"b0", "b1", "b2"})

    def test_dead_branch_pruned(self):
        blocks = [_block("b0", [10]), _block("b1", [20]), _block("b2", [30]), _block("b3", [40])]
        edges = [_edge("b0", "b1", "T"), _edge("b0", "b2", "F"), _edge("b2", "b3")]
        result = intra_slice(self._cfg(blocks, edges), 10, 20)
        kept = frozenset(b["id"] for b in result["blocks"])
        assert kept == frozenset({"b0", "b1"})

    def test_source_trace_filtered(self):
        blocks = [_block("b0", [10]), _block("b1", [20])]
        edges = [_edge("b0", "b1")]
        cfg = self._cfg(blocks, edges, source_trace=[{"line": 10}, {"line": 20}, {"line": 99}])
        result = intra_slice(cfg, 10, 20)
        assert [e["line"] for e in result["sourceTrace"]] == [10, 20]

    def test_children_filtered_by_callsite_line(self):
        blocks = [_block("b0", [10]), _block("b1", [20])]
        edges = [_edge("b0", "b1")]
        children = [
            {"class": "com.example.Svc", "method": "a", "methodSignature": "<Svc: void a()>",
             "ref": True, "callSiteLine": 10},
            {"class": "com.example.Svc", "method": "b", "methodSignature": "<Svc: void b()>",
             "ref": True, "callSiteLine": 99},
        ]
        result = intra_slice(self._cfg(blocks, edges, children=children), 10, 20)
        assert len(result["children"]) == 1
        assert result["children"][0]["callSiteLine"] == 10

    def test_handler_block_reachable_via_trap_edge(self):
        blocks = [_block("b0", [10]), _block("b1", [20]), _block("h0", [30])]
        edges = [_edge("b0", "b1"), _trap_edge("b0", "h0")]
        result = intra_slice(self._cfg(blocks, edges), 10, 30)
        kept = frozenset(b["id"] for b in result["blocks"])
        assert "b0" in kept and "h0" in kept

    def test_trap_edge_preserved_with_kind_and_traptype(self):
        blocks = [_block("b0", [10]), _block("h0", [30])]
        edges = [_trap_edge("b0", "h0", "com.example.Ex")]
        result = intra_slice(self._cfg(blocks, edges), 10, 30)
        trap_edges = [e for e in result["edges"] if e.get("kind") == "trap"]
        assert len(trap_edges) == 1
        assert trap_edges[0]["trapType"] == "com.example.Ex"

    def test_does_not_mutate_input(self):
        blocks = [_block("b0", [10]), _block("b1", [20])]
        edges = [_edge("b0", "b1")]
        cfg = self._cfg(blocks, edges)
        original = copy.deepcopy(cfg)
        intra_slice(cfg, 10, 20)
        assert cfg == original
```

- [ ] **Step 2: Run unit tests to verify they pass**

```bash
cd python && uv run pytest tests/test_xtrace_slice.py -v 2>&1 | tail -10
```
Expected: all unit tests PASS

- [ ] **Step 3: Commit**

```bash
git add python/xtrace_slice.py python/tests/test_xtrace_slice.py
git commit -m "feat: add xtrace_slice consolidating inter/intra slice and expand-refs"
```

---

### Task 3: Add CLI tests (subprocess-based)

**Files:**
- Modify: `python/tests/test_xtrace_slice.py`

These mirror `TestSliceParamsInterSlice` and `TestSliceParamsIntraSlice` from the old files, now targeting `python -m xtrace_slice`.

- [ ] **Step 1: Write CLI tests**

```python
# Append to python/tests/test_xtrace_slice.py

import json
import subprocess
import sys


def _run_xtrace_slice(args: list[str], input_json: dict) -> dict:
    result = subprocess.run(
        [sys.executable, "-m", "xtrace_slice", *args],
        input=json.dumps(input_json),
        capture_output=True,
        text=True,
        cwd=".",
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


def _envelope() -> dict:
    return {
        "trace": {
            "class": "com.example.A",
            "method": "doStuff",
            "lineStart": 10,
            "lineEnd": 50,
            "methodSignature": "<com.example.A: void doStuff()>",
            "blocks": [],
            "edges": [],
            "children": [
                {
                    "class": "com.example.B",
                    "method": "helper",
                    "lineStart": 20,
                    "lineEnd": 30,
                    "methodSignature": "<com.example.B: void helper()>",
                    "blocks": [],
                    "edges": [],
                    "children": [],
                }
            ],
        },
        "refIndex": {},
    }


class TestXtraceSliceCLI:
    def test_from_and_to_slice_params(self):
        out = _run_xtrace_slice(
            ["--from", "com.example.A", "--from-line", "10", "--to", "com.example.B", "--to-line", "20"],
            _envelope(),
        )
        params = out["sliceParams"]
        assert params["fromClass"] == "com.example.A"
        assert params["fromLine"] == 10
        assert params["toClass"] == "com.example.B"
        assert params["toLine"] == 20

    def test_from_only_omits_to_fields(self):
        out = _run_xtrace_slice(["--from", "com.example.A"], _envelope())
        params = out["sliceParams"]
        assert params["fromClass"] == "com.example.A"
        assert "toClass" not in params

    def test_from_line_zero_omitted_from_params(self):
        out = _run_xtrace_slice(["--from", "com.example.A", "--from-line", "0"], _envelope())
        assert "fromLine" not in out["sliceParams"]

    def test_no_slice_params_when_no_args(self):
        out = _run_xtrace_slice([], _envelope())
        assert "sliceParams" not in out

    def test_to_line_without_to_exits_nonzero(self):
        result = subprocess.run(
            [sys.executable, "-m", "xtrace_slice", "--to-line", "10"],
            input=json.dumps(_envelope()),
            capture_output=True,
            text=True,
            cwd=".",
        )
        assert result.returncode != 0
        assert "--to-line requires --to" in result.stderr

    def test_from_not_found_exits_nonzero(self):
        result = subprocess.run(
            [sys.executable, "-m", "xtrace_slice", "--from", "com.example.Missing"],
            input=json.dumps(_envelope()),
            capture_output=True,
            text=True,
            cwd=".",
        )
        assert result.returncode != 0

    def test_intra_slice_same_class(self):
        envelope = {
            "trace": {
                "class": "com.example.Svc",
                "method": "doWork",
                "methodSignature": "<com.example.Svc: void doWork()>",
                "lineStart": 10,
                "lineEnd": 40,
                "blocks": [
                    {"id": "b0", "stmts": [{"line": 10}]},
                    {"id": "b1", "stmts": [{"line": 20}]},
                    {"id": "b2", "stmts": [{"line": 30}]},
                ],
                "edges": [{"fromBlock": "b0", "toBlock": "b1"}, {"fromBlock": "b1", "toBlock": "b2"}],
                "traps": [], "sourceTrace": [], "children": [],
            },
            "refIndex": {},
        }
        out = _run_xtrace_slice(
            ["--from", "com.example.Svc", "--from-line", "10", "--to", "com.example.Svc", "--to-line", "20"],
            envelope,
        )
        kept_ids = {b["id"] for b in out["trace"]["blocks"]}
        assert "b0" in kept_ids
        assert "b1" in kept_ids
        assert "b2" not in kept_ids
```

- [ ] **Step 2: Run CLI tests**

```bash
cd python && uv run pytest tests/test_xtrace_slice.py -v -k "CLI" 2>&1 | tail -15
```
Expected: all CLI tests PASS

- [ ] **Step 3: Commit**

```bash
git add python/tests/test_xtrace_slice.py
git commit -m "test: add CLI tests for xtrace_slice"
```

---

### Task 4: Delete old Python files and their tests

**Files:**
- Delete: `python/ftrace_inter_slice.py`
- Delete: `python/ftrace_intra_slice.py`
- Delete: `python/ftrace_expand_refs.py`
- Delete: `python/tests/test_ftrace_inter_slice_unit.py`
- Delete: `python/tests/test_ftrace_intra_slice.py`
- Delete: `python/tests/test_expand_refs.py`

- [ ] **Step 1: Verify no non-test imports remain from the three files**

```bash
grep -rn 'from ftrace_inter_slice\|from ftrace_intra_slice\|from ftrace_expand_refs\|import ftrace_inter_slice\|import ftrace_intra_slice\|import ftrace_expand_refs' \
  /home/dev/code/java-bytecode-tools/python/ --include="*.py" | grep -v '.venv' | grep -v test_
```
Expected: no output (only `ftrace_intra_slice.py` itself imports from `ftrace_inter_slice`, and both are being deleted)

- [ ] **Step 2: Delete the six files**

```bash
cd python
rm ftrace_inter_slice.py ftrace_intra_slice.py ftrace_expand_refs.py
rm tests/test_ftrace_inter_slice_unit.py tests/test_ftrace_intra_slice.py tests/test_expand_refs.py
```

- [ ] **Step 3: Run full Python test suite to confirm nothing broken**

```bash
cd python && uv run pytest --ignore=tests/test_e2e_validation.py --ignore=tests/test_e2e_ast_pipeline.py -q 2>&1 | tail -10
```
Expected: all tests pass, no imports of deleted modules

- [ ] **Step 4: Commit**

```bash
git add -u
git commit -m "refactor: replace ftrace_inter/intra_slice and expand_refs with xtrace_slice"
```
