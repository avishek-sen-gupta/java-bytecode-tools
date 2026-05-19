"""Thin query layer over the DuckDB program model index."""

from typing import TypedDict

import duckdb


class StatementRow(TypedDict):
    stmt_id: str
    method_sig: str
    ordinal: int
    line: int
    stmt_kind: str
    jimple: str
    ast: str
    block_id: str


class LocalRow(TypedDict):
    local_name: str
    local_type: str


class FieldRow(TypedDict):
    field_sig: str
    field_name: str
    field_type: str
    is_static: bool
    visibility: str


def callers_of(db: duckdb.DuckDBPyConnection, method_sig: str) -> list[str]:
    rows = db.execute(
        "SELECT DISTINCT method_sig FROM invocation WHERE target_sig = ?",
        [method_sig],
    ).fetchall()
    return [r[0] for r in rows]


def callees_of(db: duckdb.DuckDBPyConnection, method_sig: str) -> list[str]:
    rows = db.execute(
        "SELECT DISTINCT target_sig FROM invocation WHERE method_sig = ?",
        [method_sig],
    ).fetchall()
    return [r[0] for r in rows]


def stmts_in(db: duckdb.DuckDBPyConnection, method_sig: str) -> list[StatementRow]:
    rows = db.execute(
        "SELECT stmt_id, method_sig, ordinal, line, stmt_kind, jimple, ast, block_id "
        "FROM statement WHERE method_sig = ? ORDER BY ordinal",
        [method_sig],
    ).fetchall()
    return [
        StatementRow(
            stmt_id=r[0],
            method_sig=r[1],
            ordinal=r[2],
            line=r[3],
            stmt_kind=r[4],
            jimple=r[5],
            ast=r[6],
            block_id=r[7],
        )
        for r in rows
    ]


def locals_of(db: duckdb.DuckDBPyConnection, method_sig: str) -> list[LocalRow]:
    rows = db.execute(
        "SELECT local_name, local_type FROM local WHERE method_sig = ?",
        [method_sig],
    ).fetchall()
    return [LocalRow(local_name=r[0], local_type=r[1]) for r in rows]


def methods_of(db: duckdb.DuckDBPyConnection, class_name: str) -> list[str]:
    rows = db.execute(
        "SELECT method_sig FROM method WHERE class_name = ?",
        [class_name],
    ).fetchall()
    return [r[0] for r in rows]


def fields_of(db: duckdb.DuckDBPyConnection, class_name: str) -> list[FieldRow]:
    rows = db.execute(
        "SELECT field_sig, field_name, field_type, is_static, visibility "
        "FROM field WHERE class_name = ?",
        [class_name],
    ).fetchall()
    return [
        FieldRow(
            field_sig=r[0],
            field_name=r[1],
            field_type=r[2],
            is_static=r[3],
            visibility=r[4],
        )
        for r in rows
    ]


def subclasses_of(db: duckdb.DuckDBPyConnection, class_name: str) -> list[str]:
    rows = db.execute(
        """
        WITH RECURSIVE hier(class_name) AS (
            SELECT class_name FROM clazz WHERE superclass = ?
            UNION
            SELECT c.class_name FROM clazz c JOIN hier h ON c.superclass = h.class_name
        )
        SELECT class_name FROM hier
    """,
        [class_name],
    ).fetchall()
    return [r[0] for r in rows]


def implementors_of(db: duckdb.DuckDBPyConnection, interface_name: str) -> list[str]:
    rows = db.execute(
        """
        WITH RECURSIVE hier(class_name) AS (
            SELECT class_name FROM class_interface WHERE interface_name = ?
            UNION
            SELECT c.class_name FROM clazz c JOIN hier h ON c.superclass = h.class_name
        )
        SELECT class_name FROM hier
    """,
        [interface_name],
    ).fetchall()
    return [r[0] for r in rows]
