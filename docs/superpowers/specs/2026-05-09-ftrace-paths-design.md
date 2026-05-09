# ftrace-src-flat-paths: CFG Path Enumeration Tool

## Goal

Enumerate all source-to-sink paths through a sliced CFG and output them as sequences of `(line, class, source_text)` steps. Designed to feed an LLM for automated test generation — the LLM needs to understand what conditions and data to fulfill for each execution path.

## Input

Reads a SlicedTrace envelope (output of `ftrace-inter-slice` or `ftrace-intra-slice`):

```json
{
  "sliceParams": { "fromClass": "...", "fromLine": 10, "toClass": "...", "toLine": 30 },
  "trace": { "...MethodCFG..." },
  "refIndex": { "sig -> MethodCFG" }
}
```

Source and sink are determined from `sliceParams.fromLine` / `sliceParams.toLine`.

## CLI

```
ftrace-src-flat-paths --source-root ./project [--input file.json] [--output file.json]
ftrace-src-flat-paths --source-dir src/main/java [--source-dir src/other] [--input file.json] [--output file.json]
```

- `--source-root` and `--source-dir` are mutually exclusive (same pattern as `ast-emit`)
- `--source-root` auto-discovers source directories by scanning for `*/src/main/java`, `*/src`, `src/main/java`, `src`
- `--input` defaults to stdin, `--output` defaults to stdout
- No `--from`/`--to` flags — uses `sliceParams` from input envelope

## Algorithm

### Intra-slice (single method)

1. Find source blocks: blocks containing `sliceParams.fromLine`
2. Find sink blocks: blocks containing `sliceParams.toLine`
3. DFS from each source block, targeting sink blocks
4. Visit each block at most once per path (cycle handling)
5. For each complete path, collect `(line, class)` pairs from block stmts
6. Deduplicate consecutive identical `(line, class)` pairs
7. Enrich each step with source text from the actual Java source file

### Inter-slice (across methods)

Same DFS but when a block contains a call stmt with a `callSiteLine` matching a child in `children`, recurse into that child's CFG. The child's steps are inlined into the path (flat, no nesting). The `class` field indicates method boundary crossings.

### Source enrichment

1. Build class-to-file-path map by scanning source directories
2. For each `(line, class)` step, look up the source file and read line N
3. Cache file contents to avoid re-reading
4. If source file not found or line out of range, use `""` for source text

## Output Format

```json
{
  "sliceParams": { "fromClass": "...", "fromLine": 10, "toClass": "...", "toLine": 30 },
  "paths": [
    {
      "steps": [
        { "line": 10, "class": "com.example.OrderService", "source": "Order order = new Order(id);" },
        { "line": 11, "class": "com.example.OrderService", "source": "validator.validate(order);" },
        { "line": 15, "class": "com.example.Validator", "source": "if (order.getId() == null) {" },
        { "line": 16, "class": "com.example.Validator", "source": "throw new IllegalArgumentException(\"null id\");" },
        { "line": 12, "class": "com.example.OrderService", "source": "repo.save(order);" }
      ]
    }
  ]
}
```

- `sliceParams` passed through from input envelope
- Flat step list — no nesting for inter-procedural calls
- `class` field indicates which method/class each line belongs to
- `source` is `""` when source file unavailable or line out of range
- Consecutive steps with identical `(line, class)` are deduplicated

## Error Handling

**Hard errors (exit 1):**
- No `sliceParams` in input envelope
- No source/sink blocks found for the slice param lines
- No paths between source and sink
- No `--source-root` or `--source-dir` provided

**Graceful degradation:**
- Source file not found for a class → `source: ""`
- Line out of range → `source: ""`

## Testing

- Unit tests for DFS path enumeration: linear graph, diamond, cycle, no-path
- Unit tests for source enrichment: found, not-found, out-of-range
- Unit tests for class-to-file-path mapping
- Integration test via subprocess with small envelope, assert output JSON structure
