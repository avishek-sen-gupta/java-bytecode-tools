# python/compare_calltrees.py
"""
compare-calltrees — run calltree and db-fw-calltree on the same entry point
and print a node/edge diff summary.

Usage:
  compare-calltrees --callgraph PATH --db PATH
                    --class FQCN --method METHOD
                    [--pattern REGEX]... [--max-depth N]
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import TypedDict

EdgeKey = tuple[str, str, str]


def edge_key(call: dict) -> EdgeKey:
    """(caller, callee, call-site statement) -- the identity of a call EDGE.

    (from, to) is NOT the identity. A caller may invoke the same callee from several
    statements, and each is a distinct call site. Keyed on the pair alone, this tool cannot
    see three of a pair's four call sites disappear -- which is precisely the divergence it
    exists to catch.

    An unreachable call site has no statement id; it keys on "" and stays comparable.
    """
    return (call["from"], call["to"], call.get("callSiteStmtId", ""))


def edge_keys(calls: list[dict]) -> set[EdgeKey]:
    return {edge_key(c) for c in calls}


class _CalltreeResult(TypedDict):
    nodes: dict[str, object]
    calls: list[dict[str, str]]
    metadata: dict[str, str]


def run_tool(cmd: list[str]) -> _CalltreeResult:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"ERROR running {cmd[0]}:\n{result.stderr}", file=sys.stderr)
        sys.exit(1)
    return json.loads(result.stdout)


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--callgraph", required=True, type=Path)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument("--class", dest="cls", required=True)
    parser.add_argument("--method", required=True)
    parser.add_argument("--pattern", action="append", dest="patterns", default=[])
    parser.add_argument("--max-depth", type=int, default=0)
    args = parser.parse_args()

    shared_args = [
        *(["--max-depth", str(args.max_depth)] if args.max_depth else []),
        *[a for p in args.patterns for a in ("--pattern", p)],
    ]

    print("=== Running calltree ===", file=sys.stderr)
    fw_out = run_tool(
        [
            "uv",
            "run",
            "calltree",
            "--callgraph",
            str(args.callgraph),
            "--from-class",
            args.cls,
            "--from-method",
            args.method,
        ]
        + shared_args
    )

    print("=== Running db-fw-calltree ===", file=sys.stderr)
    db_out = run_tool(
        [
            "uv",
            "run",
            "db-fw-calltree",
            "--db",
            str(args.db),
            "--class",
            args.cls,
            "--method",
            args.method,
        ]
        + shared_args
    )

    fw_nodes = set(fw_out["nodes"])
    db_nodes = set(db_out["nodes"])
    common_nodes = fw_nodes & db_nodes
    only_fw = fw_nodes - db_nodes
    only_db = db_nodes - fw_nodes

    fw_edges = edge_keys(fw_out["calls"])
    db_edges = edge_keys(db_out["calls"])
    common_edges = fw_edges & db_edges
    only_fw_edges = fw_edges - db_edges
    only_db_edges = db_edges - fw_edges

    print(f"\n{'='*60}")
    print(f"Entry: {args.cls}.{args.method}")
    print(f"{'='*60}")
    print("\nNODES")
    print(f"  calltree     : {len(fw_nodes):>6}")
    print(f"  db-calltree  : {len(db_nodes):>6}")
    print(f"  common       : {len(common_nodes):>6}")
    print(f"  only in fw   : {len(only_fw):>6}")
    print(f"  only in db   : {len(only_db):>6}")
    print("\nEDGES")
    print(f"  calltree     : {len(fw_edges):>6}")
    print(f"  db-calltree  : {len(db_edges):>6}")
    print(f"  common       : {len(common_edges):>6}")
    print(f"  only in fw   : {len(only_fw_edges):>6}")
    print(f"  only in db   : {len(only_db_edges):>6}")

    if only_fw:
        print(f"\nNodes only in calltree ({len(only_fw)}):")
        for n in sorted(only_fw):
            print(f"  {n}")
    if only_db:
        print(f"\nNodes only in db-fw-calltree ({len(only_db)}):")
        for n in sorted(only_db):
            print(f"  {n}")


if __name__ == "__main__":
    main()
