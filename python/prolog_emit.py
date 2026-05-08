"""CLI entry point for the Prolog fact emitter.

Usage:
    python prolog_emit.py --cfg trace.json --ddg ddg.json --output facts.pl
    python prolog_emit.py --cfg trace.json --ddg ddg.json --ast ast.json --output facts.pl
"""

import argparse
import json
from pathlib import Path

from prolog_extract import extract_combined
from prolog_render import render_fact_base


def main():
    parser = argparse.ArgumentParser(
        description="Emit Prolog/Datalog facts from CFG + DDG JSON."
    )
    parser.add_argument("--cfg", required=True, help="Path to CFG JSON file")
    parser.add_argument("--ddg", required=True, help="Path to DDG JSON file")
    parser.add_argument("--ast", help="Path to AST JSON file (optional)")
    parser.add_argument("--output", required=True, help="Path for output .pl file")
    args = parser.parse_args()

    cfg_json = json.loads(Path(args.cfg).read_text())
    ddg_json = json.loads(Path(args.ddg).read_text())
    ast_json = json.loads(Path(args.ast).read_text()) if args.ast else {}

    fact_base = extract_combined(cfg_json, ddg_json, ast_json)
    prolog_text = render_fact_base(fact_base)

    Path(args.output).write_text(prolog_text)
    print(f"Wrote {len(prolog_text.splitlines())} facts to {args.output}")


if __name__ == "__main__":
    main()
