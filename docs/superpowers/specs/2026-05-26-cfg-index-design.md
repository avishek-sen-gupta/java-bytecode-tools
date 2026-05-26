# cfg-index Design

## Context

`xtrace` (Java) is a coupled tool: it extracts bytecode CFGs **and** applies rooting, DFS discovery,
and filtering in a single pass. This means every consumer must commit to an entry point upfront, and
the topology decisions live in Java where they're hard to iterate on.

`cfg-index` decouples these concerns:

- **Java extracts** — builds a full MethodCFG for every method in the program, stored flat in
  `refIndex`. No entry point, no filter, no DFS.
- **Python reasons** — a new `cfg-root` tool does what `xtrace` used to do at the topology level:
  picks a root, walks the ref graph, and produces the familiar `{ trace, refIndex }` envelope that
  `xtrace-slice` already consumes unchanged.

`xtrace` (Java) is eventually retired. `cfg-index` + `cfg-root` replace it end-to-end.

---

## Pipeline

```
bytecode ... cfg-index --call-graph cg.json --cfg-output all.json
                         ↓
         all.json  →  { refIndex: { "<sig>": MethodCFG, ... } }   (no trace)
                         ↓
cfg-root --input all.json --from com.example.Foo --from-method bar --output rooted.json
                         ↓
         rooted.json  →  { trace: MethodCFG, refIndex: { ... } }   (same as xtrace today)
                         ↓
xtrace-slice  (unchanged)
```

---

## Component 1: `cfg-index` (Java)

### Responsibility

Enumerate every method with a body in the project, build its block-level CFG, attach callee
ref leaves, and write all entries into a flat `refIndex`. No DFS, no rooting, no filtering.

### CLI

```
bytecode <classpath> cfg-index
    --call-graph <path>    [required] Call graph JSON produced by buildcg
    --cfg-output  <path>   [required] Output file path
```

No `--from`, no `--from-method`, no `--from-line`, no `--filter`.

### Output schema

```json
{
  "refIndex": {
    "<com.example.Foo: void bar()>": {
      "class": "com.example.Foo",
      "method": "bar",
      "methodSignature": "<com.example.Foo: void bar()>",
      "lineStart": 10,
      "lineEnd": 30,
      "sourceLineCount": 21,
      "sourceTrace": [...],
      "blocks": [...],
      "edges": [...],
      "traps": [...],
      "children": [
        { "ref": true, "class": "...", "method": "...", "methodSignature": "...", "callSiteLine": 15 }
      ]
    },
    ...
  }
}
```

No `trace` field. Every callee in `children` is `ref: true` — cycle detection is deferred to
`expand_refs` in Python (which already handles it via the `path` frozenset).

### Implementation

Reuse `ForwardTracer.buildMethodCFG` and `buildBlockTrace`. Build a synthetic `DiscoveryResult`:

1. Index all project methods with bodies into `sigToMethod`.
2. Load call graph → `calleeProvider`.
3. For each `sig` in `sigToMethod`, build a callee entry list: callees in `sigToMethod` → `NORMAL`;
   callees not in `sigToMethod` → `FILTERED`. No cycle classification — ref leaves in the output
   are all `ref: true` regardless.
4. Call `buildMethodCFG(sig, sigToMethod, discovery)` for each sig.
5. Write `{ "refIndex": { sig: result, ... } }`.

New file: `CfgIndexCommand.java`. Register in `CLI.java`.

### No stmt-ast sidecar

`cfg-index` does not emit a stmt-ast sidecar. That concern belongs to a later pipeline stage
if needed.

---

## Component 2: `cfg-root` (Python)

### Responsibility

Given `cfg-index` output, pick a root method, do a DFS over the ref graph already embedded in
`children`, and produce `{ trace, refIndex }` — identical to `xtrace` output so `xtrace-slice`
needs no changes.

### CLI

```
cfg-root --input all.json
         --from  com.example.Foo
         [--from-method bar | --from-line N]
         --output rooted.json
```

`--from` is required. `--from-method` and `--from-line` are mutually exclusive; one is required.

### Algorithm

```
1. Load refIndex from input.
2. Find root: scan refIndex for entry where class == --from AND
   (method == --from-method  OR  lineStart <= --from-line <= lineEnd).
3. DFS from root following children where ref == True, looking each up in refIndex.
   Collect all visited signatures into reachable_sigs.
4. trace    = refIndex[root_sig]   (with fromClass / fromLine metadata added)
5. scoped_refIndex = { sig: refIndex[sig] for sig in reachable_sigs - {root_sig} }
6. Output: { "trace": trace, "refIndex": scoped_refIndex }
```

Step 3 stops at a ref child if its sig is not in the full refIndex (external method) or if it was
already visited (no re-expansion needed; cycle-safety at expand_refs time is handled by Python).

### Output

Identical to `xtrace` envelope. `xtrace-slice` consumes it without any changes.

New file: `cfg_root.py`. Registered as `cfg-root` in `pyproject.toml`.

---

## What does NOT change

- `xtrace-slice` — zero changes. It already reads `{ trace, refIndex }`.
- `ForwardTracer.buildMethodCFG` and `buildBlockTrace` — reused as-is.
- `ftrace_types.py` — `MethodCFG` TypedDict already covers this schema.
- All downstream tools (ftrace-semantic, ftrace-to-dot, prolog-emit, etc.) — unchanged.

---

## Testing

### Java (`CfgIndexCommand`)

Integration test (`CfgIndexCommandIntegrationTest`):
- Run `cfg-index` against the test-fixtures compiled classes.
- Assert output has no `trace` key.
- Assert `refIndex` contains expected method signatures.
- Assert each entry has `blocks`, `edges`, `traps`, `children`.
- Assert at least one entry has non-empty `children` with `ref: true` leaves.

### Python (`cfg_root.py`)

Unit tests (`test_cfg_root.py`, TDD):
- `test_finds_root_by_method_name` — DFS starts from correct entry.
- `test_finds_root_by_line` — line-range lookup works.
- `test_scoped_ref_index_excludes_root` — root not duplicated in refIndex.
- `test_scoped_ref_index_limited_to_reachable` — unreachable methods excluded.
- `test_root_not_found_exits` — missing root → non-zero exit.
- `test_does_not_mutate_input` — input refIndex unchanged.

### E2E

Add `test_cfg_index_and_root.sh` to `test-fixtures/tests/`:
- Run `cfg-index` → `all.json`.
- Run `cfg-root --from ... --from-method ...` → `rooted.json`.
- Pipe `rooted.json` through existing `xtrace-slice` and assert the output matches the
  equivalent `xtrace` → `xtrace-slice` pipeline output for the same entry point.

---

## Deprecation path

Once `cfg-index` + `cfg-root` are stable and E2E-verified:

1. Mark `xtrace` (Java) as deprecated in its `@Command` description.
2. Remove `xtrace` in a follow-up commit once no E2E tests reference it.
