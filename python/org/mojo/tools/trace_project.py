"""Resolve a runtime trace's line steps onto the blocks of a source CFG.

A step carries a source line, and several blocks can report the same line: java-src-cfg splits
short-circuit operands and ternaries into their own blocks, and a loop header shares its line with
the condition it tests. A global line-to-block map is therefore not a function. Resolution instead
follows the CFG from the block the execution is currently in, so only reachable candidates are
considered, and a loop's revisit of its header falls out naturally.
"""

import argparse
import json
import logging
import re
import sys
from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

from tree_sitter import Parser

from org.mojo.tools.java_src_cfg import (
    JAVA_LANGUAGE,
    build_method_cfg,
    cfg_to_json,
    find_method_overload_lines,
    find_method_param_types,
)
from org.mojo.tools.xtrace_source_enrich import (
    DEFAULT_SOURCE_PATTERN,
    discover_source_dirs,
    find_java_file,
)

_log = logging.getLogger(__name__)

NO_BLOCK = ""
NO_PATH = Path("")


_CALLED_NAME = re.compile(r"\b(\w+)\s*\(")


@dataclass(frozen=True)
class Cfg:
    entry: str
    lines: dict[str, frozenset[int]]
    successors: dict[str, tuple[str, ...]]
    calls: dict[str, frozenset[str]] = field(default_factory=dict)


def _called_names(stmts: list[dict]) -> frozenset[str]:
    """Method names this block's source text invokes.

    Lets a call event pick between blocks reporting the same source line: in
    `if (c) { add(i); }` the condition and the arm are both on that line, but only the arm's text
    invokes `add`.
    """
    return frozenset(
        name for s in stmts for name in _CALLED_NAME.findall(s.get("text", ""))
    )


def cfg_of(trace: dict) -> Cfg:
    """Read the blocks and edges of one java-src-cfg method CFG."""
    blocks = trace.get("blocks", [])
    lines = {
        b["id"]: frozenset(
            n
            for s in b.get("stmts", [])
            for n in range(s["line"], s.get("endLine", s["line"]) + 1)
        )
        for b in blocks
    }
    successors: dict[str, list[str]] = {b["id"]: [] for b in blocks}
    for edge in trace.get("edges", []):
        successors.setdefault(edge["fromBlock"], []).append(edge["toBlock"])
    return Cfg(
        entry=blocks[0]["id"] if blocks else NO_BLOCK,
        lines=lines,
        successors={bid: tuple(succ) for bid, succ in successors.items()},
        calls={b["id"]: _called_names(b.get("stmts", [])) for b in blocks},
    )


def _nearest_with_line(cfg: Cfg, start: str, line: int) -> str:
    """Breadth-first search from start for the closest block reporting line.

    Breadth-first so that "nearest" means fewest edges, and edges are followed in declaration
    order, which makes the choice deterministic when two candidates sit at the same distance.
    The start block is not a candidate -- the caller has already checked it.
    """
    seen = {start}
    queue = deque(cfg.successors.get(start, ()))
    while queue:
        block = queue.popleft()
        if block in seen:
            continue
        seen.add(block)
        if line in cfg.lines.get(block, frozenset()):
            return block
        queue.extend(cfg.successors.get(block, ()))
    return NO_BLOCK


def _nearest_calling(cfg: Cfg, start: str, line: int, name: str) -> str:
    """Closest block reporting `line` whose source text invokes `name`."""
    seen = {start}
    queue = deque(cfg.successors.get(start, ()))
    while queue:
        block = queue.popleft()
        if block in seen:
            continue
        seen.add(block)
        if line in cfg.lines.get(block, frozenset()) and name in cfg.calls.get(
            block, frozenset()
        ):
            return block
        queue.extend(cfg.successors.get(block, ()))
    return NO_BLOCK


def _arrives_at(cfg: Cfg, start: str, line: int) -> bool:
    """Whether `line` is the next source line executed on entering `start`.

    True for the block reporting `line`, and for a statement-free block leading to it: java-src-cfg
    emits empty join blocks between an if-arm and what follows, so a jump's landing block is often
    a hop or two from the line the jump names. A block that reports lines of its own is not a
    pass-through -- reaching `line` beyond it means executing those first.
    """
    seen: set[str] = set()
    queue = deque([start])
    while queue:
        block = queue.popleft()
        if block in seen:
            continue
        seen.add(block)
        own = cfg.lines.get(block, frozenset())
        if line in own:
            return True
        if not own:
            queue.extend(cfg.successors.get(block, ()))
    return False


def _branch_destination(cfg: Cfg, condition: str, item: dict) -> str:
    """Successor of `condition` that a conditional jump reached, or NO_BLOCK.

    `taken` means control arrived at `targetLine`; a fall-through went to the other successor. The
    target line is read rather than assumed because javac's jump polarity is construct-dependent:
    an `if` jumps past its body, a `do { } while (c)` jumps back into it.

    NO_BLOCK when the target line does not pick out exactly one successor -- a synthetic target
    with no line information, or both successors arriving there. Guessing would silently swap the
    arms of the construct, which is worse than declining to say.
    """
    successors = cfg.successors.get(condition, ())
    target_line = item.get("targetLine", 0)
    if len(successors) != 2 or not target_line:
        return NO_BLOCK
    at_target = [b for b in successors if _arrives_at(cfg, b, target_line)]
    if len(at_target) != 1:
        return NO_BLOCK
    if item.get("taken", False):
        return at_target[0]
    return next(b for b in successors if b != at_target[0])


@dataclass(frozen=True)
class Resolution:
    """Which body item ran, the block it ran in, and whether that counts as a visit.

    A resolved branch destination is not always a visit: when it reports a line the condition block
    does not, the step that lands there records it, and recording it twice would inflate a loop's
    iteration count. The item still ran in that block, so annotation wants it and `visited` does not.

    `item` is carried rather than left implicit in the position, because a loop pass is a
    sub-sequence of these and a sub-sequence must still be able to say which body items it covers.
    """

    item: int
    block: str
    visited: bool


def _resolve_item(cfg: Cfg, current: str, index: int, item: dict) -> Resolution:
    own = cfg.lines.get(current, frozenset())
    line = item.get("line", 0)
    if item.get("what", "") == "branch":
        destination = (
            _branch_destination(cfg, current, item) if line in own else NO_BLOCK
        )
        return Resolution(
            index,
            destination,
            bool(destination) and cfg.lines.get(destination, frozenset()) <= own,
        )
    name = item.get("target", {}).get("method", "")
    if item.get("what", "") == "call" and name:
        if line in own and name in cfg.calls.get(current, frozenset()):
            return Resolution(index, current, True)
        calling = _nearest_calling(cfg, current, line, name)
        if calling:
            return Resolution(index, calling, True)
    if line in own:
        return Resolution(index, current, True)
    return Resolution(index, _nearest_with_line(cfg, current, line), True)


def resolve_body(cfg: Cfg, items: Iterable[dict]) -> tuple[Resolution, ...]:
    """Resolve an invocation's body -- steps, calls AND branches -- onto blocks, one per item.

    A call event is evidence that a block was entered. Where a line step alone cannot separate two
    blocks reporting the same line, the call's target name usually can: only one of them invokes it.
    Resolving steps alone made a one-line `if (c) { f(); }` look untaken while `f` demonstrably ran.

    A branch event settles the same case even when the arm calls nothing, by naming the successor
    control moved to.

    An item the CFG cannot place resolves to NO_BLOCK and leaves the cursor where it was.
    """
    resolutions: list[Resolution] = []
    current = cfg.entry
    for index, item in enumerate(items):
        resolution = _resolve_item(cfg, current, index, item)
        resolutions.append(resolution)
        current = resolution.block or current
    return tuple(resolutions)


def visited_blocks(resolutions: Iterable[Resolution]) -> tuple[str, ...]:
    """The blocks execution is counted as having entered -- the sequence `decisions_of` reads."""
    return tuple(r.block for r in resolutions if r.visited)


def block_per_item(resolutions: Iterable[Resolution]) -> tuple[str, ...]:
    """One block per body item, NO_BLOCK where the item did not resolve -- the annotation sequence.

    Derived from the same resolutions as `visited_blocks` so the two cannot drift apart.
    """
    return tuple(r.block for r in resolutions)


def resolve_blocks(cfg: Cfg, lines: Iterable[int]) -> tuple[str, ...]:
    """Map each executed line to the block it ran in, following the CFG.

    An unresolvable line yields NO_BLOCK and leaves the cursor where it was: a trace can carry lines
    the CFG does not model, and neither raising nor guessing a block is acceptable there.
    """
    resolved: list[str] = []
    current = cfg.entry
    for line in lines:
        if line in cfg.lines.get(current, frozenset()):
            resolved.append(current)
            continue
        found = _nearest_with_line(cfg, current, line)
        resolved.append(found)
        if found:
            current = found
    return tuple(resolved)


@dataclass(frozen=True)
class Pass:
    """One execution of a loop body: what it decided, and which body items ran in it.

    Items are indices into the invocation's `body`, not copies, so the renderer can reach the whole
    item -- a call's callees included -- without the projection inlining it here.
    """

    decisions: tuple["Decision", ...]
    items: tuple[int, ...]


@dataclass(frozen=True)
class Decision:
    kind: str
    line: int
    text: str
    taken: tuple[str, ...]
    iterations: int
    children: tuple["Decision", ...]
    passes: tuple[Pass, ...] = ()


BODY_ROLE = "body"
HEADER_ROLE = "header"
EXIT_ROLE = "exit"


def _pass_spans(
    resolutions: tuple[Resolution, ...], parts: dict
) -> tuple[tuple[int, int], ...]:
    """Half-open ranges of body item indices, one per execution of the loop body.

    A pass opens at the body's entry block and closes where the loop is re-tested or left -- not at
    the next appearance of the entry block, because one pass can visit that block more than once: a
    step and a call on the same source line both name it, and counting each as an iteration reports
    twice as many as ran.
    """
    body = parts.get(BODY_ROLE, NO_BLOCK)
    closers = frozenset(
        block
        for block in (parts.get(HEADER_ROLE, NO_BLOCK), parts.get(EXIT_ROLE, NO_BLOCK))
        if block
    )
    visits = [r for r in resolutions if r.visited]
    marks = [r for r in visits if r.block == body or r.block in closers]
    starts = [
        mark.item
        for i, mark in enumerate(marks)
        if mark.block == body and (i == 0 or marks[i - 1].block != body)
    ]
    return tuple((start, _pass_end(visits, start, closers)) for start in starts)


def _pass_end(visits: list[Resolution], start: int, closers: frozenset[str]) -> int:
    """Where a pass stops: the item that re-tested or left the loop, else the last item it ran."""
    closing = [r.item for r in visits if r.item > start and r.block in closers]
    if closing:
        return closing[0]
    return visits[-1].item + 1


def _pass_of(
    children: list[dict], resolutions: tuple[Resolution, ...], start: int, end: int
) -> Pass:
    within = tuple(r for r in resolutions if start <= r.item < end)
    return Pass(
        decisions=tuple(_decision_of(child, within) for child in children),
        items=tuple(range(start, end)),
    )


def _decision_of(node: dict, resolutions: tuple[Resolution, ...]) -> Decision:
    parts = node.get("parts", {})
    seen = {r.block for r in resolutions if r.visited}
    children = node.get("children", [])
    spans = _pass_spans(resolutions, parts) if parts.get(BODY_ROLE, NO_BLOCK) else ()
    return Decision(
        kind=node.get("kind", ""),
        line=node.get("line", 0),
        text=node.get("text", ""),
        taken=tuple(role for role, block in parts.items() if block in seen),
        iterations=len(spans),
        children=tuple(_decision_of(child, resolutions) for child in children),
        passes=tuple(
            _pass_of(children, resolutions, start, end) for start, end in spans
        ),
    )


def decisions_of(
    structure: dict, resolutions: tuple[Resolution, ...]
) -> tuple[Decision, ...]:
    """Decisions for every construct beneath the method root, nesting preserved.

    A construct that was never entered is still reported, with taken=(). Dropping it would make
    "this branch never ran" indistinguishable from "this branch does not exist".

    `iterations` counts entries to the body, not evaluations of the header: a `for` loop tests its
    condition once more than it runs its body, and that last test is what ends the loop.

    A construct with no body role scores 0 iterations rather than counting NO_BLOCK: an
    unresolved step contributes "" to visited, so counting it would report phantom iterations.

    An empty `taken` means the construct did not run. It never means "could not tell": branch
    capture is a precondition (see require_branch_capture), so a trace that reaches this point
    carries everything needed to settle every outcome.
    """
    return tuple(
        _decision_of(child, resolutions) for child in structure.get("children", [])
    )


def _pass_json(p: Pass) -> dict:
    return {
        "decisions": [_decision_json(d) for d in p.decisions],
        "items": list(p.items),
    }


def _decision_json(d: Decision) -> dict:
    return {
        "kind": d.kind,
        "line": d.line,
        "text": d.text,
        "taken": list(d.taken),
        "iterations": d.iterations,
        "passes": [_pass_json(p) for p in d.passes],
        "children": [_decision_json(c) for c in d.children],
    }


def _has_branch(inv: dict) -> bool:
    return any(
        item.get("what", "") == "branch"
        or any(_has_branch(c) for c in item.get("callees", []))
        for item in inv.get("body", [])
    )


def require_branch_capture(walk: dict) -> None:
    """Reject a walk that cannot settle every branch outcome.

    Where a construct's arms share a source line -- `if (c) { f(); }` -- only branch events say
    which ran. A trace captured without them cannot answer, so it is refused at the door rather
    than producing a result with a hole in it and a field describing the hole.
    """
    if any(_has_branch(root) for root in walk.get("roots", [])):
        return
    raise ValueError(
        "trace carries no branch events; re-run the agent with -Dlogging.agent.branch=true "
        "(with -Dlogging.agent.json=true and -Dlogging.agent.trace=true)"
    )


def method_key(method: dict) -> tuple[str, str, str]:
    """The (cls, method, desc) identity trace-walk emits for an invocation."""
    return (
        method.get("cls", ""),
        method.get("method", ""),
        method.get("desc", ""),
    )


def _project_invocation(inv: dict, cfgs: dict) -> dict:
    trace = cfgs.get(method_key(inv.get("method", {})), {})
    items = inv.get("body", [])
    projected = [
        _project_call(item, cfgs) if item.get("what", "") == "call" else item
        for item in items
    ]
    if not trace:
        return {
            **inv,
            "body": [{**item, "block": NO_BLOCK} for item in projected],
            "visited": [],
            "decisions": [],
            "cfgMissing": True,
        }

    resolutions = resolve_body(cfg_of(trace), items)
    visited = visited_blocks(resolutions)
    body = [
        {**item, "block": block}
        for item, block in zip(projected, block_per_item(resolutions))
    ]
    return {
        **inv,
        "body": body,
        "visited": list(visited),
        "decisions": [
            _decision_json(d)
            for d in decisions_of(trace.get("structure", {}), resolutions)
        ],
        "cfgMissing": False,
    }


def _project_call(item: dict, cfgs: dict) -> dict:
    return {
        **item,
        "callees": [_project_invocation(c, cfgs) for c in item.get("callees", [])],
    }


def project_walk(walk: dict, cfgs: dict) -> dict:
    """Annotate every invocation in the walk with its visited blocks and decisions."""
    return {
        **walk,
        "roots": [_project_invocation(r, cfgs) for r in walk.get("roots", [])],
    }


def method_keys(walk: dict) -> frozenset[tuple[str, str, str]]:
    """Every distinct method identity in the walk, callees included."""
    return frozenset(
        key for root in walk.get("roots", []) for key in _keys_of_invocation(root)
    )


def _keys_of_invocation(inv: dict) -> Iterable[tuple[str, str, str]]:
    yield method_key(inv.get("method", {}))
    for item in inv.get("body", []):
        for callee in item.get("callees", []):
            yield from _keys_of_invocation(callee)


def source_path(cls: str, sources: dict, source_dirs: tuple[Path, ...]) -> Path:
    """Locate the .java file declaring cls, or NO_PATH.

    The class name is tried first because it carries the package: the walk's `sources` map records
    only the bare file name the agent saw, which several packages can share. That map is the
    fallback for a class whose source does not sit on its package path.
    """
    by_package = find_java_file(cls, source_dirs)
    if by_package.name:
        return by_package
    name = sources.get(cls, "")
    if not name:
        return NO_PATH
    return next(
        (p for d in source_dirs for p in sorted(d.rglob(name))),
        NO_PATH,
    )


_PRIMITIVES = {
    "B": "byte",
    "C": "char",
    "D": "double",
    "F": "float",
    "I": "int",
    "J": "long",
    "S": "short",
    "Z": "boolean",
    "V": "void",
}


def descriptor_params(descriptor: str) -> tuple[str, ...]:
    """Simple type names of a JVM descriptor's parameters, in order.

    Simple names, and array depth dropped, so they can be compared with what a source declaration
    says -- `Ljava/lang/String;` and a declared `String` must match.
    """
    inner = descriptor[descriptor.find("(") + 1 : descriptor.rfind(")")]
    names: list[str] = []
    i = 0
    while i < len(inner):
        while i < len(inner) and inner[i] == "[":
            i += 1
        if inner[i] == "L":
            end = inner.index(";", i)
            names.append(inner[i + 1 : end].rsplit("/", 1)[-1])
            i = end + 1
        else:
            names.append(_PRIMITIVES.get(inner[i], inner[i]))
            i += 1
    return tuple(names)


def _declaration_line(tree, cls: str, method: str, descriptor: str) -> int:
    """Source line of the declaration matching `descriptor`, or 0 when it cannot be pinned down.

    A single declaration needs no matching. Overloads are matched on parameter type names, which
    separates every overload except ones distinguished purely by a generic argument -- and bytecode
    erases those too, so they are genuinely indistinguishable rather than merely unhandled.
    """
    declarations = find_method_overload_lines(tree.root_node, method, cls)
    if len(declarations) == 1:
        return declarations[0]
    wanted = descriptor_params(descriptor)
    matches = [
        line
        for line, params in find_method_param_types(tree.root_node, method, cls).items()
        if params == wanted
    ]
    return matches[0] if len(matches) == 1 else 0


def _cfg_trace(tree, source: bytes, cls: str, method: str, descriptor: str) -> dict:
    """The java-src-cfg CFG for one method, or {} when its source declaration cannot be pinned down."""
    line = _declaration_line(tree, cls, method, descriptor)
    if not line:
        _log.debug("[skip] %s.%s%s: no unique declaration", cls, method, descriptor)
        return {}
    cfg = build_method_cfg(tree.root_node, source, cls, method, line)
    return cfg_to_json(cfg)["trace"]


def build_cfgs(walk: dict, source_dirs: tuple[Path, ...]) -> dict:
    """A CFG per method identity in the walk that could be located and identified."""
    sources = walk.get("sources", {})
    keys = sorted(method_keys(walk))
    paths = {cls: source_path(cls, sources, source_dirs) for cls, _, _ in keys if cls}
    texts = {cls: path.read_bytes() for cls, path in paths.items() if path.name}
    trees = {cls: Parser(JAVA_LANGUAGE).parse(text) for cls, text in texts.items()}
    built = {
        key: _cfg_trace(trees[key[0]], texts[key[0]], key[0], key[1], key[2])
        for key in keys
        if key[0] in trees
    }
    return {key: trace for key, trace in built.items() if trace}


def _unresolved_steps(node) -> int:
    """Count of "" entries across every visited array in the projected walk."""
    if isinstance(node, dict):
        return node.get("visited", []).count(NO_BLOCK) + sum(
            _unresolved_steps(v) for k, v in node.items() if k != "visited"
        )
    if isinstance(node, list):
        return sum(_unresolved_steps(item) for item in node)
    return 0


def main(argv: list[str] = []) -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")
    parser = argparse.ArgumentParser(
        description="Project a trace-walk invocation tree onto each method's source CFG."
    )
    parser.add_argument("--walk", required=True, help="trace-walk output JSON")
    parser.add_argument(
        "--output", default="", help="Write JSON here (stdout if omitted)"
    )
    parser.add_argument(
        "--source-dir",
        action="append",
        dest="source_dirs",
        default=[],
        metavar="DIR",
        help="Root of Java source tree (repeatable for multi-module projects)",
    )
    parser.add_argument(
        "--source-root",
        action="append",
        dest="source_roots",
        default=[],
        metavar="DIR",
        help="Project root to search for source directories (repeatable)",
    )
    parser.add_argument(
        "--source-pattern",
        default=DEFAULT_SOURCE_PATTERN,
        metavar="GLOB",
        help=f"Glob pattern for source root discovery (default: {DEFAULT_SOURCE_PATTERN!r})",
    )
    args = parser.parse_args(argv or None)

    if not args.source_dirs and not args.source_roots:
        parser.error("at least one of --source-dir or --source-root is required")

    walk = json.loads(Path(args.walk).read_text())
    try:
        require_branch_capture(walk)
    except ValueError as incomplete:
        parser.error(str(incomplete))
    discovered = tuple(
        p
        for root in args.source_roots
        for p in discover_source_dirs(Path(root), pattern=args.source_pattern)
    )
    source_dirs = tuple(Path(d) for d in args.source_dirs) + discovered

    cfgs = build_cfgs(walk, source_dirs)
    projected = project_walk(walk, cfgs)

    wanted = len(method_keys(walk))
    _log.info(
        "%d/%d methods resolved, %d missing a CFG, %d steps unresolved",
        len(cfgs),
        wanted,
        wanted - len(cfgs),
        _unresolved_steps(projected),
    )

    payload = json.dumps(projected, indent=2)
    if args.output:
        Path(args.output).write_text(payload)
        _log.info("wrote %s", args.output)
    else:
        print(payload)
