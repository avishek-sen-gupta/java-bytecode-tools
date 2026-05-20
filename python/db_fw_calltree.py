#!/usr/bin/env python3
"""
db-fw-calltree — replicate fw-calltree using DuckDB index lookups.

Usage:
  db-fw-calltree --db PATH --class FQCN --method METHOD [--pattern REGEX]...
                 [--max-depth N] [--output PATH]
"""

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

import duckdb

from fw_calltree import build_graph
from j2ee.index.calltree_loader import load_callees, load_callsites, load_method_lines

_MAX_RECURSION_DEPTH = 10_000


def main() -> None:
    sys.setrecursionlimit(_MAX_RECURSION_DEPTH)
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--db", required=True, type=Path, help="DuckDB index path")
    parser.add_argument("--class", dest="cls", required=True, metavar="FQCN")
    parser.add_argument("--method", required=True)
    parser.add_argument(
        "--pattern",
        action="append",
        dest="patterns",
        metavar="REGEX",
        help="Regex to match in-scope class names (repeatable, ORed); default: all",
    )
    parser.add_argument("--max-depth", type=int, default=0, metavar="N")
    parser.add_argument("--output", "-o", type=Path, metavar="PATH")
    args = parser.parse_args()

    db = duckdb.connect(str(args.db), read_only=True)
    print("[db-fw-calltree] loading callees...", file=sys.stderr)
    cg = load_callees(db)
    print(f"[db-fw-calltree] {len(cg)} callers loaded", file=sys.stderr)
    callsites = load_callsites(db)
    method_lines = load_method_lines(db)
    db.close()

    entry_re = re.compile(rf"^<{re.escape(args.cls)}: .+\b{re.escape(args.method)}\(")
    entries = [sig for sig in cg if entry_re.match(sig)]

    if not entries:
        print(
            f"ERROR: method '{args.method}' not found in '{args.cls}'", file=sys.stderr
        )
        sys.exit(1)

    if len(entries) > 1:
        print(
            f"WARNING: multiple overloads found, using: {entries[0]}", file=sys.stderr
        )

    pat = re.compile("|".join(args.patterns or [".*"]))
    nodes: dict[str, Any] = {}
    calls: list[Any] = []
    stats: dict[str, int] = {"visited": 0, "max_depth": 0}

    depth_msg = f" (max depth: {args.max_depth})" if args.max_depth else ""
    print(
        f"[db-fw-calltree] starting DFS from {entries[0]}{depth_msg}", file=sys.stderr
    )
    found = build_graph(
        entries[0],
        cg,
        pat,
        set(),
        set(),
        nodes,
        calls,
        callsites,
        method_lines,
        "",
        0,
        stats,
        args.max_depth,
    )
    print(
        f"[db-fw-calltree] done | {len(nodes)} nodes | {len(calls)} edges"
        f" | max depth {stats['max_depth']}",
        file=sys.stderr,
    )

    if not found:
        print(
            f"ERROR: no methods matching pattern reachable from '{args.method}'",
            file=sys.stderr,
        )
        sys.exit(1)

    output = {
        "nodes": nodes,
        "calls": calls,
        "metadata": {
            "tool": "db-fw-calltree",
            "entryClass": args.cls,
            "entryMethod": args.method,
            "root": entries[0],
        },
    }
    if args.output:
        args.output.write_text(json.dumps(output, indent=2) + "\n")
    else:
        json.dump(output, sys.stdout, indent=2)
        print()


if __name__ == "__main__":
    main()
