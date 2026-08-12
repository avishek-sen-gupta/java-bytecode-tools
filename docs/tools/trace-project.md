# trace-project — What Each Source Construct Decided

Takes a [`trace-walk`](trace-walk.md) invocation stream and attaches, to every invocation, what the
source constructs in that method decided: which `if`-arm ran, which `switch`-case, how many times
each loop body executed, whether a `catch` was entered.

Constructs are read straight from the `.java` source with tree-sitter. **There is no CFG.** A CFG
introduces blocks, whose identity a trace event cannot name, and bridging that gap is what an
earlier version of this tool spent four tie-breaking heuristics on. A construct instead carries what
an event *can* be matched against: a line, a source order, and the line range of each arm.

**Invocation:** `uv run --project python trace-project --input walk.ndjson --source-dir src [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | `trace-walk` output NDJSON (stdin if omitted) |
| `--output <file>` | no | Write NDJSON here (stdout if omitted) |
| `--source-dir <dir>` | yes* | Root of a Java source tree (repeatable for multi-module projects) |
| `--source-root <dir>` | yes* | Project root to search for source directories (repeatable) |
| `--source-pattern <glob>` | no | Glob for `--source-root` discovery (default `src/main/java`) |

\* at least one of `--source-dir` or `--source-root`.

Non-standard layouts are common in legacy projects; a `--source-dir` pointing at a module's own
`src` works as well as a Maven default.

## Input

A `trace-walk` invocation stream. The trace behind it must have been captured with
`-Dlogging.agent.trace=true`, which also enables branch events — a construct's outcome is read from
them.

## Output

The same stream, with two fields added to every invocation node:

```json
{"n": "inv", "id": 42, "depth": 3, "method": {"cls": "demo.Demo", "method": "run", "desc": "(I)V"}, "file": "Demo.java", "exitKind": "normal", "body": ["…unchanged…"], "sourceMissing": false, "decisions": [{"kind": "loop:for", "line": 7, "text": "i < limit", "ran": true, "taken": ["then", "skip"], "evaluations": 101, "iterations": 100, "children": [], "passes": [{"decisions": ["…"], "items": [3, 4]}]}]}
```

The record shape changed (node lines, not nested trees), but the semantics are unchanged.

- `kind` — `if`, `ternary`, `switch`, `loop:while`, `loop:for`, `loop:for-each`, `loop:do`, `try`,
  `catch:<Type>`, `finally`.
- `text` — the condition as written, collapsed onto one line. A line number says where to look; the
  condition says what was being decided.
- `ran` — whether the construct executed. Read from the branch events for a condition, and from the
  lines that ran for a `try`/`catch`/`finally`, which are entered without any condition being tested.
- `taken` — the arms reached, in first-seen order: `then`, `else`, `skip`, `key:<n>`, `default`. One
  arm per evaluation. An empty `taken` with `ran: false` means the construct never executed.
- `evaluations` — how many times the condition was tested. Deliberately more than `iterations` for a
  loop: the test that ends the loop runs no body.
- `iterations` — how many times the body executed. A `do-while` runs its body once more than its
  back edge is taken, because it tests at the bottom.
- `passes` — one entry per body execution, each holding that pass's own `decisions` and the `items`
  it covered (indices into this invocation's `body`, so a call can be placed in the pass it ran in).
  Only loops have passes.
- `children` — nested constructs. **A loop's nested constructs live in its `passes`, not here**:
  emitting both doubles the tree at every nesting level, which a legacy method nesting twenty deep
  turns into gigabytes.
- `sourceMissing` — `true` only when the source could not be read: the file was not found, or the
  method name is overloaded and no declaration matched the bytecode descriptor. A method with no
  control flow at all is **not** missing — it has nothing to report, which is a different fact.

## How an outcome is decided

Three rules, all exact. Nothing searches, and no polarity is inferred from an opcode.

**Which construct a branch belongs to.** Branch events carry a `site` — a per-method probe ordinal.
Sites on one line, in ascending order, correspond to the conditions on that line in source order,
because Java specifies left-to-right evaluation and `javac` preserves it. That is what separates the
two conditions in `if (k > 0) { if (k > 10) { … } }`, which share a line and would otherwise be
indistinguishable. A short-circuit condition owns as many consecutive sites as it has operands.

**Which arm ran.** Within one evaluation, the first branch that is *taken* names the arm, via the
line it jumps to; if none is taken, control fell through. Two qualifications, both learned from real
traces:

- A target on the condition's own line is uninformative, because a wholly one-line construct puts
  its arms there too. Fall-through semantics apply instead.
- Falling through enters the first arm only when the arm *follows* the condition. A `do-while` tests
  at the bottom, so falling through its condition leaves the loop.

**Which switch-arm ran.** The event's `key` names the source case directly; `arm: -1` is the default.

## Arm ranges span statements, not braces

`javac` attributes a jump past a block to that block's **closing brace**. A range covering the
braces therefore makes *leaving* an arm look like *entering* it — it reported every `catch` as having
run, and inflated `while` iteration counts. Ranges are the span of a block's statements.

## Overloads

The bytecode descriptor's parameter type names are matched against each source declaration's. Two
overloads distinguished only by a generic argument stay unresolved and report `sourceMissing`,
because bytecode erases them too — they are genuinely indistinguishable, not merely unhandled.

## Worked example

```java
package demo;
public class Demo {
  int total = 0;
  void step(int n) { total = total + n; }
  void hiccup(int n) { total = total - n; }
  void run(int limit) {
    for (int i = 0; i < limit; i++) {
      if (i == 37) { hiccup(i); } else { step(i); }
    }
  }
  public static void main(String[] a) { new Demo().run(100); }
}
```

`run`'s loop reports `iterations: 100` and `evaluations: 101` — the hundred-and-first test is what
ends the loop. Its hundred `passes` each carry the nested `if`'s own outcome, `then` on the
thirty-eighth and `else` on the rest, which is what lets [`trace-fold`](trace-fold.md) collapse them
into three runs.
