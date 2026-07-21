# java-src-cfg — Intraprocedural CFG from Java Source

Builds an intraprocedural CFG from a Java source file using tree-sitter. Handles all major control flow constructs without requiring compiled bytecode.

**Invocation:** `uv run --project python java-src-cfg [options]`

## Supported Constructs

- `if`/`else`
- `while`
- `for` (traditional and enhanced)
- `do-while`
- `try`/`catch`/`finally`
- `try`-with-resources — resource declarations appear in the try region (opening a resource can throw), and an implicit `close()` is emitted per resource in reverse declaration order on the normal-completion path (also able to throw, so it feeds the catch edges)
- `switch` (colon and arrow style)
- Switch expressions, including `yield` — a `yield` terminates its arm and jumps to the switch expression's join, exactly like `return`/`break` do for their targets
- Guarded pattern cases (`case T x when cond ->`) — the pattern match dispatches into a dedicated guard-test block that branches: true to the guarded body, false onward to the next case (guard-false fall-through). Branching inside the guard (`when a && b`) expands into its own diamond
- `assert` — modelled as a two-way branch: the condition true (or assertions disabled) continues, false reaches a `throw AssertionError` block that unwinds pending finallys and feeds an enclosing catch, like any other throw
- `synchronized` blocks
- Labelled statements (`lbl: for (...)`, `lbl: { ... }`), including labelled `break lbl` / `continue lbl`, which target the labelled loop rather than the innermost one

### Selecting non-method roots

`--method` also accepts synthetic names for declarations that are not ordinary methods. Because several of these carry no name of their own, combine them with `--line` to pick a specific one:

- `--method '<clinit>'` — a `static { ... }` initializer block
- `--method '<init>'` — a constructor, or an instance initializer block (`{ ... }` directly in the class body)
- `--method '<lambda>' --line <n>` — the body of the lambda whose arrow starts at line `n` (block-bodied `x -> { ... }` or expression-bodied `x -> expr`, the latter treated as an implicit return)
- `--class '' --method <name> --line <n>` — a method of an anonymous class (an empty `--class` skips class-name scoping; `--line` pins the specific declaration)

## Known Simplifications

- **Implicit runtime exceptions** (NPE on a null deref, divide-by-zero, array-index-out-of-bounds, iterator exhaustion in an enhanced `for`) are not modelled — only explicit `throw`, calls, `assert` failure, and resource `close()` mark a block as able to raise.
- **try-with-resources** models resource visibility, normal-path reverse-order `close()`, and close-time throws feeding the catch. It does **not** model close on the *exceptional* path or suppressed-exception chaining.

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--source-file <file>` | yes | Java source file path |
| `--class <fqcn>` | yes | Fully-qualified class name (pass an empty string to disable class-name scoping, e.g. to reach an anonymous class's method by `--line`) |
| `--method <name>` | yes | Method name, or a synthetic root name (`<init>`, `<clinit>`, `<lambda>`) — see "Selecting non-method roots" |
| `--line <n>` | no | Declaration start line, to disambiguate an overloaded method or select a specific initializer/lambda (default: first match) |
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
uv run --project python java-src-cfg \
  --source-file src/main/java/com/example/app/OrderService.java \
  --class com.example.app.OrderService \
  --method processOrder \
  --output cfg.json

# Disambiguate an overloaded method by its declaration line
# (OverloadedService has process(int) at line 5 and process(String) at line 9)
uv run --project python java-src-cfg \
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
