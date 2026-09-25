"""flow-explain: a business-readable explainer page for one or more src-xcfg flows."""

import argparse
import json
import logging
import os
import sys
from pathlib import Path

from org.mojo.tools.flow_explain.analysis import analyse
from org.mojo.tools.flow_explain.jsonl_narrator import JsonlNarrator
from org.mojo.tools.flow_explain.narrator import LoremNarrator, Narrator
from org.mojo.tools.flow_explain.requests import build_requests
from org.mojo.tools.flow_explain.runner import load_records
from org.mojo.tools.flow_explain.render import (
    TEMPLATE_PATH,
    render_page,
    render_multi_page,
)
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

    if args.manifest:
        manifest = json.loads(args.manifest.read_text())
        hidden = args.hide_prefix or DEFAULT_HIDDEN
        tabs = []
        for tab_def in manifest["tabs"]:
            graph = json.loads(Path(tab_def["input"]).read_text())
            narration_path = tab_def.get("narration")
            narrator: Narrator = (
                JsonlNarrator(
                    build_requests(analyse(graph, hidden)),
                    load_records(Path(narration_path)),
                )
                if narration_path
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
            webgl_abs = tab_def.get("webgl_path", "")
            webgl_rel = (
                os.path.relpath(webgl_abs, args.output.parent)
                if webgl_abs and Path(webgl_abs).exists()
                else ""
            )
            tabs.append(
                {
                    "label": tab_def["label"],
                    "trigger": tab_def.get("trigger"),
                    "cics_programs": tab_def.get("cics_programs", []),
                    "screen_html": tab_def.get("screen_html", ""),
                    "webgl_path": webgl_rel,
                    "vm": view_model,
                }
            )
        args.output.write_text(render_multi_page(manifest["title"], tabs, template))
        log.info("%d tabs → %s", len(tabs), args.output)
        return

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
