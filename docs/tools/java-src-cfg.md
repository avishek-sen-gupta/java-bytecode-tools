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

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--source <file>` | yes | Java source file path |
| `--class <fqcn>` | yes | Fully-qualified class name |
| `--method <name>` | yes | Method name |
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
        "id": "b0",
        "stmts": [
          { "line": 12, "text": "Order o = repo.findById(id);" }
        ]
      }
    ],
    "edges": [
      { "from": "b0", "to": "b1", "label": "T" }
    ],
    "regions": []
  }
}
```

## Examples

```bash
uv --directory python run java-src-cfg \
  --source src/main/java/com/example/app/OrderService.java \
  --class com.example.app.OrderService \
  --method processOrder \
  --output cfg.json

# Inspect blocks
jq '.trace.blocks | length' cfg.json
jq '.trace.edges' cfg.json
```

## Notes

- Source-level CFG — uses tree-sitter, not SootUp. Operates on `.java` files directly.
- Used by the [`cfg-ui`](cfg-ui.md) web server to render per-method CFG pages
