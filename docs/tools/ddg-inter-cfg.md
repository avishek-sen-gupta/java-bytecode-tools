# ddg-inter-cfg — Build the interprocedural data dependency graph

Which statements feed which, across methods? `ddg-inter-cfg` builds a data dependency graph over
the methods of a `calltree` and links them through parameters, return values and (with
`--unbounded`) fields. Its output is what [`ddg-slice`](ddg-slice.md) slices.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
uv run --project python calltree --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder --pattern 'com\.example' \
  | scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-inter-cfg --unbounded \
  > ddg-artifact.json
jq '.ddg.edges | map(.edge_info.kind) | unique' ddg-artifact.json
```

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | `calltree` JSON. Reads stdin if omitted. |
| `--output <file>` | Write the artifact here instead of stdout. |
| `--unbounded` | Also link field writes to field reads (`HEAP` edges, conservative may-alias), instance and static fields alike. |

## Output

- `ddg.nodes[]` — one per statement: `id` (`<signature>#sN`, unique across methods), `stmt`
  (Jimple), `line`, `kind` (`ASSIGN`, `ASSIGN_INVOKE`, `IDENTITY`, `INVOKE`, `RETURN`).
- `ddg.edges[]` — `from`, `to`, and `edge_info.kind`, one of the [edge kinds](#edge-kinds).
- `calltree` — the input methods and call edges, re-serialised; `metadata.root` — the entry point.

## Known limitations

- **Without `--unbounded` there are no field edges**: a value that passes through a field looks
  like it comes from nowhere.
- **`HEAP` edges over-approximate.** Any write of a field links to any read of it, whatever the
  receiver object.
- **Call sites match by sub-signature** (name and parameter types, no declaring class), so two
  callees sharing one match each other's call sites. That looseness is what lets interface
  dispatch resolve.
- **Regenerate artifacts after upgrading** — the format carries no version marker, so an old
  artifact is not detected.

## Related tools

- [`calltree`](calltree.md) — produces the input.
- [`ddg-slice`](ddg-slice.md) — slice it; [`prolog-emit`](prolog-emit.md) — turn it into facts.
- Recipe: [where does this value come from](../recipes.md#where-does-this-value-come-from).

## Details

### Edge kinds

| Kind | Meaning |
|---|---|
| `LOCAL` | Def-use on a Jimple local variable. |
| `HEAP` | Field write → read (`--unbounded` only). A static field is one location, so its reads link to every in-scope write — usually the declaring class's `<clinit>`, which the call tree includes whenever a static field is touched. |
| `PARAM` | Argument → parameter across a call, from each definition of the argument that reaches the call (one per branch arm when assigned on several). |
| `CONST_PARAM` | A constant argument → parameter; carries `value`. |
| `RETURN` | Callee return value → the caller's use. |

A constant argument has no defining statement, so its `CONST_PARAM` edge starts at the call site
and carries the literal as Jimple writes it — quotes included for strings, bare for numbers,
booleans and `null`:

```json
{
  "from": "<com.example.app.Caller: java.lang.String entry()>#s2",
  "to":   "<com.example.app.Service: java.lang.String link(java.lang.String,int)>#s2",
  "edge_info": { "kind": "CONST_PARAM", "value": "\"PGM0001\"" }
}
```

### Edge identity

An interprocedural edge (`PARAM`, `CONST_PARAM`, `RETURN`) is a fact about a `(caller, callee)`
pair and appears once, even though `calltree` sends one call edge per invoke statement: three
calls to one callee give three call-site edges, not nine. The `callSiteStmtId` on `calltree`'s
edges is not used — `buildcg` and the DDG builder number statements independently, so the same
`#sN` names different statements. `callSiteLine` and `cycle` are not read either.

### Output schema

All `ddg` fields are snake_case (`stmt_id`), including `calltree.nodes[].class_name` /
`method_name` — unlike `calltree`'s own camelCase output — because the artifact re-serialises
through the project's snake_case `ObjectMapper`.

```json
{
  "metadata": {
    "root": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
    "tool": "ddg-inter-cfg",
    "inputTool": "calltree"
  },
  "calltree": {
    "nodes": [
      {
        "id": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
        "class_name": "com.example.app.OrderService",
        "method_name": "processOrder",
        "return_type": { "kind": "class", "fqcn": "java.lang.String" },
        "param_types": [ { "kind": "class", "fqcn": "int" } ]
      }
    ],
    "edges": [ { "from": "<caller-sig>", "to": "<callee-sig>" } ]
  },
  "ddg": {
    "nodes": [
      {
        "id": "<sig>#s5",
        "method": "<sig>",
        "stmt_id": "s5",
        "stmt": "result = virtualinvoke this.<com.example.app.OrderService: java.lang.String transform(java.lang.String)>(order)",
        "line": 21,
        "kind": "ASSIGN_INVOKE",
        "call": { "targetMethodSignature": "<com.example.app.OrderService: java.lang.String transform(java.lang.String)>" },
        "left_op": { "name": "result", "kind": "local", "type": "java.lang.String" },
        "right_op": {
          "kind": "virtual_invoke_expr",
          "method": "<com.example.app.OrderService: java.lang.String transform(java.lang.String)>",
          "base": { "name": "this", "kind": "local", "type": "com.example.app.OrderService" },
          "arg0": { "name": "order", "kind": "local", "type": "java.lang.String" }
        },
        "invoke_expr": { "...": "same as right_op for an invoke" },
        "return_op": null
      }
    ],
    "edges": [
      { "from": "<sig>#s5", "to": "<sig>#s0", "edge_info": { "kind": "LOCAL" } },
      {
        "from": "<com.example.app.FieldProvenanceService: void update(int)>#s0",
        "to": "<com.example.app.FieldProvenanceService: int read()>#s1",
        "edge_info": { "kind": "HEAP", "field": "<com.example.app.FieldProvenanceService: int count>" }
      }
    ]
  },
  "field_types": {}
}
```

- `call` is on every node (`{}` unless it is an invoke, then `targetMethodSignature`).
- `left_op`/`right_op` are set on `ASSIGN`/`ASSIGN_INVOKE`, `invoke_expr` on invokes,
  `return_op` on `RETURN`; otherwise `null`.
- `field_types` maps field signatures to type trees as fields are resolved; `{}` when no
  field-typed data flows through.
