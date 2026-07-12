"""DOT enrichment with HREF links for java-src-cfg traces.

build_dot(trace, calls, source_root) -> str

Enriches statement <TD> cells:
  - resolved + local source → clickable HREF link
  - resolved + no local source → greyed out (library call)
  - unresolved or no call on line → plain
"""

import html
import subprocess
from itertools import groupby
from pathlib import Path

_LINE_NUM_COLOR = "gray"
_LIBRARY_CALL_COLOR = "#888888"
_EMPTY_NODE_COLOR = "#888888"


def _build_source_index(source_root: Path) -> frozenset[str]:
    """One rglob scan → frozenset of all .java posix paths for O(1) suffix checks."""
    return frozenset(p.as_posix() for p in source_root.rglob("*.java"))


def _source_in_index(declaring_type: str, source_index: frozenset[str]) -> bool:
    top_level = declaring_type.split("$")[0]
    suffix = top_level.replace(".", "/") + ".java"
    return any(s.endswith(suffix) for s in source_index)


def _href(name: str, declaring_type: str) -> str:
    return f"/cfg?class={declaring_type}&amp;method={html.escape(name)}"


def _impl_td(cls: str, meth: str) -> str:
    short = cls.split(".")[-1]
    href = _href(meth, cls)
    return f'<TD ALIGN="LEFT" HREF="{href}" TARGET="_top"><U>[{html.escape(short)}]</U></TD>'


def _stmt_td(
    stmt: dict,
    calls_on_line: list[dict],
    source_index: frozenset[str],
    cg_candidates: list[tuple[str, str]],
) -> str:
    text = html.escape(stmt.get("text", ""))
    resolved = [c for c in calls_on_line if c.get("resolved") is not None]

    # Priority 1: call graph callees + local source (concrete bytecode targets)
    cg_with_source = [
        (cls, meth)
        for cls, meth in cg_candidates
        if _source_in_index(cls, source_index)
    ]
    if cg_with_source:
        impl_tds = "".join(_impl_td(cls, meth) for cls, meth in cg_with_source)
        return f'<TD ALIGN="LEFT">{text}</TD>{impl_tds}'

    # Priority 2: JavaParser resolved + local source (declared type fallback)
    jp_with_source = [
        c
        for c in resolved
        if _source_in_index(c["resolved"]["declaring_type"], source_index)
    ]
    if jp_with_source:
        primary = jp_with_source[0]
        href = _href(primary["name"], primary["resolved"]["declaring_type"])
        return f'<TD ALIGN="LEFT" HREF="{href}" TARGET="_top"><U>{text}</U></TD>'

    # Priority 3: grey — known call but no local source
    if resolved or cg_candidates:
        return (
            f'<TD ALIGN="LEFT"><FONT COLOR="{_LIBRARY_CALL_COLOR}">{text}</FONT></TD>'
        )

    # Priority 4: plain
    return f'<TD ALIGN="LEFT">{text}</TD>'


def _node_label(
    block: dict,
    calls_by_line: dict[int, list[dict]],
    source_index: frozenset[str],
    cg_by_line: dict[int, list[tuple[str, str]]],
    region_kind: str = "",
) -> str:
    block_id = block["id"]
    rows = [
        f"<TR>"
        f'<TD ALIGN="RIGHT"><FONT COLOR="{_LINE_NUM_COLOR}">{stmt.get("line", "?")}</FONT></TD>'
        + _stmt_td(
            stmt,
            calls_by_line.get(stmt.get("line", -1), []),
            source_index,
            cg_by_line.get(stmt.get("line", -1), []),
        )
        + f"</TR>"
        for stmt in block.get("stmts", [])
    ]
    # Without clusters the region has to be legible on the node itself.
    tag = (
        f' <FONT COLOR="{_region_color(region_kind)}">'
        f"[{html.escape(region_kind)}]</FONT>"
        if region_kind
        else ""
    )
    header = f'<TR><TD COLSPAN="99"><B>{block_id}</B>{tag}</TD></TR>'
    table = (
        f'<TABLE BORDER="2" CELLBORDER="1" CELLSPACING="0" '
        f'COLOR="{_region_color(region_kind)}">'
        if region_kind
        else '<TABLE BORDER="0" CELLBORDER="1" CELLSPACING="0">'
    )
    body = "\n    ".join(rows)
    return f"<{table}\n" f"    {header}\n" f"    {body}\n" f"  </TABLE>>"


def _node_def(
    block: dict,
    calls_by_line: dict[int, list[dict]],
    source_index: frozenset[str],
    cg_by_line: dict[int, list[tuple[str, str]]],
    region_kind: str = "",
) -> str:
    bid = block["id"]
    if not block.get("stmts"):
        color = _region_color(region_kind) if region_kind else _EMPTY_NODE_COLOR
        return f'{bid} [shape=point width=0.15 style=filled fillcolor="{color}"]'
    label = _node_label(block, calls_by_line, source_index, cg_by_line, region_kind)
    return f"{bid} [label={label}]"


def _edge_line(edge: dict) -> str:
    src = edge["fromBlock"]
    tgt = edge["toBlock"]
    label = edge.get("label", "")
    if not label:
        return f"  {src} -> {tgt};"
    color = "blue" if label in ("T", "F") else "orange"
    return f'  {src} -> {tgt} [label="{html.escape(label)}" fontcolor={color} fontsize=10];'


_REGION_COLORS = {"try": "steelblue", "finally": "forestgreen"}


def _region_color(kind: str) -> str:
    if kind.startswith("catch:"):
        return "darkorange"
    return _REGION_COLORS.get(kind, "gray")


def _region_kind_of(regions: list[dict]) -> dict[str, str]:
    """block id -> region kind, for tinting. Regions are disjoint."""
    return {
        bid: r["kind"] for r in regions for bid in r.get("blocks", []) if r.get("kind")
    }


def _region_index_of(regions: list[dict]) -> dict[str, int]:
    """block id -> region INDEX.

    Keyed by index, not kind: a method has many distinct `try` regions, and an
    edge between two of them is a real inter-cluster edge, not a self-loop.
    """
    return {bid: idx for idx, r in enumerate(regions) for bid in r.get("blocks", [])}


def can_cluster(regions: list[dict], edges: list[dict]) -> bool:
    """Whether dot can lay these regions out as clusters.

    dot collapses every cluster into one virtual node to assign ranks, so the
    region-level graph has to be acyclic. It is not when a loop's back edge runs
    from one try region into an earlier one -- exactly what a screen loop with a
    per-iteration try/catch produces. Handed that, dot aborts the whole drawing
    with "trouble in init_rank" rather than degrading.

    Regions are only a visual grouping, so when they cannot be clustered we tint
    the nodes instead of losing the graph.
    """
    owner = _region_index_of(regions)
    successors: dict[int, set[int]] = {}
    for edge in edges:
        src = owner.get(edge.get("fromBlock", ""), -1)
        dst = owner.get(edge.get("toBlock", ""), -1)
        if src >= 0 and dst >= 0 and src != dst:
            successors.setdefault(src, set()).add(dst)

    visiting: set[int] = set()
    settled: set[int] = set()

    def cyclic(node: int) -> bool:
        if node in visiting:
            return True
        if node in settled:
            return False
        visiting.add(node)
        found = any(cyclic(nxt) for nxt in successors.get(node, ()))
        visiting.discard(node)
        settled.add(node)
        return found

    return not any(cyclic(idx) for idx in list(successors))


def _cluster_lines(
    region: dict,
    idx: int,
    blocks_by_id: dict,
    calls_by_line: dict[int, list[dict]],
    source_index: frozenset[str],
    cg_by_line: dict[int, list[tuple[str, str]]],
) -> list[str]:
    kind = region["kind"]
    block_ids = [bid for bid in region.get("blocks", []) if bid in blocks_by_id]
    if not block_ids:
        return []
    color = _region_color(kind)
    node_defs = [
        f"    {_node_def(blocks_by_id[bid], calls_by_line, source_index, cg_by_line)};"
        for bid in block_ids
    ]
    return (
        [
            f"  subgraph cluster_{idx} {{",
            f'    label="{html.escape(kind)}";',
            "    style=dashed;",
            f"    color={color};",
            f"    fontcolor={color};",
        ]
        + node_defs
        + ["  }"]
    )


def build_dot(
    trace: dict,
    calls: list[dict],
    source_root: Path,
    cg_by_line: dict[int, list[tuple[str, str]]] = {},
) -> str:
    """Render enriched Graphviz DOT for a java-src-cfg trace."""
    source_index = _build_source_index(source_root)
    calls_by_line: dict[int, list[dict]] = {
        line: list(group)
        for line, group in groupby(
            sorted(calls, key=lambda c: c["line"]), key=lambda c: c["line"]
        )
    }

    class_name = html.escape(trace.get("class", ""))
    method_name = html.escape(trace.get("method", ""))
    title = f"{class_name}.{method_name}()"

    header = [
        "digraph cfg {",
        f'  graph [fontname="Courier" label=<<B>{title}</B>> labelloc=t rankdir=TB];',
        '  node [fontname="Courier" shape=plain];',
        '  edge [fontname="Courier"];',
        "",
    ]

    blocks_by_id = {b["id"]: b for b in trace.get("blocks", [])}
    regions = trace.get("regions", [])
    edges = trace.get("edges", [])

    # Clusters are the nicer rendering, but dot cannot rank them when the
    # region graph is cyclic. Then regions ride on the nodes instead.
    use_clusters = can_cluster(regions, edges)
    kind_of = {} if use_clusters else _region_kind_of(regions)
    clustered = (
        {bid for r in regions for bid in r.get("blocks", [])} if use_clusters else set()
    )

    cluster_sections = (
        [
            line
            for idx, region in enumerate(regions)
            for line in _cluster_lines(
                region, idx, blocks_by_id, calls_by_line, source_index, cg_by_line
            )
        ]
        if use_clusters
        else []
    )

    top_level_nodes = [
        "  "
        + _node_def(
            blocks_by_id[bid],
            calls_by_line,
            source_index,
            cg_by_line,
            kind_of.get(bid, ""),
        )
        + ";"
        for bid in blocks_by_id
        if bid not in clustered
    ]

    edge_lines = [_edge_line(edge) for edge in trace.get("edges", [])]

    return "\n".join(
        header + cluster_sections + [""] + top_level_nodes + [""] + edge_lines + ["}"]
    )


def render_svg(dot_src: str) -> str:
    result = subprocess.run(
        ["dot", "-Tsvg"],
        input=dot_src.encode(),
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"dot failed: {result.stderr.decode()}")
    return result.stdout.decode()
