"""Integration test: cfg-root from cfg-index JSON vs cfg-root from DuckDB are structurally equivalent.

Pipeline under test:
  1. cfg-index (Java) → cfg-index.json
  2. build-index (Java) + build-index-db (Python) → codebase.db
  3. cfg-root --input cfg-index.json  → from-json.json
  4. cfg-root --db     codebase.db    → from-db.json
  5. Assert structural equivalence

"Structural equivalence" means every reachable method has the same:
  - identity   (class, method, methodSignature, lineStart, lineEnd)
  - block IDs  (same set)
  - block stmt lines  (same multiset per block)
  - CFG edges  (same set of fromBlock × toBlock × kind × label)
  - traps      (same set of handler × type × coveredBlocks × handlerBlocks)
  - child refs (same set of methodSignatures that are ref=True)

Explicitly NOT compared (differ by construction):
  - sourceTrace    — empty list on DB path; populated by Java on JSON path
  - sourceLineCount — not stored in DB
  - branchCondition — not reconstructed from DB
  - stmt call/branch/assign text — only line is reconstructed from DB
"""

import json
import subprocess
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

REPO_ROOT = Path(__file__).parent.parent.parent
FIXTURES_CP = REPO_ROOT / "test-fixtures" / "classes"
BYTECODE_SH = REPO_ROOT / "scripts" / "bytecode.sh"
BUILD_INDEX_SH = REPO_ROOT / "scripts" / "build-index.sh"
UV = ["uv", "--directory", str(REPO_ROOT / "python"), "run"]

ROOT_CLASS = "com.example.app.OrderService"
ROOT_METHOD = "processOrder"

# ---------------------------------------------------------------------------
# Session fixture — build artifacts once
# ---------------------------------------------------------------------------


def _run(cmd: list[str], **kwargs: Any) -> None:
    result = subprocess.run(cmd, capture_output=True, text=True, **kwargs)
    if result.returncode != 0:
        raise RuntimeError(
            f"Command failed: {' '.join(cmd)}\nstdout: {result.stdout}\nstderr: {result.stderr}"
        )


@pytest.fixture(scope="session")
def artifacts(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Build cfg-index.json, codebase.db, from-json.json, from-db.json."""
    out = tmp_path_factory.mktemp("equiv")
    cg = out / "callgraph.json"
    cfg_json = out / "cfg-index.json"
    db = out / "codebase.db"
    tsv_dir = out / "tsv"
    from_json = out / "from-json.json"
    from_db = out / "from-db.json"

    cp = str(FIXTURES_CP)

    # Compile fixtures if needed
    if not (FIXTURES_CP / "com" / "example" / "app").exists():
        src = list(
            (REPO_ROOT / "test-fixtures" / "src" / "com" / "example" / "app").glob(
                "*.java"
            )
        )
        FIXTURES_CP.mkdir(parents=True, exist_ok=True)
        _run(["javac", "-g", "-d", cp] + [str(s) for s in src])

    # Build call graph
    _run(
        [
            str(BYTECODE_SH),
            "--prefix",
            "com.example.",
            cp,
            "buildcg",
            "--output",
            str(cg),
        ]
    )

    # cfg-index
    _run(
        [
            str(BYTECODE_SH),
            "--prefix",
            "com.example.",
            cp,
            "cfg-index",
            "--call-graph",
            str(cg),
            "--cfg-output",
            str(cfg_json),
        ],
    )

    # build-index (TSVs + DuckDB)
    _run(
        [str(BUILD_INDEX_SH), "--app", cp, "--db", str(db), "--tsv-dir", str(tsv_dir)],
    )

    # cfg-root from JSON
    _run(
        UV
        + [
            "cfg-root",
            "--input",
            str(cfg_json),
            "--from",
            ROOT_CLASS,
            "--from-method",
            ROOT_METHOD,
            "--output",
            str(from_json),
        ],
    )

    # cfg-root from DB
    _run(
        UV
        + [
            "cfg-root",
            "--db",
            str(db),
            "--from",
            ROOT_CLASS,
            "--from-method",
            ROOT_METHOD,
            "--output",
            str(from_db),
        ],
    )

    return {
        "from_json": from_json,
        "from_db": from_db,
    }


# ---------------------------------------------------------------------------
# Normalization helpers
# ---------------------------------------------------------------------------


def _drilldown_sig(block_id: str, blocks: list[dict]) -> str:
    """Resolve R* block ID to its callee methodSignature (stable across orderings)."""
    for b in blocks:
        if b["id"] == block_id and b.get("kind") == "drilldown":
            return b.get("methodSignature", block_id)
    return block_id


def _norm_blocks(blocks: list[dict]) -> frozenset:
    """Normalise blocks to (stable_id, frozenset(line_counter)) pairs.

    Drilldown (R*) blocks are keyed by callee methodSignature rather than R*
    index, so the comparison is stable regardless of callee ordering.
    """
    return frozenset(
        (
            (
                b.get("methodSignature", b["id"])
                if b.get("kind") == "drilldown"
                else b["id"]
            ),
            frozenset(Counter(s["line"] for s in b.get("stmts", [])).items()),
        )
        for b in blocks
    )


def _norm_edges(edges: list[dict], blocks: list[dict] | None = None) -> frozenset:
    """Normalise edges; drilldown toBlock R* IDs are resolved to callee sig."""
    resolved_blocks = blocks or []
    result = set()
    for e in edges:
        to = e["toBlock"]
        if e.get("kind") == "drilldown":
            to = _drilldown_sig(to, resolved_blocks)
        result.add((e["fromBlock"], to, e.get("kind", "normal"), e.get("label")))
    return frozenset(result)


def _norm_traps(traps: list[dict]) -> frozenset:
    return frozenset(
        (
            t["handler"],
            t["type"],
            frozenset(t["coveredBlocks"]),
            frozenset(t["handlerBlocks"]),
        )
        for t in traps
    )


def _norm_ref_children(children: list[dict]) -> frozenset:
    """Only ref=True children matter for reachability; filtered are external."""
    return frozenset(c["methodSignature"] for c in children if c.get("ref"))


def _norm_entry(entry: dict) -> dict:
    blocks = entry.get("blocks", [])
    return {
        "class": entry.get("class", ""),
        "method": entry.get("method", ""),
        "methodSignature": entry.get("methodSignature", ""),
        "lineStart": entry.get("lineStart", 0),
        "lineEnd": entry.get("lineEnd", 0),
        "blocks": _norm_blocks(blocks),
        "edges": _norm_edges(entry.get("edges", []), blocks),
        "traps": _norm_traps(entry.get("traps", [])),
        "refChildren": _norm_ref_children(entry.get("children", [])),
    }


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def from_json(artifacts: dict[str, Path]) -> dict:
    return json.loads(artifacts["from_json"].read_text())


@pytest.fixture(scope="session")
def from_db(artifacts: dict[str, Path]) -> dict:
    return json.loads(artifacts["from_db"].read_text())


def test_trace_identity(from_json: dict, from_db: dict) -> None:
    tj = from_json["trace"]
    td = from_db["trace"]
    assert tj["class"] == td["class"]
    assert tj["method"] == td["method"]
    assert tj["methodSignature"] == td["methodSignature"]
    assert tj["lineStart"] == td["lineStart"]
    assert tj["lineEnd"] == td["lineEnd"]


def test_same_reachable_sigs(from_json: dict, from_db: dict) -> None:
    json_sigs = set(from_json["refIndex"])
    db_sigs = set(from_db["refIndex"])
    only_json = json_sigs - db_sigs
    only_db = db_sigs - json_sigs
    assert not only_json, f"Sigs in JSON only: {only_json}"
    assert not only_db, f"Sigs in DB only: {only_db}"


def test_trace_block_ids(from_json: dict, from_db: dict) -> None:
    json_ids = {b["id"] for b in from_json["trace"]["blocks"]}
    db_ids = {b["id"] for b in from_db["trace"]["blocks"]}
    assert json_ids == db_ids


def test_trace_edges(from_json: dict, from_db: dict) -> None:
    assert _norm_edges(
        from_json["trace"]["edges"], from_json["trace"]["blocks"]
    ) == _norm_edges(from_db["trace"]["edges"], from_db["trace"]["blocks"])


def test_trace_traps(from_json: dict, from_db: dict) -> None:
    assert _norm_traps(from_json["trace"]["traps"]) == _norm_traps(
        from_db["trace"]["traps"]
    )


def test_trace_block_stmt_lines(from_json: dict, from_db: dict) -> None:
    json_blocks = _norm_blocks(from_json["trace"]["blocks"])
    db_blocks = _norm_blocks(from_db["trace"]["blocks"])
    assert json_blocks == db_blocks


def test_ref_index_entries_all_equivalent(from_json: dict, from_db: dict) -> None:
    """Every sig in refIndex must have the same structural fingerprint."""
    sigs = set(from_json["refIndex"]) & set(from_db["refIndex"])
    mismatches = []
    for sig in sorted(sigs):
        j = _norm_entry(from_json["refIndex"][sig])
        d = _norm_entry(from_db["refIndex"][sig])
        if j != d:
            diffs = {k: (j[k], d[k]) for k in j if j[k] != d[k]}
            mismatches.append((sig, diffs))
    assert not mismatches, f"{len(mismatches)} mismatches:\n" + "\n".join(
        f"  {sig}: {diffs}" for sig, diffs in mismatches[:5]
    )


def test_ref_children_consistent(from_json: dict, from_db: dict) -> None:
    """ref=True children in each entry must name the same set of signatures."""
    sigs = set(from_json["refIndex"]) & set(from_db["refIndex"])
    mismatches = []
    for sig in sorted(sigs):
        j = _norm_ref_children(from_json["refIndex"][sig].get("children", []))
        d = _norm_ref_children(from_db["refIndex"][sig].get("children", []))
        if j != d:
            mismatches.append((sig, {"only_json": j - d, "only_db": d - j}))
    assert not mismatches, f"{len(mismatches)} child-set mismatches:\n" + "\n".join(
        f"  {sig}: {diff}" for sig, diff in mismatches[:5]
    )
