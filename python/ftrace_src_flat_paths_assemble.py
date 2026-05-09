"""Path assembly — combines DFS enumeration with source enrichment.

Converts MethodCFG + source directories into enriched path step dicts
ready for JSON serialization.
"""

from pathlib import Path

from ftrace_src_flat_paths_core import PathStep, collect_steps, enumerate_block_paths
from ftrace_source import build_class_file_map, read_source_line
from ftrace_types import MethodCFG, RawBlock, RawBlockEdge

_LABEL_MAP = {"T": "True", "F": "False"}


def _enumerate_child_paths(
    blocks: list[RawBlock],
    edges: list[RawBlockEdge],
) -> list[list[str]]:
    """Enumerate all maximal paths through a child CFG.

    Returns all paths starting from the first block to any sink block.
    A sink block is one with no outgoing edges.
    """
    if not blocks:
        return []

    # Build adjacency and reverse adjacency
    adj: dict[str, list[str]] = {}
    for edge in edges:
        adj.setdefault(edge["fromBlock"], []).append(edge["toBlock"])

    # Find sink blocks (blocks with no outgoing edges)
    all_blocks = {b["id"] for b in blocks}
    blocks_with_successors = {edge["fromBlock"] for edge in edges}
    sink_ids = frozenset(all_blocks - blocks_with_successors)

    # DFS from first block to any sink
    def _dfs(block_id: str, visited: frozenset[str]) -> list[list[str]]:
        """DFS from block_id to any sink."""
        if block_id in sink_ids:
            return [[block_id]]
        return [
            [block_id, *tail]
            for successor in adj.get(block_id, [])
            if successor not in visited
            for tail in _dfs(successor, visited | {successor})
        ]

    start_id = blocks[0]["id"]
    return _dfs(start_id, frozenset({start_id}))


def _build_edge_label_index(
    edges: list[RawBlockEdge],
) -> dict[tuple[str, str], str]:
    """Map (fromBlock, toBlock) -> "True"/"False" for labeled edges."""
    return {
        (e["fromBlock"], e["toBlock"]): _LABEL_MAP[e["label"]]
        for e in edges
        if "label" in e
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


def _child_at_line(children: list[MethodCFG], line: int) -> list[MethodCFG]:
    """Return children whose callSiteLine matches line, excluding ref/cycle/filtered markers."""
    return [
        child
        for child in children
        if child.get("callSiteLine", -1) == line
        and not child.get("ref", False)
        and not child.get("cycle", False)
        and not child.get("filtered", False)
    ]


def _collect_inter_steps(
    cfg: MethodCFG,
    block_path: list[str],
    block_index: dict[str, RawBlock],
    class_file_map: dict[str, Path],
    cache: dict[Path, list[str]],
    edge_labels: dict[tuple[str, str], str],
) -> list[list[dict[str, str | int]]]:
    """Collect steps for a block path, recursing into children at call sites.

    Returns a list of path variants. If children have branches, multiple paths
    are returned (one for each child path variation).
    """
    class_name: str = cfg.get("class", "")
    children: list[MethodCFG] = cfg.get("children", [])

    # Pre-compute branch annotations for this block path
    branch_at_line: dict[int, str] = {}
    for from_bid, to_bid in zip(block_path, block_path[1:]):
        label = edge_labels.get((from_bid, to_bid), "")
        if label:
            from_stmts = block_index.get(from_bid, {"id": "", "stmts": []}).get(
                "stmts", []
            )
            if from_stmts:
                branch_at_line[from_stmts[-1]["line"]] = label

    # Collect parent steps, tracking indices where children exist
    parent_steps: list[dict[str, str | int]] = []
    child_indices_variants: list[tuple[int, list[list[dict[str, str | int]]]]] = []

    for block_id in block_path:
        block = block_index.get(block_id, {"id": "", "stmts": []})
        for stmt in block.get("stmts", []):
            line = stmt["line"]
            step = PathStep(line=line, cls=class_name)
            # Deduplicate consecutive
            if (
                parent_steps
                and parent_steps[-1]["line"] == step.line
                and parent_steps[-1]["class"] == step.cls
            ):
                continue
            step_dict: dict[str, str | int] = {
                "line": step.line,
                "class": step.cls,
                "source": read_source_line(
                    class_file_map.get(step.cls, Path("")), step.line, cache
                ),
            }
            if step.line in branch_at_line:
                step_dict["branchOutcome"] = branch_at_line[step.line]
            parent_steps.append(step_dict)

            # Recurse into children at this call site line
            matched_children = _child_at_line(children, line)
            if matched_children:
                all_child_variants: list[list[dict[str, str | int]]] = []
                for child in matched_children:
                    child_blocks: list[RawBlock] = child.get("blocks", [])
                    child_edges = child.get("edges", [])
                    if child_blocks:
                        child_block_index = {b["id"]: b for b in child_blocks}
                        child_edge_labels = _build_edge_label_index(child_edges)
                        # Enumerate all maximal paths through child
                        child_paths = _enumerate_child_paths(child_blocks, child_edges)

                        # Collect steps for each child path
                        for cp in child_paths:
                            child_variants = _collect_inter_steps(
                                child,
                                cp,
                                child_block_index,
                                class_file_map,
                                cache,
                                child_edge_labels,
                            )
                            all_child_variants.extend(child_variants)

                child_indices_variants.append(
                    (len(parent_steps) - 1, all_child_variants)
                )

    # If no children, return single path
    if not child_indices_variants:
        return [parent_steps]

    # Cartesian product of child variants to create all final paths
    def cartesian_product_paths(
        acc: list[list[dict[str, str | int]]],
        variants: tuple[int, list[list[dict[str, str | int]]]],
    ) -> list[list[dict[str, str | int]]]:
        """Insert child variants at the given index."""
        idx, child_variants = variants
        result: list[list[dict[str, str | int]]] = []
        for path in acc:
            for child_path in child_variants:
                new_path = path[: idx + 1] + child_path + path[idx + 1 :]
                result.append(new_path)
        return result

    paths = [parent_steps]
    for variant_info in child_indices_variants:
        paths = cartesian_product_paths(paths, variant_info)

    return paths


def assemble_inter_paths(
    cfg: MethodCFG,
    slice_params: dict[str, str | int],
    source_dirs: tuple[Path, ...],
) -> list[list[dict[str, str | int]]]:
    """Assemble all source-to-sink paths, recursing into children at call sites.

    For inter-slice output where children represent called methods.
    """
    blocks: list[RawBlock] = cfg.get("blocks", [])
    edges = cfg.get("edges", [])
    from_line = int(slice_params.get("fromLine", 0))
    to_line = int(slice_params.get("toLine", 0))

    block_paths = enumerate_block_paths(blocks, edges, from_line, to_line)

    block_index = {b["id"]: b for b in blocks}
    class_file_map = build_class_file_map(source_dirs)
    cache: dict[Path, list[str]] = {}
    edge_labels = _build_edge_label_index(edges)

    result: list[list[dict[str, str | int]]] = []
    for block_path in block_paths:
        path_variants = _collect_inter_steps(
            cfg, block_path, block_index, class_file_map, cache, edge_labels
        )
        result.extend(path_variants)

    return result
