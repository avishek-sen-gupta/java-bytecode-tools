"""flow-narrate: ask a model for every text a flow-explain page needs, once, and store it in JSONL."""

import argparse
import json
import logging
import sys
from collections import Counter
from pathlib import Path

from org.mojo.tools.flow_explain.analysis import analyse
from org.mojo.tools.flow_explain.completers import (
    Completer,
    LiteLLMCompleter,
    LoremCompleter,
)
from org.mojo.tools.flow_explain.requests import build_requests
from org.mojo.tools.flow_explain.runner import (
    appender,
    load_records,
    plan,
    run,
    write_records,
)

DEFAULT_MODEL = "bedrock/anthropic.claude-opus-5"
DEFAULT_HIDDEN = ["java.", "javax.", "jdk."]
LOREM_MODEL = "lorem"
RECURSION_LIMIT = 200_000

log = logging.getLogger("flow-narrate")
# LiteLLM installs its own INFO handler at import and logs every call; left alone it buries progress.
NOISY_LOGGERS = [
    "LiteLLM",
    "LiteLLM Router",
    "LiteLLM Proxy",
    "httpx",
    "botocore",
    "urllib3",
]


def quiet_library_logs() -> None:
    for name in NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Narrate a src-xcfg flow for flow-explain, caching results in JSONL"
    )
    parser.add_argument("--input", type=Path, required=True, help="src-xcfg JSON")
    parser.add_argument(
        "--output",
        type=Path,
        required=True,
        help="Narration JSONL (read, extended, compacted)",
    )
    parser.add_argument(
        "--model",
        default=DEFAULT_MODEL,
        help=f"LiteLLM model (default {DEFAULT_MODEL})",
    )
    parser.add_argument(
        "--backend",
        choices=["litellm", "lorem"],
        default="litellm",
        help="litellm calls the model; lorem writes offline placeholder text",
    )
    parser.add_argument(
        "--concurrency",
        type=int,
        default=4,
        help="Parallel requests per level (default 4)",
    )
    parser.add_argument(
        "--hide-prefix",
        action="append",
        default=[],
        help="Package prefix of library calls that are not outside systems (repeatable)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report new / cached / stale counts; call nothing",
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="[flow-narrate] %(message)s", stream=sys.stderr
    )
    quiet_library_logs()
    sys.setrecursionlimit(RECURSION_LIMIT)

    model = LOREM_MODEL if args.backend == "lorem" else args.model
    requests = build_requests(
        analyse(json.loads(args.input.read_text()), args.hide_prefix or DEFAULT_HIDDEN)
    )
    existing = load_records(args.output)
    kinds = Counter(r.kind.value for r in requests)
    log.info(
        "%d requests (%s) · model %s · concurrency %d",
        len(requests),
        ", ".join(f"{n} {k}" for k, n in kinds.items()),
        model,
        args.concurrency,
    )

    if args.dry_run:
        planned = plan(requests, model, existing)
        for kind, p in planned.items():
            log.info(
                "%s · %d new · %d cached · %d stale", kind, p.new, p.cached, p.stale
            )
        log.info(
            "total · %d new · %d cached · %d stale",
            sum(p.new for p in planned.values()),
            sum(p.cached for p in planned.values()),
            sum(p.stale for p in planned.values()),
        )
        return

    completer: Completer = (
        LoremCompleter() if args.backend == "lorem" else LiteLLMCompleter(args.model)
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    report = run(
        requests, completer, model, existing, appender(args.output), args.concurrency
    )
    write_records(args.output, load_records(args.output))
    if report.failed:
        log.error(
            "%d items failed; rerun to retry them (successful items are kept)",
            len(report.failed),
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
