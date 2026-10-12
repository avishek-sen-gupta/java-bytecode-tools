# ddg-slice — Backward data dependency slice

Where does this variable's value come from? `ddg-slice` walks a
[`ddg-inter-cfg`](ddg-inter-cfg.md) artifact backward from one variable in one method, across
parameters, return values and (in an `--unbounded` artifact) fields, and reports every statement
and literal that may feed it.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
uv run --project python calltree --callgraph callgraph.json \
  --from com.example.app.OrderController#handleGet --pattern 'com\.example' \
  | scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-inter-cfg --unbounded \
  | scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-slice \
      --method '<com.example.app.OrderService: java.lang.String processOrder(int)>' \
      --local-var result --output slice.json
jq '.nodes[] | {line, stmt}' slice.json
```

## Options

| Option | Meaning |
|---|---|
| `--method <signature>` | Required. The seed method's full signature. |
| `--local-var <name>` | Required. The seed variable: a Java name (`result`) matches every SSA definition of it; an exact Jimple name (`result#0`) matches one. `this` for the receiver, `$r0`-style for temporaries. |
| `--input <file>` | The `ddg-inter-cfg` artifact. Reads stdin if omitted. |
| `--output <file>` | Write the slice here instead of stdout. |
| `--resolve-receiver-types` | Prune a virtual call's fanned-out targets to the implementor its receiver was actually allocated as, by tracing the receiver back to a `new`. Falls back to all targets whenever the trace cannot confirm one, so nothing reachable is dropped. Off by default. |

## Output

- `seed` — the method and variable you sliced from.
- `nodes[]` — every statement the seed depends on: `method`, `line`, `stmt` (Jimple), `kind`,
  `local_var`, and `constant` when the statement wrote a literal.
- `edges[]` — `from`/`to` (`method`, `stmt_id`) with `edge_info.kind`: `LOCAL`, `PARAM`,
  `CONST_PARAM` (literal in `edge_info.value`), `RETURN`, `HEAP`.

Render it with [`ddg-format`](ddg-format.md). Literals are under
[Where literals are reported](#where-literals-are-reported).

## Known limitations

- **A field's implicit default value is never surfaced.** A field with no initializer holds
  `null`, `0` or `false` until written, but no statement carries that value. If nothing in scope
  writes the field, the slice ends at the field read (`$v = this.<C: T f>`) and exits 0 — looking
  identical to an artifact built without `--unbounded`, which the artifact's `metadata` does not
  record. Even when writes exist, the read may run before them; `HEAP` edges are unordered, so
  that case is not detectable either.
- **A slice reports every literal that *may* reach the seed, not the one that does.** Each branch
  arm contributes its own, and a field initializer is still reported after a setter overwrites it.
  Read the full set, not the first hit.
- **Constants for other arguments come along.** Reaching a call site pulls in the `CONST_PARAM`
  edges of all its arguments, not only the seeded one. Pick yours by the edge's `to`
  ([background](../archive/ddg-slice-receiver-conflation-bug.md)).
- **Values the slice cannot see are reported as nothing** — e.g. a JDK call's result.

## Related tools

- [`ddg-inter-cfg`](ddg-inter-cfg.md) — builds the input; use `--unbounded` to follow fields.
- [`ddg-format`](ddg-format.md) — render the slice.
- Recipe: [where does this value come from](../recipes.md#where-does-this-value-come-from).

## Details

### Where literals are reported

A literal that reaches the seed is reported in exactly one of two places:

| How the literal was written | Reported as |
|---|---|
| Passed straight to a call: `link("PGM0001")` | `CONST_PARAM` edge, `edge_info.value` (`"\"PGM0001\""`, quoted as written) |
| Returned: `return "PGM_A"` | that node's `constant` |
| Stored in a field: `this.code = "PGM0042"`, or `CODE = "PGM_C"` in `<clinit>` (needs `--unbounded`) | that node's `constant` |
| Assigned to a local: `code = "PGM_X"` | that node's `constant` |

`constant` carries the operand's own kind and unquoted value —
`{"kind": "string_constant", "value": "PGM0042"}` — so you never parse `stmt`. For a
`CONST_PARAM` edge, the matching node is the call-site statement, with `local_var` set to the
literal (a constant defines no variable):

```json
{
  "from": { "method": "<com.example.app.Caller: java.lang.String entry()>", "stmt_id": "s2" },
  "to":   { "method": "<com.example.app.Service: java.lang.String link(java.lang.String,int)>", "stmt_id": "s2" },
  "edge_info": { "kind": "CONST_PARAM", "value": "\"PGM0001\"" }
}
```

### Edge kinds in output

The same vocabulary as [`ddg-inter-cfg`](ddg-inter-cfg.md#edge-kinds), uppercase:

| Kind | Meaning |
|---|---|
| `LOCAL` | Def-use on a local, within a method. |
| `PARAM` | Argument → parameter across a call. |
| `CONST_PARAM` | Constant argument → parameter; `edge_info.value` holds the literal. |
| `RETURN` | Callee return → the caller's use. |
| `HEAP` | Field write → read; only in an `--unbounded` artifact. |

### Output schema

Field names are snake_case, as in `ddg-inter-cfg`; `kind` values are uppercase.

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
      "from": { "method": "<com.example.app.OrderService: java.lang.String transform(java.lang.String)>", "stmt_id": "s3" },
      "to":   { "method": "<com.example.app.OrderService: java.lang.String processOrder(int)>", "stmt_id": "s6" },
      "edge_info": { "kind": "RETURN" }
    }
  ]
}
```

`local_var` is the variable a node contributes: a Java name, a `$stack`/SSA temporary, `this`, a
parameter name, or a literal for a `CONST_PARAM` call site. `kind` is one of `ASSIGN`,
`ASSIGN_INVOKE`, `IDENTITY`, `RETURN`.

### Possible follow-up for implicit defaults

Have `ddg-inter-cfg` record `--unbounded` in `metadata`, and have `ddg-slice` mark a reached field
read with no incoming `HEAP` edge (unbounded artifacts only) as an implicit-default terminal, with
a stderr warning. This would cover only the no-write case.
