# Branch Condition Indicators Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Annotate path steps with `branchOutcome: "True"/"False"` when traversing branch blocks in a CFG.

**Architecture:** Post-process block paths to look up edge labels from a `(fromBlock, toBlock) -> label` index. No changes to DFS or core path enumeration. Only the assembly layer changes.

**Tech Stack:** Python 3.13+, pytest, existing ftrace pipeline types.

---

### Task 1: Edge-label index builder + intra-procedural branch annotation

**Files:**
- Modify: `python/ftrace_src_flat_paths_assemble.py`
- Modify: `python/tests/test_ftrace_src_flat_paths_assemble.py`

- [ ] **Step 1: Write failing tests for intra-procedural branch annotation**

Add to `TestAssembleIntraPaths` in `python/tests/test_ftrace_src_flat_paths_assemble.py`:

```python
def test_branch_step_has_branch_outcome(self):
    cfg = {
        "class": "com.example.Svc",
        "method": "doWork",
        "methodSignature": "<com.example.Svc: void doWork()>",
        "blocks": [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 20}]},
            {"id": "b2", "stmts": [{"line": 30}]},
        ],
        "edges": [
            {"fromBlock": "b0", "toBlock": "b1", "label": "T"},
            {"fromBlock": "b0", "toBlock": "b2", "label": "F"},
        ],
        "children": [],
    }
    paths = assemble_intra_paths(cfg, 10, 20, ())
    assert len(paths) == 1
    # The last step of b0 (line 10) should have branchOutcome
    assert paths[0][0] == {
        "line": 10,
        "class": "com.example.Svc",
        "source": "",
        "branchOutcome": "True",
    }
    # The step from b1 (line 20, the sink) should NOT have branchOutcome
    assert paths[0][1] == {
        "line": 20,
        "class": "com.example.Svc",
        "source": "",
    }

def test_branch_false_outcome(self):
    cfg = {
        "class": "com.example.Svc",
        "method": "doWork",
        "methodSignature": "<com.example.Svc: void doWork()>",
        "blocks": [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 20}]},
            {"id": "b2", "stmts": [{"line": 30}]},
        ],
        "edges": [
            {"fromBlock": "b0", "toBlock": "b1", "label": "T"},
            {"fromBlock": "b0", "toBlock": "b2", "label": "F"},
        ],
        "children": [],
    }
    paths = assemble_intra_paths(cfg, 10, 30, ())
    assert len(paths) == 1
    assert paths[0][0]["branchOutcome"] == "False"

def test_non_branch_steps_have_no_branch_outcome(self):
    cfg = self._simple_cfg()  # no edge labels
    paths = assemble_intra_paths(cfg, 10, 30, ())
    assert len(paths) == 1
    for step in paths[0]:
        assert "branchOutcome" not in step

def test_diamond_both_branches_labeled(self):
    cfg = {
        "class": "com.example.Svc",
        "method": "doWork",
        "methodSignature": "<com.example.Svc: void doWork()>",
        "blocks": [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 20}]},
            {"id": "b2", "stmts": [{"line": 21}]},
            {"id": "b3", "stmts": [{"line": 30}]},
        ],
        "edges": [
            {"fromBlock": "b0", "toBlock": "b1", "label": "T"},
            {"fromBlock": "b0", "toBlock": "b2", "label": "F"},
            {"fromBlock": "b1", "toBlock": "b3"},
            {"fromBlock": "b2", "toBlock": "b3"},
        ],
        "children": [],
    }
    paths = assemble_intra_paths(cfg, 10, 30, ())
    assert len(paths) == 2
    outcomes = sorted(paths[0][0].get("branchOutcome", ""), paths[1][0].get("branchOutcome", ""))
    assert outcomes == ["False", "True"]
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd python && uv run pytest tests/test_ftrace_src_flat_paths_assemble.py -v -k "branch"`
Expected: FAIL — steps don't have `branchOutcome` key.

- [ ] **Step 3: Implement edge-label index and annotate intra-procedural paths**

In `python/ftrace_src_flat_paths_assemble.py`:

1. Add `_build_edge_label_index`:

```python
_LABEL_MAP = {"T": "True", "F": "False"}

def _build_edge_label_index(
    edges: list[RawBlockEdge],
) -> dict[tuple[str, str], str]:
    """Map (fromBlock, toBlock) -> "True"/"False" for labeled edges."""
    return {
        (e["fromBlock"], e["toBlock"]): _LABEL_MAP[e["label"]]
        for e in edges
        if "label" in e
    }
```

2. Add `_annotate_branch_outcomes`:

```python
def _annotate_branch_outcomes(
    steps: list[dict[str, str | int]],
    block_path: list[str],
    block_index: dict[str, RawBlock],
    edge_labels: dict[tuple[str, str], str],
) -> list[dict[str, str | int]]:
    """Add branchOutcome to steps at block boundaries where a labeled edge was taken."""
    # Build a map: for each block in the path, count how many stmts it contributes
    block_stmt_counts = [
        len(block_index.get(bid, {"id": "", "stmts": []}).get("stmts", []))
        for bid in block_path
    ]
    # Walk block pairs: find the step index of the last stmt in each block
    step_offset = 0
    result = [dict(s) for s in steps]  # shallow copy each step dict
    for i, bid in enumerate(block_path[:-1]):
        last_step_idx = step_offset + block_stmt_counts[i] - 1
        next_bid = block_path[i + 1]
        label = edge_labels.get((bid, next_bid), "")
        if label and 0 <= last_step_idx < len(result):
            result[last_step_idx]["branchOutcome"] = label
        step_offset += block_stmt_counts[i]
    return result
```

Note: This approach uses raw stmt counts, not deduplicated step counts. Since `collect_steps` deduplicates consecutive identical `(line, cls)` pairs, the step count may differ from the raw stmt count. A more robust approach: track which block each step came from during `collect_steps`, or compute last-step-of-block by matching the step's line to the block's last stmt line.

**Revised approach — use block-to-last-line mapping:**

```python
def _annotate_branch_outcomes(
    steps: list[dict[str, str | int]],
    block_path: list[str],
    block_index: dict[str, RawBlock],
    edge_labels: dict[tuple[str, str], str],
) -> list[dict[str, str | int]]:
    """Add branchOutcome to the last step before each block transition with a labeled edge."""
    if not edge_labels:
        return steps

    # For each consecutive block pair with a label, find the last stmt line of the "from" block
    branch_annotations: dict[int, str] = {}
    for from_bid, to_bid in zip(block_path, block_path[1:]):
        label = edge_labels.get((from_bid, to_bid), "")
        if label:
            from_stmts = block_index.get(from_bid, {"id": "", "stmts": []}).get("stmts", [])
            if from_stmts:
                last_line = from_stmts[-1]["line"]
                branch_annotations[last_line] = label

    # Annotate steps whose line matches a branch point
    return [
        {**step, "branchOutcome": branch_annotations[step["line"]]}
        if step["line"] in branch_annotations
        else step
        for step in steps
    ]
```

3. Update `assemble_intra_paths` to build edge labels and call `_annotate_branch_outcomes`:

```python
def assemble_intra_paths(
    cfg: MethodCFG,
    from_line: int,
    to_line: int,
    source_dirs: tuple[Path, ...],
) -> list[list[dict[str, str | int]]]:
    blocks: list[RawBlock] = cfg.get("blocks", [])
    edges = cfg.get("edges", [])
    class_name: str = cfg.get("class", "")

    block_paths = enumerate_block_paths(blocks, edges, from_line, to_line)

    block_index = {b["id"]: b for b in blocks}
    class_file_map = build_class_file_map(source_dirs)
    cache: dict[Path, list[str]] = {}
    edge_labels = _build_edge_label_index(edges)

    return [
        _annotate_branch_outcomes(
            _enrich_steps(
                collect_steps(block_path, block_index, class_name),
                class_file_map,
                cache,
            ),
            block_path,
            block_index,
            edge_labels,
        )
        for block_path in block_paths
    ]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd python && uv run pytest tests/test_ftrace_src_flat_paths_assemble.py -v`
Expected: All tests pass (new branch tests + existing tests unchanged).

- [ ] **Step 5: Commit**

```bash
git add python/ftrace_src_flat_paths_assemble.py python/tests/test_ftrace_src_flat_paths_assemble.py
git commit -m "feat(ftrace-src-flat-paths): add branch outcome indicators to intra-procedural paths"
```

---

### Task 2: Inter-procedural branch annotation

**Files:**
- Modify: `python/ftrace_src_flat_paths_assemble.py`
- Modify: `python/tests/test_ftrace_src_flat_paths_assemble.py`

- [ ] **Step 1: Write failing tests for inter-procedural branch annotation**

Add to `TestAssembleInterPaths` in `python/tests/test_ftrace_src_flat_paths_assemble.py`:

```python
def test_branch_in_parent_has_outcome(self):
    cfg = {
        "class": "com.example.Svc",
        "method": "doWork",
        "methodSignature": "<com.example.Svc: void doWork()>",
        "blocks": [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 20}]},
            {"id": "b2", "stmts": [{"line": 30}]},
        ],
        "edges": [
            {"fromBlock": "b0", "toBlock": "b1", "label": "T"},
            {"fromBlock": "b0", "toBlock": "b2", "label": "F"},
        ],
        "children": [],
    }
    slice_params = {"fromLine": 10, "toLine": 20}
    paths = assemble_inter_paths(cfg, slice_params, ())
    assert len(paths) == 1
    assert paths[0][0]["branchOutcome"] == "True"

def test_branch_in_child_has_outcome(self):
    cfg = {
        "class": "com.example.Svc",
        "method": "doWork",
        "methodSignature": "<com.example.Svc: void doWork()>",
        "blocks": [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 20}]},
        ],
        "edges": [{"fromBlock": "b0", "toBlock": "b1"}],
        "children": [
            {
                "class": "com.example.Child",
                "method": "check",
                "methodSignature": "<com.example.Child: void check()>",
                "callSiteLine": 20,
                "blocks": [
                    {"id": "c0", "stmts": [{"line": 100}]},
                    {"id": "c1", "stmts": [{"line": 110}]},
                    {"id": "c2", "stmts": [{"line": 120}]},
                ],
                "edges": [
                    {"fromBlock": "c0", "toBlock": "c1", "label": "T"},
                    {"fromBlock": "c0", "toBlock": "c2", "label": "F"},
                ],
                "children": [],
            }
        ],
    }
    slice_params = {"fromLine": 10, "toLine": 20}
    paths = assemble_inter_paths(cfg, slice_params, ())
    # Child has a branch at c0→c1 (T) and c0→c2 (F), producing 2 paths
    assert len(paths) == 2
    # Find child steps and check branch outcomes
    child_branch_outcomes = [
        step["branchOutcome"]
        for path in paths
        for step in path
        if step["class"] == "com.example.Child" and "branchOutcome" in step
    ]
    assert sorted(child_branch_outcomes) == ["False", "True"]

def test_inter_non_branch_steps_have_no_branch_outcome(self):
    cfg = {
        "class": "com.example.Svc",
        "method": "doWork",
        "methodSignature": "<com.example.Svc: void doWork()>",
        "blocks": [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 30}]},
        ],
        "edges": [{"fromBlock": "b0", "toBlock": "b1"}],
        "children": [],
    }
    slice_params = {"fromLine": 10, "toLine": 30}
    paths = assemble_inter_paths(cfg, slice_params, ())
    assert len(paths) == 1
    for step in paths[0]:
        assert "branchOutcome" not in step
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd python && uv run pytest tests/test_ftrace_src_flat_paths_assemble.py -v -k "test_branch_in or test_inter_non_branch"`
Expected: FAIL — inter steps don't have `branchOutcome`.

- [ ] **Step 3: Implement branch annotation in `_collect_inter_steps`**

Update `_collect_inter_steps` in `python/ftrace_src_flat_paths_assemble.py` to accept `edge_labels` and annotate branch outcomes. The inter-procedural function builds steps inline (not via `_enrich_steps`), so annotation happens differently: after building all steps for a block path, annotate using the same `(from_bid, to_bid)` lookup.

```python
def _collect_inter_steps(
    cfg: MethodCFG,
    block_path: list[str],
    block_index: dict[str, RawBlock],
    class_file_map: dict[str, Path],
    cache: dict[Path, list[str]],
    edge_labels: dict[tuple[str, str], str],
) -> list[dict[str, str | int]]:
    """Collect steps for a block path, recursing into children at call sites."""
    class_name: str = cfg.get("class", "")
    children: list[MethodCFG] = cfg.get("children", [])
    result: list[dict[str, str | int]] = []

    # Pre-compute branch annotations for this block path
    branch_at_line: dict[int, str] = {}
    for from_bid, to_bid in zip(block_path, block_path[1:]):
        label = edge_labels.get((from_bid, to_bid), "")
        if label:
            from_stmts = block_index.get(from_bid, {"id": "", "stmts": []}).get("stmts", [])
            if from_stmts:
                branch_at_line[from_stmts[-1]["line"]] = label

    for block_id in block_path:
        block = block_index.get(block_id, {"id": "", "stmts": []})
        for stmt in block.get("stmts", []):
            line = stmt["line"]
            step = PathStep(line=line, cls=class_name)
            # Deduplicate consecutive
            if (
                result
                and result[-1]["line"] == step.line
                and result[-1]["class"] == step.cls
            ):
                continue
            step_dict: dict[str, str | int] = {
                "line": step.line,
                "class": step.cls,
                "source": read_source_line(
                    class_file_map.get(step.cls, Path("")), step.line, cache
                ),
            }
            if step.line in branch_at_line:
                step_dict["branchOutcome"] = branch_at_line[step.line]
            result.append(step_dict)
            # Recurse into children at this call site line
            for child in _child_at_line(children, line):
                child_blocks: list[RawBlock] = child.get("blocks", [])
                if child_blocks:
                    child_block_index = {b["id"]: b for b in child_blocks}
                    child_block_ids = [b["id"] for b in child_blocks]
                    child_edge_labels = _build_edge_label_index(
                        child.get("edges", [])
                    )
                    child_steps = _collect_inter_steps(
                        child,
                        child_block_ids,
                        child_block_index,
                        class_file_map,
                        cache,
                        child_edge_labels,
                    )
                    result.extend(child_steps)

    return result
```

Update `assemble_inter_paths` to pass `edge_labels`:

```python
def assemble_inter_paths(
    cfg: MethodCFG,
    slice_params: dict[str, str | int],
    source_dirs: tuple[Path, ...],
) -> list[list[dict[str, str | int]]]:
    blocks: list[RawBlock] = cfg.get("blocks", [])
    edges = cfg.get("edges", [])
    from_line = int(slice_params.get("fromLine", 0))
    to_line = int(slice_params.get("toLine", 0))

    block_paths = enumerate_block_paths(blocks, edges, from_line, to_line)

    block_index = {b["id"]: b for b in blocks}
    class_file_map = build_class_file_map(source_dirs)
    cache: dict[Path, list[str]] = {}
    edge_labels = _build_edge_label_index(edges)

    return [
        _collect_inter_steps(cfg, block_path, block_index, class_file_map, cache, edge_labels)
        for block_path in block_paths
    ]
```

- [ ] **Step 4: Run all tests to verify they pass**

Run: `cd python && uv run pytest tests/test_ftrace_src_flat_paths_assemble.py -v`
Expected: All tests pass (new inter-procedural branch tests + all existing tests).

- [ ] **Step 5: Commit**

```bash
git add python/ftrace_src_flat_paths_assemble.py python/tests/test_ftrace_src_flat_paths_assemble.py
git commit -m "feat(ftrace-src-flat-paths): add branch outcome indicators to inter-procedural paths"
```

---

### Task 3: Verify full test suite and existing E2E tests

**Files:** None modified (verification only).

- [ ] **Step 1: Run full Python test suite**

Run: `cd python && uv run pytest -v`
Expected: All tests pass.

- [ ] **Step 2: Run E2E tests**

Run: `cd test-fixtures && bash run-e2e.sh`
Expected: All E2E tests pass.

- [ ] **Step 3: Manual smoke test with real data**

Run the tool against real sliced data to verify branch outcomes appear in output:

```bash
cd /home/dev/code/java-bytecode-tools
uv --directory python run ftrace-src-flat-paths \
  --source-dir "$(pwd)/test-fixtures/src" \
  --input /tmp/intra-slice-out.json \
  | python -m json.tool | head -40
```

Inspect output to confirm `branchOutcome` fields appear on branch steps and are absent on non-branch steps.
