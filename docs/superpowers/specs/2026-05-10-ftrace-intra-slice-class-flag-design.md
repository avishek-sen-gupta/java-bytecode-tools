# xtrace-intra-slice: Replace `--method` with `--class`

Supersedes nothing; modifies the CLI interface of `xtrace-intra-slice`.

## Goal

Replace the `--method` flag (which takes a full Soot method signature) with a `--class` flag (FQCN), matching the convention used by `ftrace-inter-slice` and `rev-calltree`. The method is identified by which method body in the trace tree contains the `--from-line`.

## Current Interface

```bash
xtrace-intra-slice \
  --method "<com.example.Svc: void processOrder(int)>" \
  --from-line 42 --to-line 78
```

Users must know the exact Soot signature format.

## New Interface

```bash
xtrace-intra-slice \
  --class com.example.Svc \
  --from-line 42 --to-line 78
```

The method is found by searching the trace tree for a node whose `class` matches and whose `[lineStart, lineEnd]` range contains `--from-line`.

## Lookup Strategy

Replace `_find_method(envelope, method_sig)` with `_find_method_by_class_and_line(envelope, class_name, from_line)`:

1. Get the trace root from the envelope.
2. DFS the trace tree (root + all children, recursively) for a node where:
   - `node["class"] == class_name`
   - `node["lineStart"] <= from_line <= node["lineEnd"]`
3. Return the first match, or exit with an error if none found.

This is the same pattern as `ftrace_inter_slice.find_subtree` + `matches`.

## `sliceParams` Output

Currently `sliceParams.method` stores the full signature. After the change:
- `sliceParams.method` continues to store the full `methodSignature` of the matched node (not the user-provided class name). Downstream tools that consume `sliceParams` are unaffected.

## Future Work: Overload Disambiguation

All tools that use `--class` + line-based lookup share the same overload ambiguity. A future cross-cutting change could add an optional `--method` name filter to narrow matches. Out of scope for this change.

## Changes by File

### `ftrace_intra_slice.py`

- **argparse**: Remove `--method` flag. Add `--class` flag (`dest="cls"`, `required=True`, `metavar="FQCN"`).
- **`_find_method`**: Rename to `_find_method_by_class_and_line(envelope, class_name, from_line)`. Search the trace tree using DFS for a node matching class + line containment. Return the node or exit with error.
- **`main()`**: Call `_find_method_by_class_and_line(envelope, args.cls, args.from_line)`. Derive `owning_class` from the matched node's `class` field (no longer from `class_from_signature`).
- **`class_from_signature`**: Keep — it may be used elsewhere or by downstream consumers.

### `tests/test_ftrace_intra_slice.py`

- Update any test that invokes via CLI args or calls `_find_method` directly.
- Add test: method found by class + line containment.
- Add test: error when class not found.
- Add test: error when line not in any method of the class.

### E2E tests

- Update any E2E test that calls `xtrace-intra-slice` with `--method` to use `--class` instead.

### README.md, CHEATSHEET.md

- Update `xtrace-intra-slice` usage examples to show `--class` instead of `--method`.

## Testing

- Class + line finds correct method in trace tree.
- Class not found → clear error message.
- Line not in any method of the class → clear error message.
- `sliceParams.method` still contains the full signature of the matched method.
- Existing slice logic (reachability intersection) unchanged — only the lookup changes.
- Immutability: input envelope not mutated.
