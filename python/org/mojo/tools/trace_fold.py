"""Fold a projected trace into a summary of what the execution did.

Signing is bottom-up and deep: an invocation's signature covers its own decisions and, recursively,
the signatures of everything it called. Two invocations share a signature only when the whole
subtree beneath them matched, so "1000 identical iterations" is a claim that has been checked rather
than one that merely looks true from the top.

Trip-count magnitude is deliberately excluded and only a ran/did-not-run bit is kept: with counts in
the signature, no data-dependent loop would ever fold, and almost every real loop is data-dependent.
"""

import hashlib
import json
from collections.abc import Iterable

_CALL = "call"


def _calls(body: Iterable[dict]) -> list[dict]:
    return [item for item in body if item.get("what", "") == _CALL]


def decision_shape(decision: dict) -> tuple:
    """The part of a decision that distinguishes one execution shape from another."""
    return (
        decision.get("kind", ""),
        decision.get("line", 0),
        tuple(decision.get("taken", [])),
        decision.get("iterations", 0) > 0,
        tuple(_run_shapes(decision)),
        tuple(decision_shape(c) for c in decision.get("children", [])),
    )


def _run_shapes(decision: dict) -> list:
    """One entry per group of consecutive identical passes -- the loop's shape, not its length."""
    shapes = [
        tuple(decision_shape(d) for d in group) for group in decision.get("passes", [])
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
