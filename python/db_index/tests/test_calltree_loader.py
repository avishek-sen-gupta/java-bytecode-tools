# python/j2ee/index/tests/test_calltree_loader.py
from pathlib import Path
import duckdb
import pytest
from org.mojo.tools.db_index.build_index_db import load_all_tables
from org.mojo.tools.db_index.calltree_loader import (
    load_callees,
    load_callsites,
    load_method_lines,
)

FIXTURES = Path(__file__).parent / "fixtures"
DOG_SPEAK = "<com.example.Dog: void speak()>"
PRINTLN = "<java.io.PrintStream: void println(java.lang.String)>"
BARK = "<com.example.Dog: void bark()>"


@pytest.fixture
def db():
    conn = duckdb.connect(":memory:")
    load_all_tables(conn, FIXTURES)
    yield conn
    conn.close()


def test_load_callees_excludes_println_because_it_is_a_library_method(db):
    """`callees` is PROJECT-FILTERED, exactly as buildcg's is.

    This test used to assert the opposite -- that PrintStream.println IS a callee -- which
    encoded the very divergence it should have caught: buildcg keeps a callee only when the
    target is a project method with a body (verified on real output: its `callees` map contains
    ZERO library targets), while the DuckDB backend read the raw `invocation` table and walked
    into java.lang.String. The two backends of one tool disagreed about scope.
    """
    assert PRINTLN not in load_callees(db).get(DOG_SPEAK, [])


def test_load_callsites_still_records_the_println_call_site(db):
    """`callsites` is NOT filtered -- the library call SITE is kept, so downstream can show it
    as a `filtered` leaf. Only `callees`, which drives traversal, is project-filtered.
    """
    assert PRINTLN in load_callsites(db)[DOG_SPEAK]


def test_load_callees_returns_dict_of_lists(db):
    callees = load_callees(db)
    assert isinstance(callees, dict)
    assert all(isinstance(v, list) for v in callees.values())


def test_load_callsites_dog_speak_println_has_line(db):
    callsites = load_callsites(db)
    assert callsites[DOG_SPEAK][PRINTLN][0].get("line", 0) > 0


def test_load_callsites_returns_one_entry_per_invoke_statement(db):
    """The DuckDB `invocation` table is keyed on stmt_id -- a call site IS a statement.

    `load_callsites` used to do MIN(line) GROUP BY (method_sig, target_sig), collapsing N
    call sites into one line and discarding stmt_id entirely. That is the same collapse the
    JSON path was fixed for; the DB had the right key all along.
    """
    callsites = load_callsites(db)
    for targets in callsites.values():
        for sites in targets.values():
            assert isinstance(sites, list)
            assert all(isinstance(s, dict) for s in sites)


@pytest.fixture
def repeated_db():
    """Two invokes of the same callee from one caller -- what no fixture had, which is
    exactly why the collapse went unnoticed."""
    conn = duckdb.connect(":memory:")
    conn.execute(
        "CREATE TABLE statement (stmt_id VARCHAR, method_sig VARCHAR, line INT)"
    )
    conn.execute(
        "CREATE TABLE invocation (stmt_id VARCHAR, method_sig VARCHAR, target_sig VARCHAR)"
    )
    # BARK is a PROJECT method: it has statements, i.e. a body. That matters -- `callees` is
    # project-filtered, so a library callee (PRINTLN, no body) would not appear there at all.
    conn.execute(
        "INSERT INTO statement VALUES "
        f"('{DOG_SPEAK}#s2', '{DOG_SPEAK}', 7), ('{DOG_SPEAK}#s5', '{DOG_SPEAK}', 10), "
        f"('{BARK}#s1', '{BARK}', 20)"
    )
    conn.execute(
        "INSERT INTO invocation VALUES "
        f"('{DOG_SPEAK}#s2', '{DOG_SPEAK}', '{BARK}'), "
        f"('{DOG_SPEAK}#s5', '{DOG_SPEAK}', '{BARK}')"
    )
    yield conn
    conn.close()


def test_two_invokes_of_one_callee_are_two_call_sites(repeated_db):
    sites = load_callsites(repeated_db)[DOG_SPEAK][BARK]
    assert len(sites) == 2
    assert sorted(s.get("line", 0) for s in sites) == [7, 10]
    assert len({s.get("stmtId", "") for s in sites}) == 2


def test_load_callees_deduplicates_a_repeated_callee(repeated_db):
    """`invocation` has one row per call site, so a naive SELECT yields the callee twice.

    The JSON `callees` map is deduplicated. If this one is not, build_graph walks that
    callee once per row AND emits its per-call-site edges each time -- N*N edges.
    """
    assert load_callees(repeated_db)[DOG_SPEAK] == [BARK]


def test_load_method_lines_dog_speak_has_valid_range(db):
    method_lines = load_method_lines(db)
    lines = method_lines[DOG_SPEAK]
    assert lines["lineStart"] > 0
    assert lines["lineEnd"] >= lines["lineStart"]


def test_load_method_lines_returns_dict_of_dicts(db):
    method_lines = load_method_lines(db)
    assert isinstance(method_lines, dict)
    assert all("lineStart" in v and "lineEnd" in v for v in method_lines.values())


@pytest.fixture
def library_db():
    """A caller that invokes BOTH a project method (has a body) and a library method (does not).

    buildcg's `callees` map is PROJECT-FILTERED: `projectSigs.contains(target)` keeps only
    targets that are themselves project methods with bodies. The DuckDB backend read the raw
    `invocation` table, which holds every target including JDK methods -- so the two backends
    of the same tool disagreed about scope, and db-fw-calltree walked into java.lang.String.
    Caught only by running both backends against real buildcg output.
    """
    conn = duckdb.connect(":memory:")
    conn.execute(
        "CREATE TABLE statement (stmt_id VARCHAR, method_sig VARCHAR, line INT)"
    )
    conn.execute(
        "CREATE TABLE invocation (stmt_id VARCHAR, method_sig VARCHAR, target_sig VARCHAR)"
    )
    # Both DOG_SPEAK and the project callee have statements (i.e. bodies). PRINTLN does not.
    project_callee = "<com.example.Dog: void bark()>"
    conn.execute(
        "INSERT INTO statement VALUES "
        f"('{DOG_SPEAK}#s1', '{DOG_SPEAK}', 5), ('{project_callee}#s1', '{project_callee}', 9)"
    )
    conn.execute(
        "INSERT INTO invocation VALUES "
        f"('{DOG_SPEAK}#s1', '{DOG_SPEAK}', '{project_callee}'), "
        f"('{DOG_SPEAK}#s1', '{DOG_SPEAK}', '{PRINTLN}')"
    )
    yield conn
    conn.close()


def test_load_callees_excludes_targets_with_no_body(library_db):
    """A library target has no statements, so it is not a project method and is not a callee."""
    assert load_callees(library_db)[DOG_SPEAK] == ["<com.example.Dog: void bark()>"]


def test_load_callsites_still_records_library_call_sites(library_db):
    """`callsites` is NOT project-filtered -- library targets belong there, and are what make
    `filtered` leaves possible downstream. Only `callees` (which drives traversal) is filtered.
    """
    assert PRINTLN in load_callsites(library_db)[DOG_SPEAK]
