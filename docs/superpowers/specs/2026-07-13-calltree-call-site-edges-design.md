# calltree: One Edge Per Invoke Statement — Design

**Date:** 2026-07-13
**Status:** Approved for planning
**Follows:** `2026-07-13-call-site-identity-is-the-statement-design.md` (which fixed `cfg-index`)

## The root cause, stated once

SootUp hands us a call site already formed. `CallGraph.Call` carries **both**
`getTargetMethodSignature()` and `getInvokableStmt()` — a target paired with the statement that
invokes it. That pair *is* a call site.

Every bug in this saga came from discarding the statement and re-deriving something else from it:

| bug | what was discarded | cost |
|---|---|---|
| `(callee, line)` identity in `cfg-index` | the statement | 7,906 call sites collapsed |
| `findBlockForLine` | the statement | drilldown edges on guessed blocks |
| `line <= 0` guard | the statement (line was identity) | 1,142 call sites dropped |
| `first_line` reading `value[0]` | sort-by-line was incidental | 14,039 wrong lines |

`cfg-index` is fixed. `calltree` is not. **This is the same bug in the other tool.**

## The bug in calltree

`build_graph` iterates `cg["callees"]`:

```python
for callee in cg.get(sig, []):     # cg == cg_data["callees"]
```

`callees` is **deduplicated** — one entry per distinct `(caller, callee)` pair. So calltree
*structurally cannot* emit more than one edge per pair, whatever `callSiteLine` says. Fixing
`first_line` (commit `66c49d7`) made the line correct; it did nothing about the missing edges.

Meanwhile `callsites[caller][callee]` is a **list of call sites**, one per invoke statement, and has
been since the buildcg change. **The data is already there. calltree iterates the wrong map.**

Two parallel views of one fact, one deduped and one not, that inevitably drifted.

Measured on jdtcore: **96,095 pairs → 169,928 call sites (1.77×)**. Worst single pair:
`DefaultCodeFormatterOptions.getMap() -> Map.put()`, **243 call sites**.

## Design

### 1. `build_graph` iterates call sites, not callees

One edge per invoke statement. Each edge carries its own `callSiteLine` and a new
`callSiteStmtId` — the same identity `cfg-index` and the DuckDB `invocation` table already use.

```diff
  "calls": [
-   {"from": A, "to": B, "callSiteLine": 1639}
+   {"from": A, "to": B, "callSiteLine": 1639, "callSiteStmtId": "<A: ...>#s22"},
+   {"from": A, "to": B, "callSiteLine": 1808, "callSiteStmtId": "<A: ...>#s308"},
+   {"from": A, "to": B, "callSiteLine": 1849, "callSiteStmtId": "<A: ...>#s127"},
+   {"from": A, "to": B, "callSiteLine": 1881, "callSiteStmtId": "<A: ...>#s173"}
  ]
```

`callSiteStmtId` is **omitted** when the statement is unreachable (has no id), matching cfg-index.

**The `visited` set stays keyed on the callee signature.** Recursion is per *method*, not per call
site — four call sites into the same callee must not walk that callee's subtree four times. This is
the single most important detail in this design: get it wrong and jdtcore explodes.

### 2. `first_line` is deleted

`callsite_compat.first_line` exists solely to squeeze a list of call sites into the one slot a
collapsed edge model has. Once the edge model is per-statement there is no such slot. Deleting it is
the point of the change; keeping it would mean the collapse still lives somewhere.

### 3. Consumers

Only **five** files consume calltree's `{nodes, calls}` schema. The xtrace/prolog/cfg-root family
operates on the MethodCFG tree, which already carries per-statement children — untouched.

| file | change |
|---|---|
| `calltree.py` | `build_graph` + `build_frames_graph` iterate call sites; emit `callSiteStmtId` |
| `calltree_print.py` | **group duplicate-callee siblings into one subtree**, annotated with its call-site lines. Today it renders the callee's whole subtree once per edge, compounding with depth (16× at depth 2, 243× on the worst pair). Without this the ASCII tree is unusable. |
| `frames_print.py` | `_callsite_for` looks the line up by `(caller, callee)`; with N edges per pair every chain would print the same line. It must carry the line from the edge instance actually walked. |
| `db_index/calltree_loader.py` | `load_callsites` returns a per-invocation list of `{stmtId, line}`, not `MIN(line)`. `load_callees` must **dedup** (it appends per invocation row today, while the JSON `callees` is deduped — the two backends already disagree, and `MIN(line)` was masking it). |
| `db_index/compare_calltrees.py` | diff on `(from, to, callSiteStmtId)`, not `(from, to)`. Today it dedups to pairs, so it would report "no change" on a change that is *entirely about call-site cardinality* — the tool whose job is catching divergence is blind to this exact class of it. |

`calltree_to_dot.py` dedups to a `frozenset` deliberately for rendering — correct, no change.
`jspmap.py` and `db_fw_calltree.py` call `build_graph` directly and inherit the fix.

## Verification gate

The lesson from the last change: **a gate that shares the code's assumption confirms anything.** The
old gate compared `(caller, target, line)` — the same broken identity — and reported 161,821 =
161,821 while 7,906 call sites vanished. My replacement compared `(caller, target, stmtId)` and was
structurally blind to a corrupted `line` field, which is how 14,039 wrong lines shipped.

So the gate asserts on **every field**, against SootUp as ground truth:

1. calltree's edge multiset equals the ground-truth `(caller, target, stmtId)` multiset — expect
   **169,928** call sites where the old model gave 96,095 pairs.
2. Every edge's `callSiteLine` equals the line of *its own* statement — not the minimum, not the
   first. This is the assertion the collapsed model could not make.
3. Node count and reachability are **unchanged** — this fixes edges, not the call graph.
4. No path explosion: `visited` still keyed per method; runtime within 2× of baseline.
5. JSON and DuckDB backends produce identical `calls` lists on the same corpus.

## Test fixtures

The original bug survived because **no fixture called the same callee twice** and **no fixture had a
loop**. `CallSiteFixture` now has both. Tests must exercise them *through calltree*, which today
nothing does — its E2E assertions are `length > 0`, which cannot see a collapse.

- a callee invoked 4× from one caller yields **4 edges**, with 4 distinct `callSiteStmtId`s
- those 4 edges do **not** cause the callee's subtree to be walked 4 times (`visited` guard)
- `calltree_print` renders that callee **once**, annotated with 4 lines
- JSON and DB backends agree edge-for-edge

## Non-goals

- buildcg's `callsites` schema. It already carries every call site; only the *consumer* iterates the
  wrong map. No further churn to a schema that just changed.
- The `callees`/`callsites` duality itself. `callees` is a legitimate reachability view. Deduping
  `load_callees` to match the JSON is in scope; unifying the two maps is not.
