# cfg-root — Statement-level CFG from one entry point

What does the control flow look like from this method down? `cfg-root` builds a full CFG for every
method reachable from one entry point and writes the `{trace, refIndex}` envelope that
[`xtrace-slice`](xtrace-slice.md) consumes.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
scripts/bytecode.sh --prefix com.example. test-fixtures/classes cfg-root \
  --call-graph callgraph.json --from com.example.app.OrderService#processOrder \
  --cfg-output forward.json --ir-output ir.json
jq '.trace | {class, method, lineStart, lineEnd}' forward.json
jq '.refIndex | keys' forward.json
```

## Options

| Option | Meaning |
|---|---|
| `--call-graph <file>` | Required. Call graph from [`buildcg`](buildcg.md); it resolves virtual calls to their implementations. |
| `--from <method>` | Required. The entry point: `<C: R m(A)>`, `C#method`, or `C:line`. `C#name` fails, listing candidates, when the name is overloaded — use `C:line`. |
| `--cfg-output <file>` | Required. Where to write the envelope. |
| `--ir-output <file>` | Also write the [`reaching-conditions`](reaching-conditions.md) IR sidecar. |
| `--class <FQCN>` | Accepted for symmetry with `buildcg`, but `cfg-root` needs exactly one root, so it fails with the count of methods the class names. |

There is no whole-program mode: only methods reachable from `--from` are built.

## Output

- `trace` — the entry method's CFG: `blocks` (statements with `stmtId`, `line`), `edges`
  (`label` `T`/`F` for branches, `kind: "drilldown"` into a call), `traps`, `sourceTrace`
  (per-line calls and branch conditions) and `children` (its call sites).
- `refIndex` — the CFG of every other reachable project method, keyed by signature.
- `children[]` — one entry per invoke statement: `ref: true` for project callees (body in
  `refIndex`), `filtered: true` for library callees. `callSiteLine` and `callSiteStmtId` are
  independent and either may be absent.

## Known limitations

- **`ref` leaves have no `lineStart`** (the key is omitted). Run `xtrace-slice --expand-refs`
  before slicing to a `C:line` inside a callee.
- **Calls in unreachable code get no drilldown edge** — their statement is in no block, so there is
  no `callSiteStmtId`. The run logs one summary line: `N call sites had no block (unreachable code)`.
- **A root-seeded call graph must be seeded from the same root**, verbatim; a different root is
  refused. A `seededTo` (backward-sliced) graph is refused outright — it lacks full callee sets.
  See [buildcg: what a rooted graph cannot do](buildcg.md#seededfrom--and-what-a-rooted-graph-cannot-do).
- **Rebuild after the call graph changes.**

## Related tools

- [`buildcg`](buildcg.md) — the call graph it needs.
- [`xtrace-slice`](xtrace-slice.md) — slice the envelope; [`xtrace-to-dot`](xtrace-to-dot.md) —
  render it raw; [`reaching-conditions`](reaching-conditions.md) — reads the IR sidecar.
- Recipes: [control flow](../recipes.md#show-me-the-control-flow-from-x-to-y),
  [reaching conditions](../recipes.md#under-what-conditions-is-line-n-reached).

## Details

### Output schema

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
      { "id": "<sig>#s0", "kind": "cfg_block", "stmts": [ { "stmtId": "<sig>#s0", "line": 17 } ] }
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

- `fromClass` is the class passed via `--from`; `fromLine` the first source line of the root's
  body. Only `trace` carries them; the root is not duplicated into `refIndex`.
- **One child per invoke statement**, not per callee or per `(callee, line)`: two calls to the
  same target on one line are two children sharing `callSiteLine`, told apart by
  `callSiteStmtId` — the same `<signature>#sN` id `buildcg` records in `callsites`.
- A call with no line info (synthetic or bridge code) still sits in a block, so it has a
  `callSiteStmtId` and a drilldown edge. A call in unreachable code has neither, though it may have
  a `callSiteLine`: SootUp's statement list (which `buildcg` walks) is a superset of its reachable
  block graph (which `cfg-root` builds from).
- Each drilldown edge hangs off the block that contains that exact statement id — never the first
  block with a matching line, which is wrong when several invokes share a line (a for-each header's
  `iterator()`, `hasNext()`, `next()`). So **drilldown edges = children with a `callSiteStmtId`**.

### The `--ir-output` sidecar

One Jimple/AST entry per statement, for every reachable method — the `--ir` input of
[`reaching-conditions`](reaching-conditions.md):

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

### Why the call graph is required

Bytecode records only a call's declared type. In `CovBaseDao dao = new CovConcreteDao();
dao.lookup(x);` the invoke names the abstract `CovBaseDao.lookup`, which has no body; read straight
off the bytecode, the walk would stop at the abstraction. The call graph resolves it to
`CovConcreteDao.lookup`.

### Why rooted-only

Whole-program indexing mostly builds bodies one root never reaches: on a 15,165-method corpus the
mean root reached 0.26% of the program, the worst 17.9%. Following only `ref` children from
`--from` keeps the build bounded by the reachable set. This `--from` is independent of
[`buildcg`'s](buildcg.md#rooted-mode-root-seeded-cha) — run whole-program `buildcg` and query any
root, or reuse a graph seeded from the same root.
