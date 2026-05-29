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

## Features

- Mouse-wheel zoom and drag-to-pan
- Call-site links resolved in priority order: call-graph concrete target → JavaParser declared type
- Interface/abstract method pages list all known concrete implementations from the call graph
- `GET /dot` debug endpoint returns the raw enriched DOT source

## Endpoints

| Endpoint | Description |
|----------|-------------|
| `GET /cfg?class=<fqcn>&method=<name>` | Render CFG for the named method as an HTML page with inline SVG |
| `GET /dot?class=<fqcn>&method=<name>` | Return the raw DOT source for debugging |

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
