"""Core DFS path enumeration for CFG blocks.

Pure functions for finding paths through a control flow graph,
from source blocks to sink blocks, with block-visit-once cycle handling.
"""

from ftrace_types import RawBlock, RawBlockEdge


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
        adj.setdefault(edge["fromBlock"], []).append(edge["toBlock"])
    return adj


def _dfs(
    block_id: str,
    sink_ids: frozenset[str],
    adj: dict[str, list[str]],
    visited: frozenset[str],
) -> list[list[str]]:
    """DFS from block_id to any sink, returning all paths as block ID lists."""
    if block_id in sink_ids:
        return [[block_id]]
    return [
        [block_id, *tail]
        for successor in adj.get(block_id, [])
        if successor not in visited
        for tail in _dfs(successor, sink_ids, adj, visited | {successor})
    ]


def enumerate_block_paths(
    blocks: list[RawBlock],
    edges: list[RawBlockEdge],
    source_line: int,
    sink_line: int,
) -> list[list[str]]:
    """Enumerate all block-ID paths from source_line blocks to sink_line blocks.

    Each path visits each block at most once (cycle handling).
    Returns a list of paths, where each path is a list of block IDs.
    """
    source_ids = find_blocks_containing_line(blocks, source_line)
    sink_ids = find_blocks_containing_line(blocks, sink_line)
    adj = _adjacency(edges)
    return [
        path
        for src in sorted(source_ids)
        for path in _dfs(src, sink_ids, adj, frozenset({src}))
    ]
