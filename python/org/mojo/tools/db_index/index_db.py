"""Thin query layer over the DuckDB program model index."""

from enum import StrEnum
from typing import TypedDict

import duckdb


class StmtKind(StrEnum):
    ASSIGN = "JAssignStmt"
    IF = "JIfStmt"
    INVOKE = "JInvokeStmt"
    RETURN = "JReturnStmt"
    RETURN_VOID = "JReturnVoidStmt"
    GOTO = "JGotoStmt"
    SWITCH = "JSwitchStmt"
    IDENTITY = "JIdentityStmt"
    THROW = "JThrowStmt"
    ENTER_MONITOR = "JEnterMonitorStmt"
    EXIT_MONITOR = "JExitMonitorStmt"
    NOP = "JNopStmt"


class InvokeKind(StrEnum):
    VIRTUAL = "virtual"
    STATIC = "static"
    INTERFACE = "interface"
    SPECIAL = "special"
    DYNAMIC = "dynamic"


class EdgeKind(StrEnum):
    NORMAL = "normal"
    TRUE_BRANCH = "true_branch"
    FALSE_BRANCH = "false_branch"
    EXCEPTION = "exception"


class Visibility(StrEnum):
    PUBLIC = "public"
    PROTECTED = "protected"
    PRIVATE = "private"
    PACKAGE = ""


class Scope(StrEnum):
    APP = "app"
    DEP = "dep"


class StatementRow(TypedDict):
    # stmt_kind values: see StmtKind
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
        WITH RECURSIVE
        -- Step 1: expand the full interface hierarchy (interface extends interface)
        ifaces(name) AS (
            SELECT ?
            UNION ALL
            SELECT ci.class_name
            FROM class_interface ci
            JOIN ifaces i ON ci.interface_name = i.name
            JOIN clazz cl ON cl.class_name = ci.class_name AND cl.is_interface = true
        ),
        -- Step 2: collect classes that directly implement any interface in the set
        direct_implementors(name) AS (
            SELECT ci.class_name
            FROM class_interface ci
            JOIN ifaces i ON ci.interface_name = i.name
            JOIN clazz cl ON cl.class_name = ci.class_name AND cl.is_interface = false
        ),
        -- Step 3: expand subclass hierarchy of those classes
        all_classes(name) AS (
            SELECT name FROM direct_implementors
            UNION ALL
            SELECT c.class_name
            FROM clazz c
            JOIN all_classes ac ON c.superclass = ac.name
        )
        SELECT DISTINCT name FROM all_classes
        """,
        [interface_name],
    ).fetchall()
    return [r[0] for r in rows]
