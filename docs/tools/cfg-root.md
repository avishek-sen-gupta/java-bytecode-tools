# cfg-root — Rooted CFG Dump

Discovers every method reachable from a single entry point (`--from`), builds a full
`MethodCFG` for each, and emits the `{trace, refIndex}` envelope consumed directly by
[`xtrace-slice`](xtrace-slice.md). `--from` is **mandatory** — there is no whole-program
mode. Only methods reachable from the entry point are discovered and built, which keeps
the build bounded on a large codebase (whole-program `cfg-index` and the separate Python
`cfg-root` step it fed have both been folded into this one Java command).

Callees in the project are marked as `ref` leaves; callees outside the project are marked
as `filtered` leaves.

**Invocation:** `scripts/bytecode.sh [--prefix <pkg>]... <classpath> cfg-root [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--call-graph <file>` | **yes** | Call graph JSON from [`buildcg`](buildcg.md). See below — this is not optional |
| `--cfg-output <file>` | yes | Write the `{trace, refIndex}` envelope JSON to this file |
| `--from <fqcn>` | **yes** | Entry-point class. Requires exactly one of `--from-method` / `--from-line`. |
| `--from-method <name>` | no* | Entry-point method name. Requires `--from`. Exclusive with `--from-line`. Fails, listing candidates, if the name is overloaded. |
| `--from-line <n>` | no* | Any source line **within** the entry-point method. Requires `--from`. Exclusive with `--from-method`. |
| `--ir-output <file>` | no | Also write the [`reaching-conditions`](reaching-conditions.md) IR sidecar (every reachable statement's Jimple/AST) to this file |

\* Exactly one of `--from-method` or `--from-line` is required.

## Input

- Compiled `.class` files on the classpath
- `buildcg` output (call graph JSON) — required, see below

## Output Schema

```json
{
  "trace": {
    "class": "com.example.app.OrderService",
    "method": "processOrder",
    "methodSignature": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
    "lineStart": 17,
    "lineEnd": 23,
    "sourceLineCount": 7,
    "fromClass": "com.example.app.OrderService",
    "fromLine": 0,
    "sourceTrace": [
      { "line": 17, "calls": ["com.example.app.OrderRepository.findById"] },
      { "line": 19 }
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
        "class": "com.example.app.OrderService",
        "method": "transform",
        "methodSignature": "<com.example.app.OrderService: java.lang.String transform(java.lang.String)>",
        "callSiteLine": 21,
        "callSiteStmtId": "<sig>#s0",
        "ref": true
      },
      { "class": "java.util.List", "method": "add", "filtered": true }
    ]
  },
  "refIndex": {
    "<com.example.app.OrderService: java.lang.String transform(java.lang.String)>": { "...": "same MethodCFG shape as trace, minus fromClass/fromLine" }
  }
}
```

- `trace` — the root method's own `MethodCFG`, plus `fromClass` (the class passed via
  `--from`) and `fromLine` (the source line passed via `--from-line`, or `0` when
  `--from-method` was used instead)
- `refIndex` — every **other** transitively reachable project method (reached via `ref:
  true` DFS from root); the root itself is excluded from `refIndex` — it only appears
  under `trace`
- Each `MethodCFG` (both `trace` and every `refIndex` entry) has `class`, `method`,
  `methodSignature`, `lineStart`, `lineEnd`, `sourceLineCount`, `sourceTrace`, `blocks`,
  `edges`, `traps`, and `children`
- `sourceLineCount` — number of distinct source lines covered by the method
- `sourceTrace` — per-source-line summary; each entry has `line` and, when applicable,
  `calls` (callee names on that line) or `branch` (condition text)
- `blocks[].stmts[]` — each stmt has `stmtId` and `line`
- `edges[]` — `fromBlock`/`toBlock`, plus either `label` (branch edge, e.g. `T`/`F`) or
  `kind: "drilldown"` (edge into a call's own CFG)
- `traps[]` — `handler` (handler block id), `type` (exception type), `coveredBlocks`,
  `handlerBlocks`
- `children` with `ref: true` — project methods; their bodies live in `refIndex` (the
  root's own callees included — the root itself is the only method whose body is not
  duplicated into `refIndex`, since it already lives under `trace`). Include
  `methodSignature`, `callSiteLine` (the source line of the call, omitted when unknown),
  and `callSiteStmtId` (the id of the invoke statement, omitted when the statement is in
  unreachable code)
- `children` with `filtered: true` — out-of-scope callees (library methods, outside
  `--prefix`)
- `children[]` has **one entry per invoke STATEMENT**, not one per `(callee, line)` pair
  and not one per distinct callee: if a method calls the same target from two different
  lines, the same `methodSignature` appears twice in `children`, each with its own
  `callSiteLine` and `callSiteStmtId`. Two invokes of the same callee on the *same* source
  line (e.g. `foo(a); foo(b);` written on one line) **also** yield two children — they
  share `callSiteLine` but are distinguishable by `callSiteStmtId`, which is the
  `<method-signature>#sN` id `buildcg` records in its `callsites` map for that same invoke
  statement (see [buildcg.md](buildcg.md)).
- `callSiteLine` and `callSiteStmtId` are **independent facts** about a call site — neither
  implies the other:
  - A call site with no line info (synthetic, bridge, or compiler-generated code) is still
    a statement that lives in a real block, so it still gets a `callSiteStmtId` and a
    `drilldown` edge; it simply has no `callSiteLine`.
  - A call site whose statement is in NO block (unreachable code, e.g. a catch handler the
    block graph never reaches) has no `callSiteStmtId` and no `drilldown` edge — there is
    nowhere honest to hang one — but it may still carry a real `callSiteLine`. SootUp's
    linearised statement list (what `buildcg` walks to find call sites) is a superset of
    its reachable block graph (what `cfg-root` builds blocks from), so a call site can have
    a genuine line whose statement lands in no block. "Has no `callSiteStmtId`" and "is
    unreachable" are the same fact: `StatementIdIndex` only assigns ids while walking the
    reachable block graph.

  `cfg-root` counts the unreachable case and logs a single summary line at the end of the
  run (`N call sites had no block (unreachable code)`) rather than emitting one log line
  per occurrence. The `drilldown` edge for a child that DOES have a `callSiteStmtId` is
  always anchored on the block that literally CONTAINS that statement id — found by an
  exact statement-id lookup, never by searching for the first block containing a matching
  line (which is unsound whenever several invokes share a line across different blocks,
  e.g. a for-each loop header's `iterator()`, `hasNext()`, and `next()` calls). In short:
  **the number of `drilldown` edges is exactly equal to the number of children with a
  `callSiteStmtId`** — not to the number with a `callSiteLine`, which is a different,
  independent count.

## The `--ir-output` sidecar

Pass `--ir-output <file>` to additionally write the reaching-conditions IR sidecar
alongside the envelope — one Jimple/AST entry per statement, for every method reachable
from the root:

```json
{
  "<sig>#s0": {
    "stmtKind": "JAssignStmt",
    "jimple": "$stack1 = this.<com.example.app.OrderService: ...>",
    "ast": { "...": "parsed statement AST" },
    "sourceNames": {},
    "methodSignature": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
    "line": 17
  }
}
```

This sidecar is [`reaching-conditions`](reaching-conditions.md)'s `--ir` input — it
replaces the DuckDB program-model index that tool used to read IR from.

## Examples

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes \
  buildcg --output callgraph.json

# By method name
scripts/bytecode.sh --prefix com.example. test-fixtures/classes \
  cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService --from-method processOrder \
  --cfg-output forward.json

# By source line (use dump to find it; required when the name is overloaded)
scripts/bytecode.sh --prefix com.example. test-fixtures/classes \
  cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService --from-line 17 \
  --cfg-output forward.json

# Also emit the reaching-conditions IR sidecar
scripts/bytecode.sh --prefix com.example. test-fixtures/classes \
  cfg-root --call-graph callgraph.json \
  --from com.example.app.OrderService --from-method processOrder \
  --cfg-output forward.json --ir-output ir.json

# Inspect
jq '.trace | {class, method, lineStart, lineEnd}' forward.json
jq '.refIndex | keys | length' forward.json
```

## Why `--call-graph` is required

`cfg-root` is layered on [`buildcg`](buildcg.md). It reads the blocks and branches of each
method out of the bytecode itself, but to say *which* method a call actually reaches it
needs the call graph.

The reason is virtual dispatch. Bytecode records only the **declared** type at a call
site — the static type of the variable, not the object that will actually be there at
runtime:

```java
CovBaseDao dao = new CovConcreteDao();
dao.lookup(x);            // bytecode says: invokevirtual CovBaseDao.lookup
```

`CovBaseDao` is abstract. It has no body. So a callee read straight off the bytecode is
classified `filtered`, becomes a leaf, and the walk **stops at the abstraction boundary
and never enters the implementation**. The call graph is what resolves
`CovBaseDao.lookup` to `CovConcreteDao.lookup`.

## Why rooted-only

Whole-program indexing spends most of its time building method bodies that a single root
will never reach: measured on a 15,165-method corpus, the mean root reached 0.26% of the
program and the worst reached 17.9%. Discovery follows only `ref: true` children from
`--from`, so the build is bounded by the reachable set, not the size of the codebase.

`--from` here is independent of `--from` on
[`buildcg`](buildcg.md#rooted-mode-root-seeded-cha): you may run whole-program `buildcg`
and then query it with `cfg-root`, or feed `cfg-root` an already root-seeded
`callgraph.json`. In the latter case, `--from` **must name the same root buildcg was
seeded from** (verbatim, per `seededFrom`) — a different root is refused loudly rather than
silently answered with a truncated index. See
[buildcg's `seededFrom` section](buildcg.md#seededfrom--and-what-a-rooted-graph-cannot-do)
for why.

`--call-graph` must not be a
[`seededTo`](buildcg.md#seededto--backward-slices-and-the-three-graph-states) backward-sliced
graph, either: `cfg-root` walks forward, and a `seededTo` graph holds path edges to its targets
only, not a method's full callee set, so a forward walk over it would silently omit real callees.
This is refused outright.

## Notes

- Required by: [`xtrace-slice`](xtrace-slice.md), [`reaching-conditions`](reaching-conditions.md) (via `--ir-output`)
- Takes `buildcg` output — rebuild whenever the call graph changes
- `ref` leaves in the raw output have no `lineStart` key at all (it is omitted, not
  present with a `null` value) — pass `--expand-refs` to `xtrace-slice` before using
  `--to-line` matching
