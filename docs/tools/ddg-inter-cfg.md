# ddg-inter-cfg — Build Interprocedural Data Dependency Graph

Enriches a `calltree` flat graph with per-method data dependency graphs (DDGs) and CFG edges. Produces the artifact consumed by [`ddg-slice`](ddg-slice.md).

**Invocation:** `scripts/bytecode.sh [--prefix <pkg>]... <classpath> ddg-inter-cfg [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | `calltree` JSON (reads stdin if omitted) |
| `--output <file>` | no | Write artifact JSON to file (writes stdout if omitted) |
| `--unbounded` | no | Add HEAP edges for field read/write pairs (conservative may-alias), for instance and static fields alike. Without this flag, only LOCAL, PARAM, and RETURN edges are emitted |

## Input

`calltree` JSON — flat graph with `metadata.root` and `nodes`/`calls` fields. Produced by [`calltree`](calltree.md).

## Output Schema — ddg-inter-cfg artifact (v2)

The shared Jackson `ObjectMapper` used across this project is configured for SNAKE_CASE
property naming, so all `ddg` fields are snake_case (`stmt_id`, not `stmtId`). Note that
`calltree.nodes[].class_name`/`method_name` are also snake_case here — this differs from the
camelCase `class`/`method` fields `calltree` itself emits, because this artifact re-serializes
the calltree nodes through the same ObjectMapper.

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
    "edges": [
      { "from": "<caller-sig>", "to": "<callee-sig>" }
    ]
  },
  "ddg": {
    "nodes": [
      {
        "id": "<sig>#s0",
        "method": "<sig>",
        "stmt_id": "s0",
        "stmt": "if order != null",
        "line": 18,
        "kind": "ASSIGN",
        "call": {},
        "left_op": null,
        "right_op": null,
        "invoke_expr": null,
        "return_op": null
      },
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
        "invoke_expr": {
          "kind": "virtual_invoke_expr",
          "method": "<com.example.app.OrderService: java.lang.String transform(java.lang.String)>",
          "base": { "name": "this", "kind": "local", "type": "com.example.app.OrderService" },
          "arg0": { "name": "order", "kind": "local", "type": "java.lang.String" }
        },
        "return_op": null
      },
      {
        "id": "<sig>#s1",
        "method": "<sig>",
        "stmt_id": "s1",
        "stmt": "return result",
        "line": 23,
        "kind": "RETURN",
        "call": {},
        "left_op": null,
        "right_op": null,
        "invoke_expr": null,
        "return_op": { "name": "result", "kind": "local", "type": "java.lang.String" }
      }
    ],
    "edges": [
      { "from": "<sig>#s5", "to": "<sig>#s0", "edge_info": { "kind": "LOCAL" } },
      {
        "from": "<com.example.app.FieldProvenanceService: void update(int)>#s0",
        "to": "<com.example.app.FieldProvenanceService: int read()>#s1",
        "edge_info": {
          "kind": "HEAP",
          "field": "<com.example.app.FieldProvenanceService: int count>"
        }
      }
    ]
  },
  "field_types": {}
}
```

- `ddg.nodes[].call` — present (possibly `{}`) on every node; populated with
  `targetMethodSignature` for `ASSIGN_INVOKE`/`INVOKE` statements
- `ddg.nodes[].left_op` / `right_op` — assignment operands for `ASSIGN`/`ASSIGN_INVOKE` nodes;
  `null` otherwise
- `ddg.nodes[].invoke_expr` — the invoke expression for `INVOKE`/`ASSIGN_INVOKE` nodes; `null`
  otherwise
- `ddg.nodes[].return_op` — the returned value descriptor for `RETURN` nodes; `null` otherwise
- `ddg.nodes[].kind` — one of `ASSIGN`, `ASSIGN_INVOKE`, `IDENTITY`, `INVOKE`, `RETURN`
- `field_types` — top-level map of field signature → type tree, populated as fields are
  resolved during DDG construction (may be `{}` when no field-typed data flows through the
  traced slice)

### Edge kinds

| Kind | Description |
|------|-------------|
| `LOCAL` | Def-use on a Jimple local variable |
| `HEAP` | Field read/write via conservative may-alias (requires `--unbounded`). A static field is one storage location, so its reads link to every in-scope write of it, typically the declaring class's `<clinit>`, which the calltree includes whenever a static field is touched |
| `PARAM` | Argument → parameter across a call boundary, from each definition of the argument that reaches the call site (one per branch arm when the argument is assigned on several) |
| `CONST_PARAM` | Constant argument → parameter across a call boundary; carries `value` |
| `RETURN` | Callee return value → caller use site |

A constant argument has no reaching definition — it is written inline at the call site — so a
`CONST_PARAM` edge runs from the call-site statement itself, not from a statement that defines a
local, and carries the literal exactly as Jimple writes it:

```json
{
  "from": "<com.example.app.Caller: java.lang.String entry()>#s2",
  "to":   "<com.example.app.Service: java.lang.String link(java.lang.String,int)>#s2",
  "edge_info": { "kind": "CONST_PARAM", "value": "\"PGM0001\"" }
}
```

Quotes are part of `value` for string constants; numeric, boolean and `null` constants appear
bare (`1300`, `true`, `null`). Emitted for every constant kind `isConstantArg` recognises, so a
backward slice can recover both a name and a length passed to the same call.

Node IDs are compound keys `"<methodSig>#<stmtId>"` (globally unique across methods).

### Edge identity

An inter-procedural edge — `PARAM`, `CONST_PARAM` or `RETURN` — is a fact about a
`(caller, callee)` pair, and appears exactly once. `calltree` emits one call edge per invoke
statement, so the same pair arrives several times; a caller that invokes one callee from three
statements still yields three call-site edges, not nine.

Call sites are matched by **sub-signature** — method name and parameter types, without the
declaring class — because `calltree` may name a declared interface method where the DDG records
the resolved implementation. Two callees that share a sub-signature therefore match each other's
call sites; that looseness is what makes interface dispatch resolve.

The statement identity `callSiteStmtId` that `calltree` puts on each call edge is **not** used
here, and cannot be: `buildcg` and the DDG builder number statements independently, so the same
`#sN` names different statements in the two tools.

`callSiteLine` and `cycle` are likewise not read by these passes. The line of a call site is
already on the DDG node for that statement, and cyclicity is a property of the call tree rather
than of a data dependency, so neither reaches an inter-procedural edge.

Existing artifacts on disk must be regenerated after upgrading.

## Examples

```bash
# Piped from calltree
uv run --project python calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  | scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-inter-cfg \
  > ddg-artifact.json

# With heap edges
uv run --project python calltree \
  --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder \
  --pattern 'com\.example' \
  | scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-inter-cfg --unbounded \
  > ddg-artifact.json

# File-based
scripts/bytecode.sh --prefix com.example. test-fixtures/classes \
  ddg-inter-cfg --input calltree.json --output ddg-artifact.json

# Inspect
jq '.metadata' ddg-artifact.json
jq '.ddg.nodes | length' ddg-artifact.json
jq '.ddg.edges | map(.edge_info.kind) | unique' ddg-artifact.json
```

## Notes

- Required by: [`ddg-slice`](ddg-slice.md), [`prolog-emit`](prolog-emit.md)
