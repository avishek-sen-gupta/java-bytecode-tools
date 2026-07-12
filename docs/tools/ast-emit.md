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

`classes` is a LIST, not a dict keyed by FQCN — there is no `methods` grouping. Each class
object carries a flat tree-sitter `nodes` list (with `parent`/`children` links) plus separate
`declarations`/`imports` arrays, and a top-level `metadata` object describes the run.

```json
{
  "classes": [
    {
      "class_name": "com.example.app.OrderService",
      "source_file": "/abs/path/test-fixtures/src/com/example/app/OrderService.java",
      "scoped_by_calltree": true,
      "nodes": [
        {
          "id": "n0",
          "kind": "package",
          "parent": null,
          "start_line": 1,
          "end_line": 1,
          "text": null,
          "children": []
        },
        {
          "id": "n3",
          "kind": "field_declaration",
          "parent": "n2",
          "start_line": 9,
          "end_line": 9,
          "text": null,
          "children": []
        }
      ],
      "declarations": {
        "fields": [
          { "name": "repo", "type": "OrderRepository", "line": 9 }
        ],
        "methods": [
          {
            "name": "processOrder",
            "return_type": "String",
            "start_line": 16,
            "end_line": 24,
            "params": [ { "index": 0, "name": "id", "type": "int", "line": 16 } ]
          }
        ],
        "local_vars": []
      },
      "imports": []
    }
  ],
  "metadata": {
    "source_dir": "/abs/path/test-fixtures/src",
    "calltree_classes": 2,
    "transitive_classes": 0,
    "total_classes": 2,
    "tool": "ast-emit",
    "version": "0.1.0"
  }
}
```

- `classes[]` — one entry per class reached, both seed classes from the `calltree` and any
  classes pulled in transitively via type references
- `classes[].scoped_by_calltree` — `true` for classes that were seed nodes in the input
  `calltree`; `false` for classes pulled in only via transitive type-reference resolution
- `classes[].nodes` — flat list of tree-sitter parse tree nodes; `parent`/`children` hold node
  `id` references, not nested objects
- `classes[].declarations` — `fields`/`methods`/`local_vars` extracted per class (not nested
  under each method)
- `metadata.calltree_classes` / `transitive_classes` / `total_classes` — counts of seed vs.
  transitively-discovered vs. all classes in the output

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
