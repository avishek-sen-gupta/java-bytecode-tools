"""Fold a projected trace into a summary of what the execution did.

Signing is bottom-up and deep: an invocation's signature covers its own decisions and, recursively,
the signatures of everything it called. Two invocations share a signature only when the whole
subtree beneath them matched, so "1000 identical iterations" is a claim that has been checked rather
than one that merely looks true from the top.

Trip-count magnitude is deliberately excluded and only a ran/did-not-run bit is kept: with counts in
the signature, no data-dependent loop would ever fold, and almost every real loop is data-dependent.
"""

import argparse
import hashlib
import json
import logging
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

_log = logging.getLogger(__name__)

# Distinguishes "no argv given, read the command line" from "argv given and empty".
# `argv or None` conflates them, so main([]) parsed the host process's arguments.
NO_ARGS: list[str] = []

_CALL = "call"

DEFAULT_SPLIT_RATIO = 0.5


def _calls(body: Iterable[dict]) -> list[dict]:
    return [item for item in body if item.get("what", "") == _CALL]


def decision_shape(decision: dict) -> tuple:
    """The part of a decision that distinguishes one execution shape from another."""
    return (
        decision.get("kind", ""),
        decision.get("line", 0),
        decision.get("text", ""),
        tuple(decision.get("taken", [])),
        decision.get("iterations", 0) > 0,
        tuple(_run_shapes(decision)),
        tuple(decision_shape(c) for c in decision.get("children", [])),
    )


def _pass_decisions(entry: dict) -> list[dict]:
    return entry.get("decisions", [])


def _run_shapes(decision: dict) -> list:
    """One entry per group of consecutive identical passes -- the loop's shape, not its length."""
    shapes = [
        tuple(decision_shape(d) for d in _pass_decisions(p))
        for p in decision.get("passes", [])
    ]
    return [shape for i, shape in enumerate(shapes) if i == 0 or shape != shapes[i - 1]]


def _call_shape(call: dict) -> tuple:
    target = call.get("target", {})
    callees = call.get("callees", [])
    if callees:
        return ("callee", tuple(_invocation_shape(c) for c in callees))
    return (
        "opaque",
        target.get("cls", ""),
        target.get("method", ""),
        target.get("desc", ""),
    )


def _invocation_shape(inv: dict) -> tuple:
    method = inv.get("method", {})
    return (
        method.get("cls", ""),
        method.get("method", ""),
        method.get("desc", ""),
        inv.get("exitKind", ""),
        tuple(decision_shape(d) for d in inv.get("decisions", [])),
        tuple(_call_shape(c) for c in _calls(inv.get("body", []))),
    )


def signature(inv: dict) -> str:
    """A digest of an invocation's whole execution shape, computed bottom-up."""
    payload = json.dumps(_invocation_shape(inv), separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Run:
    """A maximal stretch of consecutive loop passes that all did the same thing.

    `first` and `last` are 1-based and inclusive, so they read the way a person counts iterations:
    the 38th pass of a `for (int i = 0; ...)` loop is the one where `i` is 37.

    `items` are the body indices of the run's first pass, which by construction are equivalent to
    every other pass in it: the calls a reader is shown for the run are the ones that really ran.
    """

    first: int
    last: int
    signature: str
    decisions: tuple
    items: tuple[int, ...]


def _pass_signature(entry: dict, body: list[dict]) -> str:
    """A digest of one loop pass -- the decisions it made and the calls it made.

    The calls are part of it because two passes that took the same arm and called different methods
    did not do the same thing. A decisions-only digest folds them into one run and the difference
    disappears from the output entirely, which is the failure the deep signature exists to prevent.
    """
    items = [body[i] for i in entry.get("items", [])]
    payload = json.dumps(
        (
            tuple(decision_shape(d) for d in _pass_decisions(entry)),
            tuple(_call_shape(c) for c in _calls(items)),
        ),
        separators=(",", ":"),
        default=str,
    )
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def runs_of(decision: dict, body: list[dict]) -> tuple[Run, ...]:
    """Group a loop's consecutive identical passes into runs.

    Consecutive rather than bucketed: `999x A, 1x B` says an anomaly existed, `1-36 A, 37 B,
    38-1000 A` says where it was. A run carries the decisions of its first pass, which by
    construction are the decisions of every pass in it.

    `body` is the enclosing invocation's, which each pass names by index -- that is where the calls
    a pass made are read from.
    """
    groups = decision.get("passes", [])
    signatures = [_pass_signature(entry, body) for entry in groups]
    starts = [
        i for i, sig in enumerate(signatures) if i == 0 or sig != signatures[i - 1]
    ]
    bounds = starts[1:] + [len(groups)]
    return tuple(
        Run(
            first=start + 1,
            last=end,
            signature=signatures[start],
            decisions=tuple(_pass_decisions(groups[start])),
            items=tuple(groups[start].get("items", [])),
        )
        for start, end in zip(starts, bounds)
    )


def _degraded(runs: tuple[Run, ...], passes: list, split_ratio: float) -> bool:
    """Whether the fold should decline to summarise this loop.

    A loop whose passes nearly all differ -- a stateful accumulator, say -- has no summary worth
    printing: emitting a thousand runs drowns the reader, and folding them as though uniform lies.

    The default ratio has no evidence behind it; it is a guess that half the passes differing is
    already too many to be a summary. Tune it with --split-ratio.
    """
    # One run is the most folded a loop can be, whatever the pass count. Without this floor the
    # ratio reports every single-iteration loop as unfoldable, since 1 > 0.5 * 1.
    if len(runs) <= 1:
        return False
    return len(runs) > split_ratio * len(passes)


def _fold_decision(decision: dict, body: list[dict], split_ratio: float) -> dict:
    runs = runs_of(decision, body)
    degraded = _degraded(runs, decision.get("passes", []), split_ratio)
    kept = {key: value for key, value in decision.items() if key != "passes"}
    return {
        **kept,
        "children": [
            _fold_decision(c, body, split_ratio) for c in decision.get("children", [])
        ],
        "runs": [] if degraded else [_run_json(run, body, split_ratio) for run in runs],
        "degraded": degraded,
        "distinctPasses": len(runs),
        "items": _covered_items(decision),
    }


def _covered_items(decision: dict) -> list[int]:
    """Every body item the loop's passes covered, in order.

    Kept even when degraded, because it is what says these items ran *inside* the loop rather than
    beside it. A reader shown them at the method's own level would be told they ran once each.
    """
    return [i for p in decision.get("passes", []) for i in p.get("items", [])]


def _run_json(run: Run, body: list[dict], split_ratio: float) -> dict:
    return {
        "first": run.first,
        "last": run.last,
        "signature": run.signature,
        "decisions": [_fold_decision(d, body, split_ratio) for d in run.decisions],
        "items": list(run.items),
    }


def _fold_item(item: dict, split_ratio: float) -> dict:
    if item.get("what", "") != _CALL:
        return item
    return {
        **item,
        "callees": [_fold_invocation(c, split_ratio) for c in item.get("callees", [])],
    }


def _fold_invocation(inv: dict, split_ratio: float) -> dict:
    body = inv.get("body", [])
    return {
        **inv,
        "signature": signature(inv),
        "decisions": [
            _fold_decision(d, body, split_ratio) for d in inv.get("decisions", [])
        ],
        "body": [_fold_item(item, split_ratio) for item in inv.get("body", [])],
    }


def fold(projected: dict, split_ratio: float = DEFAULT_SPLIT_RATIO) -> dict:
    """Sign every invocation in a projected walk and fold each loop's passes into runs."""
    return {
        **projected,
        "roots": [_fold_invocation(r, split_ratio) for r in projected.get("roots", [])],
    }


def _folded_invocations(inv: dict) -> Iterable[dict]:
    yield inv
    for item in inv.get("body", []):
        for callee in item.get("callees", []):
            yield from _folded_invocations(callee)


def _folded_decisions(decision: dict) -> Iterable[dict]:
    yield decision
    for child in decision.get("children", []):
        yield from _folded_decisions(child)
    for run in decision.get("runs", []):
        for nested in run.get("decisions", []):
            yield from _folded_decisions(nested)


def _summary(folded: dict) -> tuple[int, int, int, int]:
    """Invocations signed, distinct signatures, loops folded into runs, loops degraded."""
    invocations = [
        inv for root in folded.get("roots", []) for inv in _folded_invocations(root)
    ]
    decisions = [
        d
        for inv in invocations
        for top in inv.get("decisions", [])
        for d in _folded_decisions(top)
    ]
    return (
        len(invocations),
        len({inv.get("signature", "") for inv in invocations}),
        len([d for d in decisions if d.get("runs", [])]),
        len([d for d in decisions if d.get("degraded", False)]),
    )


def _read(path: str) -> str:
    """The named file, or stdin when no path was given, so the stages pipe."""
    return Path(path).read_text() if path else sys.stdin.read()


def main(argv: list[str] = NO_ARGS) -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")
    parser = argparse.ArgumentParser(
        description="Fold a projected trace into signed invocations and loop runs."
    )
    parser.add_argument(
        "--input", default="", help="trace-project output JSON (reads stdin if omitted)"
    )
    parser.add_argument(
        "--output", default="", help="Write JSON here (stdout if omitted)"
    )
    parser.add_argument(
        "--split-ratio",
        type=float,
        default=DEFAULT_SPLIT_RATIO,
        metavar="RATIO",
        help="Declare a loop degraded when distinct runs exceed RATIO x passes "
        f"(default: {DEFAULT_SPLIT_RATIO})",
    )
    args = parser.parse_args(sys.argv[1:] if argv is NO_ARGS else argv)

    projected = json.loads(_read(args.input))
    folded = fold(projected, split_ratio=args.split_ratio)

    signed, distinct, rolled, degraded = _summary(folded)
    _log.info(
        "%d invocations signed, %d distinct signatures, %d loops folded, %d degraded",
        signed,
        distinct,
        rolled,
        degraded,
    )

    payload = json.dumps(folded, indent=2)
    if args.output:
        Path(args.output).write_text(payload)
        _log.info("wrote %s", args.output)
    else:
        print(payload)
