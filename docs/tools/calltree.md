# calltree — Forward and backward call trees

What does this method reach, and who reaches that one? `calltree` walks a call graph forward from an
entry point, backward to a target, or both, and emits a flat `{nodes, calls, metadata}` graph of
methods and call edges.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json

# Forward: everything processOrder reaches
uv run --project python calltree --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder --pattern 'com\.example' \
  | uv run --project python calltree-print

# Backward: every chain reaching findById
uv run --project python calltree --callgraph callgraph.json \
  --to com.example.app.JdbcOrderRepository#findById | uv run --project python frames-print

# Bidirectional: chains from one entry point to one target
uv run --project python calltree --callgraph callgraph.json \
  --from com.example.app.OrderController#handleGet \
  --to com.example.app.JdbcOrderRepository#findById --output chains.json
```

## Options

| Option | Meaning |
|---|---|
| `-g`, `--callgraph <file>` | Required. Call graph from [`buildcg`](buildcg.md) or [`buildcg-to`](buildcg-to.md). |
| `--from <method>` | Entry method: forward traversal, or bidirectional with `--to`. |
| `--to <method>` | Target method: backward traversal, or bidirectional with `--from`. |
| `--pattern <regex>` | Expand only methods matching this regex. Repeatable (ORed). Others become `filtered` leaves. |
| `--max-depth <n>` | Cap backward search depth. |
| `--max-chains <n>` | Cap the number of returned chains. Default 50. |
| `-o`, `--output <file>` | Write here instead of stdout. |

At least one of `--from` and `--to` is required. Method forms are under
[Method specs](#method-specs).

## Output

- `nodes` — a dict keyed by method signature: `class`, `method`, `lineStart`, `lineEnd`.
- `calls` — one edge per invoke statement (not per caller/callee pair), with `from`, `to`,
  `callSiteLine` and `callSiteStmtId` when known. `filtered: true` marks a callee outside
  `--pattern`; `cycle: true` a recursive call; neither is expanded.
- `metadata` — `tool`, `entryClass`, `entryMethod`, `root`; plus `seededFrom` when the answer is
  scoped by a root-seeded graph.

## Known limitations

- **Repeated call sites repeat edges.** A method calling the same target from four statements has
  four edges; group by `(from, to)` yourself if you need one row per pair. `calltree-print` does.
- **Root-seeded and backward-sliced graphs refuse some queries** rather than return a truncated
  answer — see [Root-seeded call graphs](#root-seeded-call-graphs) and
  [Backward-sliced call graphs](#backward-sliced-call-graphs).
- **Not CFG-level.** Don't pipe it through `xtrace-semantic`; that pipeline is for `cfg-root`
  output.

## Related tools

- [`calltree-print`](calltree-print.md), [`frames-print`](frames-print.md),
  [`calltree-to-dot`](calltree-to-dot.md) — render the result.
- [`ddg-inter-cfg`](ddg-inter-cfg.md), [`ast-emit`](ast-emit.md) — consume it.
- Recipe: [who calls X](../recipes.md#who-calls-x--what-does-x-reach).

## Details

### Method specs

`--from` and `--to` each name one method, in the same forms as [`buildcg --from`](buildcg.md):

| Form | Example | Names |
|---|---|---|
| `<C: R m(A)>` | `'<com.example.Foo: void bar(int)>'` | exactly that signature |
| `C#m` | `com.example.Foo#bar` | the method `bar` declared in `Foo` |
| `C:line` | `com.example.Foo:42` | the method of `Foo` whose body spans line 42 |

- A leading `<` always means a signature, so its colons are never read as a line number.
- `C#m` on an overloaded name fails and lists every overload; pass the signature.
- `C:line` uses the graph's `methodLines`. The narrowest range spanning the line wins, so a line in
  a lambda names the lambda. Two methods with identical ranges fail as ambiguous.
- A bare class name is not a spec.

### Output schema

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

- `edge_info` is always present; it stays `{}` unless a later pass such as `ddg-inter-cfg`
  fills it.
- `callSiteStmtId` is the call site's identity — the same `<signature>#sN` id `buildcg` and
  `cfg-root` use. Two calls to one callee on one line share `callSiteLine` and differ in
  `callSiteStmtId`. Either field may be absent: unreachable statements have no id, synthetic
  ones no line.
- `calltree-print` draws a repeated callee's subtree once, labelled with all its call-site lines
  (`B.bar:1639,1808,1849,1881`, long runs elided as `(+N more)`).
- The module exposes `method_universe(cg_data)` — every method a graph knows about (`callees`
  keys and values, `methodLines`, `seededFrom`). Scanning `callees` keys alone misses every leaf
  method, getters included. [`jspmap`](jspmap.md) resolves EL bindings through it.

### Root-seeded call graphs

A graph built with `buildcg --from`/`--class` holds only what its seeds reach
([details](buildcg.md#rooted-mode-root-seeded-cha)):

- `--from` with a root not in `seededFrom` → refused, naming the seeds and the requested root.
- `--to` alone → answered within the graph's scope: callers among what the seeds reach.
  `metadata.seededFrom` is added and stderr names the roots.
- `--from R --to X` with `R` in `seededFrom` → answered in full.
- A method absent from the graph is reported as outside the seeds' reach, not as a typo.

### Backward-sliced call graphs

A graph built with [`buildcg-to`](buildcg-to.md) (`seededTo`) is the mirror image:

- `--to` → allowed for any method present in `callees`, not only the slice's targets: every caller
  of a method in the slice reaches the same target. [`frames-print`](frames-print.md) prints
  `backward slice — non-path calls omitted` in its header.
- `--from`, including bidirectional → refused; there are no full callee sets to walk forward.
