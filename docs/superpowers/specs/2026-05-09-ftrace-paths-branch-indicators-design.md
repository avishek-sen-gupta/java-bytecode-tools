# ftrace-src-flat-paths: Branch Condition Indicators

Supersedes nothing; extends the [ftrace-src-flat-paths design](2026-05-09-ftrace-paths-design.md).

## Goal

When a path traverses a branch block (if/switch), annotate the step with whether the condition evaluated to True or False to reach the next block. This tells an LLM which branch was taken at each decision point.

## Data Available in CFG

- `RawBlock.branchCondition: str` — condition text (e.g., `"order != null"`)
- `RawStmt.branch: str` — condition text on the statement
- `RawBlockEdge.label: str` — `"T"` or `"F"` for branch edges, absent for unconditional edges

## Approach

**Post-processing on block paths (Approach 2).** DFS and core path enumeration stay untouched. After block-ID paths are computed, walk consecutive block pairs and look up the edge label from a `(fromBlock, toBlock) -> label` index. Attach the label to the last step of the branching block.

## Edge-Label Index

```python
def _build_edge_label_index(edges: list[RawBlockEdge]) -> dict[tuple[str, str], str]:
    """Map (fromBlock, toBlock) -> "True"/"False" for labeled edges."""
```

Maps `"T"` to `"True"` and `"F"` to `"False"`. Unlabeled edges are not included in the index.

## Output Format

Branch steps get an extra `branchOutcome` field:

```json
{"line": 18, "class": "com.example.Svc", "source": "if (order != null) {", "branchOutcome": "True"}
```

Non-branch steps have no `branchOutcome` key (absent, not null).

## Changes by File

### `ftrace_src_flat_paths_assemble.py`

- Add `_build_edge_label_index(edges)` helper.
- `_enrich_steps`: accept edge-label index and block path; after building step dicts, annotate the last step of each block that has a labeled outgoing edge to the next block in the path.
- `assemble_intra_paths`: build edge-label index, pass to `_enrich_steps`.
- `_collect_inter_steps`: same edge-label annotation logic; for child recursion, build child's own edge-label index.
- `assemble_inter_paths`: build edge-label index, pass through.

### `ftrace_src_flat_paths_core.py`

No changes. DFS remains pure block-path enumeration.

### `ftrace_source.py`

No changes.

## Testing

- Intra-procedural: branch step gets `"True"` or `"False"`, non-branch steps have no `branchOutcome` key.
- Diamond CFG: two paths through a branch, one True and one False.
- Inter-procedural: branch in child method gets annotated.
- Existing tests: must continue to pass (non-branch CFGs produce steps without `branchOutcome`).
- Immutability: input CFG not mutated.

## Error Handling

- Edge with no label → no `branchOutcome` on the step (graceful, no error).
- Block path with single block (sink = source) → no consecutive pair to check, no annotation.
