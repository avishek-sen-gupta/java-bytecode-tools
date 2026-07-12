# java-src-cfg — Intraprocedural CFG from Java Source

Builds an intraprocedural CFG from a Java source file using tree-sitter. Handles all major control flow constructs without requiring compiled bytecode.

**Invocation:** `uv --directory python run java-src-cfg [options]`

## Supported Constructs

- `if`/`else`
- `while`
- `for` (traditional and enhanced)
- `do-while`
- `try`/`catch`/`finally`
- `switch` (colon and arrow style)
- Switch expressions
- `synchronized` blocks
- Labelled statements (`lbl: for (...)`, `lbl: { ... }`), including labelled `break lbl` / `continue lbl`, which target the labelled loop rather than the innermost one

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--source-file <file>` | yes | Java source file path |
| `--class <fqcn>` | yes | Fully-qualified class name |
| `--method <name>` | yes | Method name |
| `--line <n>` | no | Declaration start line, to disambiguate an overloaded method (default: first match) |
| `--output <file>` | no | Write CFG JSON to file (writes stdout if omitted) |

## Input

A `.java` source file. No prior tool output required.

## Output Schema

```json
{
  "trace": {
    "class": "com.example.app.OrderService",
    "method": "processOrder",
    "blocks": [
      {
        "id": "B0",
        "stmts": [
          { "line": 17, "text": "String order = repo.findById(id);" }
        ]
      },
      {
        "id": "B1",
        "stmts": [
          { "line": 18, "text": "(order == null)" }
        ]
      }
    ],
    "edges": [
      { "fromBlock": "B0", "toBlock": "B1" },
      { "fromBlock": "B1", "toBlock": "B2", "label": "T" },
      { "fromBlock": "B1", "toBlock": "B3", "label": "F" }
    ],
    "regions": [],
    "traps": [],
    "children": []
  }
}
```

Block `id`s are uppercase (`B0`, `B1`, ...). Edge keys are `fromBlock`/`toBlock`, not `from`/`to`. `traps` (exception handler regions) and `children` (nested/lambda method traces) are always present, even when empty.

## Examples

```bash
uv --directory python run java-src-cfg \
  --source-file src/main/java/com/example/app/OrderService.java \
  --class com.example.app.OrderService \
  --method processOrder \
  --output cfg.json

# Disambiguate an overloaded method by its declaration line
# (OverloadedService has process(int) at line 5 and process(String) at line 9)
uv --directory python run java-src-cfg \
  --source-file src/main/java/com/example/app/OverloadedService.java \
  --class com.example.app.OverloadedService \
  --method process \
  --line 9 \
  --output cfg.json

# Inspect blocks
jq '.trace.blocks | length' cfg.json
jq '.trace.edges' cfg.json
```

## Notes

- Source-level CFG — uses tree-sitter, not SootUp. Operates on `.java` files directly.
- Used by the [`cfg-ui`](cfg-ui.md) web server to render per-method CFG pages
