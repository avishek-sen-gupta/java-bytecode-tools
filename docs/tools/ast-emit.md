# ast-emit — AST facts for the classes a call tree touches

Need the syntax trees behind a call tree — fields, methods, parameters, locals? `ast-emit` parses the
source of every class in a [`calltree`](calltree.md) (and the types they reference) with
tree-sitter, for [`prolog-emit`](prolog-emit.md) to turn into facts.

## Quick use

```bash
scripts/bytecode.sh --prefix com.example. test-fixtures/classes buildcg --output callgraph.json
uv run --project python calltree --callgraph callgraph.json \
  --from com.example.app.OrderService#processOrder --pattern 'com\.example' --output calltree.json
uv run --project python ast-emit --source-dir test-fixtures/src --calltree calltree.json --output ast.json
jq '.classes[] | {class_name, methods: [.declarations.methods[].name]}' ast.json
```

## Options

| Option | Meaning |
|---|---|
| `--calltree <file>` | Required. A `calltree` flat graph (`{nodes, calls}`). |
| `--source-dir <dir>` | A Java source root. Repeatable, for multi-module projects. |
| `--source-root <dir>` | Walk this directory for `src/main/java` roots. Repeatable. |
| `--output <file>` | Write JSON here instead of stdout. |

At least one of `--source-root` and `--source-dir` is required.

## Output

- `classes[]` — a list, one per class: `class_name`, `source_file`, `scoped_by_calltree` (`true`
  for classes in the call tree, `false` for ones pulled in through type references).
- `classes[].declarations` — `fields`, `methods` (with `params`, line range, return type) and
  `local_vars`, per class.
- `classes[].nodes` — a flat list of tree-sitter nodes linked by `parent`/`children` ids.
- `metadata` — `calltree_classes`, `transitive_classes`, `total_classes`.

## Related tools

- [`calltree`](calltree.md) — produces the input.
- [`prolog-emit`](prolog-emit.md) — consumes the output.
- Recipe: [query the program with Prolog](../recipes.md#query-the-program-with-prolog).

## Details

### Output schema

```json
{
  "classes": [
    {
      "class_name": "com.example.app.OrderService",
      "source_file": "/abs/path/test-fixtures/src/com/example/app/OrderService.java",
      "scoped_by_calltree": true,
      "nodes": [
        { "id": "n0", "kind": "package", "parent": null, "start_line": 1, "end_line": 1, "text": null, "children": [] },
        { "id": "n3", "kind": "field_declaration", "parent": "n2", "start_line": 9, "end_line": 9, "text": null, "children": [] }
      ],
      "declarations": {
        "fields": [ { "name": "repo", "type": "OrderRepository", "line": 9 } ],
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

There is no per-method grouping: declarations are per class, and `nodes` is flat.
