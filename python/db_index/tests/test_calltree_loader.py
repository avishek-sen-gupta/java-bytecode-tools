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


@pytest.fixture
def db():
    conn = duckdb.connect(":memory:")
    load_all_tables(conn, FIXTURES)
    yield conn
    conn.close()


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
