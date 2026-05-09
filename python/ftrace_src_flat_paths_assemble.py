"""Path assembly — combines DFS enumeration with source enrichment.

Converts MethodCFG + source directories into enriched path step dicts
ready for JSON serialization.
"""

from pathlib import Path

from ftrace_src_flat_paths_core import PathStep, collect_steps, enumerate_block_paths
from ftrace_source import build_class_file_map, read_source_line
from ftrace_types import MethodCFG, RawBlock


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
    {"line": int, "class": str, "source": str}
    """
    blocks: list[RawBlock] = cfg.get("blocks", [])
    edges = cfg.get("edges", [])
    class_name: str = cfg.get("class", "")

    block_paths = enumerate_block_paths(blocks, edges, from_line, to_line)

    block_index = {b["id"]: b for b in blocks}
    class_file_map = build_class_file_map(source_dirs)
    cache: dict[Path, list[str]] = {}

    return [
        _enrich_steps(
            collect_steps(block_path, block_index, class_name),
            class_file_map,
            cache,
        )
        for block_path in block_paths
    ]
