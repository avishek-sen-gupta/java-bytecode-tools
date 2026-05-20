"""CLI: print row counts for key tables in a DuckDB index."""

import argparse
from pathlib import Path

import duckdb


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Print row counts for key index tables."
    )
    parser.add_argument("--db", required=True, type=Path, help="DuckDB file path")
    args = parser.parse_args()

    db = duckdb.connect(str(args.db), read_only=True)
    for table in ["clazz", "method", "statement", "invocation"]:
        row = db.execute(f"SELECT count(*) FROM {table}").fetchone()
        count = row[0] if row else 0
        print(f"  {table:20s}: {count:>10,}")
    db.close()


if __name__ == "__main__":
    main()
