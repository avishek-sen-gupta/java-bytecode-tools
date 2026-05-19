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


def _count(db: duckdb.DuckDBPyConnection, table: str) -> int:
    row = db.execute(f"SELECT count(*) FROM {table}").fetchone() or (0,)
    return int(row[0])


def test_clazz_row_count():
    db = duckdb.connect(":memory:")
    load_all_tables(db, FIXTURES)
    assert _count(db, "clazz") == 5  # Animal, Dog, Walkable, Runnable, Robot


def test_method_row_count():
    db = duckdb.connect(":memory:")
    load_all_tables(db, FIXTURES)
    assert _count(db, "method") == 3


def test_empty_tables_created():
    """Tables with empty fixture files must still exist."""
    db = duckdb.connect(":memory:")
    load_all_tables(db, FIXTURES)
    assert _count(db, "trap") == 0


def test_idempotent_reload():
    """Calling load_all_tables twice must not raise and must have same row counts."""
    db = duckdb.connect(":memory:")
    load_all_tables(db, FIXTURES)
    load_all_tables(db, FIXTURES)
    assert _count(db, "clazz") == 5  # not 10 — idempotent (DROP + recreate)
