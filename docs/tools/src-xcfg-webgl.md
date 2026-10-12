# src-xcfg-webgl — Explore a large src-xcfg graph in the browser

Graph too big for an SVG viewer? `src-xcfg-webgl` renders [`src-xcfg`](src-xcfg.md) JSON as one
self-contained HTML page drawn with WebGL ([sigma.js](https://www.sigmajs.org/)); thousands of
nodes stay responsive, and the page works offline.

## Quick use

```bash
scripts/src-xcfg.sh --src-root test-fixtures/checkout \
  --root 'com.example.checkout.web.CheckoutController#submit' --output checkout.json
uv run --project python src-xcfg-webgl --input checkout.json --output checkout.html
```

Open `checkout.html` in a browser.

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | Required. `src-xcfg` JSON. |
| `--output <file>` | Required. The HTML page to write. |
| `--title <text>` | Page title. Default: the root method signature. |

## Output

- One dot per node, coloured by `kind` (entry/exit blue, condition amber, return green, throw red,
  opaque grey) and sized by degree; labels `startLine: text`, cut at 60 characters.
- One arrow per edge, coloured by `category` (true green, false red, call blue, return cyan,
  exception red, sequential grey).
- A side panel with a search box (dims non-matching nodes) and a checkbox per node kind and edge
  category. Hover a node to highlight its neighbourhood; hover an edge for
  `category: source → target`; drag nodes; click one for its kind and degree.

## Known limitations

- **Needs Graphviz's `sfdp`** on the `PATH` for the layout.
- **Layout ignores labels** — `sfdp` sees only node ids and edges.
- **Edges to nodes not in the graph are dropped**, along with their category's checkbox.

## Related tools

- [`src-xcfg`](src-xcfg.md) — produces the input.
- [`src-xcfg-to-dot`](src-xcfg-to-dot.md) — a static DOT/SVG rendering for small graphs.

## Details

sigma.js and graphology are vendored in `python/org/mojo/tools/vendor/` and inlined into the page,
so it needs no server or network.
