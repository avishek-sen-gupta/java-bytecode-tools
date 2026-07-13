"""Tests for cfg_root.py — TDD first pass.

All tests use synthetic MethodCFG dicts — no file I/O.
"""

import copy
import json
import sys
import uuid
from pathlib import Path

import duckdb
import pytest

from org.mojo.tools.cfg_root import (
    build_envelope,
    collect_reachable,
    find_root_sig,
    load_ref_index_from_db,
)
from org.mojo.tools.db_index._schema import CREATE_TABLES

# ---------------------------------------------------------------------------
# Fixtures / shared test data
# ---------------------------------------------------------------------------

SIG_A = "<com.example.A: void alpha()>"
SIG_B = "<com.example.B: void beta()>"
SIG_C = "<com.example.C: void gamma()>"
SIG_EXTERNAL = "<java.util.List: boolean add(Object)>"

METHOD_A = {
    "class": "com.example.A",
    "method": "alpha",
    "methodSignature": SIG_A,
    "lineStart": 10,
    "lineEnd": 30,
    "sourceTrace": [],
    "blocks": [],
    "edges": [],
    "traps": [],
    "children": [
        {"ref": True, "methodSignature": SIG_B, "callSiteLine": 15},
        {"ref": True, "methodSignature": SIG_EXTERNAL, "callSiteLine": 20},
    ],
}

METHOD_B = {
    "class": "com.example.B",
    "method": "beta",
    "methodSignature": SIG_B,
    "lineStart": 40,
    "lineEnd": 60,
    "sourceTrace": [],
    "blocks": [],
    "edges": [],
    "traps": [],
    "children": [
        {"ref": True, "methodSignature": SIG_C, "callSiteLine": 50},
    ],
}

METHOD_C = {
    "class": "com.example.C",
    "method": "gamma",
    "methodSignature": SIG_C,
    "lineStart": 70,
    "lineEnd": 90,
    "sourceTrace": [],
    "blocks": [],
    "edges": [],
    "traps": [],
    "children": [],
}

METHOD_D_NON_REF_CHILD = {
    "class": "com.example.D",
    "method": "delta",
    "methodSignature": "<com.example.D: void delta()>",
    "lineStart": 5,
    "lineEnd": 15,
    "sourceTrace": [],
    "blocks": [],
    "edges": [],
    "traps": [],
    # child without ref=True — should not be followed
    "children": [
        {"methodSignature": SIG_C, "callSiteLine": 10},
    ],
}

REF_INDEX = {
    SIG_A: METHOD_A,
    SIG_B: METHOD_B,
    SIG_C: METHOD_C,
}


# ---------------------------------------------------------------------------
# find_root_sig
# ---------------------------------------------------------------------------


def test_finds_root_by_method_name():
    sig = find_root_sig(REF_INDEX, "com.example.A", "alpha", 0)
    assert sig == SIG_A


def test_finds_root_by_line():
    # Line 45 falls within METHOD_B's lineStart=40 .. lineEnd=60
    sig = find_root_sig(REF_INDEX, "com.example.B", "", 45)
    assert sig == SIG_B


def test_root_not_found_returns_empty_string():
    sig = find_root_sig(REF_INDEX, "com.example.X", "missing", 0)
    assert sig == ""


# ---------------------------------------------------------------------------
# collect_reachable
# ---------------------------------------------------------------------------


def test_collect_reachable_follows_ref_children():
    reachable = collect_reachable(SIG_A, REF_INDEX)
    # A → B → C (all via ref=True children present in index)
    assert SIG_A in reachable
    assert SIG_B in reachable
    assert SIG_C in reachable
    assert len(reachable) == 3


def test_collect_reachable_stops_at_non_ref_children():
    # METHOD_D has a child without ref=True; SIG_C should NOT be reachable
    sig_d = "<com.example.D: void delta()>"
    index_with_d = {sig_d: METHOD_D_NON_REF_CHILD, SIG_C: METHOD_C}
    reachable = collect_reachable(sig_d, index_with_d)
    assert sig_d in reachable
    assert SIG_C not in reachable


def test_collect_reachable_handles_missing_ref():
    # SIG_EXTERNAL is a ref=True child of A but NOT in the index — should skip gracefully
    reachable = collect_reachable(SIG_A, REF_INDEX)
    # SIG_EXTERNAL is absent from REF_INDEX; it should simply not appear
    assert SIG_EXTERNAL not in reachable
    # But A, B, C should still be there
    assert len(reachable) == 3


# ---------------------------------------------------------------------------
# build_envelope
# ---------------------------------------------------------------------------


def test_scoped_ref_index_excludes_root():
    envelope = build_envelope(SIG_A, REF_INDEX, "com.example.A", 0)
    assert SIG_A not in envelope["refIndex"]


def test_scoped_ref_index_limited_to_reachable():
    # Build a larger index with an extra unreachable method
    SIG_Z = "<com.example.Z: void zeta()>"
    METHOD_Z = {
        "class": "com.example.Z",
        "method": "zeta",
        "methodSignature": SIG_Z,
        "lineStart": 100,
        "lineEnd": 110,
        "sourceTrace": [],
        "blocks": [],
        "edges": [],
        "traps": [],
        "children": [],
    }
    extended_index = {**REF_INDEX, SIG_Z: METHOD_Z}
    envelope = build_envelope(SIG_A, extended_index, "com.example.A", 0)
    # Reachable from A: A, B, C — not Z
    assert SIG_Z not in envelope["refIndex"]
    assert SIG_B in envelope["refIndex"]
    assert SIG_C in envelope["refIndex"]


def test_does_not_mutate_input():
    index_copy = copy.deepcopy(REF_INDEX)
    build_envelope(SIG_A, REF_INDEX, "com.example.A", 10)
    # Input ref_index must be identical after the call
    assert REF_INDEX == index_copy


# ---------------------------------------------------------------------------
# Mutation tests for find_root_sig and collect_reachable
# ---------------------------------------------------------------------------


def test_find_root_sig_does_not_mutate_input():
    ref_index = copy.deepcopy(REF_INDEX)
    find_root_sig(ref_index, "com.example.A", "alpha", 0)
    assert ref_index == REF_INDEX


def test_collect_reachable_does_not_mutate_input():
    ref_index = copy.deepcopy(REF_INDEX)
    collect_reachable(SIG_A, ref_index)
    assert ref_index == REF_INDEX


# ---------------------------------------------------------------------------
# main() CLI tests
# ---------------------------------------------------------------------------


def test_root_not_found_exits(tmp_path, monkeypatch):
    input_file = tmp_path / "index.json"
    input_file.write_text(json.dumps({"refIndex": {}}))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cfg-root",
            "--input",
            str(input_file),
            "--from",
            "com.example.Missing",
            "--from-method",
            "gone",
        ],
    )
    with pytest.raises(SystemExit) as exc_info:
        from org.mojo.tools.cfg_root import main

        main()
    assert exc_info.value.code == 1


# ---------------------------------------------------------------------------
# DB fixture helpers
# ---------------------------------------------------------------------------

_DB_SIG_A = "<com.example.A: void alpha()>"
_DB_SIG_B = "<com.example.B: void beta()>"
_DB_SIG_EXT = "<java.lang.String: int length()>"

_DB_BLOCK_A0 = f"{_DB_SIG_A}#s0"
_DB_BLOCK_A1 = f"{_DB_SIG_A}#s3"
_DB_BLOCK_A_HANDLER = f"{_DB_SIG_A}#s10"
_DB_BLOCK_B0 = f"{_DB_SIG_B}#s0"


def _uid() -> str:
    return str(uuid.uuid4())


def _make_db() -> duckdb.DuckDBPyConnection:
    """Create an in-memory DuckDB with schema + minimal test data."""
    con = duckdb.connect(":memory:")
    con.execute(CREATE_TABLES)

    # Methods
    con.executemany(
        "INSERT INTO method VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                _uid(),
                _DB_SIG_A,
                "com.example.A",
                "alpha",
                "void",
                False,
                False,
                False,
                "public",
                "app",
            ),
            (
                _uid(),
                _DB_SIG_B,
                "com.example.B",
                "beta",
                "void",
                False,
                False,
                False,
                "public",
                "app",
            ),
        ],
    )

    # Statements: two blocks in A (block0 line 10-12, block1 line 14), one block in B
    con.executemany(
        "INSERT INTO statement VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                _uid(),
                f"{_DB_SIG_A}#s0",
                _DB_SIG_A,
                0,
                10,
                "JAssignStmt",
                "x = 1",
                "{}",
                _DB_BLOCK_A0,
            ),
            (
                _uid(),
                f"{_DB_SIG_A}#s1",
                _DB_SIG_A,
                1,
                11,
                "JAssignStmt",
                "y = 2",
                "{}",
                _DB_BLOCK_A0,
            ),
            (
                _uid(),
                f"{_DB_SIG_A}#s3",
                _DB_SIG_A,
                2,
                14,
                "JIfStmt",
                "if x",
                "{}",
                _DB_BLOCK_A1,
            ),
            (
                _uid(),
                f"{_DB_SIG_A}#s10",
                _DB_SIG_A,
                3,
                20,
                "JReturnStmt",
                "return",
                "{}",
                _DB_BLOCK_A_HANDLER,
            ),
            (
                _uid(),
                f"{_DB_SIG_B}#s0",
                _DB_SIG_B,
                0,
                40,
                "JInvokeStmt",
                "foo()",
                "{}",
                _DB_BLOCK_B0,
            ),
        ],
    )

    # CFG edges for A: A0 --T--> A1, A0 --F--> handler (trap)
    con.executemany(
        "INSERT INTO cfg_block_edge VALUES (?, ?, ?, ?, ?, ?)",
        [
            (_uid(), _DB_SIG_A, _DB_BLOCK_A0, _DB_BLOCK_A1, "normal", "T"),
            (_uid(), _DB_SIG_A, _DB_BLOCK_A0, _DB_BLOCK_A_HANDLER, "trap", None),
        ],
    )

    # Trap for A
    con.execute(
        "INSERT INTO cfg_trap VALUES (?, ?, ?, ?)",
        (_uid(), _DB_SIG_A, "java.lang.Exception", _DB_BLOCK_A_HANDLER),
    )
    # Trap covers: handler covers block0
    con.execute(
        "INSERT INTO cfg_trap_covers VALUES (?, ?, ?, ?)",
        (_uid(), _DB_SIG_A, _DB_BLOCK_A_HANDLER, _DB_BLOCK_A0),
    )

    # Invocations: A calls B (in-index) and EXT (external)
    con.executemany(
        "INSERT INTO invocation VALUES (?, ?, ?, ?, ?)",
        [
            (_uid(), f"{_DB_SIG_A}#s1", _DB_SIG_A, "virtual", _DB_SIG_B),
            (_uid(), f"{_DB_SIG_A}#s1", _DB_SIG_A, "virtual", _DB_SIG_EXT),
        ],
    )

    return con


# ---------------------------------------------------------------------------
# load_ref_index_from_db — unit tests using tmp DuckDB file
# ---------------------------------------------------------------------------


@pytest.fixture()
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "test.duckdb"
    src = _make_db()
    dst = duckdb.connect(str(path))
    dst.execute(CREATE_TABLES)
    for table in [
        "method",
        "statement",
        "cfg_block_edge",
        "cfg_trap",
        "cfg_trap_covers",
        "invocation",
    ]:
        rows = src.execute(f"SELECT * FROM {table}").fetchall()
        if rows:
            dst.executemany(
                f"INSERT INTO {table} VALUES ({','.join(['?'] * len(rows[0]))})", rows
            )
    dst.close()
    src.close()
    return path


def test_load_ref_index_from_db_has_all_methods(db_path: Path) -> None:
    index = load_ref_index_from_db(db_path)
    assert _DB_SIG_A in index
    assert _DB_SIG_B in index


def test_load_ref_index_from_db_method_identity(db_path: Path) -> None:
    entry = load_ref_index_from_db(db_path)[_DB_SIG_A]
    assert entry["class"] == "com.example.A"
    assert entry["method"] == "alpha"
    assert entry["methodSignature"] == _DB_SIG_A


def test_load_ref_index_from_db_line_range(db_path: Path) -> None:
    entry = load_ref_index_from_db(db_path)[_DB_SIG_A]
    assert entry["lineStart"] == 10
    assert entry["lineEnd"] == 20


def test_load_ref_index_from_db_blocks(db_path: Path) -> None:
    entry = load_ref_index_from_db(db_path)[_DB_SIG_A]
    block_ids = {b["id"] for b in entry["blocks"]}
    assert _DB_BLOCK_A0 in block_ids
    assert _DB_BLOCK_A1 in block_ids
    assert _DB_BLOCK_A_HANDLER in block_ids


def test_load_ref_index_from_db_block_stmts_have_lines(db_path: Path) -> None:
    entry = load_ref_index_from_db(db_path)[_DB_SIG_A]
    block0 = next(b for b in entry["blocks"] if b["id"] == _DB_BLOCK_A0)
    lines = [s["line"] for s in block0["stmts"]]
    assert 10 in lines
    assert 11 in lines


def test_load_ref_index_from_db_edges(db_path: Path) -> None:
    entry = load_ref_index_from_db(db_path)[_DB_SIG_A]
    from_blocks = {e["fromBlock"] for e in entry["edges"]}
    assert _DB_BLOCK_A0 in from_blocks
    t_edge = next(e for e in entry["edges"] if e.get("label") == "T")
    assert t_edge["toBlock"] == _DB_BLOCK_A1
    trap_edge = next(e for e in entry["edges"] if e.get("kind") == "trap")
    assert trap_edge["trapType"] == "java.lang.Exception"


def test_load_ref_index_from_db_traps(db_path: Path) -> None:
    entry = load_ref_index_from_db(db_path)[_DB_SIG_A]
    assert len(entry["traps"]) == 1
    trap = entry["traps"][0]
    assert trap["type"] == "java.lang.Exception"
    assert trap["handler"] == _DB_BLOCK_A_HANDLER
    assert _DB_BLOCK_A0 in trap["coveredBlocks"]
    assert _DB_BLOCK_A_HANDLER in trap["handlerBlocks"]


def test_load_ref_index_from_db_children_ref_for_in_index(db_path: Path) -> None:
    entry = load_ref_index_from_db(db_path)[_DB_SIG_A]
    ref_sigs = {c["methodSignature"] for c in entry["children"] if c.get("ref")}
    assert _DB_SIG_B in ref_sigs


def test_load_ref_index_from_db_children_filtered_for_external(db_path: Path) -> None:
    entry = load_ref_index_from_db(db_path)[_DB_SIG_A]
    filtered_sigs = {
        c["methodSignature"] for c in entry["children"] if c.get("filtered")
    }
    assert _DB_SIG_EXT in filtered_sigs


# ---------------------------------------------------------------------------
# _resolve_interface_impls memoization — one resolution per distinct target per method
# ---------------------------------------------------------------------------

_IFACE_SIG = "<com.example.IFace: void foo()>"
_IMPL_SIG = "<com.example.Impl: void foo()>"


@pytest.fixture()
def interface_call_site_db(tmp_path: Path) -> Path:
    """Method A calls the same unresolved interface target from two different lines."""
    path = tmp_path / "iface.duckdb"
    con = duckdb.connect(str(path))
    con.execute(CREATE_TABLES)

    con.executemany(
        "INSERT INTO method VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                _uid(),
                _DB_SIG_A,
                "com.example.A",
                "alpha",
                "void",
                False,
                False,
                False,
                "public",
                "app",
            ),
            (
                _uid(),
                _IMPL_SIG,
                "com.example.Impl",
                "foo",
                "void",
                False,
                False,
                False,
                "public",
                "app",
            ),
        ],
    )

    con.executemany(
        "INSERT INTO statement VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        [
            (
                _uid(),
                f"{_DB_SIG_A}#s0",
                _DB_SIG_A,
                0,
                10,
                "JInvokeStmt",
                "foo()",
                "{}",
                f"{_DB_SIG_A}#s0",
            ),
            (
                _uid(),
                f"{_DB_SIG_A}#s1",
                _DB_SIG_A,
                1,
                20,
                "JInvokeStmt",
                "foo()",
                "{}",
                f"{_DB_SIG_A}#s1",
            ),
            (
                _uid(),
                f"{_IMPL_SIG}#s0",
                _IMPL_SIG,
                0,
                5,
                "JReturnVoidStmt",
                "return",
                "{}",
                f"{_IMPL_SIG}#s0",
            ),
        ],
    )

    con.execute(
        "INSERT INTO class_interface VALUES (?, ?, ?)",
        (_uid(), "com.example.Impl", "com.example.IFace"),
    )

    # A invokes the interface method IFace.foo() from two different call sites (lines 10, 20).
    con.executemany(
        "INSERT INTO invocation VALUES (?, ?, ?, ?, ?)",
        [
            (_uid(), f"{_DB_SIG_A}#s0", _DB_SIG_A, "interface", _IFACE_SIG),
            (_uid(), f"{_DB_SIG_A}#s1", _DB_SIG_A, "interface", _IFACE_SIG),
        ],
    )

    con.close()
    return path


def test_resolve_interface_impls_memoized_per_target(
    interface_call_site_db: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A target called from two call sites triggers one DuckDB resolution, not two."""
    from org.mojo.tools import cfg_root

    call_count = 0
    original = cfg_root._resolve_interface_impls

    def counting_resolve(
        con: duckdb.DuckDBPyConnection, target_sig: str, known_sigs: object
    ):
        nonlocal call_count
        call_count += 1
        return original(con, target_sig, known_sigs)

    monkeypatch.setattr(cfg_root, "_resolve_interface_impls", counting_resolve)

    index = cfg_root.load_ref_index_from_db(interface_call_site_db)

    assert call_count == 1
    ref_sigs = [
        c["methodSignature"] for c in index[_DB_SIG_A]["children"] if c.get("ref")
    ]
    assert ref_sigs == [_IMPL_SIG, _IMPL_SIG]
    call_lines = [c["callSiteLine"] for c in index[_DB_SIG_A]["children"]]
    assert call_lines == [10, 20]


# ---------------------------------------------------------------------------
# CLI mutual exclusion: --db and --input
# ---------------------------------------------------------------------------


def test_db_and_input_mutually_exclusive(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "cfg-root",
            "--input",
            str(tmp_path / "x.json"),
            "--db",
            str(tmp_path / "x.duckdb"),
            "--from",
            "com.example.A",
            "--from-method",
            "alpha",
        ],
    )
    with pytest.raises(SystemExit) as exc_info:
        from org.mojo.tools.cfg_root import main

        main()
    assert exc_info.value.code == 2  # argparse error exit code
