# trace-project — Invocation Tree onto Source CFG Blocks

Takes a [`trace-walk`](trace-walk.md) invocation tree and resolves each invocation's line steps onto the blocks of that method's source CFG, built by [`java-src-cfg`](java-src-cfg.md). Every invocation gains a `visited` block sequence and a `decisions` list saying which if-arm ran, which switch-arm, and how many times each loop header was evaluated.

**Invocation:** `uv run --project python trace-project --walk walk.json --source-dir src [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--walk <file>` | yes | `trace-walk` output JSON |
| `--source-dir <dir>` | one of | Root of a Java source tree (repeatable for multi-module projects) |
| `--source-root <dir>` | one of | Project root to search for source directories (repeatable) |
| `--source-pattern <glob>` | no | Glob for source-root discovery (default `src/main/java`) |
| `--output <file>` | no | Write the projected JSON to file (writes stdout if omitted) |

At least one of `--source-dir` or `--source-root` is required. Discovery follows the same conventions as [`xtrace-source-enrich`](xtrace-source-enrich.md).

## Input

A `trace-walk` invocation tree, plus the `.java` sources the trace was compiled from. The class must be compiled with `javac -g` (or at least `-g:lines`) so the agent emits line steps at all.

A CFG is built per distinct `(cls, method, desc)` in the walk, callees included. The source file is located by the class's package path first (`demo.Demo` → `demo/Demo.java` under each source dir), falling back to the walk's `sources` map, which records only a bare file name.

## Output Schema

The walk, unchanged, with three fields added to every invocation:

```json
{
  "method": {"cls": "demo.Demo", "method": "run", "desc": "(I)V"},
  "exitKind": "normal",
  "body": ["…unchanged…"],
  "visited": ["B3", "B2", "B3", "B2", "B3", ""],
  "cfgMissing": false,
  "decisions": [
    {"kind": "loop:for", "line": 6, "taken": ["header", "body"], "iterations": 6,
     "ambiguous": [],
     "children": [{"kind": "if", "line": 7, "taken": [], "iterations": 0,
                   "ambiguous": ["then"], "children": []}]}
  ]
}
```

- `visited` — one block id per `step` entry in `body`, in order. `call` entries contribute nothing.
- `decisions` — one entry per construct in the CFG's `structure` tree, nesting preserved. `taken` lists the construct's role names (`then`, `else`, `arm:0`, `header`, `body`, `exit`, …) whose entry block appears in `visited`, in the order the structure declares them, not the order they were visited. `iterations` counts how many times a loop's `header` block appears in `visited`, and is `0` for anything without a `header` role. `ambiguous` lists roles the trace could not have observed — see below.
- `cfgMissing` — `true` when no CFG could be built. The invocation is still emitted, with `visited: []` and `decisions: []`: a missing CFG must not delete evidence that the method ran. A CFG is missing when the source file cannot be found, or when the name is overloaded — a bytecode descriptor cannot be matched to a source declaration, and projecting onto the wrong overload is worse than reporting nothing.

### Steps resolve by following CFG successors, not by a line lookup

Several blocks can legitimately report the same source line: `java-src-cfg` splits short-circuit operands and ternaries into their own blocks, a loop header shares its line with the condition it tests, and a one-line `if (c) { f(); }` puts the condition and the body on one line. A global `line -> block` map is therefore not a function, and picking any match would claim a block ran when it did not.

Resolution instead walks from the block execution is currently in: if that block reports the line, the cursor stays; otherwise the nearest successor reporting it (breadth-first, edges in declaration order) is taken. Only reachable candidates are considered, and a loop's revisit of its header falls out naturally.

### An unobserved arm is not the same as an untaken one

The trace records lines, not blocks. When an arm's entry block shares *every* one of its lines with a block that was visited, the arm leaves no trace of its own, and its absence from `visited` says nothing about whether it ran.

`if (i % 2 == 0) { add(i); }` on one line is the common case: the condition and the then-arm are both line 7, the single line-7 step resolves to the condition, and the arm's block never appears — even though `add` demonstrably ran. Such roles are reported in `ambiguous`, not omitted from `taken` and left to look untaken. A role is never in both lists.

Splitting the same statement across lines removes the ambiguity: `taken: ["then"], ambiguous: []`.

The `site` field on trace events cannot resolve this today. `javac` emits one `LineNumberTable` entry for the whole single-line statement, so only one probe fires and there is no second site to tell the two blocks apart. The information is absent from the bytecode, not merely unread.

### An unresolvable step yields `""`

A trace can carry lines the CFG does not model — stale bytecode, or a construct `javac` attributes differently. Such a step resolves to the empty block id `""`, the cursor does not move, and the walk continues. Failing the projection over one step would make the tool unusable on real code; inventing a block would corrupt every decision downstream.

The run summary is logged to stderr on every invocation and is the tool's own honesty check:

```
3/4 methods resolved, 1 missing a CFG, 2 steps unresolved
```

### A construct that never ran is still reported

It appears with `taken: []` and `iterations: 0`. Omitting it would make "this branch never ran" indistinguishable from "this branch does not exist", and the first is a fact worth reporting.

## Example

Using the `Demo` fixture from [`trace-walk`](trace-walk.md):

```java
 5  void run(int limit) {
 6    for (int i = 0; i < limit; i++) {
 7      if (i % 2 == 0) { add(i); }
 8    }
 9  }
```

```bash
uv run --project python trace-walk --input trace.ndjson --output walk.json
uv run --project python trace-project --walk walk.json --source-dir "$WORK" --output projected.json
# 3/4 methods resolved, 1 missing a CFG, 2 steps unresolved
```

`run`'s steps are `[6, 7, 6, 7, 6, 7, 6, 7, 6, 7, 6, 9]` and project to:

```
visited   ['B3', 'B2', 'B3', 'B2', 'B3', 'B2', 'B3', 'B2', 'B3', 'B2', 'B3', '']
decisions loop:for@6  taken=[header, body]  iterations=6
            if@7      taken=[]              iterations=0
```

Three things in that output are worth reading carefully.

**`iterations` is 6, not 5.** The header `i < limit` is evaluated once per iteration *plus* once more to fail the test, so six evaluations for `limit=5`. `javac` attributes both the condition and the `i++` update to line 6, and the agent emits one step per line change, so the trace carries exactly six line-6 steps — one per header evaluation.

**The `if` reports `taken: []` even though `add` ran three times.** The condition `i % 2 == 0` and the body `add(i)` are on the same source line. The agent's trace is line-granular, so it emits one line-7 step per iteration, which resolves to the condition block; there is no second line-7 step to move into the then-body. The `then` block therefore never appears in `visited`, and reporting `[]` is the honest answer — the trace does not contain the evidence. Splitting `add(i);` onto its own line makes the same run report `taken: ["then"]`. Line-granular tracing cannot distinguish blocks that share a line; this is a property of the input, not of the projection.

**The trailing `""` is the implicit `return`.** `javac` attributes a method's implicit return to its closing brace (line 9 for `run`, line 14 for `main`), but `java-src-cfg` emits no statement there — there is no `return_statement` in the source. Both unresolved steps in the summary above are exactly this. `Demo.<init>` is the one missing CFG: the class declares no constructor, so there is no source declaration to build one from.
