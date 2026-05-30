"""CLI entry point for the AST fact emitter.

Usage:
    ast-emit --calltree calltree.json --source-root ./project --output ast.json
    ast-emit --calltree calltree.json --source-dir ./src --output ast.json
    ast-emit --calltree calltree.json --source-dir ./mod1/src --source-dir ./mod2/src
"""

import argparse
import json
import sys
from pathlib import Path

from org.mojo.tools.ast_extract import extract_ast
from org.mojo.tools.ast_render import render_ast_json


def _discover_source_dirs(root: Path) -> tuple[Path, ...]:
    """Find all directories containing Java package trees under root.

    Scans for */src/, */src/main/java/, and src/main/java/ patterns.
    """
    candidates = [
        p
        for pattern in ("*/src/main/java", "*/src", "src/main/java", "src")
        for p in sorted(root.glob(pattern))
        if p.is_dir()
    ]
    # Deduplicate: if both Module/src/main/java and Module/src exist, prefer the deeper one
    result: list[Path] = []
    for c in candidates:
        # Skip if a deeper variant of the same module is already included
        if any(str(c).startswith(str(s)) and c != s for s in result):
            continue
        # Skip if this is a parent of an already-included deeper path
        if any(str(s).startswith(str(c)) and c != s for s in result):
            continue
        result.append(c)
    return tuple(result)


def main():
    parser = argparse.ArgumentParser(
        description="Emit AST JSON from Java source files scoped by a call tree."
    )
    parser.add_argument(
        "--calltree", required=True, help="Path to fw-calltree JSON file"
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
    parser.add_argument("--output", help="Path for output JSON file (default: stdout)")
    args = parser.parse_args()

    calltree = json.loads(Path(args.calltree).read_text())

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

    ast_output = extract_ast(calltree, source_dirs)
    json_str = render_ast_json(ast_output)

    if args.output:
        Path(args.output).write_text(json_str + "\n")
        print(
            f"Wrote {len(ast_output.classes)} classes to {args.output}",
            file=sys.stderr,
        )
    else:
        print(json_str)


if __name__ == "__main__":
    main()
