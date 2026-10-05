# ddg-slice — Backward Interprocedural Data Dependency Slice

Performs an interprocedural backward slice from a seed variable in a given method. Walks DDG edges backward and crosses method boundaries via parameter identity statements and return values.

**Invocation:** `scripts/bytecode.sh [--prefix <pkg>]... <classpath> ddg-slice [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--method <sig>` | yes | Fully-qualified Jimple method signature of the seed method |
| `--local-var <name>` | yes | Variable name to slice from. Accepts bare Java names (`exportData`) or exact SSA-renamed Jimple names (`exportData#0`). Bare names match any SSA-renamed definition of that variable. Use `this` for the receiver, `$r0`-style for temporaries. |
| `--input <file>` | no | `ddg-inter-cfg` artifact JSON (reads stdin if omitted) |
| `--output <file>` | no | Write slice JSON to file (writes stdout if omitted) |

## Input

`ddg-inter-cfg` artifact JSON — produced by [`ddg-inter-cfg`](ddg-inter-cfg.md).

## Output Schema

Field names are snake_case (`stmt_id`, not `stmtId`) — same shared Jackson `ObjectMapper`
convention as [`ddg-inter-cfg`](ddg-inter-cfg.md). `kind` values are UPPERCASE.

```json
{
  "seed": {
    "method": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
    "local_var": "result"
  },
  "nodes": [
    {
      "method": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "stmt_id": "s6",
      "stmt": "result = virtualinvoke this.<com.example.app.OrderService: java.lang.String transform(java.lang.String)>(order)",
      "local_var": "result",
      "line": 21,
      "kind": "ASSIGN_INVOKE"
    },
    {
      "method": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "stmt_id": "s2",
      "stmt": "this := @this: com.example.app.OrderService",
      "local_var": "this",
      "line": 17,
      "kind": "IDENTITY"
    },
    {
      "method": "<com.example.app.OrderService: java.lang.String transform(java.lang.String)>",
      "stmt_id": "s3",
      "stmt": "return $stack2",
      "local_var": "$stack2",
      "line": 33,
      "kind": "RETURN"
    }
  ],
  "edges": [
    {
      "from": {
        "method": "<com.example.app.OrderService: java.lang.String transform(java.lang.String)>",
        "stmt_id": "s3"
      },
      "to": {
        "method": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
        "stmt_id": "s6"
      },
      "edge_info": { "kind": "RETURN" }
    },
    {
      "from": {
        "method": "<com.example.app.OrderController: java.lang.String handleGet(int)>",
        "stmt_id": "s0"
      },
      "to": {
        "method": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
        "stmt_id": "s3"
      },
      "edge_info": { "kind": "PARAM" }
    }
  ]
}
```

- `nodes[].local_var` — the local variable name the node contributes to the slice (may be a
  bare Java name, a `$stack`/SSA temp, `this`, or a parameter name)
- `nodes[].kind` — one of `ASSIGN`, `ASSIGN_INVOKE`, `IDENTITY`, `RETURN` (uppercase, same
  vocabulary as `ddg-inter-cfg` node kinds)
- `nodes[].constant` — present only when the statement's value operand (the returned operand
  for a `RETURN`, otherwise the right-hand side) is a literal, copied verbatim from the
  `ddg-inter-cfg` node's `return_op`/`right_op`: `{"kind": "string_constant", "value": "PGM0042"}`.
  See [Where literals are reported](#where-literals-are-reported)

### Edge kinds in output

Same vocabulary as [`ddg-inter-cfg`](ddg-inter-cfg.md#edge-kinds) — reused verbatim, all
UPPERCASE. There is no separate `"ddg"` kind.

| Kind | Description |
|------|-------------|
| `LOCAL` | Def-use on a Jimple local variable, intra-method |
| `PARAM` | Cross-method argument → parameter |
| `CONST_PARAM` | Cross-method constant argument → parameter; `edge_info.value` holds the literal |
| `RETURN` | Cross-method callee return value → caller use site |
| `HEAP` | Field read/write via conservative may-alias (present only when the upstream `ddg-inter-cfg` artifact was built with `--unbounded`) |

`CONST_PARAM` is how a slice answers "what value reached this argument" when the value was never
in a variable. The backward walk crosses `PARAM` edges up the call chain and terminates on the
literal:

```json
{
  "from": { "method": "<com.example.app.Caller: java.lang.String entry()>", "stmt_id": "s2" },
  "to":   { "method": "<com.example.app.Service: java.lang.String link(java.lang.String,int)>", "stmt_id": "s2" },
  "edge_info": { "kind": "CONST_PARAM", "value": "\"PGM0001\"" }
}
```

The corresponding `nodes[]` entry is the call-site statement, with `local_var` set to the literal
rather than to a variable name, since a constant defines nothing.

Read the value off the edge and pick your parameter by the edge's `to`: a slice may contain
`CONST_PARAM` edges for arguments other than the seeded one. The walk follows every incoming edge
of each node it visits, whatever local that edge carries, so arriving at a call site brings the
other arguments' constants with it — over-approximate in the same way `PARAM` and `HEAP` already
are.

### Where literals are reported

A literal that reaches the seed is reported in exactly one of two places, both as data:

| How the literal was written | Reported as |
|---|---|
| Handed straight to a call: `link("PGM0001")` | `CONST_PARAM` edge, `edge_info.value` (`"\"PGM0001\""`, quoted as written) |
| Returned: `return "PGM_A"` | that node's `constant` |
| Stored in a field: `this.code = "PGM0042"`, `<clinit>`'s `CODE = "PGM_C"` (needs `--unbounded`) | that node's `constant` |
| Assigned to a local: `code = "PGM_X"` | that node's `constant` |

`constant` carries the operand's own kind and unquoted value, so a consumer never parses `stmt`.

Read the full set, not the first hit. A slice reports every literal that **may** reach the seed:
each arm of a branch contributes its own, and `HEAP` edges are unordered, so a field initializer is
still reported after a setter has overwritten it. A value the slice cannot see, such as a JDK
call's result or a field's implicit default, is reported as nothing at all; see
[Known limitations](#known-limitations).

## Examples

```bash
# Piped (artifact from stdin)
scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-slice \
  --method "<com.example.app.OrderController: java.lang.String handleGet(int)>" \
  --local-var '$stack3' \
  < ddg-artifact.json

# File-based
scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-slice \
  --input ddg-artifact.json \
  --method "<com.example.app.OrderService: java.lang.String processOrder(int)>" \
  --local-var 'result' \
  --output slice.json

# Full piped pipeline
uv run --project python calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderController#handleGet \
  --pattern 'com\.example' \
  | scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-inter-cfg \
  | scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-slice \
      --method '<com.example.app.OrderController: java.lang.String handleGet(int)>' \
      --local-var '$stack3'

# Inspect
jq '.seed' slice.json
jq '.nodes | length' slice.json
jq '[.edges[].edge_info.kind] | unique' slice.json
jq '.nodes[].stmt' slice.json
```

## Known limitations

- **A field's implicit default value is never surfaced.** A field with no initializer holds
  `null`, `0` or `false` until something writes it, but no statement carries that value, so the
  slice has no node for it. If nothing in scope writes the field, the slice simply ends at the
  field read (`$v = this.<C: T f>`) and exits 0. That dead end looks identical to one from an
  artifact built without `--unbounded`, and the artifact's `metadata` does not record which mode
  built it. Even when writes exist, the read may still see the default if it runs before them;
  `HEAP` edges are unordered, so that case is not detectable either.

  *Possible follow-up:* have `ddg-inter-cfg` record `--unbounded` in `metadata`, and have
  `ddg-slice` mark a reached field read with no incoming `HEAP` edge (unbounded artifacts only) as
  an implicit-default terminal, with a stderr warning. This would cover only the no-write case.

## Notes

- Required by: [`ddg-format`](ddg-format.md)
- Render the result with `ddg-format --ascii`, `--svg`, or `--dot`
