# calltree — Forward and Backward Call Tree Traversal

Walks the call graph from a named entry point (forward) or toward a target method (backward) and emits a flat `{nodes, calls, metadata}` graph. Method nodes and caller→callee edges only — no CFG blocks.

**Invocation:** `uv run --project python calltree [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--callgraph <file>`, `-g <file>` | yes | Call graph JSON from [`buildcg`](buildcg.md) |
| `--from <spec>` | no* | Entry method for forward or bidirectional traversal |
| `--to <spec>` | no* | Target method for backward or bidirectional traversal |
| `--pattern <regex>` | no | Restrict traversal to methods matching this regex (repeatable; patterns are ORed) |
| `--max-depth <n>` | no | Cap backward BFS depth |
| `--max-chains <n>` | no | Cap number of returned chains (default: 50) |
| `--output <file>`, `-o <file>` | no | Write to file instead of stdout |

\* At least one of `--from` or `--to` is required.

### Method specs

`--from` and `--to` each take one self-contained string naming one method, in the same forms as
[`buildcg --from`](buildcg.md):

| Form | Example | Names |
|------|---------|-------|
| `<C: R m(A)>` | `'<com.example.Foo: void bar(int)>'` | exactly that signature |
| `C#m` | `com.example.Foo#bar` | the method `bar` declared in `Foo` |
| `C:line` | `com.example.Foo:42` | the method of `Foo` whose body spans line 42 |

- A leading `<` always means a signature, so its own colons are never read as a line number.
- `C#m` naming an overloaded method fails and lists every overload, rather than picking one.
  Pass the exact signature instead.
- `C:line` uses the `methodLines` ranges in the call graph. A lambda's body sits inside its
  enclosing method's range, so the narrowest range spanning the line wins: a line in the lambda
  names the lambda. Two methods with identical ranges fail as ambiguous.
- A bare class name is not a spec.

## Traversal Modes

| Flags | Mode |
|-------|------|
| `--from` | **Forward** — all transitively reachable methods |
| `--to` | **Backward** — all call chains reaching the target |
| Both `--from` and `--to` | **Bidirectional** — chains from entry to target |

## Input

`buildcg` call graph JSON.

## Output Schema — flat `{nodes, calls, metadata}` graph

`nodes` is a DICT keyed by method signature, not an array. Each edge in `calls` carries
`edge_info` (always present, possibly empty) plus an optional `callSiteLine` and
`callSiteStmtId`.

**`calls` has one edge per invoke STATEMENT, not one per `(caller, callee)` pair.** A call site
is an invoke statement, identified by `callSiteStmtId` — the same `<method-signature>#sN` id
`buildcg` records in its `callsites` map and `cfg-root` puts on its children. If a method calls
the same target from four statements, the same `from`/`to` pair appears **four times** in `calls`,
each edge carrying its own `callSiteLine` and `callSiteStmtId`. Two invokes of one callee on the
*same* source line are still two edges: they share a `callSiteLine` and differ in `callSiteStmtId`.

`callSiteLine` and `callSiteStmtId` are **independent** — either may be absent. An unreachable
statement has no id; a synthetic or bridge statement has no line.

Consumers that need one row per `(caller, callee)` must group the edges themselves.
`calltree-print` does this: it draws a repeated callee's subtree **once**, labelled with all of its
call-site lines (`B.bar:1639,1808,1849,1881`), eliding long runs as `(+N more)`. Rendering one
subtree per edge would redraw the whole subtree once per call site, compounding with depth.

```json
{
  "nodes": {
    "<com.example.app.OrderService: java.lang.String processOrder(int)>": {
      "node_type": "java_method",
      "class": "com.example.app.OrderService",
      "method": "processOrder",
      "methodSignature": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "lineStart": 17,
      "lineEnd": 23
    }
  },
  "calls": [
    {
      "from": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "to": "<com.example.app.JdbcOrderRepository: java.lang.String findById(int)>",
      "edge_info": {}
    },
    {
      "from": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "to": "<com.example.app.OrderService: java.lang.String transform(java.lang.String)>",
      "edge_info": {},
      "callSiteLine": 21
    },
    {
      "from": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "to": "<com.example.app.JdbcOrderRepository: java.lang.String findById(int)>",
      "filtered": true,
      "edge_info": {}
    }
  ],
  "metadata": {
    "tool": "calltree",
    "entryClass": "com.example.app.OrderService",
    "entryMethod": "processOrder",
    "root": "<com.example.app.OrderService: java.lang.String processOrder(int)>"
  }
}
```

- `nodes[sig]` — one entry per method reached, keyed by its method signature; `node_type` is
  always `"java_method"`
- `calls[].edge_info` — edge-level metadata object, always present (empty `{}` unless populated
  by a later pass such as `ddg-inter-cfg`)
- `calls[].filtered: true` — top-level flag on the edge; callee was out of scope (not matching
  `--pattern`) and was not expanded further
- `calls[].cycle: true` — top-level flag on the edge; recursive call, not expanded further
- `calls[].callSiteLine` — source line of this call site, when known
- `calls[].callSiteStmtId` — id of the invoke statement, when the statement is reachable. This is
  the call site's identity: it is what distinguishes two invokes of the same callee

## Examples

```bash
# Forward call tree
uv run --project python calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  > calltree.json

# Backward trace (all callers reaching a target)
uv run --project python calltree \
  --callgraph callgraph.json \
  --to com.example.app.JdbcOrderRepository#findById \
  > backward.json

# Bidirectional (from entry to target)
uv run --project python calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderController#handleGet \
  --to com.example.app.JdbcOrderRepository#findById

# Pipe to ASCII print
uv run --project python calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  | uv run --project python calltree-print

# Pipe to SVG
uv run --project python calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  | uv run --project python calltree-to-dot --svg -o calltree.svg
```

## Notes

- Output feeds: [`calltree-print`](calltree-print.md), [`calltree-to-dot`](calltree-to-dot.md), [`frames-print`](frames-print.md), [`ddg-inter-cfg`](ddg-inter-cfg.md), [`ast-emit`](ast-emit.md)
- Do not pipe `calltree` output through `xtrace-semantic` — that pipeline is for CFG-level (`cfg-root`) output
- The module also exposes `method_universe(cg_data)`, the shared helper for "every method this
  graph knows about". `callees` is keyed by caller, so scanning its keys misses every leaf method —
  and getters are overwhelmingly leaves. `method_universe` unions `callees` keys, the callee lists,
  `methodLines` and `seededFrom`. [`jspmap`](jspmap.md) resolves EL bindings through it.

## Root-seeded call graphs

See [`buildcg`](buildcg.md#rooted-mode-root-seeded-cha) for what `--from`/`seededFrom` mean. A
root-seeded `callgraph.json` holds only what its seed root reached, so `calltree` refuses forward
queries it cannot answer, and labels backward answers with their scope, rather than silently
returning a truncated result:

- **`--from`** naming a root not in `seededFrom` → refused, naming both the
  graph's seed root(s) and the requested root.
- **`--to`** alone (backward queries) → answered, **within the graph's scope**: the callers of
  the target among the methods the seed roots reach. A caller the seeds never reach is absent, so
  the output's `metadata` gains `"seededFrom": [...]` and stderr prints a note naming the roots.
  The backward graph itself (`nodes`, `calls`) has the same shape as a whole-program answer.
- **`--from R --to X`** (bidirectional) with `R` in `seededFrom` → answered in full, with no
  note: every path from a seed root lies inside the seeded graph. `R` not in `seededFrom` is
  refused, as for `--from` alone.
- Querying a method that is not in the graph at all — the common case when the graph is
  root-seeded and the method simply wasn't reached — is diagnosed as such (naming the seed
  root(s)), not reported as a plain "not found" that sends you hunting for a typo.

A whole-program graph (no `seededFrom` key) answers any query, exactly as before this guard
existed.

## Backward-sliced call graphs

See [`buildcg`](buildcg.md#seededto--backward-slices-and-the-three-graph-states) for what
`seededTo` means. A `seededTo` graph is the mirror image of a `seededFrom` one:

- **`--to`** (backward queries) → **allowed**. The guard is presence in
  `callees`, not presence in `seededTo` itself: a `seededTo` graph is complete for any backward
  query rooted at a method it knows about, because every caller of a method already in the slice
  also reaches the same target. A rendering of the result always announces itself, since
  `seededTo`'s callees are path edges only, not any method's full callee set:
  [`frames-print`](frames-print.md) prints `backward slice — non-path calls omitted` once in the
  header of its output whenever any node in the graph carries the annotation.
- **`--from`** (forward queries, including bidirectional) → refused. A
  `seededTo` graph has no full callee sets to walk forward over.
