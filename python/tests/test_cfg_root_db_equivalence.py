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


def _cfg_root(
    *,
    cfg_json: Path,
    db: Path,
    from_class: str,
    from_method: str,
    out_json: Path,
    out_db: Path,
) -> None:
    """Run cfg-root twice (--input and --db) against the same corpus for one root."""
    _run(
        UV
        + [
            "cfg-root",
            "--input",
            str(cfg_json),
            "--from",
            from_class,
            "--from-method",
            from_method,
            "--output",
            str(out_json),
        ],
    )
    _run(
        UV
        + [
            "cfg-root",
            "--db",
            str(db),
            "--from",
            from_class,
            "--from-method",
            from_method,
            "--output",
            str(out_db),
        ],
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

    # cfg-root, rooted at OrderService.processOrder (the main comparison root)
    _cfg_root(
        cfg_json=cfg_json,
        db=db,
        from_class=ROOT_CLASS,
        from_method=ROOT_METHOD,
        out_json=from_json,
        out_db=from_db,
    )

    # cfg-root, rooted at two fixture methods that each call the same callee from two
    # distinct call sites -- neither is reachable from OrderService.processOrder, so they need
    # their own roots to appear in a refIndex at all. Used by
    # test_call_site_cardinality_not_collapsed.
    nested_from_json = out / "nested-from-json.json"
    nested_from_db = out / "nested-from-db.json"
    _cfg_root(
        cfg_json=cfg_json,
        db=db,
        from_class="com.example.app.NestedExceptionService",
        from_method="nestedHandle",
        out_json=nested_from_json,
        out_db=nested_from_db,
    )

    complex_from_json = out / "complex-from-json.json"
    complex_from_db = out / "complex-from-db.json"
    _cfg_root(
        cfg_json=cfg_json,
        db=db,
        from_class="com.example.app.ComplexService",
        from_method="entryMethod",
        out_json=complex_from_json,
        out_db=complex_from_db,
    )

    return {
        "from_json": from_json,
        "from_db": from_db,
        "nested_from_json": nested_from_json,
        "nested_from_db": nested_from_db,
        "complex_from_json": complex_from_json,
        "complex_from_db": complex_from_db,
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


def _entry_for(envelope: dict, sig: str) -> dict:
    """Resolve `sig` to its MethodCFG entry: the root lives at envelope['trace'], every other
    reachable method lives in envelope['refIndex']."""
    trace = envelope.get("trace", {})
    if trace.get("methodSignature", "") == sig:
        return trace
    return envelope.get("refIndex", {}).get(sig, {})


def _children_for(envelope: dict, sig: str, callee_sig: str) -> list[dict]:
    """All children of `sig` in `envelope` whose methodSignature is callee_sig."""
    entry = _entry_for(envelope, sig)
    return [
        c
        for c in entry.get("children", [])
        if c.get("methodSignature", "") == callee_sig
    ]


@pytest.fixture(scope="session")
def nested_from_json(artifacts: dict[str, Path]) -> dict:
    return json.loads(artifacts["nested_from_json"].read_text())


@pytest.fixture(scope="session")
def nested_from_db(artifacts: dict[str, Path]) -> dict:
    return json.loads(artifacts["nested_from_db"].read_text())


@pytest.fixture(scope="session")
def complex_from_json(artifacts: dict[str, Path]) -> dict:
    return json.loads(artifacts["complex_from_json"].read_text())


@pytest.fixture(scope="session")
def complex_from_db(artifacts: dict[str, Path]) -> dict:
    return json.loads(artifacts["complex_from_db"].read_text())


def _assert_two_call_sites(
    caller_json: dict,
    caller_db: dict,
    caller_sig: str,
    callee_sig: str,
    expected_lines: set[int],
) -> None:
    json_children = _children_for(caller_json, caller_sig, callee_sig)
    db_children = _children_for(caller_db, caller_sig, callee_sig)

    assert len(json_children) == 2, (
        f"JSON path: expected 2 children of {callee_sig} in {caller_sig}, "
        f"got {len(json_children)}: {json_children}"
    )
    assert len(db_children) == 2, (
        f"DB path: expected 2 children of {callee_sig} in {caller_sig}, "
        f"got {len(db_children)}: {db_children}"
    )

    json_lines = {c["callSiteLine"] for c in json_children}
    db_lines = {c["callSiteLine"] for c in db_children}

    assert len(json_lines) == 2, f"JSON path: callSiteLines collapsed: {json_lines}"
    assert len(db_lines) == 2, f"DB path: callSiteLines collapsed: {db_lines}"
    assert (
        json_lines == expected_lines
    ), f"JSON path: expected lines {expected_lines}, got {json_lines}"
    assert db_lines == json_lines, (
        f"JSON and DB paths disagree on call site lines for {callee_sig} in "
        f"{caller_sig}: json={json_lines} db={db_lines}"
    )


def test_call_site_cardinality_not_collapsed_nested_handle(
    nested_from_json: dict, nested_from_db: dict
) -> None:
    """NestedExceptionService.nestedHandle calls println from two distinct lines (9, 13).

    This is the property the whole "call site is the unit" change is about: the frozenset-keyed
    comparisons above (_norm_blocks/_norm_edges/_norm_ref_children) key by callee signature and
    so would pass even if either path collapsed duplicate call sites down to one. This test
    counts occurrences directly, so it fails if the JSON path, the DB path, or both regress to
    per-callee dedup.
    """
    nested_sig = "<com.example.app.NestedExceptionService: void nestedHandle(int)>"
    println_sig = "<java.io.PrintStream: void println(java.lang.String)>"
    _assert_two_call_sites(
        nested_from_json, nested_from_db, nested_sig, println_sig, {9, 13}
    )


def test_call_site_cardinality_not_collapsed_complex_entry(
    complex_from_json: dict, complex_from_db: dict
) -> None:
    """ComplexService.entryMethod calls ExceptionService.handleException from two distinct
    lines (8, 9). See test_call_site_cardinality_not_collapsed_nested_handle for why this
    property needs its own test (the existing frozenset comparisons are blind to it)."""
    complex_sig = "<com.example.app.ComplexService: void entryMethod(int)>"
    handle_exc_sig = next(
        sig
        for sig in {**complex_from_json["refIndex"], **complex_from_db["refIndex"]}
        if sig.startswith("<com.example.app.ExceptionService: ")
        and "handleException" in sig
    )
    _assert_two_call_sites(
        complex_from_json, complex_from_db, complex_sig, handle_exc_sig, {8, 9}
    )


def _norm_children_with_stmt_ids(children: list[dict]) -> frozenset:
    """(methodSignature, callSiteLine, callSiteStmtId) triples for children that carry a line."""
    return frozenset(
        (
            c.get("methodSignature", ""),
            c.get("callSiteLine"),
            c.get("callSiteStmtId", ""),
        )
        for c in children
        if c.get("callSiteLine") is not None
    )


def test_call_site_stmt_ids_agree(from_json: dict, from_db: dict) -> None:
    """Both paths must carry the SAME stmtId identity per call site: the JSON path (buildcg /
    cfg-index, via StatementIdIndex) and the DB path (already keyed on stmt_id via
    StatementRowExtractor) must agree on what a call site IS, not just on line numbers.
    """
    sigs = set(from_json["refIndex"]) & set(from_db["refIndex"])
    mismatches = []
    for sig in sorted(sigs):
        j = _norm_children_with_stmt_ids(from_json["refIndex"][sig].get("children", []))
        d = _norm_children_with_stmt_ids(from_db["refIndex"][sig].get("children", []))
        if j != d:
            mismatches.append((sig, {"only_json": j - d, "only_db": d - j}))
    assert (
        not mismatches
    ), f"{len(mismatches)} callSiteStmtId mismatches:\n" + "\n".join(
        f"  {sig}: {diff}" for sig, diff in mismatches[:5]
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
