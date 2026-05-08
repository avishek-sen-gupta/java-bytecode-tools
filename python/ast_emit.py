"""CLI entry point for the AST fact emitter.

Usage:
    ast-emit --calltree calltree.json --source-dir ./src --output ast.json
    ast-emit --calltree calltree.json --source-dir ./mod1/src --source-dir ./mod2/src
"""

import argparse
import json
import sys
from pathlib import Path

from ast_extract import extract_ast
from ast_render import render_ast_json


def main():
    parser = argparse.ArgumentParser(
        description="Emit AST JSON from Java source files scoped by a call tree."
    )
    parser.add_argument(
        "--calltree", required=True, help="Path to fw-calltree JSON file"
    )
    parser.add_argument(
        "--source-dir",
        required=True,
        action="append",
        dest="source_dirs",
        help="Root of Java source tree (repeatable for multi-module projects)",
    )
    parser.add_argument("--output", help="Path for output JSON file (default: stdout)")
    args = parser.parse_args()

    calltree = json.loads(Path(args.calltree).read_text())
    source_dirs: tuple[Path, ...] = tuple(Path(d) for d in args.source_dirs)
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
