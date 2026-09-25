"""flow-explain: a business-readable explainer page for one src-xcfg flow."""

import argparse
import json
import logging
import sys
from collections.abc import Callable
from pathlib import Path

from org.mojo.tools.flow_explain.analysis import analyse
from org.mojo.tools.flow_explain.graph import XcfgGraph
from org.mojo.tools.flow_explain.jsonl_narrator import JsonlNarrator
from org.mojo.tools.flow_explain.manifest import Manifest, page_tab
from org.mojo.tools.flow_explain.narrator import LoremNarrator, Narrator
from org.mojo.tools.flow_explain.requests import build_requests
from org.mojo.tools.flow_explain.runner import load_records
from org.mojo.tools.flow_explain.render import (
    TEMPLATE_PATH,
    render_page,
    render_multi_page,
)
from org.mojo.tools.flow_explain.viewmodel import ViewModel, build_view_model

DEFAULT_HIDDEN = ["java.", "javax.", "jdk."]
NO_NARRATION = Path("")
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


def narrator_for(graph: XcfgGraph, narration: Path, hidden: list[str]) -> Narrator:
    if narration == NO_NARRATION:
        return LoremNarrator()
    return JsonlNarrator(
        build_requests(analyse(graph, hidden)), load_records(narration)
    )


def view_model_or_exit(
    graph: XcfgGraph,
    narration: Path,
    read_source: Callable[[str], list[str]],
    hidden: list[str],
) -> ViewModel:
    try:
        return build_view_model(
            graph, narrator_for(graph, narration, hidden), read_source, hidden
        )
    except FileNotFoundError as e:
        log.error("%s", e)
        sys.exit(1)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Render a src-xcfg flow as a business-readable HTML page"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--input", type=Path, help="src-xcfg JSON")
    group.add_argument(
        "--manifest", type=Path, help="manifest JSON for multi-tab rendering"
    )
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

    template = TEMPLATE_PATH.read_text()
    args.output.parent.mkdir(parents=True, exist_ok=True)

    hidden = args.hide_prefix or DEFAULT_HIDDEN
    read_source = source_reader(args.source_base)

    if args.manifest:
        import os

        manifest: Manifest = json.loads(args.manifest.read_text())
        tabs = [
            page_tab(
                tab,
                view_model_or_exit(
                    json.loads(Path(tab["input"]).read_text()),
                    Path(tab.get("narration", "")),
                    read_source,
                    hidden,
                ),
            )
            for tab in manifest["tabs"]
        ]
        for tab in tabs:
            wp = tab.get("webgl_path", "")
            if wp and Path(wp).exists():
                tab["webgl_path"] = os.path.relpath(wp, args.output.parent)
        args.output.write_text(render_multi_page(manifest["title"], tabs, template))
        log.info("%d tabs → %s", len(tabs), args.output)
        return

    view_model = view_model_or_exit(
        json.loads(args.input.read_text()),
        args.narration or NO_NARRATION,
        read_source,
        hidden,
    )
    status = view_model["narration"]
    if status["source"] == "jsonl":
        log.info(
            "narration: %d narrated · %d missing · %d stale",
            status["narrated"],
            status["missing"],
            status["stale"],
        )
    args.output.write_text(render_page(view_model, template))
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
