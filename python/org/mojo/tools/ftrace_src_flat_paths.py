"""CLI entry point for ftrace-src-flat-paths — CFG path enumeration tool.

Usage:
    ftrace-src-flat-paths --source-root ./project [--input file.json] [--output file.json]
    ftrace-src-flat-paths --source-dir src/main/java [--input file.json] [--output file.json]

Reads a SlicedTrace envelope (from ftrace-inter-slice or ftrace-intra-slice),
enumerates all source-to-sink execution paths, and outputs them as sequences
of (line, class, source_text) steps for LLM-based test generation.
"""

import argparse
import json
import sys
from pathlib import Path
from typing import cast

from org.mojo.tools.ftrace_src_flat_paths_assemble import assemble_inter_paths
from org.mojo.tools.ftrace_types import MethodCFG


def _discover_source_dirs(root: Path) -> tuple[Path, ...]:
    """Find all directories containing Java package trees under root.

    Scans for */src/main/java, */src, src/main/java, src patterns.
    Same logic as ast_emit._discover_source_dirs.
    """
    candidates = [
        p
        for pattern in ("*/src/main/java", "*/src", "src/main/java", "src")
        for p in sorted(root.glob(pattern))
        if p.is_dir()
    ]
    result: list[Path] = []
    for c in candidates:
        if any(str(c).startswith(str(s)) and c != s for s in result):
            continue
        if any(str(s).startswith(str(c)) and c != s for s in result):
            continue
        result.append(c)
    return tuple(result)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Enumerate execution paths through a sliced CFG with source enrichment."
    )
    parser.add_argument(
        "--input", type=Path, help="Input SlicedTrace JSON (default: stdin)"
    )
    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument(
        "--source-root",
        help="Project root — auto-discovers all */src/ directories",
    )
    source_group.add_argument(
        "--source-dir",
        action="append",
        dest="source_dirs",
        help="Root of Java source tree (repeatable for multi-module projects)",
    )
    parser.add_argument(
        "--max-paths",
        dest="max_paths",
        type=int,
        metavar="N",
        help="Limit output to the first N paths (default: no limit)",
    )
    parser.add_argument("--output", type=Path, help="Output file (default: stdout)")
    args = parser.parse_args()

    # Read input
    raw_json = args.input.read_text() if args.input else sys.stdin.read()
    envelope = json.loads(raw_json)

    # Validate sliceParams
    slice_params = envelope.get("sliceParams")
    if not slice_params:
        print("Error: input envelope has no 'sliceParams' key.", file=sys.stderr)
        sys.exit(1)

    # Resolve source directories
    if args.source_root:
        source_dirs = _discover_source_dirs(Path(args.source_root))
        if not source_dirs:
            print(
                f"No source directories found under {args.source_root}", file=sys.stderr
            )
            sys.exit(1)
        print(f"Discovered {len(source_dirs)} source dirs", file=sys.stderr)
    else:
        source_dirs = tuple(Path(d) for d in args.source_dirs)

    cfg = cast(MethodCFG, envelope.get("trace", {}))

    # Enumerate paths
    paths = assemble_inter_paths(cfg, slice_params, source_dirs)
    if args.max_paths:
        paths = paths[: args.max_paths]

    if not paths:
        from_line = slice_params.get("fromLine", "?")
        to_line = slice_params.get("toLine", "?")
        print(
            f"Error: no paths found between line {from_line} and line {to_line}.",
            file=sys.stderr,
        )
        sys.exit(1)

    # Build output
    output_data = {
        "sliceParams": slice_params,
        "paths": [{"steps": path} for path in paths],
    }
    output = json.dumps(output_data, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output)
        print(f"Wrote {len(paths)} path(s) to {args.output}", file=sys.stderr)
    else:
        print(output)


if __name__ == "__main__":
    main()
