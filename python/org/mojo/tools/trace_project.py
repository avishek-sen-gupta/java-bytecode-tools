"""Resolve a runtime trace's line steps onto the blocks of a source CFG.

A step carries a source line, and several blocks can report the same line: java-src-cfg splits
short-circuit operands and ternaries into their own blocks, and a loop header shares its line with
the condition it tests. A global line-to-block map is therefore not a function. Resolution instead
follows the CFG from the block the execution is currently in, so only reachable candidates are
considered, and a loop's revisit of its header falls out naturally.
"""

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass

NO_BLOCK = ""


@dataclass(frozen=True)
class Cfg:
    entry: str
    lines: dict[str, frozenset[int]]
    successors: dict[str, tuple[str, ...]]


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
