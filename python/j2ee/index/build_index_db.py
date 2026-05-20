"""CLI and library: load 18 TSV files into a DuckDB database."""

import argparse
import concurrent.futures
from pathlib import Path

import duckdb

from j2ee.index._schema import CREATE_TABLES

TABLE_NAMES = [
    "clazz",
    "class_interface",
    "class_annotation",
    "method",
    "method_param",
    "method_annotation",
    "field",
    "local",
    "statement",
    "cfg_edge",
    "basic_block_edge",
    "trap",
    "invocation",
    "invocation_arg",
    "field_read",
    "field_write",
    "static_field_read",
    "static_field_write",
]

WAVE1 = ["clazz", "method", "field"]
WAVE2 = [t for t in TABLE_NAMES if t not in WAVE1]


def _copy_table(db: duckdb.DuckDBPyConnection, tsv_dir: Path, table: str) -> None:
    tsv = tsv_dir / f"{table}.tsv"
    if not tsv.exists():
        return
    if tsv.stat().st_size == 0:
        return
    tsv_str = str(tsv)
    if "'" in tsv_str:
        raise ValueError(f"TSV path contains single quote: {tsv_str}")
    db.execute(
        f"COPY {table} FROM '{tsv_str}' (DELIMITER '\t', HEADER FALSE, NULLSTR 'NULL', QUOTE '')"
    )


def _load_wave(db: duckdb.DuckDBPyConnection, tsv_dir: Path, tables: list[str]) -> None:
    with concurrent.futures.ThreadPoolExecutor() as pool:
        futures = [pool.submit(_copy_table, db, tsv_dir, t) for t in tables]
        for f in concurrent.futures.as_completed(futures):
            f.result()


def load_all_tables(db: duckdb.DuckDBPyConnection, tsv_dir: Path) -> None:
    """Drop all tables, recreate schema, load TSVs in two parallel waves."""
    for table in reversed(TABLE_NAMES):
        db.execute(f"DROP TABLE IF EXISTS {table}")
    db.execute(CREATE_TABLES)
    _load_wave(db, tsv_dir, WAVE1)
    _load_wave(db, tsv_dir, WAVE2)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Load TSV index files into a DuckDB database."
    )
    parser.add_argument(
        "--tsv-dir",
        required=True,
        type=Path,
        dest="tsv_dir",
        help="Directory containing the 18 TSV files",
    )
    parser.add_argument(
        "--db", required=True, type=Path, help="Output DuckDB file path"
    )
    args = parser.parse_args()

    db = duckdb.connect(str(args.db))
    load_all_tables(db, args.tsv_dir)
    db.close()
    print(f"Loaded index into {args.db}")


if __name__ == "__main__":
    main()
