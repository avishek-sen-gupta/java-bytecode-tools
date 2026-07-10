# ddg-inter-cfg — Build Interprocedural Data Dependency Graph

Enriches a `calltree` flat graph with per-method data dependency graphs (DDGs) and CFG edges. Produces the artifact consumed by [`ddg-slice`](ddg-slice.md).

**Invocation:** `scripts/bytecode.sh [--prefix <pkg>]... <classpath> ddg-inter-cfg [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | `calltree` JSON (reads stdin if omitted) |
| `--output <file>` | no | Write artifact JSON to file (writes stdout if omitted) |
| `--unbounded` | no | Add HEAP edges for field read/write pairs (conservative may-alias). Without this flag, only LOCAL, PARAM, and RETURN edges are emitted |

## Input

`calltree` JSON — flat graph with `metadata.root` and `nodes`/`calls` fields. Produced by [`calltree`](calltree.md).

## Output Schema — ddg-inter-cfg artifact (v2)

```json
{
  "metadata": {
    "root": "<com.example.app.OrderService: java.lang.String processOrder(int)>"
  },
  "calltree": {
    "nodes": [
      { "id": "<sig>", "className": "OrderService", "methodName": "processOrder" }
    ],
    "edges": [
      { "from": "<caller-sig>", "to": "<callee-sig>" }
    ]
  },
  "ddg": {
    "nodes": [
      {
        "id": "<sig>#s1",
        "method": "<sig>",
        "stmtId": "s1",
        "stmt": "i0 := @parameter0: int",
        "line": -1,
        "kind": "IDENTITY"
      }
    ],
    "edges": [
      { "from": "<sig>#s1", "to": "<sig>#s6", "edge_info": { "kind": "LOCAL" } },
      {
        "from": "<sigA>#s5",
        "to": "<sigB>#s2",
        "edge_info": {
          "kind": "HEAP",
          "field": "<com.example.app.Order: java.lang.String status>"
        }
      }
    ]
  }
}
```

### Edge kinds

| Kind | Description |
|------|-------------|
| `LOCAL` | Def-use on a Jimple local variable |
| `HEAP` | Field read/write via conservative may-alias (requires `--unbounded`) |
| `PARAM` | Argument → parameter across a call boundary |
| `RETURN` | Callee return value → caller use site |

Node IDs are compound keys `"<methodSig>#<stmtId>"` (globally unique across methods).

Existing artifacts on disk must be regenerated after upgrading.

## Examples

```bash
# Piped from calltree
uv --directory python run calltree \
  --callgraph callgraph.json \
  --from-class com.example.app.OrderService \
  --from-method processOrder \
  --pattern 'com\.example' \
  | scripts/bytecode.sh --prefix com.example. test-fixtures/classes ddg-inter-cfg \
  > ddg-artifact.json

# With heap edges
uv --directory python run calltree \
  --callgraph callgraph.json \
  --from-class com.example.app.OrderService \
  --from-method processOrder \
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
