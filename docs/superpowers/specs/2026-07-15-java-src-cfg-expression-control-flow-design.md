# java-src-cfg: Control Flow Inside Expressions — Design

**Date:** 2026-07-15
**Status:** Approved for planning

## Problem

`java-src-cfg` builds an intraprocedural CFG from Java source via tree-sitter. It models control flow
that appears as a **statement** (`if`, loops, `switch`, `try`, labelled jumps) and is blind to control
flow that lives inside an **expression**.

All of this was measured, not inferred:

| construct | result today |
|---|---|
| `return n > 0 ? pos() : neg();` | **1 block, 0 edges** |
| `return a(n) && b(n);` | **1 block, 0 edges** |
| `return switch (o) { ... };` | **1 block, 0 edges** |
| `String r = switch (o) { ... };` | 6 blocks, 7 edges — works |
| `if (switch (o) {...})` | `T`/`F` only; the switch's cases are invisible |
| `(switch(o){...}) + (switch(o){...})` | only the **first** switch is expanded |

### The two of these that are not merely incomplete, but WRONG

A missing edge produces a smaller CFG. **A ternary or a short-circuit produces a FALSE one.**

```java
return n > 0 ? pos() : neg();
```
emits a single block containing both `pos()` and `neg()`. Any consumer asking *"is `neg()` called on
this path?"* is told **yes**. It is not a gap in the answer; it is the wrong answer. The same holds for
`a() && b()`, where `b()` is asserted to run unconditionally.

Everything else on the list yields a CFG that is too small. These two yield one that lies.

## Root cause: one bug, wearing five hats

The dispatch in `_build_stmts` handles `if`/loops/`switch`/`try`/jumps explicitly and sends everything
else to a fall-through `else`, which calls `_find_nested_switch_expr` — a **single-shot lookup for one
node type, wired into exactly one branch of the dispatch.**

That explains every row above:

- `return switch` fails because `return_statement` is dispatched **before** the `else`, so the lookup
  never runs (dispatch-order bug).
- `if (switch ...)` fails because a condition is passed to `_add_stmt`, not to the switch builder.
- Only the first switch expands because the lookup returns a single node.
- Ternary and `&&`/`||` fail because they were never in the lookup at all.

So this is not five fixes. It is one mechanism, generalised.

## Design

Replace `_find_nested_switch_expr` with two mutually-recursive builders.

### 1. `_expand_value(node, entry, ctx) -> list[str]` — VALUE position

For a branching subexpression in value position (inside a `return`, an assignment, an argument).
Builds a diamond and returns its join block. Handles the ternary, `&&`/`||`, and switch expressions;
recurses for nesting; expands **every** branching subexpression in a statement, in **source order**
(which is Java's evaluation order).

```
c ? a : b        [c] --T--> [a] --.
                     --F--> [b] --+--> join

a && b           [a] --T--> [b] ---> join        b runs only if a is true
                     --F-----------> join        <- the F edge SKIPS b. That is the fact we are recording.

a || b           [a] --F--> [b] ---> join
                     --T-----------> join
```

The short-circuit `F` edge that **skips the RHS block** is the entire point: it is what tells a
consumer that `b()` may not execute.

### 2. `_build_condition(node, entry, true_target, false_target, ctx)` — CONDITION position

For `if` / `while` / `for` / `do` conditions. The classic control-flow translation of boolean
expressions (Dragon Book "B.true / B.false"), which **fuses** the short-circuit into the branch
instead of materialising a value and then testing it:

```
if (a && b) X else Y

    [a] --T--> [b] --T--> X
        --F--> Y   [b] --F--> Y
```

- `a && b` — build `a` with `false_target` unchanged and `true` going to a fresh block for `b`.
- `a || b` — mirror image.
- `!a` — swap the targets.
- anything else — call `_expand_value` first (so `if (c ? a : b)` becomes a diamond, then a test),
  then emit the leaf test block with its `T`/`F` edges.

**Why fuse rather than value-then-test:** it is the shape javac emits, so the source CFG agrees with
the bytecode CFG that `buildcg`/SootUp see; and it avoids a redundant extra test block on
`if (x != null && x.foo())` — the most common compound condition in Java, and precisely the one where
short-circuit matters (it is a null guard).

This is an internal choice in the builder. The output schema (blocks + edges) is unchanged, so it can
be swapped for value-then-test later by rewriting one function. Nothing downstream bakes it in.

### 3. Statement text placement

Follow the precedent the existing switch handling already sets: the branching subexpression is built
first, and the **enclosing statement's text lands in the join block**. Arm blocks carry the arm's own
text — otherwise the arms are empty and you cannot see which call happens on which path, which is the
whole reason for the change. `_stmt_text` already truncates to the first source line, so the
duplication is minimal.

## THE TRAP: loop conditions are re-evaluated every iteration

`while (a() ? b() : c())` — the ternary is evaluated on **every** iteration.

If the expansion is hoisted **before** the loop header, the CFG says it happens once. That graph is
well-formed, renders fine, and is **wrong** — the failure is silent.

The expansion blocks must sit **inside** the loop, and **the back edge must target the start of the
expansion, not the test.** This does not arise for `if`, `return`, or a local declaration, which is
why the loop-condition wiring lands last, after the safe cases are in.

`do { } while (cond)` has the same requirement on its condition block.

## Scope: five increments

Each is independently committable and leaves the tool strictly better.

| # | change | fixes |
|---|---|---|
| 1 | `_expand_value` replaces `_find_nested_switch_expr`, wired where it already lives (the `else` branch). Switch expressions only — no new node types. | multiple switch exprs per statement |
| 2 | Wire `_expand_value` into `return` / `throw` before the jump. | `return switch (...)` |
| 3 | Add the ternary to `_expand_value`. | ternary — **the false-path bug** |
| 4 | Add `&&` / `\|\|` to `_expand_value` (value position). | short-circuit — **the false-path bug** |
| 5 | `_build_condition` wired into `if` / `while` / `for` / `do`. | switch/ternary in a condition; fuses short-circuit |

Steps 1–2 are plumbing with no new semantics. Steps 3–4 remove the two false-path bugs. Step 5 carries
the loop-condition trap and goes last.

## Not in scope

**Lambdas, anonymous inner classes, and method references** are also invisible today (`xs.forEach(x ->
{ for (...) { if (...) continue; } })` yields **1 block, 0 edges**). They are deliberately excluded:
a lambda body is **deferred** — it does not execute at the point it appears, and may run zero or many
times. Inlining it into the enclosing method's CFG would be a *new* false-path bug, exactly the kind
this spec removes. The honest model is a separate CFG per lambda body (as SootUp treats it, a
synthetic method), which is a different design and deserves its own spec.

Implicit runtime exceptions (NPE, divide-by-zero, array index) remain unmodelled, as today.

## Verification

**Correctness — the two false-path bugs specifically.** For `return n > 0 ? pos() : neg();` assert
there is **no block containing both `pos()` and `neg()`** — that is the bug, stated directly. Assert
`pos()` and `neg()` are on *different* paths from the condition. Likewise for `a() && b()`: assert an
edge from `a()`'s block that **skips** `b()`'s block.

**Loop re-evaluation.** For `while (a() ? b() : c())`, assert the back edge targets the **start of the
expansion**, so the ternary is inside the loop. A test that only checks "the ternary produced blocks"
would pass on the hoisted, wrong CFG — it must assert the back edge's target.

**Every gap in the table above** gets a test asserting the block/edge count it should now produce, and
each must be shown to FAIL before its step lands.

**No regression.** The full existing `test_java_src_cfg.py` suite must pass — labelled break/continue,
`synchronized`, `finally` unwinding, try-with-resources, colon and arrow switch, guarded patterns.
Those all work today and must keep working.

**MEASURE THE BLOWUP — do not assume it is acceptable.** After step 5, `if (x != null && x.foo())`
goes from one block to a diamond. Compound conditions are everywhere. Run the tool across a real
corpus of Java source before and after, and report total block and edge counts and the worst-case
method. If the growth makes cfg-ui unusable, that is a finding to bring back, not something to
discover after merge.

## Consumers

`java_src_cfg_to_dot.py`, `ui/cfg_dot.py`, `ui/cfg_server.py` all consume blocks and edges
generically, so more of them is structurally safe — the output schema does not change. The visible
effect is denser graphs in cfg-ui.
