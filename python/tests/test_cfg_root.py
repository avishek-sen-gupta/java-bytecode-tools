"""Tests for cfg_root.py — TDD first pass.

All tests use synthetic MethodCFG dicts — no file I/O.
"""

import copy
import json
import sys

import pytest

from cfg_root import (
    build_envelope,
    collect_reachable,
    find_root_sig,
)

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
    "sourceLineCount": 21,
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
    "sourceLineCount": 21,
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
    "sourceLineCount": 21,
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
    "sourceLineCount": 11,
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
        "sourceLineCount": 11,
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
        from cfg_root import main

        main()
    assert exc_info.value.code == 1
