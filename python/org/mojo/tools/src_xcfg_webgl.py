"""src-xcfg-webgl: render a src-xcfg JSON as a self-contained WebGL page.

Reads src-xcfg's {root, nodes, edges} JSON, runs sfdp for layout, and emits
a sigma.js WebGL page with node/edge kind toggles, search, and hover emphasis.

Usage:
    src-xcfg-webgl --input src-xcfg.json --output graph-webgl.html [--title "My Flow"]

Requires graphviz's sfdp on PATH for layout. The page is self-contained; no
server or network access needed to open it.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

# ---------------------------------------------------------------------------
# Vendor paths
# ---------------------------------------------------------------------------

_VENDOR = Path(__file__).parent / "vendor"
_SIGMA_JS = _VENDOR / "sigma.min.js"
_GRAPHOLOGY_JS = _VENDOR / "graphology.umd.min.js"

# ---------------------------------------------------------------------------
# Colour palettes  (node kinds match src_xcfg_to_dot.py's NodeKind enum)
# ---------------------------------------------------------------------------

DEFAULT_COLOR = "#aaaaaa"

NODE_COLORS: dict[str, str] = {
    "entry": "#2563eb",  # blue  — entry point
    "exit": "#2563eb",  # blue  — exit point
    "stmt": "#64748b",  # slate — plain statement
    "cond": "#d97706",  # amber — branch condition
    "return": "#059669",  # green — return
    "throw": "#dc2626",  # red   — throw
    "break": "#7c3aed",  # purple
    "continue": "#7c3aed",  # purple
    "yield": "#0891b2",  # cyan
    "catch": "#c2410c",  # burnt orange
    "finally": "#9333ea",  # violet
    "opaque": "#94a3b8",  # grey  — call with no source
}

EDGE_COLORS: dict[str, str] = {
    "sequential": "#cbd5e1",  # light grey
    "true": "#16a34a",  # green
    "false": "#dc2626",  # red
    "call": "#2563eb",  # blue
    "return": "#0891b2",  # cyan
    "exception": "#dc2626",  # red
    "throw": "#dc2626",  # red
    "next": "#cbd5e1",  # grey
    "case": "#d97706",  # amber
    "default": "#64748b",  # slate
}

# ---------------------------------------------------------------------------
# HTML template  (same structure as cobble's render_webgl.py)
# ---------------------------------------------------------------------------

_HTML = """\
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
  body, html {{ margin: 0; overflow: hidden; background: #f8fafc; font-family: system-ui, sans-serif; }}
  #graph {{ position: absolute; inset: 0; }}
  #panel {{
    position: absolute; top: 0; left: 0; max-height: 100%; overflow-y: auto;
    padding: 10px 14px; background: rgba(255,255,255,0.94);
    border-right: 1px solid #ddd; border-bottom: 1px solid #ddd; font-size: 13px;
    max-width: 220px;
  }}
  #panel h1 {{ font-size: 14px; margin: 0 0 2px; word-break: break-all; }}
  #counts {{ color: #666; font-size: 12px; margin-bottom: 8px; }}
  #search {{ width: 100%; box-sizing: border-box; margin-bottom: 8px; }}
  details {{ margin-bottom: 6px; }}
  summary {{ cursor: pointer; color: #444; }}
  label {{ display: block; line-height: 1.5; white-space: nowrap; }}
  .swatch {{ display: inline-block; width: 9px; height: 9px; margin: 0 4px 0 2px; border-radius: 50%; vertical-align: baseline; }}
  #selected {{ margin-top: 8px; color: #222; font-family: monospace; font-size: 11px; word-break: break-all; }}
</style>
</head>
<body>
<div id="graph"></div>
<div id="panel">
  <h1>{title}</h1>
  <div id="counts">{node_count} nodes, {edge_count} edges</div>
  <input type="text" id="search" placeholder="find a label...">
  <details open><summary>Node kinds</summary><div id="node-kinds"></div></details>
  <details><summary>Edge kinds</summary><div id="edge-kinds"></div></details>
  <div id="selected"></div>
</div>
<script>{graphology_js}</script>
<script>{sigma_js}</script>
<script>
const NODE_KINDS  = {node_kinds_json};
const EDGE_KINDS  = {edge_kinds_json};
const NODE_COLORS = {node_colors_json};
const EDGE_COLORS = {edge_colors_json};
// [label, kindIndex, x, y, size]
const NODES = {nodes_json};
// [sourceIndex, targetIndex, kindIndex]
const EDGES = {edges_json};

const DIMMED = "#e8e8e8";
const EMPHASIS_EDGE_SIZE = 1.7;

const graph = new graphology.MultiDirectedGraph();
NODES.forEach(([label, kind, x, y, size], index) => {{
  graph.addNode(String(index), {{
    label, kind: NODE_KINDS[kind], x, y, size,
    color: NODE_COLORS[NODE_KINDS[kind]] || DIMMED,
  }});
}});
EDGES.forEach(([source, target, kind], index) => {{
  graph.addEdgeWithKey(index, String(source), String(target), {{
    kind: EDGE_KINDS[kind], color: EDGE_COLORS[EDGE_KINDS[kind]] || DIMMED,
  }});
}});

const visibleNodeKinds = new Set(NODE_KINDS);
const visibleEdgeKinds = new Set(EDGE_KINDS);
let matching = null;
let emphasisEdges = null;
let emphasisNodes = null;
let dragged = null;

const ArrowProgram = Sigma.rendering.createEdgeArrowProgram({{
  lengthToThicknessRatio: 9,
  widenessToThicknessRatio: 6,
}});
const renderer = new Sigma(graph, document.getElementById("graph"), {{
  edgeProgramClasses: {{ arrow: ArrowProgram }},
  defaultEdgeType: "arrow",
  hideEdgesOnMove: true,
  hideLabelsOnMove: true,
  labelRenderedSizeThreshold: 9,
  labelDensity: 0.5,
  enableEdgeEvents: true,
  zIndex: false,
  nodeReducer: (node, data) => {{
    if (!visibleNodeKinds.has(data.kind)) return {{ ...data, hidden: true }};
    if (emphasisNodes) {{
      if (!emphasisNodes.has(node)) return {{ ...data, color: DIMMED, label: null }};
      return {{ ...data, forceLabel: true }};
    }}
    if (matching && !matching.has(node)) return {{ ...data, color: DIMMED, label: null }};
    return data;
  }},
  edgeReducer: (edge, data) => {{
    if (!visibleEdgeKinds.has(data.kind)) return {{ ...data, hidden: true }};
    if (emphasisEdges) {{
      if (!emphasisEdges.has(edge)) return {{ ...data, hidden: true }};
      return {{ ...data, size: EMPHASIS_EDGE_SIZE }};
    }}
    if (matching) return {{ ...data, color: DIMMED }};
    return data;
  }},
}});

function buildKindToggles(containerId, kinds, colors, visible) {{
  const c = document.getElementById(containerId);
  kinds.forEach(kind => {{
    const lbl = document.createElement("label");
    const cb  = document.createElement("input");
    cb.type = "checkbox"; cb.checked = true;
    cb.addEventListener("change", () => {{
      if (cb.checked) visible.add(kind); else visible.delete(kind);
      renderer.refresh({{ skipIndexation: true }});
    }});
    const sw = document.createElement("span");
    sw.className = "swatch"; sw.style.background = colors[kind] || DIMMED;
    lbl.append(cb, sw, document.createTextNode(kind));
    c.appendChild(lbl);
  }});
}}
buildKindToggles("node-kinds", NODE_KINDS, NODE_COLORS, visibleNodeKinds);
buildKindToggles("edge-kinds", EDGE_KINDS, EDGE_COLORS, visibleEdgeKinds);

document.getElementById("search").addEventListener("input", e => {{
  const q = e.target.value.trim().toLowerCase();
  matching = q ? new Set(graph.filterNodes((n, d) => d.label.toLowerCase().includes(q))) : null;
  renderer.refresh({{ skipIndexation: true }});
}});

let settle = null;
const redrawWhenSettled = () => {{
  clearTimeout(settle);
  settle = setTimeout(() => {{
    if (renderer.getCamera().isAnimated()) return redrawWhenSettled();
    renderer.refresh({{ skipIndexation: true }});
  }}, 80);
}};
renderer.getCamera().on("updated", redrawWhenSettled);

const emphasise = (edges, nodes) => {{ emphasisEdges = edges; emphasisNodes = nodes; renderer.refresh({{ skipIndexation: true }}); }};
const clearEmphasis = () => {{ if (!emphasisEdges) return; emphasisEdges = emphasisNodes = null; renderer.refresh({{ skipIndexation: true }}); }};

renderer.on("enterEdge", ({{ edge }}) => {{
  const [src, tgt] = graph.extremities(edge);
  emphasise(new Set([edge]), new Set([src, tgt]));
  document.getElementById("selected").textContent =
    graph.getEdgeAttribute(edge, "kind") + ": " +
    graph.getNodeAttribute(src, "label") + " → " + graph.getNodeAttribute(tgt, "label");
}});
renderer.on("leaveEdge", clearEmphasis);
renderer.on("enterNode", ({{ node }}) => {{ emphasise(new Set(graph.edges(node)), new Set([node, ...graph.neighbors(node)])); }});
renderer.on("leaveNode", () => {{ if (!dragged) clearEmphasis(); }});
renderer.on("downNode", ({{ node }}) => {{ dragged = node; }});
renderer.on("moveBody", ({{ event }}) => {{
  if (!dragged) return;
  const pt = renderer.viewportToGraph(event);
  graph.setNodeAttribute(dragged, "x", pt.x);
  graph.setNodeAttribute(dragged, "y", pt.y);
  event.preventSigmaDefault(); event.original.preventDefault(); event.original.stopPropagation();
}});
renderer.on("upNode", () => {{ dragged = null; }});
renderer.on("upStage", () => {{ dragged = null; }});
renderer.on("clickNode", ({{ node }}) => {{
  const d = graph.getNodeAttributes(node);
  document.getElementById("selected").textContent = d.kind + ": " + d.label + " (degree " + graph.degree(node) + ")";
}});
renderer.on("clickStage", () => {{ document.getElementById("selected").textContent = ""; }});
</script>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# sfdp layout via subprocess
# ---------------------------------------------------------------------------

_BASE_SIZE = 4.0
_SIZE_PER_DEGREE = 1.2


def _node_size(degree: int) -> float:
    return _BASE_SIZE + _SIZE_PER_DEGREE * math.sqrt(degree)


def _sfdp_positions(dot_src: str) -> dict[str, tuple[float, float]]:
    """Run sfdp on DOT source, return {node_id: (x, y)} from plain-text output."""
    result = subprocess.run(
        ["sfdp", "-Tplain"],
        input=dot_src.encode(),
        capture_output=True,
    )
    if result.returncode != 0:
        sys.exit(f"sfdp failed:\n{result.stderr.decode()}")
    positions: dict[str, tuple[float, float]] = {}
    for line in result.stdout.decode().splitlines():
        parts = line.split()
        if parts and parts[0] == "node":
            # node <name> <x> <y> <width> <height> <label> ...
            name, x, y = parts[1], float(parts[2]), float(parts[3])
            # sfdp quotes names with special chars; strip surrounding quotes
            name = name.strip('"')
            positions[name] = (x, y)
    return positions


# ---------------------------------------------------------------------------
# Graph construction from src-xcfg JSON
# ---------------------------------------------------------------------------


def _minimal_dot(nodes: list[dict], edges: list[dict]) -> str:
    """Minimal DOT for sfdp — just structure, no labels (labels slow layout)."""
    lines = ["digraph xcfg {"]
    for n in nodes:
        nid = n["id"].replace('"', '\\"')
        lines.append(f'  "{nid}";')
    for e in edges:
        src = e["from"].replace('"', '\\"')
        tgt = e["to"].replace('"', '\\"')
        lines.append(f'  "{src}" -> "{tgt}";')
    lines.append("}")
    return "\n".join(lines)


def _label(node: dict) -> str:
    """Short label: line number + first 60 chars of text, or node id."""
    text = node.get("text", "")
    line = node.get("startLine", "")
    prefix = f"{line}: " if line else ""
    short = text[:60] + ("…" if len(text) > 60 else "")
    return (prefix + short) if short else node["id"]


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--input", type=Path, required=True, help="src-xcfg JSON")
    ap.add_argument("--output", type=Path, required=True, help="WebGL HTML output")
    ap.add_argument("--title", default="", help="Page title (default: root method)")
    args = ap.parse_args(argv)

    for vendor in (_SIGMA_JS, _GRAPHOLOGY_JS):
        if not vendor.is_file():
            sys.exit(f"Missing vendored file: {vendor}")

    xcfg = json.loads(args.input.read_text())
    nodes: list[dict] = xcfg.get("nodes", [])
    edges: list[dict] = xcfg.get("edges", [])

    title = args.title or xcfg.get("root", args.input.stem)

    # --- layout ---
    print(
        f"[src-xcfg-webgl] laying out {len(nodes)} nodes / {len(edges)} edges via sfdp…",
        file=sys.stderr,
    )
    positions = _sfdp_positions(_minimal_dot(nodes, edges))

    # --- build index structures ---
    node_ids = [n["id"] for n in nodes]
    node_idx = {nid: i for i, nid in enumerate(node_ids)}

    degree: dict[str, int] = {nid: 0 for nid in node_ids}
    for e in edges:
        degree[e["from"]] = degree.get(e["from"], 0) + 1
        degree[e["to"]] = degree.get(e["to"], 0) + 1

    # distinct kinds in first-sighting order
    seen_node_kinds: dict[str, None] = {}
    for n in nodes:
        seen_node_kinds[n.get("kind", "stmt")] = None
    seen_edge_kinds: dict[str, None] = {}
    for e in edges:
        seen_edge_kinds[e.get("category", "sequential")] = None

    node_kinds = list(seen_node_kinds)
    edge_kinds = list(seen_edge_kinds)
    nk_idx = {k: i for i, k in enumerate(node_kinds)}
    ek_idx = {k: i for i, k in enumerate(edge_kinds)}

    node_colors = {k: NODE_COLORS.get(k, DEFAULT_COLOR) for k in node_kinds}
    edge_colors = {k: EDGE_COLORS.get(k, DEFAULT_COLOR) for k in edge_kinds}

    # --- rows ---
    node_rows = []
    for n in nodes:
        nid = n["id"]
        pos = positions.get(nid, (0.0, 0.0))
        kind = n.get("kind", "stmt")
        node_rows.append(
            [_label(n), nk_idx[kind], pos[0], pos[1], _node_size(degree.get(nid, 0))]
        )

    edge_rows = []
    for e in edges:
        src = e["from"]
        tgt = e["to"]
        cat = e.get("category", "sequential")
        if src in node_idx and tgt in node_idx and cat in ek_idx:
            edge_rows.append([node_idx[src], node_idx[tgt], ek_idx[cat]])

    # --- render ---
    args.output.parent.mkdir(parents=True, exist_ok=True)
    html = _HTML.format(
        title=title,
        node_count=f"{len(node_rows):,}",
        edge_count=f"{len(edge_rows):,}",
        graphology_js=_GRAPHOLOGY_JS.read_text(),
        sigma_js=_SIGMA_JS.read_text(),
        node_kinds_json=json.dumps(node_kinds),
        edge_kinds_json=json.dumps(edge_kinds),
        node_colors_json=json.dumps(node_colors),
        edge_colors_json=json.dumps(edge_colors),
        nodes_json=json.dumps(node_rows),
        edges_json=json.dumps(edge_rows),
    )
    args.output.write_text(html)
    print(
        f"[src-xcfg-webgl] {len(node_rows):,} nodes, {len(edge_rows):,} edges "
        f"→ {args.output} ({args.output.stat().st_size / 1e6:.1f} MB)",
        file=sys.stderr,
    )


if __name__ == "__main__":
    main()
