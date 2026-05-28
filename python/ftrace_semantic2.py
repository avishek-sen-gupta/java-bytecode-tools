"""Transform flat xtrace JSON (with ref blocks) into a FlatSemanticGraph.

Unlike ftrace_semantic, this pipeline:
- Does not recurse on children
- Reads drilldown edges directly from the blocks/edges arrays
- Produces FlatSemanticGraph (no children field)

R-nodes (blocks with kind="drilldown") become REF semantic nodes.
Drilldown edges in the raw edges array become semantic edges with kind="drilldown".
"""

from functools import reduce
from typing import cast

from ftrace_semantic import (
    _build_clusters,
    _build_edges,
    _build_nodes,
    assign_trap_clusters,
    merge_block_stmts,
)
from ftrace_types import (
    ClusterAssignment,
    FlatSemanticGraph,
    NodeKind,
    RawBlock,
    SemanticNode,
    short_class,
)

# --- Field-name constants ---
_F_KIND = "kind"
_F_DRILLDOWN = "drilldown"
_F_BLOCKS = "blocks"
_F_EDGES = "edges"
_F_TRAPS = "traps"

BlockId = str
NodeId = str


def _split_blocks(blocks: list[RawBlock]) -> tuple[list[RawBlock], list[RawBlock]]:
    """Partition blocks into (real_blocks, ref_blocks).

    Ref blocks have kind="drilldown" and represent called methods.
    Real blocks are all other blocks.
    """
    real = [b for b in blocks if b.get(_F_KIND) != _F_DRILLDOWN]
    ref = [b for b in blocks if b.get(_F_KIND) == _F_DRILLDOWN]
    return real, ref


def _build_ref_nodes(
    r_blocks: list[RawBlock], next_id: int
) -> tuple[list[SemanticNode], dict[BlockId, NodeId], dict[BlockId, NodeId], int]:
    """Build semantic REF nodes for each drilldown ref block.

    Returns (nodes, block_first, block_last, next_counter).
    Each R-node maps to exactly one semantic node — block_first and block_last
    point to the same node ID so drilldown edges resolve correctly.
    """

    def fold(
        acc: tuple[list[SemanticNode], dict, dict, int], block: RawBlock
    ) -> tuple[list[SemanticNode], dict, dict, int]:
        nodes, first, last, counter = acc
        bid = block["id"]
        nid = f"n{counter}"
        label = short_class(block.get("class", "?")) + "." + block.get("method", "?")
        node: SemanticNode = {
            "id": nid,
            "lines": [],
            "kind": NodeKind.REF,
            "label": [label],
            "className": block.get("class", ""),
        }
        return (
            [*nodes, node],
            {**first, bid: nid},
            {**last, bid: nid},
            counter + 1,
        )

    return reduce(fold, r_blocks, ([], {}, {}, next_id))


def _merge_real_blocks(blocks: list[RawBlock]) -> list[RawBlock]:
    """Add mergedStmts to each real block."""
    return [
        {**block, "mergedStmts": merge_block_stmts(block.get("stmts", []))}
        for block in blocks
    ]


def transform_flat(cfg: dict) -> FlatSemanticGraph:
    """Build a FlatSemanticGraph from a flat xtrace method CFG.

    Separates real blocks from ref blocks (kind=drilldown), builds semantic
    nodes for both, then resolves all edges (including drilldown edges) using
    the combined block→node maps.
    """
    all_blocks: list[RawBlock] = cfg.get(_F_BLOCKS, [])
    raw_edges = cfg.get(_F_EDGES, [])
    traps = cfg.get(_F_TRAPS, [])

    real_blocks, ref_blocks = _split_blocks(all_blocks)
    merged_real = _merge_real_blocks(real_blocks)

    cluster_assignment: dict[str, ClusterAssignment] = assign_trap_clusters(traps)

    # Only blocks with BOTH T and F labeled outgoing edges are true branch blocks
    blocks_with_t = frozenset(
        e["fromBlock"] for e in raw_edges if e.get("label") == "T"
    )
    blocks_with_f = frozenset(
        e["fromBlock"] for e in raw_edges if e.get("label") == "F"
    )
    branch_block_ids = blocks_with_t & blocks_with_f

    # Build semantic nodes for real blocks
    real_node_build = _build_nodes(merged_real, 0)

    # Build semantic REF nodes for R-nodes, continuing from real node counter
    ref_nodes, ref_first, ref_last, _ = _build_ref_nodes(
        ref_blocks, real_node_build["node_counter"]
    )

    # Merge block→node maps so edge resolution covers both real and ref blocks
    combined_first = {**real_node_build["block_first"], **ref_first}
    combined_last = {**real_node_build["block_last"], **ref_last}

    edge_build = _build_edges(
        raw_edges,
        combined_first,
        combined_last,
        real_node_build["bid_to_nids"],
        branch_block_ids,
    )

    cluster_build = _build_clusters(
        traps,
        cluster_assignment,
        real_node_build["bid_to_nids"],
        real_node_build["block_first"],
    )

    all_nodes = [*real_node_build["nodes"], *ref_nodes]
    entry_node_id = all_nodes[0]["id"] if all_nodes else ""

    return cast(
        FlatSemanticGraph,
        {
            "nodes": all_nodes,
            "edges": edge_build["edges"],
            "clusters": cluster_build["clusters"],
            "exceptionEdges": cluster_build["exception_edges"],
            "entryNodeId": entry_node_id,
        },
    )


def main() -> None:
    import argparse
    import json
    import logging
    import sys
    from pathlib import Path

    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")
    _log = logging.getLogger(__name__)

    parser = argparse.ArgumentParser(
        description="Transform flat xtrace JSON (with ref blocks) into a FlatSemanticGraph."
    )
    parser.add_argument("--input", type=Path, help="Input JSON file (default: stdin)")
    parser.add_argument(
        "--output", type=Path, help="Output JSON file (default: stdout)"
    )
    args = parser.parse_args()

    raw = Path(args.input).read_text() if args.input else sys.stdin.read()
    data = json.loads(raw)
    cfg = data.get("trace", data)

    _log.info(
        "Building flat semantic graph for %s.%s",
        cfg.get("class", "?"),
        cfg.get("method", "?"),
    )

    result = transform_flat(cfg)
    _log.info(
        "Produced %d nodes, %d edges, %d clusters",
        len(result["nodes"]),
        len(result["edges"]),
        len(result["clusters"]),
    )

    output = json.dumps(result, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output)
        _log.info("Wrote flat semantic graph to %s", args.output)
    else:
        print(output)


if __name__ == "__main__":
    main()
