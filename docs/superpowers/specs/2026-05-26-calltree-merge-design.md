# Calltree Merge Design

**Date:** 2026-05-26

## Goal

Merge `fw_calltree.py` and `rev_calltree.py` into a single `calltree.py` with a unified CLI,
replacing the `fw-calltree` and `rev-calltree` entry points with a single `calltree` command.
Also fixes a latent bug in `fw_calltree.py` where `_node_entry` read the wrong field names from JSON.

## Background

Both tools consume the same `callgraph.json` input and produce the same `{nodes, calls, metadata}`
output schema. They share `extract_class`, `extract_method`, and `_node_entry` helpers (duplicated).
The merge follows the same pattern as `xtrace-slice`, which consolidated three separate ftrace tools.

`rev_calltree.py` identified target methods by source line number (`--to-line`, `--from-line`).
This is awkward — method names are a better interface and consistent with the forward tool.

`fw_calltree.py` has a latent bug: `_node_entry` reads `lineStart`/`lineEnd` (camelCase) from
`methodLines`, but `BaseCommand.java` serializes with `PropertyNamingStrategies.SNAKE_CASE`, so
the actual JSON keys are `line_start`/`line_end`. Nodes emitted by `fw-calltree` always have
`lineStart=0`, `lineEnd=0`, `sourceLineCount=1` when processing real callgraph files.

## Output contract (unchanged)

```
{nodes, calls, metadata}

nodes     dict[sig, node]        sig → {node_type, class, method, methodSignature,
                                         lineStart?, lineEnd?, sourceLineCount?}
calls     list[edge]             {from, to, edge_info, callSiteLine?, cycle?, filtered?}
metadata  dict                   tool, + mode-specific fields (see below)
```

Written to stdout (or `--output` file) as JSON.

## Architecture

### Three modes

| `--from` | `--to` | Algorithm |
|----------|--------|-----------|
| ✓ | | Forward DFS from entry; pattern-filtered |
| | ✓ | Backward BFS from target → enumerate chains |
| ✓ | ✓ | Backward BFS from `--to` for reachable set; forward DFS from `--from` constrained to that set |

Mode is determined by which args are supplied:
- `--to-class` present → backward mode (either `--to`-only or `--from+--to`)
- `--to-class` absent → forward mode (requires `--from-class` + `--from-method`)

### Forward-only (`--from` without `--to`)

`build_graph` DFS unchanged from `fw_calltree.py`. Pattern filter via `--pattern`.
Emits filtered and cycle edges as before.

### Backward-only (`--to` without `--from`)

Same algorithm as `rev_calltree.py`:
1. `find_target_sig(cls, method, all_sigs)` — method-name lookup replacing line-range scan
2. `build_reverse_map(callees)` → callers map
3. `bfs_backward(target_sig, callers_map, max_depth)` → reachable set
4. `enumerate_chains(target_sig, reachable, callees, max_chains)` → chains
5. `build_frames_graph(chains, callsites, method_lines)` → nodes, calls

`--max-chains` applies here only.

### Bidirectional (`--from` + `--to`)

1. `find_target_sig` for both `--from` and `--to` methods
2. `build_reverse_map` + `bfs_backward` from `--to` → backward-reachable set
3. `build_graph` forward DFS from `--from`, treating a node as in-scope only if it is in the
   backward-reachable set (in addition to matching `--pattern`)

This is more efficient than forward-then-prune: backward BFS from a specific target is typically
small; the constrained forward DFS then only explores relevant paths.
`enumerate_chains`/`build_frames_graph` are not used in this mode.

### Shared helpers

- `extract_class(sig)`, `extract_method(sig)` — identical in both tools, defined once
- `_node_entry(sig, method_lines)` — unified; reads `line_start`/`line_end` (snake_case, actual
  JSON format), writes `lineStart`/`lineEnd` to output node (camelCase, as downstream consumers
  expect). Fixes the latent bug in `fw_calltree.py`.

## CLI

```
calltree --callgraph PATH
         [--from-class FQCN --from-method NAME]
         [--to-class FQCN --to-method NAME]
         [--pattern REGEX]...
         [--max-depth N]
         [--max-chains N]
         [--output PATH]
```

| Arg | Default | Notes |
|-----|---------|-------|
| `--callgraph / -g` | required | replaces `--callgraph` (fw) and `--call-graph` (rev) |
| `--from-class` | | replaces `--class` (fw) and `--from-class` (rev) |
| `--from-method` | | replaces `--method` (fw); new for backward stop |
| `--to-class` | | replaces `--to-class` (rev); triggers backward mode |
| `--to-method` | | replaces `--to-line` (rev); method-name lookup |
| `--pattern` | `.*` | repeatable, ORed; applies to all modes |
| `--max-depth` | 0 (unlimited) in forward; 20 in backward | |
| `--max-chains` | 50 | backward-only mode only |
| `--output / -o` | stdout | replaces fw-only flag; now available in all modes |

## Metadata

| Mode | Fields |
|------|--------|
| Forward-only | `tool:"calltree"`, `entryClass`, `entryMethod`, `root` |
| Backward-only | `tool:"calltree"`, `toClass`, `toMethod` |
| Bidirectional | `tool:"calltree"`, `fromClass`, `fromMethod`, `toClass`, `toMethod` |

`tool` changes from `"rev-calltree"` to `"calltree"` for backward modes — E2E tests updated accordingly.

## Files changed

| File | Change |
|------|--------|
| `python/calltree.py` | Create — merged implementation |
| `python/fw_calltree.py` | Delete |
| `python/rev_calltree.py` | Delete |
| `python/pyproject.toml` | Replace `fw-calltree` + `rev-calltree` with `calltree = "calltree:main"` |
| `python/tests/test_calltree.py` | Create — merge of `test_fw_calltree.py` + `test_rev_calltree.py`; update imports; fix fw fixtures to use `line_start`/`line_end`; add tests for bidirectional mode |
| `python/tests/test_fw_calltree.py` | Delete |
| `python/tests/test_rev_calltree.py` | Delete |
| `test-fixtures/tests/test_frames_backward.sh` | `rev-calltree` → `calltree`; `--call-graph` → `--callgraph`; `--to-line` → `--to-method`; update `metadata.tool` assertion |
| `test-fixtures/tests/test_frames_bidirectional.sh` | Same renames; `--from-line` → `--from-method`; update metadata assertions |
| `test-fixtures/tests/test_full_pipeline.sh` | `fw-calltree` → `calltree`; `--class` → `--from-class`; `--method` → `--from-method` |
| `test-fixtures/tests/test_field_provenance.sh` | Same renames as full pipeline |
| `test-fixtures/tests/test_prolog_runner_e2e.sh` | Same renames as full pipeline |

## Tests

Acceptance criterion: all E2E tests pass after the change.

Unit tests in `test_calltree.py` cover:
- `build_graph`: all existing `test_fw_calltree.py` cases (import updated to `calltree`)
- `find_target_sig`: all existing `test_rev_calltree.py` cases (import updated to `calltree`)
- `build_reverse_map`, `bfs_backward`, `enumerate_chains`, `build_frames_graph`: all existing cases
- `_node_entry` bug fix: new test asserting `lineStart`/`lineEnd` are correctly populated when method_lines uses `line_start`/`line_end` keys
- Bidirectional mode: new test for `build_graph` with backward-reachable set as scope filter

## Known caveats

- The `--to`-only case still uses `enumerate_chains` with `--max-chains`. Large codebases with
  many callers of a hot method (e.g. a logging utility) may hit the chain limit.
- Backward BFS for the `--from+--to` case runs on the full callgraph. If the callgraph is large
  and `--to` has many callers, this BFS is still O(N+E) on the full graph. In practice this is fast.
- `--pattern` in backward-only mode filters chains: only chains containing at least one
  in-scope class are included. (Same semantics as forward mode's pattern filter.)
