"""CLI entry point for the Prolog fact emitter.

Usage:
    python prolog_emit.py --cfg trace.json --ddg ddg.json --ast ast.json --output facts.pl
"""

import argparse
import json
import logging
import sys
from pathlib import Path

from org.mojo.tools.prolog_extract import extract_combined
from org.mojo.tools.prolog_render import render_fact_base

_log = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(
        description="Emit Prolog/Datalog facts from CFG + DDG JSON."
    )
    parser.add_argument("--cfg", required=True, help="Path to CFG JSON file")
    parser.add_argument("--ddg", required=True, help="Path to DDG JSON file")
    parser.add_argument("--ast", required=True, help="Path to AST JSON file")
    parser.add_argument("--output", required=True, help="Path for output .pl file")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")

    _log.info("Loading input files...")
    cfg_text = Path(args.cfg).read_text()
    ddg_text = Path(args.ddg).read_text()
    ast_text = Path(args.ast).read_text()
    _log.info(
        "Loaded CFG (%d bytes), DDG (%d bytes), AST (%d bytes)",
        len(cfg_text),
        len(ddg_text),
        len(ast_text),
    )

    cfg_json = json.loads(cfg_text)
    ddg_json = json.loads(ddg_text)
    ast_json = json.loads(ast_text)

    _log.info("Extracting facts...")
    fact_base = extract_combined(cfg_json, ddg_json, ast_json)
    _log.info(
        "Extraction complete: %d methods, %d classes, %d fields, %d types in registry",
        len(fact_base.registry.methods),
        len(fact_base.registry.classes),
        len(fact_base.registry.fields),
        len(fact_base.registry.types),
    )

    _log.info("Rendering Prolog facts...")
    prolog_text = render_fact_base(fact_base)

    Path(args.output).write_text(prolog_text)
    _log.info("Wrote %d lines to %s", len(prolog_text.splitlines()), args.output)


if __name__ == "__main__":
    main()
