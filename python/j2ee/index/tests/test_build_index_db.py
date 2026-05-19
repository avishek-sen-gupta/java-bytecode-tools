from pathlib import Path
import duckdb

from j2ee.index.build_index_db import load_all_tables, TABLE_NAMES, WAVE1, WAVE2

FIXTURES = Path(__file__).parent / "fixtures"


def test_all_table_names_covered():
    """Every table in TABLE_NAMES must appear in WAVE1 or WAVE2."""
    covered = set(WAVE1) | set(WAVE2)
    assert covered == set(TABLE_NAMES)


def test_load_creates_all_tables():
    db = duckdb.connect(":memory:")
    load_all_tables(db, FIXTURES)
    tables = {row[0] for row in db.execute("SHOW TABLES").fetchall()}
    assert set(TABLE_NAMES) == tables


def _fetchone_int(db: duckdb.DuckDBPyConnection, sql: str) -> int:
    row = db.execute(sql).fetchone()
    assert row is not None
    return int(row[0])


def test_clazz_row_count():
    db = duckdb.connect(":memory:")
    load_all_tables(db, FIXTURES)
    assert _fetchone_int(db, "SELECT count(*) FROM clazz") == 3  # Animal, Dog, Walkable


def test_method_row_count():
    db = duckdb.connect(":memory:")
    load_all_tables(db, FIXTURES)
    assert _fetchone_int(db, "SELECT count(*) FROM method") == 3


def test_empty_tables_created():
    """Tables with empty fixture files must still exist."""
    db = duckdb.connect(":memory:")
    load_all_tables(db, FIXTURES)
    assert _fetchone_int(db, "SELECT count(*) FROM trap") == 0


def test_idempotent_reload():
    """Calling load_all_tables twice must not raise and must have same row counts."""
    db = duckdb.connect(":memory:")
    load_all_tables(db, FIXTURES)
    load_all_tables(db, FIXTURES)
    assert (
        _fetchone_int(db, "SELECT count(*) FROM clazz") == 3
    )  # not 6 — idempotent (DROP + recreate)
