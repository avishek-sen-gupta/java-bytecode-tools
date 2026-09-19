# cfg-ui — Interactive CFG Web UI

A FastAPI server that renders per-method CFGs as inline SVG pages in the browser. Each call-site statement is a clickable link that navigates to the callee's CFG. Interface dispatch is resolved via the call graph index.

**Invocation:** `cd ui && uv run python -m cfg_server [options]`

## Setup

```bash
cd ui && uv sync
```

Requires `graphviz` (`dot`) on `PATH`.

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--source-root <dir>` | yes | Root directory of the Java source tree |
| `--jar <file>` | no | Additional JARs for type resolution (repeatable) |
| `--call-graph <file>` | no | Call graph JSON from [`buildcg`](buildcg.md) for interface dispatch resolution |
| `--port <n>` | no | Port to listen on (default: `8080`) |
| `--host <addr>` | no | Address to bind to (default: `127.0.0.1`) |

## Features

- Mouse-wheel zoom and drag-to-pan
- Call-site links resolved in priority order: call-graph concrete target → JavaParser declared type
- Interface/abstract method pages list all known concrete implementations from the call graph
- `GET /dot` debug endpoint returns the raw enriched DOT source

## Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /cfg?class=<fqcn>&method=<name>&line=<n>` | Render CFG for the named method as an HTML page with inline SVG |
| `GET /dot?class=<fqcn>&method=<name>&line=<n>` | Return the raw DOT source for debugging |

Both endpoints accept an optional `line` query parameter (source line number) to disambiguate overloaded methods. When `method` is overloaded and `line` is omitted (or `0`), the server does not guess — it returns a disambiguation page listing the candidate source lines instead of a CFG. Pass the line number (obtainable via [`dump`](dump.md) or [`symbol-types`](symbol-types.md)) to select the specific overload.

## Example

```bash
cd ui && uv run python -m cfg_server \
  --source-root /path/to/src \
  --jar /path/to/app.jar \
  --call-graph /path/to/callgraph.json \
  --port 8080
```

Then open:

```
http://localhost:8080/cfg?class=com.example.Foo&method=bar
```

## Notes

- Uses [`java-src-cfg`](java-src-cfg.md) internally to build CFGs from source files
- Call graph is optional but required for interface dispatch link resolution
- `--call-graph` MUST be a whole-program graph (no `--from`/`seededFrom` — see
  [`buildcg`](buildcg.md#rooted-mode-root-seeded-cha)). cfg-ui is inherently a whole-program
  browser: any class, any method, any drilldown link. Handed a root-seeded graph, the server
  refuses to start rather than silently rendering every method outside the seed root's reach with
  zero call candidates and zero drilldown links.
- `--call-graph` also MUST NOT be a
  [`seededTo`](buildcg.md#seededto--backward-slices-and-the-three-graph-states) backward-sliced
  graph, for the same reason: it holds path edges to its targets only, not every method's full
  callee set, so the server refuses to start rather than rendering everything outside those paths
  with zero call candidates.
