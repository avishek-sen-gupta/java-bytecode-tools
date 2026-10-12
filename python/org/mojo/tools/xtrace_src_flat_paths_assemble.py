"""Path assembly — combines DFS enumeration with source enrichment.

Converts MethodCFG + source directories into enriched path step dicts
ready for JSON serialization.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import reduce
from itertools import islice
from pathlib import Path

from org.mojo.tools.xtrace_src_flat_paths_core import (
    PathStep,
    block_paths_between,
    collect_steps,
    enumerate_block_paths,
)
from org.mojo.tools.xtrace_source import build_class_file_map, read_source_line
from org.mojo.tools.xtrace_types import MethodCFG, RawBlock, RawBlockEdge, RawStmt

_LABEL_MAP = {"T": "True", "F": "False"}


def _build_edge_label_index(
    edges: list[RawBlockEdge],
) -> dict[tuple[str, str], str]:
    """Map (fromBlock, toBlock) -> "True"/"False" for labeled edges."""
    return {
        (e["fromBlock"], e["toBlock"]): _LABEL_MAP[e["label"]]
        for e in edges
        if "label" in e and e.get("kind") != "drilldown"
    }


def _annotate_branch_outcomes(
    steps: list[dict[str, str | int]],
    block_path: list[str],
    block_index: dict[str, RawBlock],
    edge_labels: dict[tuple[str, str], str],
) -> list[dict[str, str | int]]:
    """Add branchOutcome to the last step before each block transition with a labeled edge."""
    if not edge_labels:
        return steps

    branch_annotations: dict[int, str] = {}
    for from_bid, to_bid in zip(block_path, block_path[1:]):
        label = edge_labels.get((from_bid, to_bid), "")
        if label:
            from_stmts = block_index.get(from_bid, {"id": "", "stmts": []}).get(
                "stmts", []
            )
            if from_stmts:
                last_line = from_stmts[-1]["line"]
                branch_annotations[last_line] = label

    return [
        (
            {**step, "branchOutcome": branch_annotations[step["line"]]}
            if step["line"] in branch_annotations
            else step
        )
        for step in steps
    ]


def _enrich_steps(
    steps: list[PathStep],
    class_file_map: dict[str, Path],
    cache: dict[Path, list[str]],
) -> list[dict[str, str | int]]:
    """Convert PathSteps to output dicts with source text."""
    return [
        {
            "line": step.line,
            "class": step.cls,
            "source": read_source_line(
                class_file_map.get(step.cls, Path("")), step.line, cache
            ),
        }
        for step in steps
    ]


def assemble_intra_paths(
    cfg: MethodCFG,
    from_line: int,
    to_line: int,
    source_dirs: tuple[Path, ...],
) -> list[list[dict[str, str | int]]]:
    """Assemble all source-to-sink paths through a single method's CFG.

    Returns a list of paths, each path being a list of step dicts:
    {"line": int, "class": str, "source": str, "branchOutcome"?: str}
    """
    blocks: list[RawBlock] = cfg.get("blocks", [])
    edges = cfg.get("edges", [])
    class_name: str = cfg.get("class", "")

    block_paths = enumerate_block_paths(blocks, edges, from_line, to_line)

    block_index = {b["id"]: b for b in blocks}
    class_file_map = build_class_file_map(source_dirs)
    cache: dict[Path, list[str]] = {}
    edge_labels = _build_edge_label_index(edges)

    return [
        _annotate_branch_outcomes(
            _enrich_steps(
                collect_steps(block_path, block_index, class_name),
                class_file_map,
                cache,
            ),
            block_path,
            block_index,
            edge_labels,
        )
        for block_path in block_paths
    ]


Step = dict[str, str | int]
_LEAF_MARKERS = ("ref", "cycle", "filtered")


@dataclass(frozen=True)
class _Sink:
    cls: str
    line: int


@dataclass(frozen=True)
class _Sources:
    """Where source text comes from, shared by every frame of one run."""

    class_file_map: dict[str, Path]
    cache: dict[Path, list[str]]


StmtPredicate = Callable[[RawStmt], bool]


def _on_line(line: int) -> StmtPredicate:
    return lambda stmt: stmt["line"] == line


def _is_stmt(stmt_id: str) -> StmtPredicate:
    return lambda stmt: stmt.get("stmtId", "") == stmt_id


def _any_stmt(stmt: RawStmt) -> bool:
    return True


def _has_body(child: MethodCFG) -> bool:
    return bool(child.get("blocks")) and not any(
        child.get(m, False) for m in _LEAF_MARKERS
    )


def _callees_at(cfg: MethodCFG, stmt_id: str) -> list[MethodCFG]:
    """Expanded callees invoked by exactly this statement. A call is identified by its
    statement, never its line: several statements, and several calls, share a line."""
    return [
        c
        for c in cfg.get("children", [])
        if _has_body(c) and c.get("callSiteStmtId", "") == stmt_id
    ]


def _flow_edges(cfg: MethodCFG) -> list[RawBlockEdge]:
    return [e for e in cfg.get("edges", []) if e.get("kind") != "drilldown"]


def _entry_ids(cfg: MethodCFG) -> frozenset[str]:
    """Blocks control enters the method at: non-empty, no incoming flow edge, not a handler
    (handlers are entered by exceptions, which the block graph does not carry)."""
    targets = {e["toBlock"] for e in _flow_edges(cfg)}
    handlers = {
        h for trap in cfg.get("traps", []) for h in trap.get("handlerBlocks", [])
    }
    return frozenset(
        b["id"]
        for b in cfg.get("blocks", [])
        if b.get("stmts") and b["id"] not in targets and b["id"] not in handlers
    )


def _exit_ids(cfg: MethodCFG) -> frozenset[str]:
    sources = {e["fromBlock"] for e in _flow_edges(cfg)}
    return frozenset(
        b["id"]
        for b in cfg.get("blocks", [])
        if b.get("stmts") and b["id"] not in sources
    )


def _blocks_with(cfg: MethodCFG, keep: StmtPredicate) -> frozenset[str]:
    return frozenset(
        b["id"]
        for b in cfg.get("blocks", [])
        if any(keep(s) for s in b.get("stmts", []))
    )


def _stmts_on(
    cfg: MethodCFG, block_path: list[str], last_kept: StmtPredicate
) -> list[RawStmt]:
    """The statements a block path executes, ending at the last statement of the final block
    that satisfies last_kept (the sink line, or the call that leads on to it)."""
    index = {b["id"]: b for b in cfg.get("blocks", [])}
    head = [s for bid in block_path[:-1] for s in index[bid].get("stmts", [])]
    final = index[block_path[-1]].get("stmts", [])
    kept_positions = [i for i, s in enumerate(final) if last_kept(s)]
    return head + final[: kept_positions[-1] + 1] if kept_positions else head + final


def _outcomes(cfg: MethodCFG, block_path: list[str]) -> dict[str, str]:
    """Branch outcome keyed by the stmtId that ends each block left through a labelled edge."""
    labels = _build_edge_label_index(cfg.get("edges", []))
    index = {b["id"]: b for b in cfg.get("blocks", [])}
    return {
        index[a]["stmts"][-1].get("stmtId", ""): labels[(a, b)]
        for a, b in zip(block_path, block_path[1:])
        if (a, b) in labels and index[a].get("stmts")
    }


def _step(
    cfg: MethodCFG, stmt: RawStmt, outcomes: dict[str, str], src: _Sources
) -> Step:
    cls: str = cfg.get("class", "")
    outcome = outcomes.get(stmt.get("stmtId", ""), "")
    return {
        "line": stmt["line"],
        "class": cls,
        "source": read_source_line(
            src.class_file_map.get(cls, Path("")), stmt["line"], src.cache
        ),
        **({"branchOutcome": outcome} if outcome else {}),
    }


def _walk(
    cfg: MethodCFG,
    stmts: list[RawStmt],
    outcomes: dict[str, str],
    src: _Sources,
    stop_id: str,
) -> Iterator[list[Step]]:
    """Every step sequence for these statements: each call other than stop_id expands into
    each whole path through each of its callees, in turn."""
    if not stmts:
        yield []
        return
    stmt, rest = stmts[0], stmts[1:]
    here = [_step(cfg, stmt, outcomes, src)]
    stmt_id = stmt.get("stmtId", "")
    callees = [] if stmt_id == stop_id else _callees_at(cfg, stmt_id)
    inlined = (
        (path for callee in callees for path in _whole_paths(callee, src))
        if callees
        else iter([[]])
    )
    for inner in inlined:
        for tail in _walk(cfg, rest, outcomes, src, stop_id):
            yield here + inner + tail


def _whole_paths(cfg: MethodCFG, src: _Sources) -> Iterator[list[Step]]:
    """Every path through a callee, entry to exit."""
    for block_path in block_paths_between(
        _flow_edges(cfg), _entry_ids(cfg), _exit_ids(cfg)
    ):
        yield from _walk(
            cfg,
            _stmts_on(cfg, block_path, _any_stmt),
            _outcomes(cfg, block_path),
            src,
            "",
        )


def _reaches(cfg: MethodCFG, sink: _Sink) -> bool:
    return _owns(cfg, sink) or any(
        _reaches(c, sink) for c in cfg.get("children", []) if _has_body(c)
    )


def _owns(cfg: MethodCFG, sink: _Sink) -> bool:
    return cfg.get("class", "") == sink.cls and bool(
        _blocks_with(cfg, _on_line(sink.line))
    )


def _paths_to_sink(
    cfg: MethodCFG, start_ids: frozenset[str], sink: _Sink, src: _Sources
) -> Iterator[list[Step]]:
    """Every path from start_ids to the sink: ending in this frame if it owns the sink line,
    or running to a call whose callee leads on to it and continuing inside that callee.
    """
    edges = _flow_edges(cfg)
    if _owns(cfg, sink):
        at_sink = _on_line(sink.line)
        for bp in block_paths_between(edges, start_ids, _blocks_with(cfg, at_sink)):
            yield from _walk(
                cfg, _stmts_on(cfg, bp, at_sink), _outcomes(cfg, bp), src, ""
            )
    onward = [c for c in cfg.get("children", []) if _has_body(c) and _reaches(c, sink)]
    for callee in onward:
        call_id = callee.get("callSiteStmtId", "")
        at_call = _is_stmt(call_id)
        for bp in block_paths_between(edges, start_ids, _blocks_with(cfg, at_call)):
            for prefix in _walk(
                cfg, _stmts_on(cfg, bp, at_call), _outcomes(cfg, bp), src, call_id
            ):
                for rest in _paths_to_sink(callee, _entry_ids(callee), sink, src):
                    yield prefix + rest


def _collapse_repeats(steps: list[Step]) -> list[Step]:
    """Several statements on one line are one step; keep the branch outcome if any carries one."""
    if not steps:
        return []
    merged = reduce(
        lambda acc, s: (
            acc[:-1]
            + [{**acc[-1], **{k: v for k, v in s.items() if k == "branchOutcome"}}]
            if (acc[-1]["line"], acc[-1]["class"]) == (s["line"], s["class"])
            else acc + [s]
        ),
        steps[1:],
        [steps[0]],
    )
    return merged


def assemble_inter_paths(
    cfg: MethodCFG,
    slice_params: dict[str, str | int],
    source_dirs: tuple[Path, ...],
    max_paths: int = 0,
) -> list[list[Step]]:
    """Every path from (fromClass, fromLine) in the root to (toClass, toLine), which may lie
    in any callee. Calls along the way are inlined as each whole path through the callee, so a
    callee with two arms doubles the paths. max_paths caps the result; 0 means unlimited.
    """
    sink = _Sink(
        cls=str(slice_params.get("toClass", "")),
        line=int(slice_params.get("toLine", 0)),
    )
    from_line = int(slice_params.get("fromLine", 0))
    src = _Sources(class_file_map=build_class_file_map(source_dirs), cache={})
    start_ids = _blocks_with(cfg, _on_line(from_line))
    paths = (_collapse_repeats(p) for p in _paths_to_sink(cfg, start_ids, sink, src))
    return list(islice(paths, max_paths) if max_paths > 0 else paths)
