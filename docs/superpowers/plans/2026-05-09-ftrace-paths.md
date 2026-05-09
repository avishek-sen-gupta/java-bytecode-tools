# ftrace-src-flat-paths Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a CFG path enumeration tool that reads sliced trace output and emits all source-to-sink execution paths as `(line, class, source_text)` step sequences for LLM-based test generation.

**Architecture:** Pure-functional core with three composable layers: (1) source enrichment builds a class→file map and caches source lines, (2) DFS path enumeration walks the CFG collecting `(line, class)` steps, (3) CLI reads envelope, orchestrates enrichment + enumeration, writes JSON. Inter-procedural paths recurse into children at call sites.

**Tech Stack:** Python 3.13+, pytest, existing ftrace pipeline types

**Spec:** `docs/superpowers/specs/2026-05-09-ftrace-paths-design.md`

---

### Task 1: Source enrichment — class-to-file mapping and line reading

**Files:**
- Create: `python/ftrace_source.py`
- Test: `python/tests/test_ftrace_source.py`

- [ ] **Step 1: Write the failing tests for `build_class_file_map`**

Create `python/tests/test_ftrace_source.py`:

```python
"""Tests for ftrace_source module — source enrichment utilities."""

from pathlib import Path

from ftrace_source import build_class_file_map, read_source_line


class TestBuildClassFileMap:
    def test_simple_class(self, tmp_path: Path):
        # com/example/Foo.java → com.example.Foo
        pkg_dir = tmp_path / "com" / "example"
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "Foo.java").write_text("class Foo {}")
        result = build_class_file_map((tmp_path,))
        assert result["com.example.Foo"] == pkg_dir / "Foo.java"

    def test_default_package(self, tmp_path: Path):
        (tmp_path / "Main.java").write_text("class Main {}")
        result = build_class_file_map((tmp_path,))
        assert result["Main"] == tmp_path / "Main.java"

    def test_multiple_source_dirs(self, tmp_path: Path):
        dir_a = tmp_path / "a" / "com" / "example"
        dir_a.mkdir(parents=True)
        (dir_a / "A.java").write_text("class A {}")

        dir_b = tmp_path / "b" / "org" / "other"
        dir_b.mkdir(parents=True)
        (dir_b / "B.java").write_text("class B {}")

        result = build_class_file_map((tmp_path / "a", tmp_path / "b"))
        assert result["com.example.A"] == dir_a / "A.java"
        assert result["org.other.B"] == dir_b / "B.java"

    def test_inner_class_resolves_to_outer_file(self, tmp_path: Path):
        pkg_dir = tmp_path / "com" / "example"
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "Outer.java").write_text("class Outer { class Inner {} }")
        result = build_class_file_map((tmp_path,))
        # Inner class com.example.Outer$Inner is not a .java file,
        # but the map should contain the outer class
        assert result["com.example.Outer"] == pkg_dir / "Outer.java"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd python && uv run pytest tests/test_ftrace_source.py::TestBuildClassFileMap -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'ftrace_source'`

- [ ] **Step 3: Implement `build_class_file_map`**

Create `python/ftrace_source.py`:

```python
"""Source enrichment utilities for ftrace-src-flat-paths.

Provides class-to-file mapping and cached source line reading.
"""

from pathlib import Path


def build_class_file_map(source_dirs: tuple[Path, ...]) -> dict[str, Path]:
    """Build a mapping from fully-qualified class name to .java file path.

    Scans each source directory for .java files and derives the class name
    from the relative path (e.g., com/example/Foo.java → com.example.Foo).
    """
    return {
        ".".join(java_file.relative_to(source_dir).with_suffix("").parts): java_file
        for source_dir in source_dirs
        for java_file in source_dir.rglob("*.java")
    }


def read_source_line(file_path: Path, line: int, cache: dict[Path, list[str]]) -> str:
    """Read a specific line from a source file, using cache.

    Returns empty string if file not found or line out of range.
    """
    if file_path not in cache:
        try:
            cache[file_path] = file_path.read_text().splitlines()
        except (OSError, UnicodeDecodeError):
            cache[file_path] = []
    lines = cache[file_path]
    return lines[line - 1].strip() if 0 < line <= len(lines) else ""
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd python && uv run pytest tests/test_ftrace_source.py::TestBuildClassFileMap -v`
Expected: ALL PASS

- [ ] **Step 5: Write the failing tests for `read_source_line`**

Add to `python/tests/test_ftrace_source.py`:

```python
class TestReadSourceLine:
    def test_reads_correct_line(self, tmp_path: Path):
        f = tmp_path / "Foo.java"
        f.write_text("line1\nline2\nline3\n")
        cache: dict[Path, list[str]] = {}
        assert read_source_line(f, 2, cache) == "line2"

    def test_caches_file_contents(self, tmp_path: Path):
        f = tmp_path / "Foo.java"
        f.write_text("line1\nline2\n")
        cache: dict[Path, list[str]] = {}
        read_source_line(f, 1, cache)
        assert f in cache
        # Second call uses cache (even if file changed)
        f.write_text("changed\n")
        assert read_source_line(f, 1, cache) == "line1"

    def test_missing_file_returns_empty(self):
        cache: dict[Path, list[str]] = {}
        assert read_source_line(Path("/nonexistent/Foo.java"), 1, cache) == ""

    def test_line_out_of_range_returns_empty(self, tmp_path: Path):
        f = tmp_path / "Foo.java"
        f.write_text("only one line\n")
        cache: dict[Path, list[str]] = {}
        assert read_source_line(f, 99, cache) == ""

    def test_strips_whitespace(self, tmp_path: Path):
        f = tmp_path / "Foo.java"
        f.write_text("    indented line;\n")
        cache: dict[Path, list[str]] = {}
        assert read_source_line(f, 1, cache) == "indented line;"
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd python && uv run pytest tests/test_ftrace_source.py -v`
Expected: ALL PASS (implementation already handles these cases)

- [ ] **Step 7: Commit**

```bash
git add python/ftrace_source.py python/tests/test_ftrace_source.py
git commit -m "feat(ftrace-src-flat-paths): add source enrichment utilities"
```

---

### Task 2: DFS path enumeration — intra-procedural

**Files:**
- Create: `python/ftrace_src_flat_paths_core.py`
- Test: `python/tests/test_ftrace_src_flat_paths_core.py`

- [ ] **Step 1: Write the failing tests for `find_blocks_containing_line`**

Create `python/tests/test_ftrace_src_flat_paths_core.py`:

```python
"""Tests for ftrace_src_flat_paths_core — DFS path enumeration."""

from ftrace_src_flat_paths_core import find_blocks_containing_line, enumerate_block_paths


class TestFindBlocksContainingLine:
    def test_finds_matching_block(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}, {"line": 11}]},
            {"id": "b1", "stmts": [{"line": 20}]},
        ]
        assert find_blocks_containing_line(blocks, 10) == frozenset({"b0"})

    def test_returns_multiple_blocks(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 10}]},
        ]
        assert find_blocks_containing_line(blocks, 10) == frozenset({"b0", "b1"})

    def test_no_match_returns_empty(self):
        blocks = [{"id": "b0", "stmts": [{"line": 10}]}]
        assert find_blocks_containing_line(blocks, 99) == frozenset()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd python && uv run pytest tests/test_ftrace_src_flat_paths_core.py::TestFindBlocksContainingLine -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'ftrace_src_flat_paths_core'`

- [ ] **Step 3: Implement `find_blocks_containing_line` and `enumerate_block_paths`**

Create `python/ftrace_src_flat_paths_core.py`:

```python
"""Core DFS path enumeration for CFG blocks.

Pure functions for finding paths through a control flow graph,
from source blocks to sink blocks, with block-visit-once cycle handling.
"""

from ftrace_types import RawBlock, RawBlockEdge


def find_blocks_containing_line(blocks: list[RawBlock], line: int) -> frozenset[str]:
    """Return IDs of blocks whose stmts contain the given source line."""
    return frozenset(
        block["id"]
        for block in blocks
        if any(stmt["line"] == line for stmt in block.get("stmts", []))
    )


def _adjacency(edges: list[RawBlockEdge]) -> dict[str, list[str]]:
    """Build block ID → [successor block IDs] adjacency list."""
    adj: dict[str, list[str]] = {}
    for edge in edges:
        adj.setdefault(edge["fromBlock"], []).append(edge["toBlock"])
    return adj


def _dfs(
    block_id: str,
    sink_ids: frozenset[str],
    adj: dict[str, list[str]],
    visited: frozenset[str],
) -> list[list[str]]:
    """DFS from block_id to any sink, returning all paths as block ID lists."""
    if block_id in sink_ids:
        return [[block_id]]
    return [
        [block_id, *tail]
        for successor in adj.get(block_id, [])
        if successor not in visited
        for tail in _dfs(successor, sink_ids, adj, visited | {successor})
    ]


def enumerate_block_paths(
    blocks: list[RawBlock],
    edges: list[RawBlockEdge],
    source_line: int,
    sink_line: int,
) -> list[list[str]]:
    """Enumerate all block-ID paths from source_line blocks to sink_line blocks.

    Each path visits each block at most once (cycle handling).
    Returns a list of paths, where each path is a list of block IDs.
    """
    source_ids = find_blocks_containing_line(blocks, source_line)
    sink_ids = find_blocks_containing_line(blocks, sink_line)
    adj = _adjacency(edges)
    return [
        path
        for src in sorted(source_ids)
        for path in _dfs(src, sink_ids, adj, frozenset({src}))
    ]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd python && uv run pytest tests/test_ftrace_src_flat_paths_core.py::TestFindBlocksContainingLine -v`
Expected: ALL PASS

- [ ] **Step 5: Write the failing tests for `enumerate_block_paths`**

Add to `python/tests/test_ftrace_src_flat_paths_core.py`:

```python
class TestEnumerateBlockPaths:
    def test_linear_path(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 20}]},
            {"id": "b2", "stmts": [{"line": 30}]},
        ]
        edges = [
            {"fromBlock": "b0", "toBlock": "b1"},
            {"fromBlock": "b1", "toBlock": "b2"},
        ]
        paths = enumerate_block_paths(blocks, edges, 10, 30)
        assert paths == [["b0", "b1", "b2"]]

    def test_diamond_produces_two_paths(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 20}]},
            {"id": "b2", "stmts": [{"line": 21}]},
            {"id": "b3", "stmts": [{"line": 30}]},
        ]
        edges = [
            {"fromBlock": "b0", "toBlock": "b1"},
            {"fromBlock": "b0", "toBlock": "b2"},
            {"fromBlock": "b1", "toBlock": "b3"},
            {"fromBlock": "b2", "toBlock": "b3"},
        ]
        paths = enumerate_block_paths(blocks, edges, 10, 30)
        assert len(paths) == 2
        assert ["b0", "b1", "b3"] in paths
        assert ["b0", "b2", "b3"] in paths

    def test_cycle_terminates(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 20}]},
            {"id": "b2", "stmts": [{"line": 30}]},
        ]
        edges = [
            {"fromBlock": "b0", "toBlock": "b1"},
            {"fromBlock": "b1", "toBlock": "b0"},  # back-edge
            {"fromBlock": "b1", "toBlock": "b2"},
        ]
        paths = enumerate_block_paths(blocks, edges, 10, 30)
        assert paths == [["b0", "b1", "b2"]]

    def test_no_path_returns_empty(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 30}]},
        ]
        edges: list[dict] = []  # no edges
        paths = enumerate_block_paths(blocks, edges, 10, 30)
        assert paths == []

    def test_source_is_sink(self):
        blocks = [{"id": "b0", "stmts": [{"line": 10}, {"line": 30}]}]
        edges: list[dict] = []
        paths = enumerate_block_paths(blocks, edges, 10, 30)
        # Source block IS the sink block → single path of one block
        assert paths == [["b0"]]
```

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd python && uv run pytest tests/test_ftrace_src_flat_paths_core.py -v`
Expected: ALL PASS

- [ ] **Step 7: Commit**

```bash
git add python/ftrace_src_flat_paths_core.py python/tests/test_ftrace_src_flat_paths_core.py
git commit -m "feat(ftrace-src-flat-paths): add DFS path enumeration for CFG blocks"
```

---

### Task 3: Step collection — blocks to `(line, class)` steps with deduplication

**Files:**
- Modify: `python/ftrace_src_flat_paths_core.py`
- Test: `python/tests/test_ftrace_src_flat_paths_core.py`

- [ ] **Step 1: Write the failing tests for `collect_steps`**

Add to `python/tests/test_ftrace_src_flat_paths_core.py`:

```python
from ftrace_src_flat_paths_core import collect_steps, PathStep


class TestCollectSteps:
    def test_collects_lines_from_blocks(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}, {"line": 11}]},
            {"id": "b1", "stmts": [{"line": 20}]},
        ]
        block_index = {b["id"]: b for b in blocks}
        steps = collect_steps(["b0", "b1"], block_index, "com.example.Foo")
        assert steps == [
            PathStep(line=10, cls="com.example.Foo"),
            PathStep(line=11, cls="com.example.Foo"),
            PathStep(line=20, cls="com.example.Foo"),
        ]

    def test_deduplicates_consecutive(self):
        blocks = [
            {"id": "b0", "stmts": [{"line": 10}]},
            {"id": "b1", "stmts": [{"line": 10}]},  # same line
            {"id": "b2", "stmts": [{"line": 20}]},
        ]
        block_index = {b["id"]: b for b in blocks}
        steps = collect_steps(["b0", "b1", "b2"], block_index, "com.example.Foo")
        assert steps == [
            PathStep(line=10, cls="com.example.Foo"),
            PathStep(line=20, cls="com.example.Foo"),
        ]

    def test_same_line_different_class_not_deduplicated(self):
        blocks_a = [{"id": "b0", "stmts": [{"line": 10}]}]
        blocks_b = [{"id": "b1", "stmts": [{"line": 10}]}]
        block_index = {b["id"]: b for b in blocks_a + blocks_b}
        # Simulate two method contexts by collecting and concatenating
        steps_a = collect_steps(["b0"], block_index, "com.example.A")
        steps_b = collect_steps(["b1"], block_index, "com.example.B")
        combined = steps_a + steps_b
        assert len(combined) == 2
        assert combined[0].cls == "com.example.A"
        assert combined[1].cls == "com.example.B"

    def test_does_not_mutate_input(self):
        blocks = [{"id": "b0", "stmts": [{"line": 10}]}]
        block_index = {b["id"]: b for b in blocks}
        original_keys = set(block_index.keys())
        collect_steps(["b0"], block_index, "com.example.Foo")
        assert set(block_index.keys()) == original_keys
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd python && uv run pytest tests/test_ftrace_src_flat_paths_core.py::TestCollectSteps -v`
Expected: FAIL with `ImportError: cannot import name 'collect_steps'`

- [ ] **Step 3: Implement `PathStep` and `collect_steps`**

Add to `python/ftrace_src_flat_paths_core.py` (at the top, after imports):

```python
from dataclasses import dataclass


@dataclass(frozen=True)
class PathStep:
    """A single step in an execution path: source line + owning class."""

    line: int
    cls: str
```

Add the function after `enumerate_block_paths`:

```python
def collect_steps(
    block_ids: list[str],
    block_index: dict[str, RawBlock],
    class_name: str,
) -> list[PathStep]:
    """Collect (line, class) steps from a sequence of block IDs, deduplicating consecutive identical steps."""
    raw_steps = [
        PathStep(line=stmt["line"], cls=class_name)
        for block_id in block_ids
        for stmt in block_index.get(block_id, {"id": "", "stmts": []}).get("stmts", [])
    ]
    return [
        step
        for i, step in enumerate(raw_steps)
        if i == 0 or step != raw_steps[i - 1]
    ]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd python && uv run pytest tests/test_ftrace_src_flat_paths_core.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add python/ftrace_src_flat_paths_core.py python/tests/test_ftrace_src_flat_paths_core.py
git commit -m "feat(ftrace-src-flat-paths): add step collection with deduplication"
```

---

### Task 4: Intra-procedural path assembly — end-to-end from MethodCFG to enriched paths

**Files:**
- Create: `python/ftrace_src_flat_paths_assemble.py`
- Test: `python/tests/test_ftrace_src_flat_paths_assemble.py`

- [ ] **Step 1: Write the failing tests for `assemble_intra_paths`**

Create `python/tests/test_ftrace_src_flat_paths_assemble.py`:

```python
"""Tests for ftrace_src_flat_paths_assemble — path assembly from MethodCFG to enriched output."""

from pathlib import Path

from ftrace_src_flat_paths_assemble import assemble_intra_paths


class TestAssembleIntraPaths:
    def _simple_cfg(self) -> dict:
        return {
            "class": "com.example.Svc",
            "method": "doWork",
            "methodSignature": "<com.example.Svc: void doWork()>",
            "blocks": [
                {"id": "b0", "stmts": [{"line": 10}, {"line": 11}]},
                {"id": "b1", "stmts": [{"line": 20}]},
                {"id": "b2", "stmts": [{"line": 30}]},
            ],
            "edges": [
                {"fromBlock": "b0", "toBlock": "b1"},
                {"fromBlock": "b1", "toBlock": "b2"},
            ],
            "children": [],
        }

    def test_linear_path_produces_correct_steps(self, tmp_path: Path):
        # Write a source file
        pkg_dir = tmp_path / "com" / "example"
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "Svc.java").write_text(
            "\n".join(
                [
                    *[""] * 9,        # lines 1-9 blank
                    "Order o = new Order();",   # line 10
                    "validate(o);",             # line 11
                    *[""] * 8,        # lines 12-19 blank
                    "repo.save(o);",            # line 20
                    *[""] * 9,        # lines 21-29 blank
                    "return o;",                # line 30
                ]
            )
        )
        cfg = self._simple_cfg()
        paths = assemble_intra_paths(cfg, 10, 30, (tmp_path,))
        assert len(paths) == 1
        steps = paths[0]
        assert len(steps) == 4
        assert steps[0] == {"line": 10, "class": "com.example.Svc", "source": "Order o = new Order();"}
        assert steps[1] == {"line": 11, "class": "com.example.Svc", "source": "validate(o);"}
        assert steps[2] == {"line": 20, "class": "com.example.Svc", "source": "repo.save(o);"}
        assert steps[3] == {"line": 30, "class": "com.example.Svc", "source": "return o;"}

    def test_missing_source_returns_empty_string(self):
        cfg = self._simple_cfg()
        # No source dirs → no source files
        paths = assemble_intra_paths(cfg, 10, 30, ())
        assert len(paths) == 1
        assert all(step["source"] == "" for step in paths[0])

    def test_diamond_produces_two_paths(self, tmp_path: Path):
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
                {"fromBlock": "b0", "toBlock": "b1"},
                {"fromBlock": "b0", "toBlock": "b2"},
                {"fromBlock": "b1", "toBlock": "b3"},
                {"fromBlock": "b2", "toBlock": "b3"},
            ],
            "children": [],
        }
        paths = assemble_intra_paths(cfg, 10, 30, ())
        assert len(paths) == 2

    def test_does_not_mutate_input(self):
        cfg = self._simple_cfg()
        import copy
        original = copy.deepcopy(cfg)
        assemble_intra_paths(cfg, 10, 30, ())
        assert cfg == original
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd python && uv run pytest tests/test_ftrace_src_flat_paths_assemble.py::TestAssembleIntraPaths -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'ftrace_src_flat_paths_assemble'`

- [ ] **Step 3: Implement `assemble_intra_paths`**

Create `python/ftrace_src_flat_paths_assemble.py`:

```python
"""Path assembly — combines DFS enumeration with source enrichment.

Converts MethodCFG + source directories into enriched path step dicts
ready for JSON serialization.
"""

from pathlib import Path

from ftrace_src_flat_paths_core import PathStep, collect_steps, enumerate_block_paths
from ftrace_source import build_class_file_map, read_source_line
from ftrace_types import MethodCFG, RawBlock


def _enrich_steps(
    steps: list[PathStep],
    class_file_map: dict[str, Path],
    cache: dict[Path, list[str]],
) -> list[dict[str, str | int]]:
    """Convert PathSteps to output dicts with source text."""
    return [
        {
            "line": step.line,
            "class": step.cls,
            "source": read_source_line(
                class_file_map.get(step.cls, Path("")), step.line, cache
            ),
        }
        for step in steps
    ]


def assemble_intra_paths(
    cfg: MethodCFG,
    from_line: int,
    to_line: int,
    source_dirs: tuple[Path, ...],
) -> list[list[dict[str, str | int]]]:
    """Assemble all source-to-sink paths through a single method's CFG.

    Returns a list of paths, each path being a list of step dicts:
    {"line": int, "class": str, "source": str}
    """
    blocks: list[RawBlock] = cfg.get("blocks", [])
    edges = cfg.get("edges", [])
    class_name: str = cfg.get("class", "")

    block_paths = enumerate_block_paths(blocks, edges, from_line, to_line)

    block_index = {b["id"]: b for b in blocks}
    class_file_map = build_class_file_map(source_dirs)
    cache: dict[Path, list[str]] = {}

    return [
        _enrich_steps(
            collect_steps(block_path, block_index, class_name),
            class_file_map,
            cache,
        )
        for block_path in block_paths
    ]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd python && uv run pytest tests/test_ftrace_src_flat_paths_assemble.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add python/ftrace_src_flat_paths_assemble.py python/tests/test_ftrace_src_flat_paths_assemble.py
git commit -m "feat(ftrace-src-flat-paths): add intra-procedural path assembly with source enrichment"
```

---

### Task 5: Inter-procedural path assembly — recurse into children at call sites

**Files:**
- Modify: `python/ftrace_src_flat_paths_assemble.py`
- Test: `python/tests/test_ftrace_src_flat_paths_assemble.py`

- [ ] **Step 1: Write the failing tests for `assemble_inter_paths`**

Add to `python/tests/test_ftrace_src_flat_paths_assemble.py`:

```python
from ftrace_src_flat_paths_assemble import assemble_inter_paths


class TestAssembleInterPaths:
    def test_recurses_into_child_at_call_site(self):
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
                {"fromBlock": "b0", "toBlock": "b1"},
                {"fromBlock": "b1", "toBlock": "b2"},
            ],
            "children": [
                {
                    "class": "com.example.Repo",
                    "method": "save",
                    "methodSignature": "<com.example.Repo: void save()>",
                    "callSiteLine": 20,
                    "blocks": [
                        {"id": "c0", "stmts": [{"line": 100}]},
                        {"id": "c1", "stmts": [{"line": 110}]},
                    ],
                    "edges": [{"fromBlock": "c0", "toBlock": "c1"}],
                    "children": [],
                }
            ],
        }
        slice_params = {"fromLine": 10, "toLine": 30}
        paths = assemble_inter_paths(cfg, slice_params, ())
        assert len(paths) == 1
        # Steps should include parent + child inline
        classes = [step["class"] for step in paths[0]]
        assert "com.example.Svc" in classes
        assert "com.example.Repo" in classes

    def test_no_children_same_as_intra(self):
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
        assert all(step["class"] == "com.example.Svc" for step in paths[0])

    def test_child_with_ref_marker_skipped(self):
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
                    "class": "com.example.Ref",
                    "method": "refMethod",
                    "methodSignature": "<com.example.Ref: void refMethod()>",
                    "callSiteLine": 20,
                    "ref": True,
                    "blocks": [],
                    "edges": [],
                    "children": [],
                }
            ],
        }
        slice_params = {"fromLine": 10, "toLine": 20}
        paths = assemble_inter_paths(cfg, slice_params, ())
        assert len(paths) == 1
        # Ref child should not contribute steps
        assert all(step["class"] == "com.example.Svc" for step in paths[0])

    def test_does_not_mutate_input(self):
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
        import copy
        original = copy.deepcopy(cfg)
        assemble_inter_paths(cfg, {"fromLine": 10, "toLine": 30}, ())
        assert cfg == original
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd python && uv run pytest tests/test_ftrace_src_flat_paths_assemble.py::TestAssembleInterPaths -v`
Expected: FAIL with `ImportError: cannot import name 'assemble_inter_paths'`

- [ ] **Step 3: Implement `assemble_inter_paths`**

Add to `python/ftrace_src_flat_paths_assemble.py`:

```python
def _child_at_line(children: list[MethodCFG], line: int) -> list[MethodCFG]:
    """Return children whose callSiteLine matches line, excluding ref/cycle/filtered markers."""
    return [
        child
        for child in children
        if child.get("callSiteLine", -1) == line
        and not child.get("ref", False)
        and not child.get("cycle", False)
        and not child.get("filtered", False)
    ]


def _collect_inter_steps(
    cfg: MethodCFG,
    block_path: list[str],
    block_index: dict[str, RawBlock],
    class_file_map: dict[str, Path],
    cache: dict[Path, list[str]],
) -> list[dict[str, str | int]]:
    """Collect steps for a block path, recursing into children at call sites."""
    class_name: str = cfg.get("class", "")
    children: list[MethodCFG] = cfg.get("children", [])
    result: list[dict[str, str | int]] = []

    for block_id in block_path:
        block = block_index.get(block_id, {"id": "", "stmts": []})
        for stmt in block.get("stmts", []):
            line = stmt["line"]
            step = PathStep(line=line, cls=class_name)
            # Deduplicate consecutive
            if result and result[-1]["line"] == step.line and result[-1]["class"] == step.cls:
                continue
            result.append({
                "line": step.line,
                "class": step.cls,
                "source": read_source_line(
                    class_file_map.get(step.cls, Path("")), step.line, cache
                ),
            })
            # Recurse into children at this call site line
            for child in _child_at_line(children, line):
                child_blocks: list[RawBlock] = child.get("blocks", [])
                child_edges = child.get("edges", [])
                if child_blocks:
                    child_class: str = child.get("class", "")
                    child_block_index = {b["id"]: b for b in child_blocks}
                    # All blocks in child are part of the path (child is already sliced)
                    child_block_ids = [b["id"] for b in child_blocks]
                    child_steps = _collect_inter_steps(
                        child, child_block_ids, child_block_index,
                        class_file_map, cache,
                    )
                    result.extend(child_steps)

    return result


def assemble_inter_paths(
    cfg: MethodCFG,
    slice_params: dict[str, str | int],
    source_dirs: tuple[Path, ...],
) -> list[list[dict[str, str | int]]]:
    """Assemble all source-to-sink paths, recursing into children at call sites.

    For inter-slice output where children represent called methods.
    """
    blocks: list[RawBlock] = cfg.get("blocks", [])
    edges = cfg.get("edges", [])
    from_line = int(slice_params.get("fromLine", 0))
    to_line = int(slice_params.get("toLine", 0))

    block_paths = enumerate_block_paths(blocks, edges, from_line, to_line)

    block_index = {b["id"]: b for b in blocks}
    class_file_map = build_class_file_map(source_dirs)
    cache: dict[Path, list[str]] = {}

    return [
        _collect_inter_steps(cfg, block_path, block_index, class_file_map, cache)
        for block_path in block_paths
    ]
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd python && uv run pytest tests/test_ftrace_src_flat_paths_assemble.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add python/ftrace_src_flat_paths_assemble.py python/tests/test_ftrace_src_flat_paths_assemble.py
git commit -m "feat(ftrace-src-flat-paths): add inter-procedural path assembly with child recursion"
```

---

### Task 6: CLI entry point and pyproject.toml registration

**Files:**
- Create: `python/ftrace_src_flat_paths.py`
- Modify: `python/pyproject.toml:12` (add script entry)
- Test: `python/tests/test_ftrace_src_flat_paths.py`

- [ ] **Step 1: Write the failing integration test**

Create `python/tests/test_ftrace_src_flat_paths.py`:

```python
"""Integration tests for ftrace-src-flat-paths CLI."""

import json
import subprocess
import sys
from pathlib import Path


class TestFtracePathsCLI:
    def _run(self, args: list[str], input_json: dict, cwd: str = ".") -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "ftrace_src_flat_paths", *args],
            input=json.dumps(input_json),
            capture_output=True,
            text=True,
            cwd=cwd,
        )

    def _envelope(self, tmp_path: Path) -> dict:
        # Write source file
        pkg_dir = tmp_path / "com" / "example"
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "Svc.java").write_text(
            "\n".join(
                [
                    *[""] * 9,
                    "Order o = new Order();",  # line 10
                    "validate(o);",            # line 11
                    *[""] * 8,
                    "repo.save(o);",           # line 20
                    *[""] * 9,
                    "return o;",               # line 30
                ]
            )
        )
        return {
            "sliceParams": {
                "fromClass": "com.example.Svc",
                "fromLine": 10,
                "toClass": "com.example.Svc",
                "toLine": 30,
            },
            "trace": {
                "class": "com.example.Svc",
                "method": "doWork",
                "methodSignature": "<com.example.Svc: void doWork()>",
                "blocks": [
                    {"id": "b0", "stmts": [{"line": 10}, {"line": 11}]},
                    {"id": "b1", "stmts": [{"line": 20}]},
                    {"id": "b2", "stmts": [{"line": 30}]},
                ],
                "edges": [
                    {"fromBlock": "b0", "toBlock": "b1"},
                    {"fromBlock": "b1", "toBlock": "b2"},
                ],
                "children": [],
            },
            "refIndex": {},
        }

    def test_outputs_valid_json_with_paths(self, tmp_path: Path):
        envelope = self._envelope(tmp_path)
        result = self._run(["--source-dir", str(tmp_path)], envelope)
        assert result.returncode == 0, result.stderr
        output = json.loads(result.stdout)
        assert "paths" in output
        assert "sliceParams" in output
        assert len(output["paths"]) == 1
        assert len(output["paths"][0]["steps"]) == 4

    def test_source_enrichment(self, tmp_path: Path):
        envelope = self._envelope(tmp_path)
        result = self._run(["--source-dir", str(tmp_path)], envelope)
        output = json.loads(result.stdout)
        steps = output["paths"][0]["steps"]
        assert steps[0]["source"] == "Order o = new Order();"
        assert steps[3]["source"] == "return o;"

    def test_missing_slice_params_exits_1(self):
        envelope = {"trace": {"blocks": [], "edges": []}, "refIndex": {}}
        result = self._run(["--source-dir", "/tmp"], envelope)
        assert result.returncode == 1
        assert "sliceParams" in result.stderr

    def test_no_source_dir_exits_1(self):
        envelope = {
            "sliceParams": {"fromLine": 10, "toLine": 30},
            "trace": {"blocks": [], "edges": []},
            "refIndex": {},
        }
        result = self._run([], envelope)
        assert result.returncode != 0

    def test_output_to_file(self, tmp_path: Path):
        envelope = self._envelope(tmp_path)
        out_file = tmp_path / "out.json"
        result = self._run(
            ["--source-dir", str(tmp_path), "--output", str(out_file)],
            envelope,
        )
        assert result.returncode == 0, result.stderr
        output = json.loads(out_file.read_text())
        assert "paths" in output
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd python && uv run pytest tests/test_ftrace_src_flat_paths.py -v`
Expected: FAIL with `ModuleNotFoundError` or similar

- [ ] **Step 3: Implement the CLI**

Create `python/ftrace_src_flat_paths.py`:

```python
"""CLI entry point for ftrace-src-flat-paths — CFG path enumeration tool.

Usage:
    ftrace-src-flat-paths --source-root ./project [--input file.json] [--output file.json]
    ftrace-src-flat-paths --source-dir src/main/java [--input file.json] [--output file.json]

Reads a SlicedTrace envelope (from ftrace-inter-slice or ftrace-intra-slice),
enumerates all source-to-sink execution paths, and outputs them as sequences
of (line, class, source_text) steps for LLM-based test generation.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import cast

from ftrace_src_flat_paths_assemble import assemble_inter_paths
from ftrace_types import MethodCFG


def _discover_source_dirs(root: Path) -> tuple[Path, ...]:
    """Find all directories containing Java package trees under root.

    Scans for */src/main/java, */src, src/main/java, src patterns.
    Same logic as ast_emit._discover_source_dirs.
    """
    candidates = [
        p
        for pattern in ("*/src/main/java", "*/src", "src/main/java", "src")
        for p in sorted(root.glob(pattern))
        if p.is_dir()
    ]
    result: list[Path] = []
    for c in candidates:
        if any(str(c).startswith(str(s)) and c != s for s in result):
            continue
        if any(str(s).startswith(str(c)) and c != s for s in result):
            continue
        result.append(c)
    return tuple(result)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Enumerate execution paths through a sliced CFG with source enrichment."
    )
    parser.add_argument("--input", type=Path, help="Input SlicedTrace JSON (default: stdin)")
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument(
        "--source-root",
        help="Project root — auto-discovers all */src/ directories",
    )
    source_group.add_argument(
        "--source-dir",
        action="append",
        dest="source_dirs",
        help="Root of Java source tree (repeatable for multi-module projects)",
    )
    parser.add_argument("--output", type=Path, help="Output file (default: stdout)")
    args = parser.parse_args()

    # Read input
    raw_json = args.input.read_text() if args.input else sys.stdin.read()
    envelope = json.loads(raw_json)

    # Validate sliceParams
    slice_params = envelope.get("sliceParams")
    if not slice_params:
        print("Error: input envelope has no 'sliceParams' key.", file=sys.stderr)
        sys.exit(1)

    # Resolve source directories
    if args.source_root:
        source_dirs = _discover_source_dirs(Path(args.source_root))
        if not source_dirs:
            print(f"No source directories found under {args.source_root}", file=sys.stderr)
            sys.exit(1)
        print(f"Discovered {len(source_dirs)} source dirs", file=sys.stderr)
    else:
        source_dirs = tuple(Path(d) for d in args.source_dirs)

    cfg = cast(MethodCFG, envelope.get("trace", {}))

    # Enumerate paths
    paths = assemble_inter_paths(cfg, slice_params, source_dirs)

    if not paths:
        from_line = slice_params.get("fromLine", "?")
        to_line = slice_params.get("toLine", "?")
        print(
            f"Error: no paths found between line {from_line} and line {to_line}.",
            file=sys.stderr,
        )
        sys.exit(1)

    # Build output
    output_data = {
        "sliceParams": slice_params,
        "paths": [{"steps": path} for path in paths],
    }
    output = json.dumps(output_data, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output)
        print(f"Wrote {len(paths)} path(s) to {args.output}", file=sys.stderr)
    else:
        print(output)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Register in pyproject.toml**

Add to `python/pyproject.toml` in the `[project.scripts]` section:

```
ftrace-src-flat-paths = "ftrace_src_flat_paths:main"
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd python && uv run pytest tests/test_ftrace_src_flat_paths.py -v`
Expected: ALL PASS

- [ ] **Step 6: Run full test suite**

Run: `cd python && uv run pytest -v`
Expected: ALL PASS

- [ ] **Step 7: Commit**

```bash
git add python/ftrace_src_flat_paths.py python/pyproject.toml python/tests/test_ftrace_src_flat_paths.py
git commit -m "feat(ftrace-src-flat-paths): add CLI entry point for path enumeration"
```

---

### Task 7: Verify with E2E tests and existing pipeline

**Files:**
- None modified — verification only

- [ ] **Step 1: Run full Python test suite**

Run: `cd python && uv run pytest -v`
Expected: ALL PASS

- [ ] **Step 2: Run E2E tests**

Run: `bash test-fixtures/run-e2e.sh`
Expected: ALL PASS (ftrace-src-flat-paths is additive, doesn't affect existing tools)

- [ ] **Step 3: Manual smoke test with real data**

```bash
B="./scripts/bytecode.sh"
UV="uv --directory python run"

$B --prefix com.example. test-fixtures/classes xtrace \
  --call-graph test-fixtures/out/callgraph.json \
  --from com.example.app.OrderService \
  --from-method processOrder \
  | $UV ftrace-inter-slice --from com.example.app.OrderService \
  | $UV ftrace-src-flat-paths --source-dir test-fixtures/src \
  | jq '.paths | length'
```

Expected: A positive integer (number of paths found).

```bash
$B --prefix com.example. test-fixtures/classes xtrace \
  --call-graph test-fixtures/out/callgraph.json \
  --from com.example.app.OrderService \
  --from-method processOrder \
  | $UV ftrace-inter-slice --from com.example.app.OrderService \
  | $UV ftrace-src-flat-paths --source-dir test-fixtures/src \
  | jq '.paths[0].steps[:3]'
```

Expected: First 3 steps of the first path with `line`, `class`, and `source` fields populated.
