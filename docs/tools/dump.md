# dump — List a class's methods and line ranges

Which lines does each method span? `dump` lists every method of a class with its source line
range — the numbers you pass as `C:line` to `cfg-root`, `xtrace-slice` and friends.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes dump com.example.app.OrderService \
  --output order-service.json
jq '.methods[] | {method, lineStart, lineEnd}' order-service.json
```

## Options

| Option | Meaning |
|---|---|
| `<class>` | Required positional. The fully qualified class name. |
| `--output <file>` | Write JSON here instead of stdout. |

## Output

- `methods[].method`, `signature` — the name and full SootUp signature.
- `methods[].lineStart`, `lineEnd` — the source line range.
- `methods[].lineMap` — source line → number of bytecode statements on it; shows which lines
  carry code.

## Related tools

- [`cfg-root`](cfg-root.md), [`xtrace-slice`](xtrace-slice.md) — take `C:line` arguments.
- Recipe: [diagnostics](../recipes.md#diagnostics).

## Details

### Output schema

```json
{
  "class": "com.example.app.OrderService",
  "methodCount": 4,
  "methods": [
    {
      "method": "processOrder",
      "signature": "<com.example.app.OrderService: java.lang.String processOrder(int)>",
      "lineStart": 17,
      "lineEnd": 23,
      "stmtCount": 10,
      "sourceLines": 6,
      "lineMap": {"17": 4, "18": 1, "19": 1, "21": 1, "22": 2, "23": 1}
    }
  ]
}
```

`stmtCount` is the method's bytecode statement count; `sourceLines` the number of distinct lines
it maps to.
