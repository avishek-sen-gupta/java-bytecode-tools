# ftrace-intra-slice: Replace `--method` with `--class` Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the `--method` flag (full Soot signature) with `--class` (FQCN), finding the method by class + line containment in the trace tree.

**Architecture:** The argparser drops `--method` and adds `--class`. A new `_find_method_by_class_and_line` function DFS-searches the trace tree for a node whose `class` matches and whose `[lineStart, lineEnd]` range contains `--from-line`. The slice logic and output format are unchanged — `sliceParams.method` still stores the matched node's full signature.

**Tech Stack:** Python 3.13+, pytest, argparse

---

## File Structure

| File | Action | Responsibility |
|------|--------|---------------|
| `python/ftrace_intra_slice.py` | Modify | Replace `--method` with `--class`, new lookup function |
| `python/tests/test_ftrace_intra_slice.py` | Modify | Update CLI tests, add lookup tests |
| `README.md` | Modify | Update usage examples |
| `CHEATSHEET.md` | Modify | Update usage examples |

---

### Task 1: New lookup function with TDD

**Files:**
- Modify: `python/ftrace_intra_slice.py:153-159`
- Test: `python/tests/test_ftrace_intra_slice.py`

- [ ] **Step 1: Write failing tests for the new lookup function**

Add to `python/tests/test_ftrace_intra_slice.py`:

```python
from ftrace_intra_slice import _find_method_by_class_and_line


class TestFindMethodByClassAndLine:
    def _envelope(self) -> dict:
        return {
            "trace": {
                "class": "com.example.Svc",
                "method": "doWork",
                "methodSignature": "<com.example.Svc: void doWork()>",
                "lineStart": 10,
                "lineEnd": 40,
                "blocks": [
                    {"id": "b0", "stmts": [{"line": 10}]},
                    {"id": "b1", "stmts": [{"line": 20}]},
                    {"id": "b2", "stmts": [{"line": 30}]},
                ],
                "edges": [
                    {"fromBlock": "b0", "toBlock": "b1"},
                    {"fromBlock": "b1", "toBlock": "b2"},
                ],
                "traps": [],
                "sourceTrace": [],
                "children": [],
            },
            "refIndex": {},
        }

    def test_finds_root_method_by_class_and_line(self):
        envelope = self._envelope()
        result = _find_method_by_class_and_line(envelope, "com.example.Svc", 10)
        assert result["methodSignature"] == "<com.example.Svc: void doWork()>"

    def test_finds_root_method_by_line_in_middle(self):
        envelope = self._envelope()
        result = _find_method_by_class_and_line(envelope, "com.example.Svc", 25)
        assert result["methodSignature"] == "<com.example.Svc: void doWork()>"

    def test_finds_child_method(self):
        envelope = self._envelope()
        envelope["trace"]["children"] = [
            {
                "class": "com.example.Repo",
                "method": "save",
                "methodSignature": "<com.example.Repo: void save()>",
                "lineStart": 100,
                "lineEnd": 120,
                "blocks": [{"id": "c0", "stmts": [{"line": 100}]}],
                "edges": [],
                "traps": [],
                "sourceTrace": [],
                "children": [],
            }
        ]
        result = _find_method_by_class_and_line(envelope, "com.example.Repo", 110)
        assert result["methodSignature"] == "<com.example.Repo: void save()>"

    def test_returns_empty_dict_when_class_not_found(self):
        envelope = self._envelope()
        result = _find_method_by_class_and_line(envelope, "com.example.Missing", 10)
        assert result == {}

    def test_returns_empty_dict_when_line_outside_range(self):
        envelope = self._envelope()
        result = _find_method_by_class_and_line(envelope, "com.example.Svc", 999)
        assert result == {}

    def test_does_not_mutate_input(self):
        import copy

        envelope = self._envelope()
        original = copy.deepcopy(envelope)
        _find_method_by_class_and_line(envelope, "com.example.Svc", 10)
        assert envelope == original
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd python && uv run pytest tests/test_ftrace_intra_slice.py::TestFindMethodByClassAndLine -v`
Expected: FAIL with `ImportError` (function does not exist)

- [ ] **Step 3: Implement `_find_method_by_class_and_line`**

In `python/ftrace_intra_slice.py`, replace the existing `_find_method` function (lines 153-159) with:

```python
def _find_method_by_class_and_line(
    envelope: dict, class_name: str, line: int
) -> MethodCFG:
    """DFS the trace tree for a method node matching class + line containment.

    Returns the first MethodCFG whose class matches and whose [lineStart, lineEnd]
    contains line. Returns empty dict if no match found.
    """
    trace = cast(MethodCFG, envelope.get("trace", {}))
    return _search_tree(trace, class_name, line)


def _search_tree(node: MethodCFG, class_name: str, line: int) -> MethodCFG:
    """Recursive DFS for a node matching class + line containment."""
    if (
        node.get("class", "") == class_name
        and node.get("lineStart", 0) <= line <= node.get("lineEnd", 0)
    ):
        return node
    return next(
        (
            result
            for child in node.get("children", [])
            for result in [_search_tree(child, class_name, line)]
            if result
        ),
        cast(MethodCFG, {}),
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd python && uv run pytest tests/test_ftrace_intra_slice.py::TestFindMethodByClassAndLine -v`
Expected: PASS (6 tests)

- [ ] **Step 5: Commit**

```bash
git add python/ftrace_intra_slice.py python/tests/test_ftrace_intra_slice.py
git commit -m "feat(ftrace-intra-slice): add _find_method_by_class_and_line lookup"
```

---

### Task 2: Replace `--method` with `--class` in argparser and main()

**Files:**
- Modify: `python/ftrace_intra_slice.py:162-249`
- Test: `python/tests/test_ftrace_intra_slice.py`

- [ ] **Step 1: Update the CLI test to use `--class` instead of `--method`**

In `python/tests/test_ftrace_intra_slice.py`, update `TestSliceParamsIntraSlice`:

Replace the `test_includes_all_fields` method:

```python
    def test_includes_all_fields(self):
        output = self._run_intra_slice(
            ["--class", "com.example.Svc", "--from-line", "10", "--to-line", "30"],
            self._envelope(),
        )
        params = output["sliceParams"]
        assert params["fromClass"] == "com.example.Svc"
        assert params["fromLine"] == 10
        assert params["toClass"] == "com.example.Svc"
        assert params["toLine"] == 30
        assert params["method"] == "<com.example.Svc: void doWork()>"
```

Replace the `test_class_extracted_from_nested_signature` method:

```python
    def test_class_extracted_from_nested_signature(self):
        envelope = self._envelope()
        envelope["trace"]["class"] = "org.foo.bar.Baz"
        envelope["trace"]["methodSignature"] = (
            "<org.foo.bar.Baz: java.lang.String process(int, boolean)>"
        )
        output = self._run_intra_slice(
            ["--class", "org.foo.bar.Baz", "--from-line", "10", "--to-line", "30"],
            envelope,
        )
        params = output["sliceParams"]
        assert params["fromClass"] == "org.foo.bar.Baz"
        assert params["toClass"] == "org.foo.bar.Baz"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd python && uv run pytest tests/test_ftrace_intra_slice.py::TestSliceParamsIntraSlice -v`
Expected: FAIL with `error: unrecognized arguments: --class`

- [ ] **Step 3: Update argparser and main()**

In `python/ftrace_intra_slice.py`, replace the argparser and main body. The full `main()` function becomes:

```python
def main() -> None:
    parser = argparse.ArgumentParser(
        description="Intra-procedural CFG slice from an ftrace envelope."
    )
    parser.add_argument(
        "--input", type=Path, help="Input ftrace JSON file (default: stdin)"
    )
    parser.add_argument(
        "--class",
        dest="cls",
        required=True,
        metavar="FQCN",
        help="Fully qualified class name of the method to slice",
    )
    parser.add_argument(
        "--from-line",
        dest="from_line",
        type=int,
        required=True,
        metavar="N",
        help="Source line anchoring the slice start",
    )
    parser.add_argument(
        "--to-line",
        dest="to_line",
        type=int,
        required=True,
        metavar="N",
        help="Source line anchoring the slice end",
    )
    parser.add_argument("--output", type=Path, help="Output file (default: stdout)")
    args = parser.parse_args()

    raw_json = args.input.read_text() if args.input else sys.stdin.read()
    envelope = json.loads(raw_json)

    cfg = _find_method_by_class_and_line(envelope, args.cls, args.from_line)
    if not cfg:
        print(
            f"Error: no method in '{args.cls}' contains line {args.from_line}.",
            file=sys.stderr,
        )
        sys.exit(1)

    blocks = cfg.get("blocks", [])
    if not blocks_containing_line(blocks, args.from_line):
        print(
            f"Error: --from-line {args.from_line} not found in any block.",
            file=sys.stderr,
        )
        sys.exit(1)
    if not blocks_containing_line(blocks, args.to_line):
        print(
            f"Error: --to-line {args.to_line} not found in any block.", file=sys.stderr
        )
        sys.exit(1)

    sliced_cfg = intra_slice(cfg, args.from_line, args.to_line)

    if not sliced_cfg.get("blocks"):
        print(
            f"Error: no path between line {args.from_line} and line {args.to_line}.",
            file=sys.stderr,
        )
        sys.exit(1)

    ref_sigs = collect_ref_signatures(sliced_cfg)
    full_ref_index: dict[str, MethodCFG] = envelope.get("refIndex", {})
    ref_index = {sig: full_ref_index[sig] for sig in ref_sigs if sig in full_ref_index}

    owning_class = cfg.get("class", "")
    method_sig = cfg.get("methodSignature", "")
    slice_params: dict[str, str | int] = {
        "fromClass": owning_class,
        "fromLine": args.from_line,
        "toClass": owning_class,
        "toLine": args.to_line,
        "method": method_sig,
    }

    output = json.dumps(
        {"sliceParams": slice_params, "trace": sliced_cfg, "refIndex": ref_index},
        indent=2,
    )
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output)
        print(f"Wrote intra-slice to {args.output}", file=sys.stderr)
    else:
        print(output)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd python && uv run pytest tests/test_ftrace_intra_slice.py -v`
Expected: ALL PASS

- [ ] **Step 5: Run full test suite**

Run: `cd python && uv run pytest -x -q`
Expected: ALL PASS

- [ ] **Step 6: Commit**

```bash
git add python/ftrace_intra_slice.py python/tests/test_ftrace_intra_slice.py
git commit -m "feat(ftrace-intra-slice): replace --method with --class flag"
```

---

### Task 3: Update documentation

**Files:**
- Modify: `README.md:778-801`
- Modify: `CHEATSHEET.md:469-497`

- [ ] **Step 1: Update README.md**

In `README.md`, replace the ftrace-intra-slice usage block (lines 780-786) with:

```bash
uv --directory python run ftrace-intra-slice \
  --input forward.json \
  --class com.example.app.OrderService \
  --from-line 17 \
  --to-line 23 \
  --output intra.json
```

Replace the description on line 789:

```
The tool searches the trace tree for a method in `--class` whose line range contains `--from-line`. The output is the same `SlicedTrace` envelope, so it feeds directly into the rest of the pipeline:
```

Replace the piped example (lines 791-800) with:

```bash
scripts/bytecode.sh --prefix com.example. "$CP" \
  xtrace --call-graph callgraph.json \
  --from com.example.app.OrderService --from-line 17 \
  | uv --directory python run ftrace-intra-slice \
      --class com.example.app.OrderService \
      --from-line 17 --to-line 23 \
  | uv --directory python run ftrace-expand-refs \
  | uv --directory python run ftrace-semantic \
  | uv --directory python run ftrace-semantic-to-dot --output intra.svg
```

Replace the Quick Reference line (line 993) with:

```
uv --directory python run ftrace-intra-slice      --input forward.json --class com.example.app.OrderService --from-line 17 --to-line 23 --output intra.json
```

- [ ] **Step 2: Update CHEATSHEET.md**

Replace the ftrace-intra-slice section (lines 469-497) with:

```markdown
### `ftrace-intra-slice` — Intra-method CFG slicing

Slice one method between two source lines:

```bash
$UV ftrace-intra-slice \
  --input forward.json \
  --class com.example.app.OrderService \
  --from-line 17 \
  --to-line 23 \
  --output intra.json
```

Run after pruning the trace interprocedurally:

```bash
$UV ftrace-inter-slice \
  --input forward.json \
  --from com.example.app.OrderService \
  --from-line 17 \
  --output sliced-service.json

$UV ftrace-intra-slice \
  --input sliced-service.json \
  --class com.example.app.OrderService \
  --from-line 17 \
  --to-line 23 \
  --output intra.json
```
```

- [ ] **Step 3: Commit**

```bash
git add README.md CHEATSHEET.md
git commit -m "docs: update ftrace-intra-slice examples to use --class flag"
```
