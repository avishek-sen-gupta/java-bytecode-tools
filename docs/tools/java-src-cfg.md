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
    "structure": { "kind": "method", "line": 16, "parts": {}, "children": [] },
    "traps": [],
    "children": []
  }
}
```

Block `id`s are uppercase (`B0`, `B1`, ...). Edge keys are `fromBlock`/`toBlock`, not `from`/`to`. `traps` (exception handler regions), `children` (nested/lambda method traces) and `structure` are always present, even when empty.

## Structure Tree

`structure` is the source's own control-flow nesting: one node per construct, with each construct's
role-tagged entry blocks. It lets a trace be narrated against semantic constructs ("the loop body ran,
the else arm was taken") instead of bare block ids.

```json
"structure": {
  "kind": "method", "line": 12, "parts": {}, "children": [
    { "kind": "loop:while", "line": 14,
      "parts": {"header": "B1", "body": "B2", "exit": "B7"},
      "children": [
        { "kind": "if", "line": 15,
          "parts": {"then": "B3", "else": "B4"}, "children": [] }
      ] }
  ]
}
```

The root is always the `method` node, present even for a method with no control flow.

- `kind` — `method`, `if`, `switch`, `loop:while`, `loop:for`, `loop:do`. Both `for (;;)` and the
  enhanced `for (T t : xs)` are `loop:for`.
- `line` — the 1-based source line of the construct's keyword.
- `parts` — role → the **entry block id** of that role, not a span. A role is present only when the
  construct has it.
- `children` — nested constructs, in source order.

Roles per kind:

| kind | roles |
| --- | --- |
| `method` | none |
| `if` | `then`; `else` only when an else arm exists |
| `loop:while`, `loop:for`, `loop:do` | `header` (the block the back edge re-enters), `body`, `exit` |
| `switch` | `arm:0`, `arm:1`, … per non-default arm in source order; `default` when a default arm exists |

Switch arm numbering counts only the non-default arms, so a `default` in the middle — which Java
permits — does not shift the numbering of the arms after it. For `loop:do`, `header` is the condition
block, which is emitted after the body but is what the back edge re-enters.

The worked example above corresponds to a `while` whose body contains an `if`: the `if` is a *child*
of the loop, and its `then` block `B3` is a different block from the loop's `body` entry `B2`.

### Why `structure` is separate from `regions`

`regions` is a flat, non-overlapping claim: each block is claimed by at most one region and tagged
with exactly one kind, which is what the DOT renderer needs. Constructs nest, so a block sitting in a
loop's body *and* an if's then-arm has to appear under both. Folding constructs into `regions` would
make the exclusive claim silently drop the outer construct. The two fields answer different questions
and are maintained independently.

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
