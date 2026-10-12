# symbol-types — Types, scopes and call-site signatures from source

What type is this variable, where is it used, and which method does this call resolve to?
`symbol-types` answers per method of a class, from `.java` source with JavaParser and
JavaSymbolSolver — no compiled bytecode needed.

## Quick use

```bash
scripts/bytecode.sh symbol-types --source-root test-fixtures/src \
  --class com.example.app.OrderService --output types.json
jq '.methods[] | select(.method == "processOrder") | .symbols[] | {name, type}' types.json
jq '[.methods[].calls[] | select(.resolved)] | length' types.json
```

No classpath argument goes before `symbol-types`.

## Options

| Option | Meaning |
|---|---|
| `--source-root <dir>` | Required. Root of the Java source tree; searched recursively for the class. |
| `--class <FQCN>` | Required. The class to analyse. |
| `--jar <file>` | A dependency JAR for type resolution. Repeatable. |
| `--tab-size <n>` | Tab width for column numbers. Default 4; must match the source or columns drift. |
| `--output <file>` | Write JSON here instead of stdout. |

## Output

Per method, `symbols` and `calls`. For `OrderService.processOrder` in the fixture:

```json
{
  "method": "processOrder",
  "symbols": [
    {"name": "this",   "type": "com.example.app.OrderService",    "scope": [16, 40, 24, 5], "occurrences": []},
    {"name": "repo",   "type": "com.example.app.OrderRepository", "scope": [16, 40, 24, 5], "occurrences": [[17, 24], [22, 9]]},
    {"name": "id",     "type": "int",                             "scope": [16, 40, 24, 5], "occurrences": [[17, 38]]},
    {"name": "order",  "type": "java.lang.String",                "scope": [17, 16, 24, 5], "occurrences": [[18, 13], [21, 35]]},
    {"name": "result", "type": "java.lang.String",                "scope": [21, 16, 24, 5], "occurrences": [[22, 19], [23, 16]]}
  ],
  "calls": [
    {"line": 17, "col": 29, "name": "findById",
     "resolved": {"declaring_type": "com.example.app.OrderRepository", "signature": "findById(int)", "return_type": "java.lang.String"}}
  ]
}
```

- `symbols` lists, in order: `this` (instance methods only), the fields the method references,
  parameters, then locals.
- `scope` is `[startLine, startCol, endLine, endCol]`, 1-based and tab-expanded; locals start at
  their declaration.
- `occurrences` are the `[line, col]` uses of each name, in source order; the declaration is not
  one.
- `calls[].line`/`col` point at the method-name token; `resolved` is the declaration the call
  binds to.

## Known limitations

- **A type it cannot find is `"unknown"`.** Types resolve from the JDK, then other sources under
  `--source-root`, then `--jar`s; a dependency whose JAR you did not pass stays unknown.
- **An unresolvable call has no `resolved` key** (omitted, not `null`).
- **`this` counts only explicit `this` tokens.** `repo.save(x)` is a use of `repo`, not of
  `this`.

## Related tools

- [`src-xcfg`](src-xcfg.md) — a source-level CFG over the same kind of input.
- Recipe: [diagnostics](../recipes.md#diagnostics).

## Details

Uses are attributed by resolving each name to its declaration, not by matching text: a local that
shadows a field is not a use of the field, and a field shadowed throughout a method does not
appear in its `symbols` at all.
