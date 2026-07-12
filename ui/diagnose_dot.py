"""Localise a graphviz failure for one method. Prints structure only, no source.

    cd ui && uv run python diagnose_dot.py --source-root <dir> --class <fqcn> --method <name> [--line N]

Renders the same CFG three ways to separate the possible causes:
  full         what cfg-ui actually emits
  no-clusters  same graph, region clusters dropped   -> fails only if clusters are the trigger
  ids-only     same graph, every label replaced by the block id
                                                     -> fails only if label CONTENT is the trigger
"""

import argparse
import re
from collections import Counter
from pathlib import Path

from cfg_dot import build_dot, render_svg
from cfg_lookup import find_source_file, run_java_src_cfg


def _node_defs(dot_src: str) -> Counter:
    return Counter(
        m.group(1)
        for m in (re.match(r"\s*(B\d+)\s*\[", line) for line in dot_src.splitlines())
        if m
    )


def _render(label: str, dot_src: str) -> None:
    try:
        svg = render_svg(dot_src)
        print(f"  {label:<12} RENDERS  ({len(svg)} bytes)")
    except RuntimeError as e:
        first = str(e).strip().splitlines()[0][:90]
        print(f"  {label:<12} FAILS    {first}")


def _strip_clusters(dot_src: str) -> str:
    """Drop subgraph wrappers, keep every node definition at top level."""
    out, depth = [], 0
    for line in dot_src.splitlines():
        if re.match(r"\s*subgraph cluster_\d+\s*\{", line):
            depth += 1
            continue
        if depth and re.match(r"\s*\}\s*$", line):
            depth -= 1
            continue
        if depth and re.match(r"\s*(label|style|color|fontcolor)\s*=", line):
            continue
        out.append(line)
    return "\n".join(out)


def _ids_only(trace: dict) -> dict:
    return {**trace, "blocks": [{**b, "stmts": []} for b in trace.get("blocks", [])]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source-root", required=True, type=Path)
    ap.add_argument("--class", required=True, dest="cls")
    ap.add_argument("--method", required=True)
    ap.add_argument("--line", type=int, default=0)
    args = ap.parse_args()

    source_file = find_source_file(args.source_root, args.cls)
    trace = run_java_src_cfg(source_file, args.cls, args.method, args.line).get(
        "trace", {}
    )

    blocks = trace.get("blocks", [])
    edges = trace.get("edges", [])
    regions = trace.get("regions", [])
    ids = {b["id"] for b in blocks}

    print(f"\nblocks={len(blocks)}  edges={len(edges)}  regions={len(regions)}")

    members = Counter(bid for r in regions for bid in r.get("blocks", []))
    print(f"  blocks in >1 region : {sorted(b for b, n in members.items() if n > 1)}")
    print(
        f"  region names unknown: {sorted({b for b in members if b not in ids})}"
    )

    endpoints = {e[k] for e in edges for k in ("fromBlock", "toBlock")}
    print(f"  edge -> unknown block: {sorted(endpoints - ids)}")

    reached, frontier = set(), [blocks[0]["id"]] if blocks else []
    while frontier:
        cur = frontier.pop()
        for e in edges:
            if e["fromBlock"] == cur and e["toBlock"] not in reached:
                reached.add(e["toBlock"])
                frontier.append(e["toBlock"])
    orphans = [b["id"] for b in blocks[1:] if b["id"] not in reached]
    print(f"  unreachable blocks  : {len(orphans)} {orphans[:12]}")

    full = build_dot(trace, [], args.source_root)
    dupes = sorted(b for b, n in _node_defs(full).items() if n > 1)
    print(f"  duplicate node defs : {dupes}")

    print("\nrender:")
    _render("full", full)
    _render("no-clusters", _strip_clusters(full))
    _render("ids-only", build_dot(_ids_only(trace), [], args.source_root))
    print()


if __name__ == "__main__":
    main()
