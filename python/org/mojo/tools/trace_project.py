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
    lines = {b["id"]: frozenset(s["line"] for s in b.get("stmts", [])) for b in blocks}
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


def resolve_body(cfg: Cfg, items: Iterable[dict]) -> tuple[str, ...]:
    """Resolve an invocation's body -- steps AND calls -- onto blocks.

    A call event is evidence that a block was entered. Where a line step alone cannot separate two
    blocks reporting the same line, the call's target name usually can: only one of them invokes it.
    Resolving steps alone made a one-line `if (c) { f(); }` look untaken while `f` demonstrably ran.
    """
    resolved: list[str] = []
    current = cfg.entry
    for item in items:
        line = item.get("line", 0)
        name = item.get("target", {}).get("method", "")
        if item.get("what", "") == "call" and name:
            if line in cfg.lines.get(current, frozenset()) and name in cfg.calls.get(
                current, frozenset()
            ):
                resolved.append(current)
                continue
            found = _nearest_calling(cfg, current, line, name)
            if found:
                resolved.append(found)
                current = found
                continue
        if line in cfg.lines.get(current, frozenset()):
            resolved.append(current)
            continue
        found = _nearest_with_line(cfg, current, line)
        resolved.append(found)
        if found:
            current = found
    return tuple(resolved)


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
class Decision:
    kind: str
    line: int
    taken: tuple[str, ...]
    iterations: int
    children: tuple["Decision", ...]
    ambiguous: tuple[str, ...] = ()


def _is_ambiguous(block: str, seen: set[str], lines: dict[str, frozenset[int]]) -> bool:
    """Whether a line-granular trace could have entered `block` without saying so.

    True when every line the block reports is also reported by a block that was visited. The trace
    records lines, not blocks, so such a block leaves no trace of its own -- `if (c) { a(); }` on
    one line puts the condition and the arm on the same line, and only the condition resolves.
    Reporting that as untaken would be indistinguishable from a branch that genuinely never ran.
    """
    own = lines.get(block, frozenset())
    if not own:
        return False
    covered = frozenset().union(
        *(lines.get(b, frozenset()) for b in seen or [NO_BLOCK])
    )
    return own <= covered


def _decision_of(
    node: dict, visited: tuple[str, ...], lines: dict[str, frozenset[int]]
) -> Decision:
    parts = node.get("parts", {})
    seen = set(visited)
    return Decision(
        kind=node.get("kind", ""),
        line=node.get("line", 0),
        taken=tuple(role for role, block in parts.items() if block in seen),
        iterations=visited.count(parts["header"]) if "header" in parts else 0,
        children=tuple(
            _decision_of(child, visited, lines) for child in node.get("children", [])
        ),
        ambiguous=tuple(
            role
            for role, block in parts.items()
            if block not in seen and _is_ambiguous(block, seen, lines)
        ),
    )


def decisions_of(
    structure: dict,
    visited: tuple[str, ...],
    lines: dict[str, frozenset[int]] = {},
) -> tuple[Decision, ...]:
    """Decisions for every construct beneath the method root, nesting preserved.

    A construct that was never entered is still reported, with taken=(). Dropping it would make
    "this branch never ran" indistinguishable from "this branch does not exist".

    A construct with no header role scores 0 iterations rather than counting NO_BLOCK: an
    unresolved step contributes "" to visited, so counting it would report phantom iterations.

    `lines` supplies each block's source lines so a role the trace could not have distinguished is
    reported as ambiguous rather than untaken. Omitting it claims no ambiguity, which is the honest
    answer when there is nothing to judge against.
    """
    return tuple(
        _decision_of(child, visited, lines) for child in structure.get("children", [])
    )


def _decision_json(d: Decision) -> dict:
    return {
        "kind": d.kind,
        "line": d.line,
        "taken": list(d.taken),
        "iterations": d.iterations,
        "ambiguous": list(d.ambiguous),
        "children": [_decision_json(c) for c in d.children],
    }


def method_key(method: dict) -> tuple[str, str, str]:
    """The (cls, method, desc) identity trace-walk emits for an invocation."""
    return (
        method.get("cls", ""),
        method.get("method", ""),
        method.get("desc", ""),
    )


def _project_invocation(inv: dict, cfgs: dict) -> dict:
    trace = cfgs.get(method_key(inv.get("method", {})), {})
    body = [
        item if item.get("what", "") == "step" else _project_call(item, cfgs)
        for item in inv.get("body", [])
    ]
    if not trace:
        return {**inv, "body": body, "visited": [], "decisions": [], "cfgMissing": True}

    cfg = cfg_of(trace)
    visited = resolve_body(cfg, inv.get("body", []))
    return {
        **inv,
        "body": body,
        "visited": list(visited),
        "decisions": [
            _decision_json(d)
            for d in decisions_of(trace.get("structure", {}), visited, cfg.lines)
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


def _cfg_trace(tree, source: bytes, cls: str, method: str) -> dict:
    """The java-src-cfg CFG for one method, or {} if it cannot be identified unambiguously.

    An overloaded name cannot be matched to a bytecode descriptor from source alone, so no CFG is
    returned: the invocation is reported as cfgMissing rather than projected onto the wrong body.
    """
    declarations = find_method_overload_lines(tree.root_node, method, cls)
    if len(declarations) != 1:
        _log.debug("[skip] %s.%s has %d declarations", cls, method, len(declarations))
        return {}
    cfg = build_method_cfg(tree.root_node, source, cls, method, declarations[0])
    return cfg_to_json(cfg)["trace"]


def build_cfgs(walk: dict, source_dirs: tuple[Path, ...]) -> dict:
    """A CFG per method identity in the walk that could be located and identified."""
    sources = walk.get("sources", {})
    keys = sorted(method_keys(walk))
    paths = {cls: source_path(cls, sources, source_dirs) for cls, _, _ in keys if cls}
    texts = {cls: path.read_bytes() for cls, path in paths.items() if path.name}
    trees = {cls: Parser(JAVA_LANGUAGE).parse(text) for cls, text in texts.items()}
    built = {
        key: _cfg_trace(trees[key[0]], texts[key[0]], key[0], key[1])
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
