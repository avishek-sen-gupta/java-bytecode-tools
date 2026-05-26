# Calltree Merge Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Merge `fw_calltree.py` and `rev_calltree.py` into a single `calltree.py` with three modes (forward, backward, bidirectional), fix a latent `_node_entry` field-name bug, and update all consumers.

**Architecture:** `calltree.py` dispatches on whether `--to-class` is present: forward-only uses DFS; backward-only uses backward BFS + chain enumeration; bidirectional uses backward BFS to get reachable set then constrains forward DFS to that set. `find_target_sig` is rewritten to do method-name lookup (dropping line-number lookup). Shared helpers (`extract_class`, `extract_method`, `_node_entry`) defined once with the snake_case field-name fix.

**Tech Stack:** Python 3.13, pytest, uv, JUnit 5 (no Java changes), bash E2E tests.

---

## Context

- `python/fw_calltree.py` — forward DFS. Entry: `--class/--method`. Has latent bug: `_node_entry` reads `lineStart`/`lineEnd` (camelCase) but Jackson serializes with SNAKE_CASE so actual JSON keys are `line_start`/`line_end`. All nodes emitted by fw-calltree have `lineStart=0` from real files.
- `python/rev_calltree.py` — backward BFS + chain enumeration. Entry: `--to-class/--to-line`.
- `python/tests/test_fw_calltree.py` — tests for `build_graph`. Fixtures use `{"lineStart": ..., "lineEnd": ...}` (matching the bug). After fix, fixtures become `{"line_start": ..., "line_end": ...}`.
- `python/tests/test_rev_calltree.py` — tests for backward functions. `find_target_sig` uses line-range lookup; needs rewrite to method-name lookup.
- E2E tests that use `fw-calltree`: `test_full_pipeline.sh`, `test_field_provenance.sh`, `test_prolog_runner_e2e.sh`, `test_ddg_inter_cfg.sh`, `test_ddg_slice.sh`, `test_inter_proc_slice.sh`
- E2E tests that use `rev-calltree`: `test_frames_backward.sh`, `test_frames_bidirectional.sh`

---

## File Structure

| File | Action |
|------|--------|
| `python/calltree.py` | **Create** — full merged implementation |
| `python/tests/test_calltree.py` | **Create** — merged tests with bug-fix tests |
| `python/fw_calltree.py` | **Delete** |
| `python/rev_calltree.py` | **Delete** |
| `python/tests/test_fw_calltree.py` | **Delete** |
| `python/tests/test_rev_calltree.py` | **Delete** |
| `python/pyproject.toml` | **Modify** — replace two entry points with one |
| `test-fixtures/tests/test_frames_backward.sh` | **Modify** — rename command + args |
| `test-fixtures/tests/test_frames_bidirectional.sh` | **Modify** — rename command + args |
| `test-fixtures/tests/test_full_pipeline.sh` | **Modify** — rename command + args |
| `test-fixtures/tests/test_field_provenance.sh` | **Modify** — rename command + args |
| `test-fixtures/tests/test_prolog_runner_e2e.sh` | **Modify** — rename command + args |
| `test-fixtures/tests/test_ddg_inter_cfg.sh` | **Modify** — rename command + args |
| `test-fixtures/tests/test_ddg_slice.sh` | **Modify** — rename command + args |
| `test-fixtures/tests/test_inter_proc_slice.sh` | **Modify** — rename command + args |

---

### Task 1: Shared helpers — test and implement

**Files:**
- Create: `python/tests/test_calltree.py`
- Create: `python/calltree.py`

- [ ] **Step 1: Write the failing tests**

Create `python/tests/test_calltree.py`:

```python
"""Tests for calltree.py — merged forward/backward call graph traversal."""

import re

SIG_A = "<com.example.A: void foo()>"
SIG_B = "<com.example.B: void bar()>"
SIG_C = "<com.example.C: void baz()>"
SIG_D = "<com.example.D: void qux()>"

# NOTE: keys are snake_case — this is what Jackson SNAKE_CASE strategy produces.
METHOD_LINES = {
    SIG_A: {"line_start": 10, "line_end": 20},
    SIG_B: {"line_start": 30, "line_end": 40},
    SIG_C: {"line_start": 50, "line_end": 60},
    SIG_D: {"line_start": 70, "line_end": 80},
}


def _cg(edges: list[tuple[str, list[str]]]) -> dict[str, list[str]]:
    return dict(edges)


def _pat(pattern: str) -> re.Pattern:
    return re.compile(pattern)


class TestExtractClass:
    def test_extracts_class_from_sig(self):
        from calltree import extract_class
        assert extract_class("<com.example.Foo: void bar()>") == "com.example.Foo"

    def test_returns_empty_for_invalid_sig(self):
        from calltree import extract_class
        assert extract_class("not-a-sig") == ""


class TestExtractMethod:
    def test_extracts_method_name(self):
        from calltree import extract_method
        assert extract_method("<com.example.Foo: void bar()>") == "bar"

    def test_extracts_method_from_complex_sig(self):
        from calltree import extract_method
        assert extract_method("<com.example.Foo: java.lang.String processOrder(int)>") == "processOrder"


class TestNodeEntry:
    def test_reads_snake_case_line_keys_from_method_lines(self):
        """_node_entry reads line_start/line_end (snake_case) from the JSON dict."""
        from calltree import _node_entry
        node = _node_entry(SIG_A, METHOD_LINES)
        assert node["lineStart"] == 10
        assert node["lineEnd"] == 20
        assert node["sourceLineCount"] == 11

    def test_no_line_fields_when_sig_absent(self):
        from calltree import _node_entry
        node = _node_entry(SIG_A, {})
        assert "lineStart" not in node
        assert "lineEnd" not in node

    def test_node_type_is_java_method(self):
        from calltree import _node_entry
        node = _node_entry(SIG_A, {})
        assert node["node_type"] == "java_method"

    def test_class_and_method_fields(self):
        from calltree import _node_entry
        node = _node_entry(SIG_A, {})
        assert node["class"] == "com.example.A"
        assert node["method"] == "foo"
        assert node["methodSignature"] == SIG_A
```

- [ ] **Step 2: Run to verify tests fail**

```bash
cd python && uv run pytest tests/test_calltree.py -v 2>&1 | head -20
```

Expected: `ModuleNotFoundError: No module named 'calltree'`

- [ ] **Step 3: Create `python/calltree.py` with shared helpers**

```python
#!/usr/bin/env python3
"""
calltree — forward and backward call graph traversal from a callgraph.json file.

Usage:
  Forward:       calltree -g PATH --from-class FQCN --from-method NAME [--pattern REGEX]...
  Backward:      calltree -g PATH --to-class FQCN --to-method NAME [--pattern REGEX]...
  Bidirectional: calltree -g PATH --from-class FQCN --from-method NAME \\
                          --to-class FQCN --to-method NAME [--pattern REGEX]...
"""

import argparse
import json
import re
import sys
from pathlib import Path

from node_types import NodeType


def extract_class(sig: str) -> str:
    m = re.match(r"<([^:]+):", sig)
    return m.group(1) if m else ""


def extract_method(sig: str) -> str:
    m = re.match(r"<[^:]+:[^)]+\b(\w+)\(", sig)
    return m.group(1) if m else ""


def _node_entry(sig: str, method_lines: dict[str, dict]) -> dict:
    cls = extract_class(sig)
    method = extract_method(sig)
    base: dict = {
        "node_type": NodeType.JAVA_METHOD,
        "class": cls,
        "method": method,
        "methodSignature": sig,
    }
    lines = method_lines.get(sig, {})
    if lines:
        line_start = lines.get("line_start", 0)
        line_end = lines.get("line_end", 0)
        base["lineStart"] = line_start
        base["lineEnd"] = line_end
        base["sourceLineCount"] = max(0, line_end - line_start + 1)
    return base
```

- [ ] **Step 4: Run to verify helper tests pass**

```bash
cd python && uv run pytest tests/test_calltree.py::TestExtractClass tests/test_calltree.py::TestExtractMethod tests/test_calltree.py::TestNodeEntry -v
```

Expected: all 7 tests PASS.

---

### Task 2: Forward mode — test and implement

`find_target_sig` is shared by all modes (locates entry/target method by class+name). `build_graph` is the forward DFS, extended with an optional `scope_sigs` parameter for bidirectional mode (Task 4). In this task `scope_sigs` is always `None`.

**Files:**
- Modify: `python/tests/test_calltree.py`
- Modify: `python/calltree.py`

- [ ] **Step 1: Add forward-mode tests**

Append to `python/tests/test_calltree.py`:

```python
ALL_SIGS = frozenset({SIG_A, SIG_B, SIG_C, SIG_D})


class TestFindTargetSig:
    def test_finds_by_class_and_method(self):
        from calltree import find_target_sig
        assert find_target_sig("com.example.A", "foo", ALL_SIGS) == SIG_A

    def test_returns_empty_when_class_not_found(self):
        from calltree import find_target_sig
        assert find_target_sig("com.example.Missing", "foo", ALL_SIGS) == ""

    def test_returns_empty_when_method_not_found(self):
        from calltree import find_target_sig
        assert find_target_sig("com.example.A", "nonexistent", ALL_SIGS) == ""

    def test_matches_method_name_in_overloaded_class(self):
        from calltree import find_target_sig
        sig_overload = "<com.example.A: int foo(int)>"
        sigs = frozenset({SIG_A, sig_overload})
        # Returns first match — either overload is acceptable
        result = find_target_sig("com.example.A", "foo", sigs)
        assert result in {SIG_A, sig_overload}


class TestBuildGraph:
    def test_single_root_no_children_emits_node(self):
        from calltree import build_graph
        nodes, calls = {}, []
        build_graph(SIG_A, _cg([(SIG_A, [])]), _pat("com.example"),
                    set(), set(), nodes, calls, {}, METHOD_LINES, "", 0,
                    {"visited": 0, "max_depth": 0})
        assert SIG_A in nodes
        assert nodes[SIG_A]["class"] == "com.example.A"
        assert nodes[SIG_A]["method"] == "foo"
        assert nodes[SIG_A]["lineStart"] == 10
        assert nodes[SIG_A]["lineEnd"] == 20
        assert nodes[SIG_A]["sourceLineCount"] == 11

    def test_normal_call_edge_emitted(self):
        from calltree import build_graph
        nodes, calls = {}, []
        build_graph(SIG_A, _cg([(SIG_A, [SIG_B]), (SIG_B, [])]), _pat("com.example"),
                    set(), set(), nodes, calls, {SIG_A: {SIG_B: 15}}, METHOD_LINES, "", 0,
                    {"visited": 0, "max_depth": 0})
        assert any(c["from"] == SIG_A and c["to"] == SIG_B for c in calls)

    def test_callsite_line_on_edge(self):
        from calltree import build_graph
        nodes, calls = {}, []
        build_graph(SIG_A, _cg([(SIG_A, [SIG_B]), (SIG_B, [])]), _pat("com.example"),
                    set(), set(), nodes, calls, {SIG_A: {SIG_B: 15}}, METHOD_LINES, "", 0,
                    {"visited": 0, "max_depth": 0})
        edge = next(c for c in calls if c["from"] == SIG_A and c["to"] == SIG_B)
        assert edge["callSiteLine"] == 15

    def test_cycle_edge_flagged(self):
        from calltree import build_graph
        nodes, calls = {}, []
        build_graph(SIG_A, _cg([(SIG_A, [SIG_B]), (SIG_B, [SIG_A])]), _pat("com.example"),
                    set(), set(), nodes, calls, {}, METHOD_LINES, "", 0,
                    {"visited": 0, "max_depth": 0})
        assert any(c.get("cycle") and c["to"] == SIG_A for c in calls)

    def test_out_of_scope_callee_emits_filtered_edge(self):
        from calltree import build_graph
        sig_other = "<other.pkg.X: void run()>"
        nodes, calls = {}, []
        build_graph(SIG_A, _cg([(SIG_A, [sig_other])]), _pat("com.example"),
                    set(), set(), nodes, calls, {}, {}, "", 0,
                    {"visited": 0, "max_depth": 0})
        assert any(c.get("filtered") and c["to"] == sig_other for c in calls)
        assert sig_other not in nodes

    def test_deduplicated_nodes_via_visited(self):
        from calltree import build_graph
        nodes, calls = {}, []
        build_graph(SIG_A, _cg([(SIG_A, [SIG_B, SIG_C]), (SIG_B, [SIG_C]), (SIG_C, [])]),
                    _pat("com.example"), set(), set(), nodes, calls, {}, METHOD_LINES, "", 0,
                    {"visited": 0, "max_depth": 0})
        assert list(nodes.keys()).count(SIG_C) == 1

    def test_no_linestart_when_method_lines_missing(self):
        from calltree import build_graph
        nodes, calls = {}, []
        build_graph(SIG_A, _cg([(SIG_A, [])]), _pat("com.example"),
                    set(), set(), nodes, calls, {}, {}, "", 0,
                    {"visited": 0, "max_depth": 0})
        assert "lineStart" not in nodes[SIG_A]

    def test_does_not_mutate_inputs(self):
        from calltree import build_graph
        callsites_in = {SIG_A: {SIG_B: 15}}
        orig = {SIG_A: {SIG_B: 15}}
        nodes, calls = {}, []
        build_graph(SIG_A, _cg([(SIG_A, [SIG_B]), (SIG_B, [])]), _pat("com.example"),
                    set(), set(), nodes, calls, callsites_in, METHOD_LINES, "", 0,
                    {"visited": 0, "max_depth": 0})
        assert callsites_in == orig

    def test_normal_edge_has_edge_info(self):
        from calltree import build_graph
        nodes, calls = {}, []
        build_graph(SIG_A, _cg([(SIG_A, [SIG_B]), (SIG_B, [])]), _pat("com.example"),
                    set(), set(), nodes, calls, {}, METHOD_LINES, "", 0,
                    {"visited": 0, "max_depth": 0})
        edge = next(c for c in calls if c["from"] == SIG_A and c["to"] == SIG_B)
        assert edge["edge_info"] == {}

    def test_cycle_edge_has_edge_info(self):
        from calltree import build_graph
        nodes, calls = {}, []
        build_graph(SIG_A, _cg([(SIG_A, [SIG_B]), (SIG_B, [SIG_A])]), _pat("com.example"),
                    set(), set(), nodes, calls, {}, METHOD_LINES, "", 0,
                    {"visited": 0, "max_depth": 0})
        cycle_edge = next(c for c in calls if c.get("cycle"))
        assert cycle_edge["edge_info"] == {}

    def test_filtered_edge_has_edge_info(self):
        from calltree import build_graph
        sig_other = "<other.pkg.X: void run()>"
        nodes, calls = {}, []
        build_graph(SIG_A, _cg([(SIG_A, [sig_other])]), _pat("com.example"),
                    set(), set(), nodes, calls, {}, {}, "", 0,
                    {"visited": 0, "max_depth": 0})
        filtered_edge = next(c for c in calls if c.get("filtered"))
        assert filtered_edge["edge_info"] == {}
```

- [ ] **Step 2: Run to verify new tests fail**

```bash
cd python && uv run pytest tests/test_calltree.py::TestFindTargetSig tests/test_calltree.py::TestBuildGraph -v 2>&1 | head -10
```

Expected: `ImportError` or `AttributeError` — `find_target_sig` and `build_graph` not defined yet.

- [ ] **Step 3: Implement `find_target_sig` and `build_graph` in `python/calltree.py`**

Append to `python/calltree.py`:

```python
def find_target_sig(cls: str, method: str, all_sigs: set[str]) -> str:
    """Return the first sig in all_sigs whose class matches cls and method name matches method."""
    entry_re = re.compile(rf"^<{re.escape(cls)}: .+\b{re.escape(method)}\(")
    return next((sig for sig in all_sigs if entry_re.match(sig)), "")


def build_graph(
    sig: str,
    cg: dict[str, list[str]],
    pat: re.Pattern,
    on_path: set[str],
    visited: set[str],
    nodes: dict[str, dict],
    calls: list[dict],
    callsites: dict[str, dict[str, int]],
    method_lines: dict[str, dict],
    caller_sig: str,
    depth: int,
    stats: dict,
    max_depth: int = 0,
    scope_sigs: set[str] | None = None,
) -> bool:
    """DFS from sig, populating nodes and calls in place.

    Returns True if sig (or any descendant) is in-scope.
    scope_sigs: if given, a node is in-scope only if it is in this set AND matches pat.
    """
    if max_depth > 0 and depth > max_depth:
        return False

    cls = extract_class(sig)
    in_scope = bool(cls and pat.search(cls))
    if in_scope and scope_sigs is not None:
        in_scope = sig in scope_sigs

    if sig in on_path:
        callsite_line = callsites.get(caller_sig, {}).get(sig, 0) if caller_sig else 0
        edge: dict = {"from": caller_sig, "to": sig, "cycle": True, "edge_info": {}}
        if callsite_line > 0:
            edge["callSiteLine"] = callsite_line
        calls.append(edge)
        print(f"[calltree] cycle detected at depth {depth}: {sig}", file=sys.stderr)
        return in_scope

    if not in_scope:
        if caller_sig:
            callsite_line = callsites.get(caller_sig, {}).get(sig, 0)
            edge = {"from": caller_sig, "to": sig, "filtered": True, "edge_info": {}}
            if callsite_line > 0:
                edge["callSiteLine"] = callsite_line
            calls.append(edge)
        return False

    if caller_sig:
        callsite_line = callsites.get(caller_sig, {}).get(sig, 0)
        edge = {"from": caller_sig, "to": sig, "edge_info": {}}
        if callsite_line > 0:
            edge["callSiteLine"] = callsite_line
        calls.append(edge)

    if sig in visited:
        return True

    visited.add(sig)
    nodes[sig] = _node_entry(sig, method_lines)

    stats["visited"] += 1
    if depth > stats["max_depth"]:
        stats["max_depth"] = depth
        print(
            f"[calltree] new max depth {depth} | visited {stats['visited']} | {sig}",
            file=sys.stderr,
        )
    elif stats["visited"] % 500 == 0:
        print(
            f"[calltree] visited {stats['visited']} nodes | max depth {stats['max_depth']}",
            file=sys.stderr,
        )

    on_path.add(sig)
    for callee in cg.get(sig, []):
        build_graph(
            callee, cg, pat, on_path, visited, nodes, calls,
            callsites, method_lines, sig, depth + 1, stats, max_depth, scope_sigs,
        )
    on_path.remove(sig)
    return True
```

- [ ] **Step 4: Run to verify forward tests pass**

```bash
cd python && uv run pytest tests/test_calltree.py::TestFindTargetSig tests/test_calltree.py::TestBuildGraph -v
```

Expected: all 15 tests PASS.

---

### Task 3: Backward mode — test and implement

**Files:**
- Modify: `python/tests/test_calltree.py`
- Modify: `python/calltree.py`

- [ ] **Step 1: Add backward-mode tests**

Append to `python/tests/test_calltree.py`:

```python
SIG_MAIN = "<com.example.App: void main(String[])>"
SIG_SVC = "<com.example.Svc: void handle()>"
SIG_DAO = "<com.example.Dao: void save()>"
SIG_UTIL = "<com.example.Util: int compute()>"

# NOTE: backward mode functions read method_lines — keys are snake_case
METHOD_LINES_BACK = {
    SIG_MAIN: {"line_start": 5, "line_end": 15},
    SIG_SVC: {"line_start": 20, "line_end": 40},
    SIG_DAO: {"line_start": 50, "line_end": 70},
    SIG_UTIL: {"line_start": 80, "line_end": 90},
}

CALLEES = {
    SIG_MAIN: [SIG_SVC, SIG_UTIL],
    SIG_SVC: [SIG_DAO],
}

CALLSITES = {
    SIG_MAIN: {SIG_SVC: 10, SIG_UTIL: 12},
    SIG_SVC: {SIG_DAO: 35},
}


class TestBuildReverseMap:
    def test_inverts_callees(self):
        from calltree import build_reverse_map
        callers = build_reverse_map(CALLEES)
        assert SIG_MAIN in callers.get(SIG_SVC, [])
        assert SIG_MAIN in callers.get(SIG_UTIL, [])
        assert SIG_SVC in callers.get(SIG_DAO, [])

    def test_root_has_no_entry(self):
        from calltree import build_reverse_map
        callers = build_reverse_map(CALLEES)
        assert SIG_MAIN not in callers

    def test_does_not_mutate_input(self):
        from calltree import build_reverse_map
        original = {SIG_MAIN: [SIG_SVC]}
        build_reverse_map(original)
        assert original == {SIG_MAIN: [SIG_SVC]}


class TestBfsBackward:
    def test_finds_reachable_callers(self):
        from calltree import bfs_backward
        callers_map = {SIG_SVC: [SIG_MAIN], SIG_DAO: [SIG_SVC]}
        reachable = bfs_backward(SIG_DAO, callers_map, max_depth=10)
        assert SIG_SVC in reachable
        assert SIG_MAIN in reachable

    def test_stops_at_max_depth(self):
        from calltree import bfs_backward
        callers_map = {SIG_SVC: [SIG_MAIN], SIG_DAO: [SIG_SVC]}
        reachable = bfs_backward(SIG_DAO, callers_map, max_depth=1)
        assert SIG_SVC in reachable
        assert SIG_MAIN not in reachable

    def test_stops_at_from_sig(self):
        from calltree import bfs_backward
        callers_map = {SIG_SVC: [SIG_MAIN], SIG_DAO: [SIG_SVC]}
        reachable = bfs_backward(SIG_DAO, callers_map, max_depth=10, stop_at=SIG_SVC)
        assert SIG_SVC in reachable
        assert SIG_MAIN not in reachable

    def test_target_not_in_reachable(self):
        from calltree import bfs_backward
        callers_map = {SIG_DAO: [SIG_SVC]}
        reachable = bfs_backward(SIG_DAO, callers_map, max_depth=10)
        assert SIG_DAO not in reachable


class TestEnumerateChains:
    def test_single_chain(self):
        from calltree import enumerate_chains
        reachable = {SIG_MAIN, SIG_SVC}
        chains = enumerate_chains(SIG_DAO, reachable, CALLEES, max_chains=10)
        assert len(chains) == 1
        assert chains[0] == [SIG_MAIN, SIG_SVC, SIG_DAO]

    def test_multiple_entry_points(self):
        from calltree import enumerate_chains
        callees = {SIG_MAIN: [SIG_SVC], SIG_SVC: [SIG_DAO], SIG_UTIL: [SIG_DAO]}
        reachable = {SIG_MAIN, SIG_SVC, SIG_UTIL}
        chains = enumerate_chains(SIG_DAO, reachable, callees, max_chains=10)
        assert len(chains) == 2

    def test_respects_max_chains(self):
        from calltree import enumerate_chains
        callees = {SIG_MAIN: [SIG_SVC], SIG_SVC: [SIG_DAO], SIG_UTIL: [SIG_DAO]}
        reachable = {SIG_MAIN, SIG_SVC, SIG_UTIL}
        chains = enumerate_chains(SIG_DAO, reachable, callees, max_chains=1)
        assert len(chains) == 1


class TestBuildFramesGraph:
    def test_nodes_include_all_sigs_in_chains(self):
        from calltree import build_frames_graph
        nodes, calls = build_frames_graph(
            [[SIG_MAIN, SIG_SVC, SIG_DAO]], CALLSITES, METHOD_LINES_BACK
        )
        assert SIG_MAIN in nodes
        assert SIG_SVC in nodes
        assert SIG_DAO in nodes

    def test_calls_include_edges_with_callsite_lines(self):
        from calltree import build_frames_graph
        nodes, calls = build_frames_graph(
            [[SIG_MAIN, SIG_SVC, SIG_DAO]], CALLSITES, METHOD_LINES_BACK
        )
        svc_edge = next(c for c in calls if c["from"] == SIG_MAIN and c["to"] == SIG_SVC)
        assert svc_edge["callSiteLine"] == 10
        dao_edge = next(c for c in calls if c["from"] == SIG_SVC and c["to"] == SIG_DAO)
        assert dao_edge["callSiteLine"] == 35

    def test_node_has_line_metadata(self):
        from calltree import build_frames_graph
        nodes, calls = build_frames_graph(
            [[SIG_MAIN, SIG_SVC, SIG_DAO]], CALLSITES, METHOD_LINES_BACK
        )
        assert nodes[SIG_DAO]["lineStart"] == 50
        assert nodes[SIG_DAO]["lineEnd"] == 70
        assert nodes[SIG_DAO]["sourceLineCount"] == 21

    def test_no_duplicate_nodes(self):
        from calltree import build_frames_graph
        chains = [[SIG_MAIN, SIG_SVC, SIG_DAO], [SIG_UTIL, SIG_SVC, SIG_DAO]]
        nodes, calls = build_frames_graph(chains, CALLSITES, METHOD_LINES_BACK)
        assert list(nodes.keys()).count(SIG_SVC) == 1

    def test_node_type_is_java_method(self):
        from calltree import build_frames_graph
        nodes, calls = build_frames_graph(
            [[SIG_MAIN, SIG_SVC, SIG_DAO]], CALLSITES, METHOD_LINES_BACK
        )
        assert nodes[SIG_MAIN]["node_type"] == "java_method"

    def test_edge_has_edge_info(self):
        from calltree import build_frames_graph
        nodes, calls = build_frames_graph(
            [[SIG_MAIN, SIG_SVC, SIG_DAO]], CALLSITES, METHOD_LINES_BACK
        )
        for edge in calls:
            assert edge["edge_info"] == {}
```

- [ ] **Step 2: Run to verify new tests fail**

```bash
cd python && uv run pytest tests/test_calltree.py::TestBuildReverseMap tests/test_calltree.py::TestBfsBackward tests/test_calltree.py::TestEnumerateChains tests/test_calltree.py::TestBuildFramesGraph -v 2>&1 | head -10
```

Expected: `ImportError` — backward functions not yet defined.

- [ ] **Step 3: Implement backward functions in `python/calltree.py`**

Append to `python/calltree.py`:

```python
def build_reverse_map(callees: dict[str, list[str]]) -> dict[str, list[str]]:
    """Invert callees → callers: {callee-sig: [caller-sig, ...]}."""
    result: dict[str, list[str]] = {}
    for caller, callee_list in callees.items():
        for callee in callee_list:
            result.setdefault(callee, []).append(caller)
    return result


def bfs_backward(
    target_sig: str,
    callers_map: dict[str, list[str]],
    max_depth: int,
    stop_at: str = "",
) -> set[str]:
    """BFS backward from target_sig up to max_depth hops.

    Returns reachable caller sigs (not including target_sig itself).
    If stop_at is given, that sig is included but its callers are not explored.
    """
    reachable: set[str] = set()
    frontier = {target_sig}
    for _ in range(max_depth):
        next_frontier: set[str] = set()
        for sig in frontier:
            for caller in callers_map.get(sig, []):
                if caller not in reachable and caller != target_sig:
                    reachable.add(caller)
                    if caller != stop_at:
                        next_frontier.add(caller)
        if not next_frontier:
            break
        frontier = next_frontier
    return reachable


def _dfs_chains(
    sig: str,
    target_sig: str,
    reachable: set[str],
    callees: dict[str, list[str]],
    path: list[str],
    results: list[list[str]],
    max_chains: int,
) -> None:
    if len(results) >= max_chains:
        return
    if sig == target_sig:
        results.append(list(path))
        return
    for callee in callees.get(sig, []):
        if callee == target_sig or callee in reachable:
            _dfs_chains(callee, target_sig, reachable, callees, path + [callee], results, max_chains)
            if len(results) >= max_chains:
                return


def enumerate_chains(
    target_sig: str,
    reachable: set[str],
    callees: dict[str, list[str]],
    max_chains: int,
) -> list[list[str]]:
    """Enumerate distinct root→target chains. Roots = reachable sigs with no callers in reachable."""
    roots = [
        sig
        for sig in reachable
        if not any(sig in callees.get(other, []) for other in reachable)
    ]
    results: list[list[str]] = []
    for root in sorted(roots):
        if len(results) >= max_chains:
            break
        _dfs_chains(root, target_sig, reachable, callees, [root], results, max_chains)
    return results


def build_frames_graph(
    chains: list[list[str]],
    callsites: dict[str, dict[str, int]],
    method_lines: dict[str, dict],
) -> tuple[dict[str, dict], list[dict]]:
    """Build flat nodes+calls from a list of [root, ..., target] sig chains."""
    all_sigs = {sig for chain in chains for sig in chain}
    nodes: dict[str, dict] = {sig: _node_entry(sig, method_lines) for sig in all_sigs}
    calls: list[dict] = []
    seen_edges: set[tuple[str, str]] = set()
    for chain in chains:
        for i in range(len(chain) - 1):
            caller = chain[i]
            callee = chain[i + 1]
            if (caller, callee) not in seen_edges:
                seen_edges.add((caller, callee))
                callsite_line = callsites.get(caller, {}).get(callee, 0)
                edge: dict = {"from": caller, "to": callee, "edge_info": {}}
                if callsite_line > 0:
                    edge["callSiteLine"] = callsite_line
                calls.append(edge)
    return nodes, calls
```

- [ ] **Step 4: Run to verify backward tests pass**

```bash
cd python && uv run pytest tests/test_calltree.py::TestBuildReverseMap tests/test_calltree.py::TestBfsBackward tests/test_calltree.py::TestEnumerateChains tests/test_calltree.py::TestBuildFramesGraph -v
```

Expected: all 12 tests PASS.

---

### Task 4: Bidirectional scope filter — test and implement

The `scope_sigs` parameter was already added to `build_graph` in Task 2 (it defaults to `None`). This task adds tests to verify it works.

**Files:**
- Modify: `python/tests/test_calltree.py`

- [ ] **Step 1: Add bidirectional scope tests**

Append to `python/tests/test_calltree.py`:

```python
class TestBuildGraphScopeFilter:
    def test_scope_sigs_excludes_nodes_outside_set(self):
        from calltree import build_graph
        # A → B → C and A → D; scope_sigs = {A, B, C} so D is filtered
        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B, SIG_D]), (SIG_B, [SIG_C]), (SIG_C, []), (SIG_D, [])]),
            _pat("com.example"),
            set(), set(), nodes, calls, {}, METHOD_LINES, "", 0,
            {"visited": 0, "max_depth": 0},
            scope_sigs={SIG_A, SIG_B, SIG_C},
        )
        assert SIG_A in nodes
        assert SIG_B in nodes
        assert SIG_C in nodes
        assert SIG_D not in nodes

    def test_scope_sigs_emits_filtered_edge_for_excluded_node(self):
        from calltree import build_graph
        # A → D where D is not in scope_sigs → filtered edge emitted
        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_D]), (SIG_D, [])]),
            _pat("com.example"),
            set(), set(), nodes, calls, {}, METHOD_LINES, "", 0,
            {"visited": 0, "max_depth": 0},
            scope_sigs={SIG_A},
        )
        assert any(c.get("filtered") and c["to"] == SIG_D for c in calls)

    def test_none_scope_sigs_includes_all_pattern_matching_nodes(self):
        from calltree import build_graph
        nodes, calls = {}, []
        build_graph(
            SIG_A,
            _cg([(SIG_A, [SIG_B, SIG_C]), (SIG_B, []), (SIG_C, [])]),
            _pat("com.example"),
            set(), set(), nodes, calls, {}, METHOD_LINES, "", 0,
            {"visited": 0, "max_depth": 0},
            scope_sigs=None,
        )
        assert SIG_A in nodes
        assert SIG_B in nodes
        assert SIG_C in nodes
```

- [ ] **Step 2: Run to verify new tests pass immediately**

```bash
cd python && uv run pytest tests/test_calltree.py::TestBuildGraphScopeFilter -v
```

Expected: all 3 PASS (scope_sigs was already implemented in Task 2).

- [ ] **Step 3: Run full test_calltree.py**

```bash
cd python && uv run pytest tests/test_calltree.py -v
```

Expected: all tests PASS.

---

### Task 5: CLI, pyproject.toml, delete old files

**Files:**
- Modify: `python/calltree.py` (add `main()`)
- Modify: `python/pyproject.toml`
- Delete: `python/fw_calltree.py`
- Delete: `python/rev_calltree.py`
- Delete: `python/tests/test_fw_calltree.py`
- Delete: `python/tests/test_rev_calltree.py`

- [ ] **Step 1: Append `main()` to `python/calltree.py`**

```python
def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--callgraph", "-g", type=Path, required=True, metavar="PATH")
    parser.add_argument("--from-class", dest="from_cls", metavar="FQCN")
    parser.add_argument("--from-method", dest="from_method", metavar="NAME")
    parser.add_argument("--to-class", dest="to_cls", metavar="FQCN")
    parser.add_argument("--to-method", dest="to_method", metavar="NAME")
    parser.add_argument(
        "--pattern", action="append", dest="patterns", metavar="REGEX",
        help="Regex to match in-scope class names (repeatable, ORed)",
    )
    parser.add_argument("--max-depth", type=int, default=0, metavar="N")
    parser.add_argument("--max-chains", type=int, default=50, metavar="N")
    parser.add_argument("--output", "-o", type=Path, metavar="PATH")
    args = parser.parse_args()

    forward = bool(args.from_cls and args.from_method)
    backward = bool(args.to_cls and args.to_method)

    if not forward and not backward:
        print(
            "ERROR: supply --from-class/--from-method (forward), "
            "--to-class/--to-method (backward), or both",
            file=sys.stderr,
        )
        sys.exit(1)
    if args.from_cls and not args.from_method:
        print("ERROR: --from-class requires --from-method", file=sys.stderr)
        sys.exit(1)
    if args.to_cls and not args.to_method:
        print("ERROR: --to-class requires --to-method", file=sys.stderr)
        sys.exit(1)

    with open(args.callgraph) as f:
        cg_data: dict = json.load(f)

    cg: dict[str, list[str]] = cg_data.get("callees", cg_data)
    callsites: dict[str, dict[str, int]] = cg_data.get("callsites", {})
    method_lines: dict[str, dict] = cg_data.get("methodLines", {})
    all_sigs: set[str] = set(cg.keys())

    pat = re.compile("|".join(args.patterns or [".*"]))

    if backward and not forward:
        # ── Backward-only ──────────────────────────────────────────────────────
        max_depth = args.max_depth if args.max_depth > 0 else 20
        target_sig = find_target_sig(args.to_cls, args.to_method, all_sigs)
        if not target_sig:
            print(f"ERROR: method '{args.to_method}' not found in '{args.to_cls}'", file=sys.stderr)
            sys.exit(1)
        callers_map = build_reverse_map(cg)
        reachable = bfs_backward(target_sig, callers_map, max_depth)
        if not reachable:
            print(f"ERROR: no callers found for '{target_sig}' within depth {max_depth}", file=sys.stderr)
            sys.exit(1)
        chains = enumerate_chains(target_sig, reachable, cg, args.max_chains)
        if not chains:
            print(f"ERROR: could not enumerate chains to '{target_sig}'", file=sys.stderr)
            sys.exit(1)
        nodes, calls = build_frames_graph(chains, callsites, method_lines)
        metadata: dict = {"tool": "calltree", "toClass": args.to_cls, "toMethod": args.to_method}

    else:
        # ── Forward or bidirectional ───────────────────────────────────────────
        entry_sig = find_target_sig(args.from_cls, args.from_method, all_sigs)
        if not entry_sig:
            print(f"ERROR: method '{args.from_method}' not found in '{args.from_cls}'", file=sys.stderr)
            sys.exit(1)

        scope_sigs: set[str] | None = None
        if backward:
            # Bidirectional: pre-compute backward reachability from --to
            target_sig = find_target_sig(args.to_cls, args.to_method, all_sigs)
            if not target_sig:
                print(f"ERROR: method '{args.to_method}' not found in '{args.to_cls}'", file=sys.stderr)
                sys.exit(1)
            bfs_depth = args.max_depth if args.max_depth > 0 else len(all_sigs)
            callers_map = build_reverse_map(cg)
            reachable = bfs_backward(target_sig, callers_map, bfs_depth)
            scope_sigs = reachable | {target_sig, entry_sig}

        nodes_fwd: dict[str, dict] = {}
        calls_fwd: list[dict] = []
        stats: dict = {"visited": 0, "max_depth": 0}
        depth_msg = f" (max depth: {args.max_depth})" if args.max_depth else ""
        print(f"[calltree] starting DFS from {entry_sig}{depth_msg}", file=sys.stderr)
        sys.setrecursionlimit(10000)
        found = build_graph(
            entry_sig, cg, pat, set(), set(), nodes_fwd, calls_fwd,
            callsites, method_lines, "", 0, stats, args.max_depth, scope_sigs,
        )
        print(
            f"[calltree] done | {len(nodes_fwd)} nodes | {len(calls_fwd)} edges"
            f" | max depth {stats['max_depth']}",
            file=sys.stderr,
        )
        if not found:
            print(
                f"ERROR: no methods matching '{' | '.join(args.patterns or ['.*'])}'"
                f" reachable from '{args.from_method}'",
                file=sys.stderr,
            )
            sys.exit(1)
        nodes, calls = nodes_fwd, calls_fwd

        if backward:
            metadata = {
                "tool": "calltree",
                "fromClass": args.from_cls,
                "fromMethod": args.from_method,
                "toClass": args.to_cls,
                "toMethod": args.to_method,
            }
        else:
            metadata = {
                "tool": "calltree",
                "entryClass": args.from_cls,
                "entryMethod": args.from_method,
                "root": entry_sig,
            }

    output = {"nodes": nodes, "calls": calls, "metadata": metadata}
    if args.output:
        args.output.write_text(json.dumps(output, indent=2) + "\n")
    else:
        json.dump(output, sys.stdout, indent=2)
        print()


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Update `python/pyproject.toml`**

Replace lines:
```toml
rev-calltree = "rev_calltree:main"
fw-calltree = "fw_calltree:main"
```

With:
```toml
calltree = "calltree:main"
```

The exact replacement in `python/pyproject.toml` (both lines are under `[project.scripts]`):
- Remove: `rev-calltree = "rev_calltree:main"`
- Remove: `fw-calltree = "fw_calltree:main"`
- Add: `calltree = "calltree:main"`

- [ ] **Step 3: Reinstall the package to register the new entry point**

```bash
cd python && uv sync
```

Expected: package re-installed, `calltree` binary now in `.venv/bin/`.

- [ ] **Step 4: Delete old files**

```bash
rm python/fw_calltree.py python/rev_calltree.py \
   python/tests/test_fw_calltree.py python/tests/test_rev_calltree.py
```

- [ ] **Step 5: Run full Python test suite**

```bash
cd python && uv run pytest -v 2>&1 | tail -20
```

Expected: no failures. `test_fw_calltree.py` and `test_rev_calltree.py` are gone; `test_calltree.py` passes.

---

### Task 6: Update E2E tests

Replace `fw-calltree`/`rev-calltree` with `calltree` and rename args in all 8 affected scripts.

**Files:** 8 E2E test scripts (all in `test-fixtures/tests/`)

- [ ] **Step 1: Update `test_frames_backward.sh`**

Replace:
```bash
$UV rev-calltree \
  --call-graph "$OUT/callgraph.json" \
  --to-class com.example.app.JdbcOrderRepository \
  --to-line "$FIND_BY_ID_LINE" \
```
With:
```bash
$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --to-class com.example.app.JdbcOrderRepository \
  --to-method findById \
```

Replace:
```bash
$UV rev-calltree \
  --call-graph "$OUT/callgraph.json" \
  --to-class com.example.app.CovConcreteDao \
  --to-line "$COV_LOOKUP_LINE" \
```
With:
```bash
$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --to-class com.example.app.CovConcreteDao \
  --to-method lookup \
```

Replace:
```bash
    '.metadata.tool == "rev-calltree"' \
```
With:
```bash
    '.metadata.tool == "calltree"' \
```

- [ ] **Step 2: Update `test_frames_bidirectional.sh`**

Replace:
```bash
$UV rev-calltree \
  --call-graph "$OUT/callgraph.json" \
  --from-class com.example.app.OrderController \
  --from-line "$HANDLE_GET_LINE" \
  --to-class com.example.app.JdbcOrderRepository \
  --to-line "$FIND_BY_ID_LINE" \
```
With:
```bash
$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from-class com.example.app.OrderController \
  --from-method handleGet \
  --to-class com.example.app.JdbcOrderRepository \
  --to-method findById \
```

- [ ] **Step 3: Update `test_full_pipeline.sh`**

Replace:
```bash
$UV fw-calltree \
  --callgraph "$OUT/callgraph.json" \
  --class "$ENTRY_CLASS" \
  --method "$ENTRY_METHOD" \
  --pattern 'com\.example' \
  --output "$OUT/fp-fw-calltree.json"
```
With:
```bash
$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from-class "$ENTRY_CLASS" \
  --from-method "$ENTRY_METHOD" \
  --pattern 'com\.example' \
  --output "$OUT/fp-fw-calltree.json"
```

Also replace two assertion label strings (just cosmetic, not assertions):
- `"fw-calltree: nodes present"` → `"calltree: nodes present"`
- `"fw-calltree: calls present"` → `"calltree: calls present"`

- [ ] **Step 4: Update `test_field_provenance.sh`**

Replace:
```bash
$UV fw-calltree \
  --callgraph "$OUT/callgraph.json" \
  --class com.example.app.FieldProvenanceService \
  --method caller \
  --pattern 'com\.example' \
```
With:
```bash
$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from-class com.example.app.FieldProvenanceService \
  --from-method caller \
  --pattern 'com\.example' \
```

- [ ] **Step 5: Update `test_prolog_runner_e2e.sh`**

Replace:
```bash
$UV fw-calltree \
  --callgraph "$OUT/callgraph.json" \
  --class "$ENTRY_CLASS" \
  --method "$ENTRY_METHOD" \
  --pattern 'com\.example' \
  --output "$OUT/pr-fw-calltree.json"
```
With:
```bash
$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from-class "$ENTRY_CLASS" \
  --from-method "$ENTRY_METHOD" \
  --pattern 'com\.example' \
  --output "$OUT/pr-fw-calltree.json"
```

Replace assertion label:
- `"fw-calltree: generated calltree"` → `"calltree: generated calltree"`

- [ ] **Step 6: Update `test_ddg_inter_cfg.sh`**

Two occurrences of `fw-calltree` with `--class`/`--method`:

Replace first:
```bash
$UV fw-calltree \
  --callgraph "$OUT/callgraph.json" \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg 2>/dev/null | tee "$OUT/ddg-inter-cfg.json" > /dev/null
```
With:
```bash
$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from-class com.example.app.OrderService \
  --from-method processOrder \
  --pattern 'com\.example' \
  | $B ddg-inter-cfg 2>/dev/null | tee "$OUT/ddg-inter-cfg.json" > /dev/null
```

Replace second:
```bash
$UV fw-calltree \
  --callgraph "$OUT/callgraph.json" \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
  > "$OUT/fw-calltree.json"
```
With:
```bash
$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from-class com.example.app.OrderService \
  --from-method processOrder \
  --pattern 'com\.example' \
  > "$OUT/fw-calltree.json"
```

(The `.metadata.inputTool == "calltree"` assertion already passes — no change needed.)

- [ ] **Step 7: Update `test_ddg_slice.sh`**

Two occurrences:

Replace first (stdin pipeline):
```bash
$UV fw-calltree \
  --callgraph "$OUT/callgraph.json" \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
```
With:
```bash
$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from-class com.example.app.OrderService \
  --from-method processOrder \
  --pattern 'com\.example' \
```

Replace second (file mode):
```bash
$UV fw-calltree \
  --callgraph "$OUT/callgraph.json" \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
```
With:
```bash
$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from-class com.example.app.OrderService \
  --from-method processOrder \
  --pattern 'com\.example' \
```

- [ ] **Step 8: Update `test_inter_proc_slice.sh`**

Replace:
```bash
$UV fw-calltree \
  --callgraph "$OUT/callgraph.json" \
  --class com.example.app.OrderService \
  --method processOrder \
  --pattern 'com\.example' \
```
With:
```bash
$UV calltree \
  --callgraph "$OUT/callgraph.json" \
  --from-class com.example.app.OrderService \
  --from-method processOrder \
  --pattern 'com\.example' \
```

- [ ] **Step 9: Run E2E suite**

```bash
cd test-fixtures && bash run-e2e.sh 2>&1 | tail -30
```

Expected: all E2E tests pass, 0 failures.

---

### Task 7: Commit

- [ ] **Step 1: Verify clean state**

```bash
git diff --stat
```

Expected: changes to `python/calltree.py` (new), `python/tests/test_calltree.py` (new), `python/pyproject.toml`, 8 E2E scripts, and deletions of 4 files.

- [ ] **Step 2: Run full Python test suite one final time**

```bash
cd python && uv run pytest -v 2>&1 | tail -5
```

Expected: `passed`, 0 failures.

- [ ] **Step 3: Commit**

```bash
git add python/calltree.py python/tests/test_calltree.py python/pyproject.toml \
        test-fixtures/tests/test_frames_backward.sh \
        test-fixtures/tests/test_frames_bidirectional.sh \
        test-fixtures/tests/test_full_pipeline.sh \
        test-fixtures/tests/test_field_provenance.sh \
        test-fixtures/tests/test_prolog_runner_e2e.sh \
        test-fixtures/tests/test_ddg_inter_cfg.sh \
        test-fixtures/tests/test_ddg_slice.sh \
        test-fixtures/tests/test_inter_proc_slice.sh
git add -u python/fw_calltree.py python/rev_calltree.py \
           python/tests/test_fw_calltree.py python/tests/test_rev_calltree.py
git commit -m "feat: merge fw-calltree and rev-calltree into unified calltree command

Replaces fw_calltree.py + rev_calltree.py with calltree.py supporting three
modes: forward DFS (--from-class/--from-method), backward BFS with chain
enumeration (--to-class/--to-method), and bidirectional (backward BFS to
compute reachable set, then constrained forward DFS).

Also fixes a latent bug in fw_calltree._node_entry which read lineStart/lineEnd
(camelCase) but Jackson serializes with SNAKE_CASE (line_start/line_end),
causing all forward calltree nodes to have lineStart=0 from real files.

Replaces --class/--method with --from-class/--from-method; replaces
--to-line/--from-line with --to-method/--from-method (method-name lookup
instead of line-range scan). Entry points fw-calltree and rev-calltree removed;
calltree is the single replacement."
```

---

## Self-Review

**Spec coverage:**
- ✅ Three modes (forward/backward/bidirectional) → Tasks 1–5
- ✅ `find_target_sig` method-name lookup → Task 2
- ✅ `_node_entry` snake_case fix → Task 1
- ✅ `scope_sigs` for bidirectional → Tasks 2, 4
- ✅ `--pattern` in all modes → `build_graph` pat parameter applies to all modes
- ✅ `--max-chains` backward-only → `main()` only passes to `enumerate_chains`
- ✅ `--output` all modes → `main()` writes to file if given
- ✅ Delete old files → Task 5
- ✅ Update pyproject.toml → Task 5
- ✅ Update 8 E2E tests → Task 6
- ✅ E2E as acceptance criterion → Task 6 Step 9

**Placeholder scan:** None found.

**Type consistency:** `build_graph` signature is identical in Tasks 2 and 4 (scope_sigs added in Task 2, tested in Task 4). `find_target_sig(cls, method, all_sigs)` used consistently in Tasks 2 and 5.
