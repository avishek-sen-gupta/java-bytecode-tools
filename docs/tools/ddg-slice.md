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

```json
{
  "seed": {
    "method": "<com.example.app.OrderController: java.lang.String handleGet(int)>",
    "local_var": "$stack3"
  },
  "nodes": [
    {
      "method": "<com.example.app.OrderController: java.lang.String handleGet(int)>",
      "stmtId": "s3",
      "stmt": "$stack3 = virtualinvoke ...",
      "line": 15,
      "kind": "assign_invoke"
    },
    {
      "method": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "stmtId": "s9",
      "stmt": "return result",
      "line": 21,
      "kind": "return"
    }
  ],
  "edges": [
    {
      "from": { "method": "<...processOrder...>", "stmtId": "s9" },
      "to":   { "method": "<...handleGet...>",    "stmtId": "s3" },
      "edge_info": { "kind": "return" }
    }
  ]
}
```

### Edge kinds in output

| Kind | Description |
|------|-------------|
| `ddg` | Intra-method DDG edge |
| `param` | Cross-method argument → parameter |
| `return` | Cross-method callee return → caller use |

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
uv --directory python run calltree \
  --callgraph callgraph.json \
  --from-class com.example.app.OrderController \
  --from-method handleGet \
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

## Notes

- Required by: [`ddg-format`](ddg-format.md)
- Render the result with `ddg-format --ascii`, `--svg`, or `--dot`
