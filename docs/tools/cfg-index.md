# cfg-index — Whole-Program CFG Dump

Extracts a `MethodCFG` for every project method without requiring an entry point. All methods are included; callees within the project are marked as `ref` leaves, callees outside (library calls, filtered-out classes) as `filtered` leaves. The output feeds [`cfg-root`](cfg-root.md).

**Invocation:** `scripts/bytecode.sh [--prefix <pkg>]... <classpath> cfg-index [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--call-graph <file>` | **yes** | Call graph JSON from [`buildcg`](buildcg.md). See below — this is not optional |
| `--cfg-output <file>` | yes | Write the cfg-index JSON to this file |
| `--from <fqcn>` | no | Entry-point class. When omitted, the whole program is indexed. Requires exactly one of `--from-method` / `--from-line`. |
| `--from-method <name>` | no | Entry-point method name. Requires `--from`. Exclusive with `--from-line`. Fails, listing candidates, if the name is overloaded. |
| `--from-line <n>` | no | Any source line **within** the entry-point method. Requires `--from`. Exclusive with `--from-method`. |

## Input

- Compiled `.class` files on the classpath
- `buildcg` output (call graph JSON)

## Output Schema

```json
{
  "refIndex": {
    "<com.example.app.OrderService: java.lang.String processOrder(int)>": {
      "class": "com.example.app.OrderService",
      "method": "processOrder",
      "methodSignature": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "lineStart": 17,
      "lineEnd": 23,
      "sourceLineCount": 7,
      "sourceTrace": [
        { "line": 21, "calls": ["com.example.app.OrderService.transform"] },
        { "line": 18, "branch": "order != null" },
        { "line": 17 }
      ],
      "blocks": [
        {
          "id": "<sig>#s0",
          "kind": "cfg_block",
          "stmts": [
            { "stmtId": "<sig>#s0", "line": 17 }
          ]
        }
      ],
      "edges": [
        { "fromBlock": "<sig>#s0", "toBlock": "<sig>#s9", "label": "T" },
        { "fromBlock": "<sig>#s0", "toBlock": "R0", "kind": "drilldown" }
      ],
      "traps": [
        {
          "handler": "<sig>#s20",
          "type": "java.lang.RuntimeException",
          "coveredBlocks": ["<sig>#s2", "<sig>#s3"],
          "handlerBlocks": ["<sig>#s20"]
        }
      ],
      "children": [
        {
          "class": "com.example.app.JdbcOrderRepository",
          "method": "findById",
          "methodSignature": "<com.example.app.JdbcOrderRepository: java.lang.String findById(int)>",
          "callSiteLine": 17,
          "callSiteStmtId": "<sig>#s0",
          "ref": true
        },
        { "class": "java.util.List", "method": "add", "filtered": true }
      ]
    }
  }
}
```

- `refIndex` — map from method signature to full `MethodCFG`. No `trace` key.
- Each `MethodCFG` has `class`, `method`, `methodSignature`, `lineStart`, `lineEnd`, `sourceLineCount`, `sourceTrace`, `blocks`, `edges`, `traps`, and `children`
- `sourceLineCount` — number of distinct source lines covered by the method
- `sourceTrace` — per-source-line summary; each entry has `line` and, when applicable, `calls` (callee names on that line) or `branch` (condition text)
- `blocks[].stmts[]` — each stmt has `stmtId` and `line`
- `edges[]` — `fromBlock`/`toBlock`, plus either `label` (branch edge, e.g. `T`/`F`) or `kind: "drilldown"` (edge into a call's own CFG)
- `traps[]` — `handler` (handler block id), `type` (exception type), `coveredBlocks`, `handlerBlocks`
- `children` with `ref: true` — project methods; their bodies are in `refIndex`. Include
  `methodSignature`, `callSiteLine` (the source line of the call, omitted when unknown), and
  `callSiteStmtId` (the id of the invoke statement, omitted when the statement is in unreachable
  code)
- `children` with `filtered: true` — out-of-scope callees (library methods, outside prefix)
- `children[]` has **one entry per invoke STATEMENT**, not one per `(callee, line)` pair and not
  one per distinct callee: if a method calls the same target from two different lines, the same
  `methodSignature` appears twice in `children`, each with its own `callSiteLine` and
  `callSiteStmtId`. Two invokes of the same callee on the *same* source line (e.g. `foo(a);
  foo(b);` written on one line) **also** yield two children — they share `callSiteLine` but are
  distinguishable by `callSiteStmtId`, which is the `<method-signature>#sN` id `buildcg` records
  for that same invoke statement in its `callsites` map (see buildcg.md).
- `callSiteLine` and `callSiteStmtId` are **independent facts** about a call site — neither implies
  the other:
  - A call site with no line info (synthetic, bridge, or compiler-generated code) is still a
    statement that lives in a real block, so it still gets a `callSiteStmtId` and a `drilldown`
    edge; it simply has no `callSiteLine`.
  - A call site whose statement is in NO block (unreachable code, e.g. a catch handler the block
    graph never reaches) has no `callSiteStmtId` and no `drilldown` edge — there is nowhere honest
    to hang one — but it may still carry a real `callSiteLine`. SootUp's linearised statement list
    (what `buildcg` walks to find call sites) is a superset of its reachable block graph (what
    `cfg-index` builds blocks from), so a call site can have a genuine line whose statement lands
    in no block. "Has no `callSiteStmtId`" and "is unreachable" are the same fact: `StatementIdIndex`
    only assigns ids while walking the reachable block graph.

  `cfg-index` counts the unreachable case and logs a single summary line at the end of the run (`N
  call sites had no block (unreachable code)`) rather than emitting one log line per occurrence.
  The `drilldown` edge for a child that DOES have a `callSiteStmtId` is always anchored on the
  block that literally CONTAINS that statement id — found by an exact statement-id lookup, never
  by searching for the first block containing a matching line (which is unsound whenever several
  invokes share a line across different blocks, e.g. a for-each loop header's `iterator()`,
  `hasNext()`, and `next()` calls). In short: **the number of `drilldown` edges is exactly equal to
  the number of children with a `callSiteStmtId`** — not to the number with a `callSiteLine`, which
  is a different, independent count.

## Examples

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes \
  cfg-index --call-graph callgraph.json --cfg-output cfg-index.json

# Inspect keys
jq '.refIndex | keys[:5]' cfg-index.json

# Count methods indexed
jq '.refIndex | length' cfg-index.json
```

## Why `--call-graph` is required

`cfg-index` is layered on [`buildcg`](buildcg.md). It reads the blocks and branches of each method
out of the bytecode itself, but to say *which* method a call actually reaches it needs the call
graph.

The reason is virtual dispatch. Bytecode records only the **declared** type at a call site — the
static type of the variable, not the object that will actually be there at runtime:

```java
CovBaseDao dao = new CovConcreteDao();
dao.lookup(x);            // bytecode says: invokevirtual CovBaseDao.lookup
```

`CovBaseDao` is abstract. It has no body. So a callee read straight off the bytecode is classified
`filtered`, becomes a leaf, and the walk **stops at the abstraction boundary and never enters the
implementation**. The call graph is what resolves `CovBaseDao.lookup` to `CovConcreteDao.lookup`.

`--call-graph` used to be optional, with an on-demand fallback that did exactly the above. It
produced well-formed output, raised no error, and silently under-approximated the program — every
interface and abstract call became a dead end indistinguishable from a library call. On a
DI-heavy codebase that means finding almost nothing. The fallback is gone; the flag is required.

## Rooted mode

With `--from`, `cfg-index` discovers only the methods reachable from an entry point and builds
CFGs only for those. The output schema is **identical** — `{"refIndex": {...}}`, no `trace` key —
so `cfg-root` consumes it unchanged.

```bash
bytecode --prefix com.example. build/classes cfg-index \
    --call-graph callgraph.json \
    --from com.example.OrderService --from-method processOrder \
    --cfg-output rooted.json

cfg-root --input rooted.json --from com.example.OrderService \
    --from-method processOrder --output envelope.json
```

Whole-program `cfg-index` spends most of its time building method bodies, and a single root
typically needs a tiny fraction of them: measured on a 15,165-method corpus, the mean root reached
0.26% of the program and the worst reached 17.9%. Rooted mode is the right tool for "one method out
of a large codebase"; whole-program mode is still right when you will query many roots, since its
cost is amortised across all of them.

`--from` here is independent of `--from` on [`buildcg`](buildcg.md#rooted-mode-root-seeded-cha):
you may run whole-program `buildcg` and then query it with a rooted `cfg-index`, or feed
`cfg-index` an already root-seeded `callgraph.json`. In the latter case, `--from` **must name the
same root buildcg was seeded from** (verbatim, per `seededFrom`) — a different root is refused
loudly rather than silently answered with a truncated index. See
[buildcg's `seededFrom` section](buildcg.md#seededfrom--and-what-a-rooted-graph-cannot-do) for why.

Whole-program `cfg-index` (no `--from`) is likewise refused against a root-seeded
`callgraph.json`, for the same reason: there is no single root whose membership in `seededFrom`
would make "every method" a sound question. Before this guard, whole-program `cfg-index` indexed
every method from bytecode but took call edges from the rooted graph — a full-size,
whole-program-shaped index with the call edges for everything outside the seed root's reach
silently deleted.

## Notes

- Required by: [`cfg-root`](cfg-root.md)
- Takes `buildcg` output — rebuild whenever the call graph changes
