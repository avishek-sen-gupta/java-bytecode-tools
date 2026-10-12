"""Core DFS path enumeration for CFG blocks.

Pure functions for finding paths through a control flow graph,
from source blocks to sink blocks, with block-visit-once cycle handling.
"""

from dataclasses import dataclass
from collections.abc import Iterator
from itertools import islice

from org.mojo.tools.xtrace_types import RawBlock, RawBlockEdge


@dataclass(frozen=True)
class PathStep:
    """A single step in an execution path: source line + owning class."""

    line: int
    cls: str


def find_blocks_containing_line(blocks: list[RawBlock], line: int) -> frozenset[str]:
    """Return IDs of blocks whose stmts contain the given source line."""
    return frozenset(
        block["id"]
        for block in blocks
        if any(stmt["line"] == line for stmt in block.get("stmts", []))
    )


def _adjacency(edges: list[RawBlockEdge]) -> dict[str, list[str]]:
    """Build block ID → [successor block IDs] adjacency list."""
    adj: dict[str, list[str]] = {}
    for edge in edges:
        if edge.get("kind") == "drilldown":
            continue
        adj.setdefault(edge["fromBlock"], []).append(edge["toBlock"])
    return adj


def _dfs(
    block_id: str,
    sink_ids: frozenset[str],
    adj: dict[str, list[str]],
    visited: frozenset[str],
):
    """DFS from block_id to any sink, yielding paths as block ID lists."""
    if block_id in sink_ids:
        yield [block_id]
        return
    for successor in adj.get(block_id, []):
        if successor not in visited:
            for tail in _dfs(successor, sink_ids, adj, visited | {successor}):
                yield [block_id, *tail]


def enumerate_block_paths(
    blocks: list[RawBlock],
    edges: list[RawBlockEdge],
    source_line: int,
    sink_line: int,
    max_paths: int = 0,
) -> list[list[str]]:
    """Enumerate block-ID paths from source_line blocks to sink_line blocks.

    Each path visits each block at most once (cycle handling).
    max_paths: cap on number of paths returned; 0 means unlimited.
    """
    source_ids = find_blocks_containing_line(blocks, source_line)
    sink_ids = find_blocks_containing_line(blocks, sink_line)
    all_paths = block_paths_between(edges, source_ids, sink_ids)
    return list(islice(all_paths, max_paths) if max_paths > 0 else all_paths)


def block_paths_between(
    edges: list[RawBlockEdge],
    source_ids: frozenset[str],
    sink_ids: frozenset[str],
) -> Iterator[list[str]]:
    """Lazily yield block-ID paths from any source block to any sink block, each block at most
    once per path. Drilldown edges are not control flow and are not followed."""
    adj = _adjacency(edges)
    return (
        path
        for src in sorted(source_ids)
        for path in _dfs(src, sink_ids, adj, frozenset({src}))
    )


def collect_steps(
    block_ids: list[str],
    block_index: dict[str, RawBlock],
    class_name: str,
) -> list[PathStep]:
    """Collect (line, class) steps from a sequence of block IDs, deduplicating consecutive identical steps."""
    raw_steps = [
        PathStep(line=stmt["line"], cls=class_name)
        for block_id in block_ids
        for stmt in block_index.get(block_id, {"id": "", "stmts": []}).get("stmts", [])
    ]
    return [
        step for i, step in enumerate(raw_steps) if i == 0 or step != raw_steps[i - 1]
    ]
