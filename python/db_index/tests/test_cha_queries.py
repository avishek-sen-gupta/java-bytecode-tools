from pathlib import Path
import duckdb
import pytest

from org.mojo.tools.db_index.build_index_db import load_all_tables
from org.mojo.tools.db_index.index_db import subclasses_of, implementors_of

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def db():
    conn = duckdb.connect(":memory:")
    load_all_tables(conn, FIXTURES)
    return conn


def test_subclasses_of_animal_includes_dog(db):
    result = subclasses_of(db, "com.example.Animal")
    assert "com.example.Dog" in result


def test_subclasses_of_animal_excludes_self(db):
    result = subclasses_of(db, "com.example.Animal")
    assert "com.example.Animal" not in result


def test_implementors_of_walkable_includes_dog(db):
    result = implementors_of(db, "com.example.Walkable")
    assert "com.example.Dog" in result


def test_subclasses_of_unknown_returns_empty(db):
    result = subclasses_of(db, "com.example.NoSuchClass")
    assert result == []


def test_implementors_of_walkable_includes_robot_via_runnable(db):
    """Robot implements Runnable which extends Walkable — multi-level interface chain."""
    result = implementors_of(db, "com.example.Walkable")
    assert "com.example.Robot" in result


def test_implementors_of_walkable_excludes_interfaces(db):
    """Runnable extends Walkable but is itself an interface — must not be in result."""
    result = implementors_of(db, "com.example.Walkable")
    assert "com.example.Runnable" not in result
