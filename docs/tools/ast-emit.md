# ast-emit — Extract AST Facts from Java Source

Extracts AST facts from Java source files for the methods in a `calltree` flat graph. Used as input to [`prolog-emit`](prolog-emit.md).

**Invocation:** `uv --directory python run ast-emit [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--calltree <file>` | yes | `calltree` flat graph JSON (`{nodes, calls}`) |
| `--source-root <dir>` | no* | Walk DIR and auto-discover `src/main/java` source roots (repeatable) |
| `--source-dir <dir>` | no* | Explicit Java source root (repeatable; multi-module projects) |
| `--output <file>` | no | Write AST JSON to file (writes stdout if omitted) |

\* At least one of `--source-root` or `--source-dir` is required.

## Input

- `calltree` flat graph JSON — `{nodes, calls}` from [`calltree`](calltree.md) or an expanded trace
- Java source files

## Output Schema

```json
{
  "classes": {
    "com.example.app.OrderService": {
      "methods": {
        "processOrder": {
          "ast": [ ... ]
        }
      }
    }
  }
}
```

The AST nodes are tree-sitter parse tree nodes with declarations extracted per method.

## Examples

```bash
# Auto-discover source roots
uv --directory python run ast-emit \
  --source-root /path/to/project \
  --calltree expanded.json \
  --output ast.json

# Explicit source directories (multi-module)
uv --directory python run ast-emit \
  --source-dir src/main/java \
  --source-dir module-b/src/main/java \
  --calltree expanded.json \
  --output ast.json
```

## Notes

- Required by: [`prolog-emit`](prolog-emit.md)
