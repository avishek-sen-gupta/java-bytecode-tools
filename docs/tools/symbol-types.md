# symbol-types — Source-Level Symbol and Call-Site Resolution

Uses JavaParser + JavaSymbolSolver to resolve types and scopes for every symbol inside each method of a class, and to resolve the declaring type and signature of every call site. Operates on `.java` source files — no compiled bytecode required.

**Invocation:** `scripts/bytecode.sh symbol-types [options]`

No `classpath` argument before `symbol-types` — omit it or pass an empty string.

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--source-root <dir>` | yes | Root directory of the Java source tree (searched recursively for the class) |
| `--class <fqcn>` | yes | Fully-qualified class name to analyze |
| `--jar <file>` | no | Additional JARs for type resolution (repeatable) |
| `--tab-size <n>` | no | Tab width for column number calculation (default: `4`) |
| `--output <file>` | no | Write JSON to file instead of stdout |

## Input

Java source files. No prior tool output required.

## Output Schema

```json
{
  "class": "com.example.app.OrderService",
  "methods": [
    {
      "method": "processOrder",
      "symbols": [
        { "name": "this",    "type": "com.example.app.OrderService", "scope": [12, 5, 30, 5], "occurrences": [] },
        { "name": "name",    "type": "java.lang.String",             "scope": [12, 5, 30, 5], "occurrences": [[15, 33]] },
        { "name": "orderId", "type": "java.lang.String",             "scope": [12, 5, 30, 5], "occurrences": [[15, 24]] },
        { "name": "result",  "type": "java.lang.String",             "scope": [14, 9, 30, 5], "occurrences": [[18, 12], [20, 16]] }
      ],
      "calls": [
        {
          "line": 15, "col": 24, "name": "findById",
          "resolved": {
            "declaring_type": "com.example.app.JdbcOrderRepository",
            "signature": "findById(java.lang.String)",
            "return_type": "com.example.app.Order"
          }
        },
        { "line": 18, "col": 12, "name": "doSomethingExternal" }
      ]
    }
  ]
}
```

### Symbol list ordering

Each method's `symbols` list contains, in order:

1. `this` — present only for instance (non-static) methods; scope spans the full method body
2. **Referenced fields** — only class fields actually referenced in the method body; scope spans the full method body
3. **Parameters** — scope spans the full method body
4. **Local variables** — scope starts at declaration line, ends at closing brace of enclosing block

`scope` is `[startLine, startCol, endLine, endCol]` (1-based, tab-expanded per `--tab-size`).

### Use sites

`occurrences` lists every use of the symbol as `[line, col]` of the name token, in source order.
The declaration itself is not an occurrence, so a symbol that is declared and never read has `[]`.

Occurrences are attributed by resolving each name to its declaration, not by matching text, so a
local that shadows a field is not counted as a use of that field — and a field shadowed throughout a
method does not appear in `symbols` at all. `this` lists only explicit `this` tokens: a field access
written as `repo.save(x)` rather than `this.repo.save(x)` counts as a use of `repo`, not of `this`.

Types resolve to fully-qualified names (`java.lang.String`, `int`). Resolution draws on three sources, in order: the JDK, other `.java` files under `--source-root`, then any `--jar` entries. A type outside all three — a dependency whose JAR was not passed — yields `"unknown"`.

### Call site resolution

Each `calls` entry:

- `line`, `col` — position of the method **name token** (chained calls on the same line get distinct columns)
- `name` — unqualified method name
- `resolved` — resolved declaration; the key is omitted entirely (not present with a `null` value) when JavaSymbolSolver cannot resolve the call, since `CallEntry`/`ResolvedCall` are annotated `@JsonInclude(NON_NULL)`

## Examples

```bash
scripts/bytecode.sh symbol-types \
  --source-root /path/to/src/main/java \
  --class com.example.app.OrderService \
  --jar /path/to/lib.jar \
  --output symbols.json

# List all resolved call sites
jq '[.methods[].calls[] | select(.resolved != null)]' symbols.json
```
