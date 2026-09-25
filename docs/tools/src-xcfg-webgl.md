# src-xcfg-webgl — Render a src-xcfg Graph as an Interactive WebGL Page

Renders the `{root, nodes, edges}` JSON written by [`src-xcfg`](src-xcfg.md) as one self-contained
HTML page drawn with [sigma.js](https://www.sigmajs.org/) (WebGL). Use it for graphs too large for
[`src-xcfg-to-dot`](src-xcfg-to-dot.md) and an SVG viewer: thousands of nodes stay responsive.

**Invocation:** `uv run --project python src-xcfg-webgl --input graph.json --output graph.html`

Requires Graphviz's `sfdp` on `PATH` for the layout. sigma.js and graphology are vendored in
`python/org/mojo/tools/vendor/` and inlined into the page, so it opens offline without a server.

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | yes | src-xcfg JSON |
| `--output <file>` | yes | HTML page to write |
| `--title <text>` | no | Page title (default: the root method signature) |

## The page

- One dot per node, coloured by node `kind` (entry/exit blue, condition amber, return green, throw
  red, opaque callee grey), sized by degree. Labels are `startLine: text`, cut at 60 characters.
- One arrow per edge, coloured by edge `category` (true green, false red, call blue, return cyan,
  exception red, sequential grey).
- The side panel has a search box (dims every node whose label does not match) and one checkbox per
  node kind and edge category present in the graph.
- Hovering a node highlights it, its neighbours and its edges; hovering an edge shows
  `category: source → target`. Nodes can be dragged; clicking one shows its kind and degree.

Layout is structure only: `sfdp` gets node ids and edges without labels. Edges whose endpoint is not
a node of the graph are dropped, and so is their category's checkbox.

## Example

```bash
scripts/src-xcfg.sh --src-root test-fixtures/checkout \
  --root 'com.example.checkout.web.CheckoutController#submit' --output /tmp/checkout.json
uv run --project python src-xcfg-webgl --input /tmp/checkout.json --output /tmp/checkout-webgl.html
open /tmp/checkout-webgl.html
```
