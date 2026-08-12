"""Fold a projected trace's node lines into signed invocations and loop runs.

Signing is bottom-up and deep: an invocation's signature covers its own decisions and, recursively,
the signatures of everything it called. Two invocations share a signature only when the whole
subtree beneath them matched, so "1000 identical iterations" is a claim that has been checked rather
than one that merely looks true from the top.

A parent signs over its callees' *signature strings*, not their shapes, which is what makes the fold
one bounded-memory pass over the post-order stream: a callee's line is read before its caller's, so
its signature is already known, and it is dropped the moment its one consumer has used it.

Trip-count magnitude is deliberately excluded and only a ran/did-not-run bit is kept: with counts in
the signature, no data-dependent loop would ever fold, and almost every real loop is data-dependent.
"""

import argparse
import hashlib
import json
import logging
import sys
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from org.mojo.tools.trace_stream import EdgeKind, NodeKind, is_node, read_nodes

_log = logging.getLogger(__name__)

# Distinguishes "no argv given, read the command line" from "argv given and empty".
# `argv or None` conflates them, so main([]) parsed the host process's arguments.
NO_ARGS: list[str] = []

_CALL = "call"

DEFAULT_SPLIT_RATIO = 0.5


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


def _call_shape(item: dict, slot: int, by_slot: dict[int, str]) -> tuple:
    """A call's contribution to a signature: its callee's signature, or its static target.

    Signing over the callee's signature rather than its shape is what lets the fold stream: a parent
    never holds a descendant's shape. The equivalence relation is unchanged -- two parents match iff
    their callees' signatures matched -- but the values differ from the pre-streaming fold's.
    """
    if slot in by_slot:
        return ("callee", by_slot[slot])
    target = item.get("target", {})
    return (
        "opaque",
        target.get("cls", ""),
        target.get("method", ""),
        target.get("desc", ""),
    )


def _call_shapes(
    body: list[dict], slots: Iterable[int], by_slot: dict[int, str]
) -> tuple:
    """The contributions of the calls among the named body slots, in order.

    A slot is a body index, which is what a `call` edge names -- not the call's ordinal among the
    calls. `sql` and `hook` items are not calls, so they contribute nothing, but they do occupy body
    slots, and counting ordinals instead would mislay every call that follows one.
    """
    return tuple(
        _call_shape(body[slot], slot, by_slot)
        for slot in slots
        if body[slot].get("what", "") == _CALL
    )


def _invocation_shape(node: dict, by_slot: dict[int, str]) -> tuple:
    method = node.get("method", {})
    body = node.get("body", [])
    return (
        method.get("cls", ""),
        method.get("method", ""),
        method.get("desc", ""),
        node.get("exitKind", ""),
        tuple(decision_shape(d) for d in node.get("decisions", [])),
        _call_shapes(body, range(len(body)), by_slot),
    )


def _digest(shape: tuple) -> str:
    payload = json.dumps(shape, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def signature(node: dict, by_slot: dict[int, str]) -> str:
    """A digest of an invocation's whole execution shape, computed bottom-up.

    `by_slot` maps a body slot to the signature of the callee hanging from it, so everything this
    invocation called is already reduced to sixteen characters by the time it is signed.
    """
    return _digest(_invocation_shape(node, by_slot))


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


def _pass_signature(entry: dict, body: list[dict], by_slot: dict[int, str]) -> str:
    """A digest of one loop pass -- the decisions it made and the calls it made.

    The calls are part of it because two passes that took the same arm and called different methods
    did not do the same thing. A decisions-only digest folds them into one run and the difference
    disappears from the output entirely, which is the failure the deep signature exists to prevent.
    """
    return _digest(
        (
            tuple(decision_shape(d) for d in _pass_decisions(entry)),
            _call_shapes(body, entry.get("items", []), by_slot),
        )
    )


def runs_of(
    decision: dict, body: list[dict], by_slot: dict[int, str]
) -> tuple[Run, ...]:
    """Group a loop's consecutive identical passes into runs.

    Consecutive rather than bucketed: `999x A, 1x B` says an anomaly existed, `1-36 A, 37 B,
    38-1000 A` says where it was. A run carries the decisions of its first pass, which by
    construction are the decisions of every pass in it.

    `body` is the enclosing invocation's, which each pass names by index -- that is where the calls
    a pass made are read from, and `by_slot` is what those calls' callees signed as.
    """
    groups = decision.get("passes", [])
    signatures = [_pass_signature(entry, body, by_slot) for entry in groups]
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


def _fold_decision(
    decision: dict, body: list[dict], by_slot: dict[int, str], split_ratio: float
) -> dict:
    runs = runs_of(decision, body, by_slot)
    degraded = _degraded(runs, decision.get("passes", []), split_ratio)
    kept = {key: value for key, value in decision.items() if key != "passes"}
    return {
        **kept,
        "children": [
            _fold_decision(c, body, by_slot, split_ratio)
            for c in decision.get("children", [])
        ],
        "runs": (
            []
            if degraded
            else [_run_json(run, body, by_slot, split_ratio) for run in runs]
        ),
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


def _run_json(
    run: Run, body: list[dict], by_slot: dict[int, str], split_ratio: float
) -> dict:
    return {
        "first": run.first,
        "last": run.last,
        "signature": run.signature,
        "decisions": [
            _fold_decision(d, body, by_slot, split_ratio) for d in run.decisions
        ],
        "items": list(run.items),
    }


def fold_node(node: dict, by_slot: dict[int, str], split_ratio: float) -> dict:
    """One projected invocation, signed, with each loop's passes folded into runs.

    The body passes through untouched: a callee no longer hangs inside the call item that reached it,
    it is a node of its own with an edge naming that item's slot.
    """
    body = node.get("body", [])
    return {
        **node,
        "signature": signature(node, by_slot),
        "decisions": [
            _fold_decision(d, body, by_slot, split_ratio)
            for d in node.get("decisions", [])
        ],
    }


def fold_lines(
    lines: Iterable[str], split_ratio: float = DEFAULT_SPLIT_RATIO
) -> Iterator[str]:
    """Sign and fold a projected stream, in one bottom-up pass."""
    return _fold_into({}, lines, split_ratio)


def _fold_into(
    signatures: dict[int, str], lines: Iterable[str], split_ratio: float
) -> Iterator[str]:
    """The reduce, with its accumulator passed in so a test can watch it be pruned.

    A callee's signature has exactly one consumer -- its caller -- so `pop` drops it the moment that
    caller's line is written. Without the pop the dict grows to one entry per invocation in the
    trace, which is the whole memory bound of this stage.
    """
    for node, edges in read_nodes(lines):
        for edge in edges:
            yield json.dumps(edge)
        if node["n"] != NodeKind.INVOCATION.value:
            yield json.dumps(node)
            continue
        by_slot = {
            e["slot"]: signatures.pop(e["to"])
            for e in edges
            if e["e"] == EdgeKind.CALL.value
        }
        folded = fold_node(node, by_slot, split_ratio)
        signatures[node["id"]] = folded["signature"]
        yield json.dumps(folded)


def _decision_tree(decision: dict) -> Iterator[dict]:
    """A folded decision and its children -- deliberately not the decisions inside its runs.

    `runs` is the one edge in this tree that the split ratio can remove: a degraded loop has none,
    so anything counted through it appears at one ratio and vanishes at another.
    """
    yield decision
    for child in decision.get("children", []):
        yield from _decision_tree(child)


def _outer_loops(node: dict) -> list[dict]:
    """The loops this invocation ran, counting each loop nest once, from the outside.

    `distinctPasses` is what says a decision was a loop that ran: a plain conditional, and a loop
    that never entered its body, both report zero.

    A loop nested inside another loop's body is *not* counted, because trace_decide puts it in its
    parent's passes rather than its children, so the only route to it is through the parent's
    `runs`. Counting it would both move the population with --split-ratio and count one source
    `while` once per run of the enclosing loop. Same input, any ratio, same population.
    """
    return [
        d
        for top in node.get("decisions", [])
        for d in _decision_tree(top)
        if d.get("distinctPasses", 0) > 0
    ]


@dataclass(frozen=True)
class LoopCounts:
    """One invocation's contribution to the summary's loop counts.

    `rolled` and `degraded` partition `loops`: a loop that ran either folded into runs or was
    declined as degraded, never neither and never both.
    """

    loops: int
    rolled: int
    degraded: int


def _loop_counts(node: dict) -> LoopCounts:
    loops = _outer_loops(node)
    return LoopCounts(
        loops=len(loops),
        rolled=len([d for d in loops if d.get("runs", [])]),
        degraded=len([d for d in loops if d.get("degraded", False)]),
    )


def main(argv: list[str] = NO_ARGS) -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")
    parser = argparse.ArgumentParser(
        description="Fold projected trace lines into signed invocations and loop runs."
    )
    parser.add_argument(
        "--input",
        default="",
        help="trace-project output lines (reads stdin if omitted)",
    )
    parser.add_argument(
        "--output", default="", help="Write lines here (stdout if omitted)"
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

    lines = Path(args.input).open() if args.input else sys.stdin
    out = Path(args.output).open("w") if args.output else sys.stdout

    signed = 0
    distinct: set[str] = set()
    loops = 0
    rolled = 0
    degraded = 0
    for line in fold_lines(lines, split_ratio=args.split_ratio):
        out.write(line + "\n")
        record = json.loads(line)
        if not is_node(record) or record["n"] != NodeKind.INVOCATION.value:
            continue
        signed += 1
        distinct.add(record.get("signature", ""))
        counts = _loop_counts(record)
        loops += counts.loops
        rolled += counts.rolled
        degraded += counts.degraded

    out.flush()
    _log.info(
        "%d invocations signed, %d distinct / %d signatures, "
        "%d folded / %d outer loops, %d degraded / %d outer loops",
        signed,
        len(distinct),
        signed,
        rolled,
        loops,
        degraded,
        loops,
    )
