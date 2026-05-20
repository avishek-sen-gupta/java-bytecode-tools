# db-fw-calltree Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build `db-fw-calltree`, a CLI that replicates `fw-calltree`'s output using DuckDB index lookups instead of a pre-built callgraph JSON, and run a side-by-side comparison.

**Architecture:** Bulk-load `callees`, `callsites`, and `methodLines` dicts from the DB in 3 queries, then delegate directly to `fw_calltree.build_graph()` unchanged. Output format is identical to `fw-calltree`. A comparison script runs both tools on the same entry point and prints a diff summary.

**Tech Stack:** Python 3.13, DuckDB, `fw_calltree.build_graph` (reused), pytest, uv

---

## File Structure

| File | Role |
|---|---|
| `python/j2ee/index/calltree_loader.py` | 3 bulk queries → `callees`, `callsites`, `methodLines` dicts |
| `python/db_fw_calltree.py` | CLI: connect DB → load → find entry → call `build_graph` → emit JSON |
| `python/compare_calltrees.py` | Script: run both CLIs, print node/edge diff summary |
| `python/j2ee/index/tests/test_calltree_loader.py` | Unit tests for loader using in-memory fixture DB |
| `python/pyproject.toml` | Add `db-fw-calltree` and `compare-calltrees` entries |

---

## Task 1: `calltree_loader.py` — bulk DB queries

**Files:**
- Create: `python/j2ee/index/calltree_loader.py`
- Test: `python/j2ee/index/tests/test_calltree_loader.py`

- [ ] **Step 1: Write the failing tests**

```python
# python/j2ee/index/tests/test_calltree_loader.py
from pathlib import Path
import duckdb
import pytest
from j2ee.index.build_index_db import load_all_tables
from j2ee.index.calltree_loader import load_callees, load_callsites, load_method_lines

FIXTURES = Path(__file__).parent / "fixtures"
DOG_SPEAK = "<com.example.Dog: void speak()>"
PRINTLN = "<java.io.PrintStream: void println(java.lang.String)>"


@pytest.fixture
def db():
    conn = duckdb.connect(":memory:")
    load_all_tables(conn, FIXTURES)
    return conn


def test_load_callees_dog_speak_calls_println(db):
    callees = load_callees(db)
    assert PRINTLN in callees[DOG_SPEAK]


def test_load_callees_returns_dict_of_lists(db):
    callees = load_callees(db)
    assert isinstance(callees, dict)
    assert all(isinstance(v, list) for v in callees.values())


def test_load_callsites_dog_speak_println_has_line(db):
    callsites = load_callsites(db)
    assert callsites[DOG_SPEAK][PRINTLN] > 0


def test_load_callsites_returns_nested_dict_of_ints(db):
    callsites = load_callsites(db)
    assert isinstance(callsites, dict)
    for caller, targets in callsites.items():
        assert isinstance(targets, dict)
        assert all(isinstance(line, int) for line in targets.values())


def test_load_method_lines_dog_speak_has_valid_range(db):
    method_lines = load_method_lines(db)
    lines = method_lines[DOG_SPEAK]
    assert lines["lineStart"] > 0
    assert lines["lineEnd"] >= lines["lineStart"]


def test_load_method_lines_returns_dict_of_dicts(db):
    method_lines = load_method_lines(db)
    assert isinstance(method_lines, dict)
    assert all("lineStart" in v and "lineEnd" in v for v in method_lines.values())
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
cd ~/code/java-bytecode-tools/python
uv run pytest j2ee/index/tests/test_calltree_loader.py -v
```
Expected: `ModuleNotFoundError: No module named 'j2ee.index.calltree_loader'`

- [ ] **Step 3: Implement `calltree_loader.py`**

```python
# python/j2ee/index/calltree_loader.py
"""Bulk-load calltree input data from DuckDB into the dicts fw_calltree expects."""

import duckdb
from collections import defaultdict


def load_callees(db: duckdb.DuckDBPyConnection) -> dict[str, list[str]]:
    """Return {caller_sig: [callee_sig, ...]} for every invocation in the DB."""
    rows = db.execute(
        "SELECT method_sig, target_sig FROM invocation"
    ).fetchall()
    result: dict[str, list[str]] = defaultdict(list)
    for caller, callee in rows:
        result[caller].append(callee)
    return dict(result)


def load_callsites(db: duckdb.DuckDBPyConnection) -> dict[str, dict[str, int]]:
    """Return {caller_sig: {callee_sig: line}} using the call-site statement line."""
    rows = db.execute(
        """
        SELECT i.method_sig, i.target_sig, MIN(s.line) AS line
        FROM invocation i
        JOIN statement s ON i.stmt_id = s.stmt_id
        WHERE s.line > 0
        GROUP BY i.method_sig, i.target_sig
        """
    ).fetchall()
    result: dict[str, dict[str, int]] = defaultdict(dict)
    for caller, callee, line in rows:
        result[caller][callee] = line
    return dict(result)


def load_method_lines(db: duckdb.DuckDBPyConnection) -> dict[str, dict]:
    """Return {method_sig: {lineStart, lineEnd}} derived from statement line ranges."""
    rows = db.execute(
        """
        SELECT method_sig, MIN(line) AS line_start, MAX(line) AS line_end
        FROM statement
        WHERE line > 0
        GROUP BY method_sig
        """
    ).fetchall()
    return {
        sig: {"lineStart": line_start, "lineEnd": line_end}
        for sig, line_start, line_end in rows
    }
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd ~/code/java-bytecode-tools/python
uv run pytest j2ee/index/tests/test_calltree_loader.py -v
```
Expected: 6 PASSED

- [ ] **Step 5: Commit**

```bash
cd ~/code/java-bytecode-tools
git add python/j2ee/index/calltree_loader.py python/j2ee/index/tests/test_calltree_loader.py
git commit -m "feat(index): add calltree_loader bulk DB queries for fw-calltree input"
```

---

## Task 2: `db_fw_calltree.py` CLI

**Files:**
- Create: `python/db_fw_calltree.py`
- Modify: `python/pyproject.toml`

- [ ] **Step 1: Write `db_fw_calltree.py`**

```python
# python/db_fw_calltree.py
"""
db-fw-calltree — replicate fw-calltree using DuckDB index lookups.

Usage:
  db-fw-calltree --db PATH --class FQCN --method METHOD [--pattern REGEX]...
                 [--max-depth N] [--output PATH]
"""

import argparse
import json
import re
import sys
from pathlib import Path

import duckdb

from fw_calltree import build_graph
from j2ee.index.calltree_loader import load_callees, load_callsites, load_method_lines


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--db", required=True, type=Path, help="DuckDB index path")
    parser.add_argument("--class", dest="cls", required=True, metavar="FQCN")
    parser.add_argument("--method", required=True)
    parser.add_argument(
        "--pattern",
        action="append",
        dest="patterns",
        metavar="REGEX",
        help="Regex to match in-scope class names (repeatable, ORed); default: all",
    )
    parser.add_argument("--max-depth", type=int, default=0, metavar="N")
    parser.add_argument("--output", "-o", type=Path, metavar="PATH")
    args = parser.parse_args()

    db = duckdb.connect(str(args.db), read_only=True)
    print("[db-fw-calltree] loading callees...", file=sys.stderr)
    cg = load_callees(db)
    print(f"[db-fw-calltree] {len(cg)} callers loaded", file=sys.stderr)
    callsites = load_callsites(db)
    method_lines = load_method_lines(db)
    db.close()

    entry_re = re.compile(rf"^<{re.escape(args.cls)}: .+\b{re.escape(args.method)}\(")
    entries = [sig for sig in cg if entry_re.match(sig)]

    if not entries:
        print(
            f"ERROR: method '{args.method}' not found in '{args.cls}'", file=sys.stderr
        )
        sys.exit(1)

    if len(entries) > 1:
        print(
            f"WARNING: multiple overloads found, using: {entries[0]}", file=sys.stderr
        )

    pat = re.compile("|".join(args.patterns or [".*"]))
    nodes: dict = {}
    calls: list = []
    stats: dict = {"visited": 0, "max_depth": 0}

    depth_msg = f" (max depth: {args.max_depth})" if args.max_depth else ""
    print(
        f"[db-fw-calltree] starting DFS from {entries[0]}{depth_msg}", file=sys.stderr
    )
    sys.setrecursionlimit(10000)
    found = build_graph(
        entries[0], cg, pat, set(), set(), nodes, calls, callsites, method_lines,
        "", 0, stats, args.max_depth,
    )
    print(
        f"[db-fw-calltree] done | {len(nodes)} nodes | {len(calls)} edges"
        f" | max depth {stats['max_depth']}",
        file=sys.stderr,
    )

    if not found:
        print(
            f"ERROR: no methods matching pattern reachable from '{args.method}'",
            file=sys.stderr,
        )
        sys.exit(1)

    output = {
        "nodes": nodes,
        "calls": calls,
        "metadata": {
            "tool": "db-fw-calltree",
            "entryClass": args.cls,
            "entryMethod": args.method,
            "root": entries[0],
        },
    }
    if args.output:
        args.output.write_text(json.dumps(output, indent=2) + "\n")
    else:
        json.dump(output, sys.stdout, indent=2)
        print()


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Register CLI in `pyproject.toml`**

Add to the `[project.scripts]` section:
```toml
db-fw-calltree = "db_fw_calltree:main"
```

- [ ] **Step 3: Install and smoke-test**

```bash
cd ~/code/java-bytecode-tools/python
uv sync
uv run db-fw-calltree \
  --db ~/code/myapp/output/index.duckdb \
  --class com.example.util.DateUtil \
  --method equal \
  --pattern com.example \
  --max-depth 5 \
  --output /tmp/db-fw-out.json 2>&1
```
Expected: stderr shows loaded callers count, DFS start/done with non-zero nodes and edges. `/tmp/db-fw-out.json` exists with `nodes`, `calls`, `metadata` keys.

```bash
python -c "import json; d=json.load(open('/tmp/db-fw-out.json')); print(len(d['nodes']), 'nodes,', len(d['calls']), 'calls')"
```
Expected: non-zero counts.

- [ ] **Step 4: Commit**

```bash
cd ~/code/java-bytecode-tools
git add python/db_fw_calltree.py python/pyproject.toml
git commit -m "feat: add db-fw-calltree CLI using DuckDB bulk load + fw_calltree DFS"
```

---

## Task 3: Comparison script

**Files:**
- Create: `python/compare_calltrees.py`
- Modify: `python/pyproject.toml`

- [ ] **Step 1: Write `compare_calltrees.py`**

```python
# python/compare_calltrees.py
"""
compare-calltrees — run fw-calltree and db-fw-calltree on the same entry point
and print a node/edge diff summary.

Usage:
  compare-calltrees --callgraph PATH --db PATH
                    --class FQCN --method METHOD
                    [--pattern REGEX]... [--max-depth N]
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path


def run_tool(cmd: list[str]) -> dict:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"ERROR running {cmd[0]}:\n{result.stderr}", file=sys.stderr)
        sys.exit(1)
    return json.loads(result.stdout)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--callgraph", required=True, type=Path)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--class", dest="cls", required=True)
    parser.add_argument("--method", required=True)
    parser.add_argument("--pattern", action="append", dest="patterns", default=[])
    parser.add_argument("--max-depth", type=int, default=0)
    args = parser.parse_args()

    common_args = [
        "--class", args.cls,
        "--method", args.method,
        *(["--max-depth", str(args.max_depth)] if args.max_depth else []),
        *[a for p in args.patterns for a in ("--pattern", p)],
    ]

    print("=== Running fw-calltree ===", file=sys.stderr)
    fw_out = run_tool(["uv", "run", "fw-calltree", "--callgraph", str(args.callgraph)] + common_args)

    print("=== Running db-fw-calltree ===", file=sys.stderr)
    db_out = run_tool(["uv", "run", "db-fw-calltree", "--db", str(args.db)] + common_args)

    fw_nodes = set(fw_out["nodes"])
    db_nodes = set(db_out["nodes"])
    common_nodes = fw_nodes & db_nodes
    only_fw = fw_nodes - db_nodes
    only_db = db_nodes - fw_nodes

    fw_edges = {(c["from"], c["to"]) for c in fw_out["calls"]}
    db_edges = {(c["from"], c["to"]) for c in db_out["calls"]}
    common_edges = fw_edges & db_edges
    only_fw_edges = fw_edges - db_edges
    only_db_edges = db_edges - fw_edges

    print(f"\n{'='*60}")
    print(f"Entry: {args.cls}.{args.method}")
    print(f"{'='*60}")
    print(f"\nNODES")
    print(f"  fw-calltree  : {len(fw_nodes):>6}")
    print(f"  db-calltree  : {len(db_nodes):>6}")
    print(f"  common       : {len(common_nodes):>6}")
    print(f"  only in fw   : {len(only_fw):>6}")
    print(f"  only in db   : {len(only_db):>6}")
    print(f"\nEDGES")
    print(f"  fw-calltree  : {len(fw_edges):>6}")
    print(f"  db-calltree  : {len(db_edges):>6}")
    print(f"  common       : {len(common_edges):>6}")
    print(f"  only in fw   : {len(only_fw_edges):>6}")
    print(f"  only in db   : {len(only_db_edges):>6}")

    if only_fw:
        print(f"\nSAMPLE nodes only in fw-calltree (up to 10):")
        for n in sorted(only_fw)[:10]:
            print(f"  {n}")
    if only_db:
        print(f"\nSAMPLE nodes only in db-fw-calltree (up to 10):")
        for n in sorted(only_db)[:10]:
            print(f"  {n}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Register CLI in `pyproject.toml`**

Add to `[project.scripts]`:
```toml
compare-calltrees = "compare_calltrees:main"
```

- [ ] **Step 3: Install and run comparison**

```bash
cd ~/code/java-bytecode-tools/python
uv sync
uv run compare-calltrees \
  --callgraph ~/code/myapp/data/callgraph.json \
  --db ~/code/myapp/output/index.duckdb \
  --class com.example.util.DateUtil \
  --method equal \
  --pattern com.example \
  --max-depth 5
```
Expected: a printed table showing node/edge overlap between the two tools. Differences are expected since the data sources differ (callgraph JSON = runtime trace; DB = static bytecode).

- [ ] **Step 4: Commit**

```bash
cd ~/code/java-bytecode-tools
git add python/compare_calltrees.py python/pyproject.toml
git commit -m "feat: add compare-calltrees script for fw-calltree vs db-fw-calltree diff"
```

---

## Verification

```bash
# All loader unit tests
cd ~/code/java-bytecode-tools/python
uv run pytest j2ee/index/tests/test_calltree_loader.py -v

# Full test suite still green
uv run pytest -x -q
```
