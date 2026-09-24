"""Which methods are chapters, and what each statement is in the business reading of the flow."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from org.mojo.tools.flow_explain.graph import (
    MethodGraph,
    NodeKind,
    XcfgNode,
    call_targets,
)

STRUCTURAL = frozenset(
    {NodeKind.ENTRY, NodeKind.EXIT, NodeKind.CATCH, NodeKind.FINALLY}
)
EXITS = frozenset({NodeKind.RETURN, NodeKind.THROW})
JUMPS = frozenset({NodeKind.BREAK, NodeKind.CONTINUE})


class StepKind(Enum):
    ACTION = "action"
    CALL = "call"
    EXTERNAL = "external"
    EXIT = "exit"
    ALWAYS = "always"
    SKIP = "skip"


@dataclass(frozen=True)
class Step:
    kind: StepKind
    target: str = ""


def owner(signature: str) -> str:
    """`<pkg.Class: R m(A)>` → `pkg.Class`."""
    return signature[1 : signature.index(":")]


def external_to(
    methods: dict[str, MethodGraph], hidden_prefixes: list[str]
) -> Callable[[str], bool]:
    """An outside system: a call target with no source here, outside the hidden (library) packages."""

    def is_external(signature: str) -> bool:
        return signature not in methods and not any(
            owner(signature).startswith(p) for p in hidden_prefixes
        )

    return is_external


def _intrinsically_significant(
    method: MethodGraph, is_external: Callable[[str], bool]
) -> bool:
    kinds = [NodeKind(n["kind"]) for n in method.nodes.values()]
    statements = [k for k in kinds if k not in STRUCTURAL]
    return (
        NodeKind.COND in kinds
        or len(statements) > 1
        or any(is_external(t) for n in method.nodes.values() for t in call_targets(n))
    )


def _calls_any(method: MethodGraph, signatures: frozenset[str]) -> bool:
    return any(t in signatures for n in method.nodes.values() for t in call_targets(n))


def chapter_methods(
    methods: dict[str, MethodGraph], is_external: Callable[[str], bool]
) -> frozenset[str]:
    """Methods worth a chapter: a decision, a loop, an outside call, more than one statement, or a
    call to another chapter. Everything else folds into the statement that calls it."""
    root = next(iter(methods))
    base = frozenset(
        {root}
        | {s for s, m in methods.items() if _intrinsically_significant(m, is_external)}
    )

    def grow(current: frozenset[str]) -> frozenset[str]:
        grown = current | {s for s, m in methods.items() if _calls_any(m, current)}
        return current if grown == current else grow(grown)

    return grow(base)


def classifier(
    chapters: frozenset[str], is_external: Callable[[str], bool]
) -> Callable[[XcfgNode], Step]:
    def classify(node: XcfgNode) -> Step:
        kind = NodeKind(node["kind"])
        targets = call_targets(node)
        chapter = next((t for t in targets if t in chapters), "")
        outside = next((t for t in targets if is_external(t)), "")
        if kind in EXITS:
            return Step(StepKind.EXIT, chapter)
        if kind == NodeKind.FINALLY:
            return Step(StepKind.ALWAYS)
        if kind in JUMPS:
            return Step(StepKind.SKIP)
        if chapter:
            return Step(StepKind.CALL, chapter)
        if outside:
            return Step(StepKind.EXTERNAL, outside)
        return Step(StepKind.ACTION)

    return classify
