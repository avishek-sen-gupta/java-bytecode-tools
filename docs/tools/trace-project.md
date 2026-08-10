# trace-project — Invocation Tree onto Source CFG Blocks

Takes a [`trace-walk`](trace-walk.md) invocation tree and resolves each invocation's line steps onto the blocks of that method's source CFG, built by [`java-src-cfg`](java-src-cfg.md). Every invocation gains a `visited` block sequence and a `decisions` list saying which if-arm ran, which switch-arm, and how many times each loop body executed.

**Invocation:** `uv run --project python trace-project --input walk.json --source-dir src [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | `trace-walk` output JSON (stdin if omitted) |
| `--source-dir <dir>` | one of | Root of a Java source tree (repeatable for multi-module projects) |
| `--source-root <dir>` | one of | Project root to search for source directories (repeatable) |
| `--source-pattern <glob>` | no | Glob for source-root discovery (default `src/main/java`) |
| `--output <file>` | no | Write the projected JSON to file (writes stdout if omitted) |

At least one of `--source-dir` or `--source-root` is required. Discovery follows the same conventions as [`xtrace-source-enrich`](xtrace-source-enrich.md).

## Input

A `trace-walk` invocation tree, plus the `.java` sources the trace was compiled from. The class must be compiled with `javac -g` (or at least `-g:lines`) so the agent emits line steps at all.

A CFG is built per distinct `(cls, method, desc)` in the walk, callees included. The source file is located by the class's package path first (`demo.Demo` → `demo/Demo.java` under each source dir), falling back to the walk's `sources` map, which records only a bare file name.

## Output Schema

The walk, with three fields added to every invocation (`decisions` itself carrying `passes` per construct) and a `block` added to every body item:

```json
{
  "method": {"cls": "demo.Demo", "method": "run", "desc": "(I)V"},
  "exitKind": "normal",
  "body": [{"what": "step", "line": 7, "site": 0, "block": "B3"}],
  "visited": ["B3", "B2", "B4", "B3", "B2", "B3", ""],
  "cfgMissing": false,
  "decisions": [
    {"kind": "loop:for", "line": 6, "taken": ["header", "body"], "iterations": 5,
     "passes": [
       {"items": [1, 2],
        "decisions": [{"kind": "if", "line": 7, "taken": ["then"], "iterations": 0,
                       "passes": [], "children": []}]},
       {"items": [4, 5],
        "decisions": [{"kind": "if", "line": 7, "taken": [], "iterations": 0,
                       "passes": [], "children": []}]},
       "…three more…"
     ],
     "children": [{"kind": "if", "line": 7, "taken": ["then"], "iterations": 0,
                   "passes": [], "children": []}]}
  ]
}
```

- `block` — on every body item, the block that item resolved to, or `""` when it could not be resolved (and on every item when `cfgMissing`). One entry per item, so a callee can be attributed to the loop pass it ran in. It is **not** the same sequence as `visited`: a branch whose destination reports a line the condition block does not records that destination here but not in `visited`, because the step that lands there already records it and counting both would inflate the loop's iteration count. Both sequences are derived from one resolution pass, so they cannot drift apart.
- `visited` — the blocks execution passed through, in order. Every `step` in `body` contributes one entry; a `call` or a `branch` contributes one too when it identifies a block the steps alone did not reach, so a block can appear twice when two kinds of evidence name it.
- `decisions` — one entry per construct in the CFG's `structure` tree, nesting preserved. `taken` lists the construct's role names (`then`, `else`, `arm:0`, `header`, `body`, `exit`, …) whose entry block appears in `visited`, in the order the structure declares them, not the order they were visited. `iterations` counts how many times the loop's **body** executed — occurrences of the `body` role's entry block in `visited` — and is `0` for anything without a `body` role. It is deliberately **fewer than the number of condition evaluations**: a loop tests its condition once more than it runs its body, and that final evaluation is what ends the loop, so it belongs to no iteration. An empty `taken` means the construct did not run — see below on why it never means "could not tell".
- `passes` — one entry per execution of the loop's body, each an object with `decisions` (the constructs nested in that loop, **for that pass alone**) and `items` (the indices into this invocation's `body` of the items that ran in that pass). Empty for a construct with no `body` role. `len(passes) == iterations` by construction: both come from the same segmentation, not from two computations that happen to agree. The condition evaluation that ends the loop belongs to no pass.

### `passes` says what each iteration did, which the aggregate cannot

`taken` is a union over the whole invocation, so a nested `if` that ran on some iterations and not others collapses to `["then"]` — indistinguishable from an arm that ran on every one. `passes` keeps them apart by segmenting the resolved body: a pass opens at the body's entry block and closes where the loop is re-tested (the `header` role) or left (the `exit` role), or at the last item that ran. Nested constructs are then evaluated against exactly the items that executed during that pass, so a loop inside a loop is segmented within its enclosing pass.

A pass does **not** close at the next appearance of the body's entry block, because one pass can visit that block more than once — a step and a call on the same source line both name it — and counting each as an iteration reports twice as many as ran.

### `items` are indices, not copies

A pass names its body items by index so that no item is duplicated and a consumer can reach the whole item — a call's `callees` included — without the projection inlining it. The indices address this invocation's `body`, which has one entry per item; they cannot be read against `visited`, which drops the items that were resolved but not counted.
- `cfgMissing` — `true` when no CFG could be built. The invocation is still emitted, with `visited: []` and `decisions: []`: a missing CFG must not delete evidence that the method ran. A CFG is missing when the source file cannot be found, or when the name is overloaded — a bytecode descriptor cannot be matched to a source declaration, and projecting onto the wrong overload is worse than reporting nothing.

### Steps resolve by following CFG successors, not by a line lookup

Several blocks can legitimately report the same source line: `java-src-cfg` splits short-circuit operands and ternaries into their own blocks, a loop header shares its line with the condition it tests, and a one-line `if (c) { f(); }` puts the condition and the body on one line. A global `line -> block` map is therefore not a function, and picking any match would claim a block ran when it did not.

Resolution instead walks from the block execution is currently in: if that block reports the line, the cursor stays; otherwise the nearest successor reporting it (breadth-first, edges in declaration order) is taken. Only reachable candidates are considered, and a loop's revisit of its header falls out naturally.

### Branch events settle every arm, without assuming a jump polarity

Line steps alone cannot separate blocks that share a source line, and `if (i % 2 == 0) { add(i); }` written on one line puts the condition and the arm on line 7. A `call` event names the invoked method and picks the arm out when the arm calls something. When it calls nothing, the `branch` event does it.

A branch event carries `taken` and `targetLine`: the source line control reaches when the jump is taken. `taken: true` means execution arrived at `targetLine`, `taken: false` means it went to the condition block's other successor. The projection then moves its cursor to that successor and records it, so an arm with no line events of its own is still observed.

The target line is read rather than inferred from the edge labels because javac's polarity is construct-dependent: an `if` jumps *past* its guarded block, while `do { … } while (c)` jumps *back into* it. Any fixed rule is backwards for one of them, and getting it backwards silently swaps every arm in the output.

Branch events are only emitted under `-Dlogging.agent.branch=true`. **Capture with that flag whenever a construct's arms share a source line and contain no call** — it is the only evidence that resolves them.

### Branch capture is required, not optional

Where a construct's arms share a source line — `if (c) { f(); }` — only branch events settle which ran. `-Dlogging.agent.trace=true` implies branch capture, so a trace produced for this pipeline carries them. A trace captured with branch mode explicitly disabled cannot answer, so it is **rejected**:

```
trace carries no branch events; re-run the agent with -Dlogging.agent.branch=true
```

There is no third state in the output. A deterministic program traced against its own source has a determinate answer for every construct; if the tool cannot produce one, the input was incomplete, and saying so is more useful than a field describing the hole. `taken: []` therefore has exactly one meaning: the construct did not run.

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
uv run --project python trace-project --input walk.json --source-dir "$WORK" --output projected.json
# 3/4 methods resolved, 1 missing a CFG, 2 steps unresolved
```

`run`'s steps are `[6, 7, 6, 7, 6, 7, 6, 7, 6, 7, 6, 9]` and project to:

```
visited   ['B3', 'B2', 'B4', 'B4', 'B3', 'B2', 'B5', 'B3', 'B2', 'B4', 'B4', 'B3',
           'B2', 'B5', 'B3', 'B2', 'B4', 'B4', 'B3', '']
decisions loop:for@6  taken=[header, body]  iterations=5
            if@7      taken=[then]          iterations=0
passes    decisions [['then'], [], ['then'], [], ['then']]
          items     one index range per pass, into `body`
```

Four things in that output are worth reading carefully.

**`iterations` is 5, not 6.** The body ran five times, once per value of `i`. The header `i < limit` was evaluated *six* times — once per iteration plus once more to fail the test and end the loop — and the trace shows that: `javac` attributes both the condition and the `i++` update to line 6, and the agent emits one step per line change, so there are exactly six line-6 steps. `iterations` reports body executions, so it is one fewer.

**The `if` reports `taken: ["then"]` from the call events, not the steps.** The condition `i % 2 == 0` and the body `add(i)` are both line 7, so the line-7 steps all resolve to the condition block and `B4` would never appear. The trace also carries a `call` naming `add` on exactly the three iterations the arm ran, and only `B4`'s source text invokes `add`. Had the arm called nothing, `-Dlogging.agent.branch=true` would have supplied the same answer from the branch events.

**The per-pass decisions alternate, and `taken` cannot.** The arm ran on `i = 0, 2, 4` and not on `1, 3`, which is exactly `[['then'], [], ['then'], [], ['then']]`. The aggregate `taken=[then]` says only that it ran at some point. Changing the condition to `i % 2 == 1` and re-running the same pipeline inverts the list to `[[], ['then'], [], ['then'], []]`, five passes either way.

**The trailing `""` is the implicit `return`.** `javac` attributes a method's implicit return to its closing brace (line 9 for `run`, line 14 for `main`), but `java-src-cfg` emits no statement there — there is no `return_statement` in the source. Both unresolved steps in the summary above are exactly this. `Demo.<init>` is the one missing CFG: the class declares no constructor, so there is no source declaration to build one from.
