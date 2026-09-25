"""flow-explain: a business-readable explainer page for one src-xcfg flow."""

import argparse
import json
import logging
import sys
from pathlib import Path

from org.mojo.tools.flow_explain.analysis import analyse
from org.mojo.tools.flow_explain.jsonl_narrator import JsonlNarrator
from org.mojo.tools.flow_explain.narrator import LoremNarrator, Narrator
from org.mojo.tools.flow_explain.requests import build_requests
from org.mojo.tools.flow_explain.runner import load_records
from org.mojo.tools.flow_explain.render import TEMPLATE_PATH, render_page
from org.mojo.tools.flow_explain.viewmodel import build_view_model

DEFAULT_HIDDEN = ["java.", "javax.", "jdk."]
# Region trees recurse once per nested construct; generated code nests else-if chains thousands deep.
RECURSION_LIMIT = 200_000

log = logging.getLogger("flow-explain")


def source_reader(base: Path):
    def read_lines(path: str) -> list[str]:
        resolved = Path(path) if Path(path).is_absolute() else base / path
        if not resolved.is_file():
            raise FileNotFoundError(
                f"source file not found: {resolved} (use --source-base)"
            )
        return resolved.read_text(encoding="utf-8", errors="replace").splitlines()

    return read_lines


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Render a src-xcfg flow as a business-readable HTML page"
    )
    parser.add_argument("--input", type=Path, required=True, help="src-xcfg JSON")
    parser.add_argument("--output", type=Path, required=True, help="HTML page to write")
    parser.add_argument(
        "--hide-prefix",
        action="append",
        default=[],
        help="Package prefix of calls that are library plumbing, not outside systems (repeatable; "
        "default java., javax., jdk.)",
    )
    parser.add_argument(
        "--narration",
        type=Path,
        help="JSONL written by flow-narrate; without it, narrative text is lorem ipsum",
    )
    parser.add_argument(
        "--source-base",
        type=Path,
        default=Path.cwd(),
        help="Resolves relative sourcePath values",
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="[flow-explain] %(message)s", stream=sys.stderr
    )
    sys.setrecursionlimit(RECURSION_LIMIT)

    graph = json.loads(args.input.read_text())
    hidden = args.hide_prefix or DEFAULT_HIDDEN
    narrator: Narrator = (
        JsonlNarrator(
            build_requests(analyse(graph, hidden)), load_records(args.narration)
        )
        if args.narration
        else LoremNarrator()
    )
    try:
        view_model = build_view_model(
            graph,
            narrator,
            source_reader(args.source_base),
            hidden,
        )
    except FileNotFoundError as e:
        log.error("%s", e)
        sys.exit(1)
    status = view_model["narration"]
    if status["source"] == "jsonl":
        log.info(
            "narration: %d narrated · %d missing · %d stale",
            status["narrated"],
            status["missing"],
            status["stale"],
        )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(render_page(view_model, TEMPLATE_PATH.read_text()))
    log.info(
        "%d chapters, %d cards, %d decisions, %d lanes → %s",
        len(view_model["chapters"]),
        len(view_model["cards"]),
        len(view_model["rules"]),
        len(view_model["lanes"]["lanes"]),
        args.output,
    )


if __name__ == "__main__":
    main()
