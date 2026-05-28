# ftrace-source-enrich Design

## Context

`SemanticNode` labels currently show only `L<N>` — the source line number. Users want the full
Java source text of the statement starting at that line, including continuation lines, rendered in
DOT diagrams alongside the line number.

Source text is not available in the CFG pipeline data (which carries only line numbers from
bytecode). It must be recovered from the original `.java` source files using Tree-sitter parsing.

---

## Approach

A new pure-Python enrichment pass (`ftrace-source-enrich`) that reads a semantic graph, groups
nodes by class name, lazily parses each referenced `.java` file with Tree-sitter exactly once, and
adds a `source` field to each node. A minor change to `ftrace-semantic-to-dot` (both variants)
renders `source` below the line number when present.

Two prerequisites in the semantic pipeline:
1. `SemanticNode` gains a `className` field so the enricher knows which file to look up.
2. `build_semantic_graph_pass` threads the class name from `MethodCFG["class"]` down to node
   construction.

---

## Changes

### 1. `ftrace_types.py` — `SemanticNode`

Add two optional fields:

```python
class SemanticNode(TypedDict, total=False):
    # existing required fields kept as-is via split TypedDict pattern
    ...

# or just extend the existing class:
class SemanticNode(TypedDict):
    id: str
    lines: list[int]
    kind: NodeKind
    label: list[str]
    className: str   # NEW — dotted class name, e.g. "com.example.Foo"
    source: str      # NEW (optional, added by ftrace-source-enrich)
```

Use the split required/optional TypedDict pattern already established in the codebase:

```python
class _SemanticNodeRequired(TypedDict):
    id: str
    lines: list[int]
    kind: NodeKind
    label: list[str]
    className: str

class SemanticNode(_SemanticNodeRequired, total=False):
    source: str
```

---

### 2. `ftrace_semantic.py` — thread class name to nodes

In `_process_block_stmts`, add `className: str` parameter and set it on each built node.

In `_build_nodes`, pass `tree["class"]` down to `_process_block_stmts`.

In `build_semantic_graph_pass` (and `_build_from_blocks`), extract `tree.get("class", "")` and
thread it through. Leaf nodes (ref/cycle/filtered) already copy all fields from the tree dict
including `class` — no change needed there.

---

### 3. `ftrace_source_enrich.py` — new module

**Pure functions:**

```python
STATEMENT_TYPES: frozenset[str] = frozenset({
    "expression_statement",
    "local_variable_declaration",
    "return_statement",
    "if_statement",
    "for_statement",
    "enhanced_for_statement",
    "while_statement",
    "do_statement",
    "switch_statement",
    "switch_expression",
    "try_statement",
    "try_with_resources_statement",
    "throw_statement",
    "break_statement",
    "continue_statement",
    "yield_statement",
    "assert_statement",
    "synchronized_statement",
    "labeled_statement",
})

def find_java_file(class_name: str, source_dirs: tuple[Path, ...]) -> Path:
    """Return the first source dir that contains the .java file, or Path('') if not found."""
    rel = Path(class_name.replace(".", "/") + ".java")
    return next((d / rel for d in source_dirs if (d / rel).exists()), Path(""))

def find_statement_at_line(root_node, source_bytes: bytes, line: int) -> str:
    """Return collapsed single-line source text of the outermost statement starting at `line`.

    `line` is 1-indexed (matching SemanticNode.lines values).
    Uses pre-order traversal: the first statement-type node found at the target line is the
    shallowest (outermost) one. Returns "" if no statement found.
    """
    target = line - 1  # Tree-sitter is 0-indexed
    result = _first_statement_at(root_node, target)
    if result is None:
        return ""
    text = source_bytes[result.start_byte:result.end_byte].decode("utf-8", errors="replace")
    return " ".join(text.split())  # normalize whitespace: collapse newlines + spaces

def _first_statement_at(node, target_row: int):
    """Pre-order walk; return first statement-type node whose start row == target_row."""
    if node.start_point[0] == target_row and node.type in STATEMENT_TYPES:
        return node
    for child in node.children:
        # Prune: skip subtrees that start after the target line
        if child.start_point[0] > target_row:
            break
        # Prune: skip subtrees that end before the target line
        if child.end_point[0] < target_row:
            continue
        found = _first_statement_at(child, target_row)
        if found is not None:
            return found
    return None
```

**Enrichment entry point:**

```python
def enrich_graph(
    graph: FlatSemanticGraph,
    source_dirs: tuple[Path, ...],
) -> FlatSemanticGraph:
    """Add source text to each node. Parses each .java file at most once."""
    # Build cache: class_name -> (tree_root, source_bytes) or None
    # populated lazily as each unique className is encountered
    file_cache: dict[str, tuple | None] = {}

    def enriched_node(node: SemanticNode) -> SemanticNode:
        class_name = node.get("className", "")
        lines = node.get("lines", [])
        if not class_name or not lines:
            return node
        line = lines[0]
        if class_name not in file_cache:
            path = find_java_file(class_name, source_dirs)
            if not path.name:
                file_cache[class_name] = None
            else:
                src = path.read_bytes()
                tree = PARSER.parse(src)
                file_cache[class_name] = (tree.root_node, src)
        cached = file_cache[class_name]
        if cached is None:
            return node
        root_node, src_bytes = cached
        source = find_statement_at_line(root_node, src_bytes, line)
        if not source:
            return node
        return {**node, "source": source}

    return {**graph, "nodes": [enriched_node(n) for n in graph.get("nodes", [])]}
```

**`main()`:**

```python
def main() -> None:
    parser = argparse.ArgumentParser(
        description="Enrich semantic graph nodes with Java source text."
    )
    parser.add_argument("--input", type=Path, help="Input semantic graph JSON (default: stdin)")
    parser.add_argument("--output", type=Path, help="Output JSON (default: stdout)")
    parser.add_argument(
        "--source-dir",
        action="append",
        dest="source_dirs",
        required=True,
        help="Root of Java source tree (repeatable for multi-module projects)",
    )
    args = parser.parse_args()

    data = json.loads(args.input.read_text() if args.input else sys.stdin.read())
    source_dirs = tuple(Path(d) for d in args.source_dirs)

    graph: FlatSemanticGraph = data if "nodes" in data else data.get("trace", data)
    enriched = enrich_graph(graph, source_dirs)
    result = {**data, **({"nodes": enriched["nodes"]} if "nodes" in data else {"trace": enriched})}

    out = json.dumps(result, indent=2)
    if args.output:
        args.output.write_text(out)
    else:
        print(out)
```

---

### 4. `ftrace_semantic_to_dot.py` — render source in `_render_node`

`_render_node` reads `node["label"]` and joins with `\n`. No change needed to the renderer — the
enrichment pass adds `source` as an extra label line:

Instead of putting `source` in `label` (which is set at semantic-graph build time, before
enrichment), the DOT renderer checks for `source` explicitly:

```python
def _render_node(nid: str, node: SemanticNode) -> str:
    parts = list(node["label"])
    if node.get("source"):
        parts.append(node["source"])
    label = r"\n".join(escape(p) for p in parts)
    ...
```

This applies to both `ftrace_semantic_to_dot.py` (used by the recursive renderer) and
`ftrace_semantic2_to_dot.py` (which imports `_render_node` from the former — so the change is in
one place only).

---

### 5. `pyproject.toml`

Add script entry point:

```toml
ftrace-source-enrich = "ftrace_source_enrich:main"
```

---

## Parser setup

Reuse `JAVA_LANGUAGE` and `Parser` from `ast_extract.py` — import them rather than re-declaring:

```python
from ast_extract import JAVA_LANGUAGE

PARSER = Parser(JAVA_LANGUAGE)
```

---

## File structure

```
python/
  ftrace_types.py              ← SemanticNode: add className (required), source (optional)
  ftrace_semantic.py           ← thread className through _build_nodes → _process_block_stmts
  ftrace_source_enrich.py      ← new: find_java_file, find_statement_at_line, enrich_graph, main
  ftrace_semantic_to_dot.py    ← _render_node: append source to label parts if present
  pyproject.toml               ← add ftrace-source-enrich entry point
  tests/
    test_ftrace_source_enrich.py   ← new
    test_ftrace_semantic.py        ← update: assert className present on nodes
```

---

## Testing

**`test_ftrace_source_enrich.py`** — uses small synthetic `.java` fixture files written to a
`tmp_path`:

- `test_find_java_file_returns_path_when_found`
- `test_find_java_file_returns_empty_when_missing`
- `test_find_statement_at_line_returns_collapsed_text`
- `test_find_statement_at_line_collapses_multiline_statement`
- `test_find_statement_at_line_returns_empty_for_unknown_line`
- `test_enrich_graph_adds_source_to_matching_nodes`
- `test_enrich_graph_skips_nodes_with_no_lines`
- `test_enrich_graph_parses_each_file_once` — assert one parse per class (via call count or cache inspection)
- `test_enrich_graph_skips_nodes_when_file_not_found`
- `test_does_not_mutate_input`

**`test_ftrace_semantic.py`** — add assertion that nodes produced by `build_semantic_graph_pass`
carry the correct `className`.

---

## Usage

```bash
# Enrich a flat semantic graph
ftrace-source-enrich \
  --input sliced.json \
  --source-dir ./src/main/java \
  --source-dir ./other-module/src/main/java \
  --output enriched.json

# Pipe into DOT renderer
ftrace-source-enrich --input sliced.json --source-dir ./src | ftrace-semantic2-to-dot | dot -Tsvg
```
