"""src-xcfg-webgl: render a src-xcfg JSON as a self-contained WebGL page.

Reads src-xcfg's {root, nodes, edges} JSON, runs sfdp for layout, and emits
a sigma.js WebGL page with node/edge kind toggles, search, and hover emphasis.

Usage:
    src-xcfg-webgl --input src-xcfg.json --output graph-webgl.html [--title "My Flow"]

Requires graphviz's sfdp on PATH for layout. The page is self-contained; no
server or network access needed to open it.
"""

import argparse
import html
import json
import logging
import math
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


def embed_json(value: object) -> str:
    """JSON safe to embed in a <script> element."""
    import json as _json

    return _json.dumps(value, ensure_ascii=False).replace("</", "<\\/")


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
<title>{title_html}</title>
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
  <h1>{title_html}</h1>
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

_BASE_SIZE = 4.0
_SIZE_PER_DEGREE = 1.2
_LABEL_CHARS = 60
_UNPLACED = (0.0, 0.0)
_DEFAULT_NODE_KIND = "stmt"
_DEFAULT_EDGE_CATEGORY = "sequential"

log = logging.getLogger("src-xcfg-webgl")


@dataclass(frozen=True)
class WebGLGraph:
    title: str
    node_kinds: list[str]
    edge_kinds: list[str]
    node_colors: dict[str, str]
    edge_colors: dict[str, str]
    nodes: list[list]  # [label, kindIndex, x, y, size]
    edges: list[list[int]]  # [sourceIndex, targetIndex, kindIndex]


def _quoted(node_id: str) -> str:
    return '"' + node_id.replace('"', '\\"') + '"'


def minimal_dot(graph: dict) -> str:
    """Structure only: labels would slow the layout down."""
    nodes = [f"  {_quoted(n['id'])};" for n in graph["nodes"]]
    edges = [f"  {_quoted(e['from'])} -> {_quoted(e['to'])};" for e in graph["edges"]]
    return "\n".join(["digraph xcfg {", *nodes, *edges, "}"])


def parse_plain_layout(plain: str) -> dict[str, tuple[float, float]]:
    """{node id: (x, y)} from sfdp -Tplain: `node <name> <x> <y> ...`, names quoted when needed."""
    rows = [line.split() for line in plain.splitlines()]
    return {
        row[1].strip('"'): (float(row[2]), float(row[3]))
        for row in rows
        if row and row[0] == "node"
    }


def sfdp_layout(dot: str) -> dict[str, tuple[float, float]]:
    result = subprocess.run(
        ["sfdp", "-Tplain"], input=dot, capture_output=True, text=True
    )
    if result.returncode != 0:
        sys.exit(f"sfdp failed:\n{result.stderr}")
    return parse_plain_layout(result.stdout)


def _label(node: dict) -> str:
    text = node.get("text", "")
    line = node.get("startLine", "")
    prefix = f"{line}: " if line else ""
    short = text[:_LABEL_CHARS] + ("…" if len(text) > _LABEL_CHARS else "")
    return (prefix + short) if short else node["id"]


def _node_size(degree: int) -> float:
    return _BASE_SIZE + _SIZE_PER_DEGREE * math.sqrt(degree)


def _index(values: list[str]) -> dict[str, int]:
    return {v: i for i, v in enumerate(values)}


def build_webgl_graph(
    graph: dict, positions: dict[str, tuple[float, float]], title: str
) -> WebGLGraph:
    """Nodes and edges as index rows; edges with an endpoint outside the graph are dropped."""
    node_index = _index([n["id"] for n in graph["nodes"]])
    placed = [
        e for e in graph["edges"] if e["from"] in node_index and e["to"] in node_index
    ]
    node_kinds = list(
        dict.fromkeys(n.get("kind", _DEFAULT_NODE_KIND) for n in graph["nodes"])
    )
    edge_kinds = list(
        dict.fromkeys(e.get("category", _DEFAULT_EDGE_CATEGORY) for e in placed)
    )
    node_kind_index = _index(node_kinds)
    edge_kind_index = _index(edge_kinds)
    endpoints = [end for e in placed for end in (e["from"], e["to"])]
    degree = {nid: endpoints.count(nid) for nid in dict.fromkeys(endpoints)}
    return WebGLGraph(
        title=title or graph["root"],
        node_kinds=node_kinds,
        edge_kinds=edge_kinds,
        node_colors={k: NODE_COLORS.get(k, DEFAULT_COLOR) for k in node_kinds},
        edge_colors={k: EDGE_COLORS.get(k, DEFAULT_COLOR) for k in edge_kinds},
        nodes=[
            [
                _label(n),
                node_kind_index[n.get("kind", _DEFAULT_NODE_KIND)],
                *positions.get(n["id"], _UNPLACED),
                _node_size(degree.get(n["id"], 0)),
            ]
            for n in graph["nodes"]
        ],
        edges=[
            [
                node_index[e["from"]],
                node_index[e["to"]],
                edge_kind_index[e.get("category", _DEFAULT_EDGE_CATEGORY)],
            ]
            for e in placed
        ],
    )


def render_webgl(model: WebGLGraph, graphology_js: str, sigma_js: str) -> str:
    return _HTML.format(
        title_html=html.escape(model.title),
        node_count=f"{len(model.nodes):,}",
        edge_count=f"{len(model.edges):,}",
        graphology_js=graphology_js,
        sigma_js=sigma_js,
        node_kinds_json=embed_json(model.node_kinds),
        edge_kinds_json=embed_json(model.edge_kinds),
        node_colors_json=embed_json(model.node_colors),
        edge_colors_json=embed_json(model.edge_colors),
        nodes_json=embed_json(model.nodes),
        edges_json=embed_json(model.edges),
    )


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--input", type=Path, required=True, help="src-xcfg JSON")
    ap.add_argument("--output", type=Path, required=True, help="WebGL HTML output")
    ap.add_argument("--title", default="", help="Page title (default: root method)")
    args = ap.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="[src-xcfg-webgl] %(message)s", stream=sys.stderr
    )

    missing = [str(v) for v in (_SIGMA_JS, _GRAPHOLOGY_JS) if not v.is_file()]
    if missing:
        sys.exit(f"Missing vendored file: {', '.join(missing)}")

    graph = json.loads(args.input.read_text())
    log.info(
        "laying out %d nodes / %d edges via sfdp…",
        len(graph["nodes"]),
        len(graph["edges"]),
    )
    model = build_webgl_graph(graph, sfdp_layout(minimal_dot(graph)), args.title)

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        render_webgl(model, _GRAPHOLOGY_JS.read_text(), _SIGMA_JS.read_text())
    )
    log.info(
        "%s nodes, %s edges → %s (%.1f MB)",
        f"{len(model.nodes):,}",
        f"{len(model.edges):,}",
        args.output,
        args.output.stat().st_size / 1e6,
    )


if __name__ == "__main__":
    main()
