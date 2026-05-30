from pathlib import Path
import duckdb
import pytest

from org.mojo.tools.db_index.build_index_db import load_all_tables
from org.mojo.tools.db_index.index_db import (
    callers_of,
    callees_of,
    stmts_in,
    locals_of,
    methods_of,
    fields_of,
)

FIXTURES = Path(__file__).parent / "fixtures"

DOG_SPEAK = "<com.example.Dog: void speak()>"
DOG_WALK = "<com.example.Dog: void walk()>"
PRINTLN = "<java.io.PrintStream: void println(java.lang.String)>"


@pytest.fixture
def db():
    conn = duckdb.connect(":memory:")
    load_all_tables(conn, FIXTURES)
    return conn


def test_callees_of_dog_speak_contains_println(db):
    result = callees_of(db, DOG_SPEAK)
    assert PRINTLN in result


def test_callers_of_println_contains_dog_speak(db):
    result = callers_of(db, PRINTLN)
    assert DOG_SPEAK in result


def test_stmts_in_dog_speak_returns_three(db):
    result = stmts_in(db, DOG_SPEAK)
    assert len(result) == 3


def test_stmts_in_returns_ordered_by_ordinal(db):
    result = stmts_in(db, DOG_SPEAK)
    ordinals = [r["ordinal"] for r in result]
    assert ordinals == sorted(ordinals)


def test_stmts_in_row_has_stmt_id(db):
    result = stmts_in(db, DOG_SPEAK)
    assert all("stmt_id" in r for r in result)


def test_locals_of_dog_speak(db):
    result = locals_of(db, DOG_SPEAK)
    local_names = [r["local_name"] for r in result]
    assert "this" in local_names


def test_methods_of_dog(db):
    result = methods_of(db, "com.example.Dog")
    assert DOG_SPEAK in result
    assert DOG_WALK in result


def test_fields_of_dog(db):
    result = fields_of(db, "com.example.Dog")
    field_names = [r["field_name"] for r in result]
    assert "name" in field_names


def test_callers_of_returns_empty_list_for_unknown_method(db):
    result = callers_of(db, "<com.example.Nobody: void gone()>")
    assert result == []
