# sliceParams Metadata Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a `sliceParams` metadata key to the output envelope of `ftrace-inter-slice` and `ftrace-intra-slice` so downstream tools know which slice parameters were used.

**Architecture:** Each slice tool builds a `sliceParams` dict from its CLI args and includes it in the output envelope alongside `trace` and `refIndex`. A helper extracts the owning class from a method signature for `ftrace-intra-slice`.

**Tech Stack:** Python 3.13+, pytest, existing ftrace pipeline

**Spec:** `docs/superpowers/specs/2026-05-09-slice-params-design.md`

---

### Task 1: Add `sliceParams` to `ftrace-inter-slice`

**Files:**
- Modify: `python/ftrace_inter_slice.py:196-206` (output assembly in `main()`)
- Test: `python/tests/test_ftrace_inter_slice_unit.py`

- [ ] **Step 1: Write the failing test for `--from` + `--to` sliceParams**

Add to `python/tests/test_ftrace_inter_slice_unit.py`:

```python
import json
import subprocess
import sys


class TestSliceParamsInterSlice:
    """Tests for sliceParams metadata in ftrace-inter-slice output."""

    def _run_inter_slice(self, args: list[str], input_json: dict) -> dict:
        result = subprocess.run(
            [sys.executable, "-m", "ftrace_inter_slice", *args],
            input=json.dumps(input_json),
            capture_output=True,
            text=True,
            cwd="python",
        )
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    def _envelope(self) -> dict:
        return {
            "trace": {
                "class": "com.example.A",
                "method": "doStuff",
                "lineStart": 10,
                "lineEnd": 50,
                "methodSignature": "<com.example.A: void doStuff()>",
                "blocks": [],
                "edges": [],
                "children": [
                    {
                        "class": "com.example.B",
                        "method": "helper",
                        "lineStart": 20,
                        "lineEnd": 30,
                        "methodSignature": "<com.example.B: void helper()>",
                        "blocks": [],
                        "edges": [],
                        "children": [],
                    }
                ],
            },
            "refIndex": {},
        }

    def test_from_and_to_includes_all_four_fields(self):
        output = self._run_inter_slice(
            ["--from", "com.example.A", "--from-line", "10",
             "--to", "com.example.B", "--to-line", "20"],
            self._envelope(),
        )
        params = output["sliceParams"]
        assert params["fromClass"] == "com.example.A"
        assert params["fromLine"] == 10
        assert params["toClass"] == "com.example.B"
        assert params["toLine"] == 20

    def test_from_only_omits_to_fields(self):
        output = self._run_inter_slice(
            ["--from", "com.example.A"],
            self._envelope(),
        )
        params = output["sliceParams"]
        assert params["fromClass"] == "com.example.A"
        assert "fromLine" not in params
        assert "toClass" not in params
        assert "toLine" not in params

    def test_to_only_omits_from_fields(self):
        output = self._run_inter_slice(
            ["--to", "com.example.B", "--to-line", "20"],
            self._envelope(),
        )
        params = output["sliceParams"]
        assert params["toClass"] == "com.example.B"
        assert params["toLine"] == 20
        assert "fromClass" not in params
        assert "fromLine" not in params

    def test_from_line_zero_omitted(self):
        output = self._run_inter_slice(
            ["--from", "com.example.A", "--from-line", "0"],
            self._envelope(),
        )
        params = output["sliceParams"]
        assert params["fromClass"] == "com.example.A"
        assert "fromLine" not in params
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd python && uv run pytest tests/test_ftrace_inter_slice_unit.py::TestSliceParamsInterSlice -v`
Expected: FAIL with `KeyError: 'sliceParams'`

- [ ] **Step 3: Implement sliceParams in `ftrace_inter_slice.py`**

In `python/ftrace_inter_slice.py`, replace the output assembly block (lines 198-206):

```python
    # 3. Build sliceParams from CLI args (only include supplied fields)
    slice_params: dict[str, str | int] = {}
    if args.from_class:
        slice_params["fromClass"] = args.from_class
    if args.from_line:
        slice_params["fromLine"] = args.from_line
    if args.to_class:
        slice_params["toClass"] = args.to_class
    if args.to_line:
        slice_params["toLine"] = args.to_line

    # 4. Output SlicedTrace
    sliced_trace = {"sliceParams": slice_params, "trace": target, "refIndex": ref_index}
    output = json.dumps(sliced_trace, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(output)
        print(f"Wrote sliced trace to {args.output}", file=sys.stderr)
    else:
        print(output)
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd python && uv run pytest tests/test_ftrace_inter_slice_unit.py -v`
Expected: ALL PASS

- [ ] **Step 5: Commit**

```bash
git add python/ftrace_inter_slice.py python/tests/test_ftrace_inter_slice_unit.py
git commit -m "feat(ftrace-inter-slice): add sliceParams metadata to output envelope"
```

---

### Task 2: Add `sliceParams` to `ftrace-intra-slice`

**Files:**
- Modify: `python/ftrace_intra_slice.py:222-232` (output assembly in `main()`)
- Test: `python/tests/test_ftrace_intra_slice.py`

- [ ] **Step 1: Write the failing test**

Add to `python/tests/test_ftrace_intra_slice.py`:

```python
import json
import subprocess
import sys


class TestSliceParamsIntraSlice:
    """Tests for sliceParams metadata in ftrace-intra-slice output."""

    def _run_intra_slice(self, args: list[str], input_json: dict) -> dict:
        result = subprocess.run(
            [sys.executable, "-m", "ftrace_intra_slice", *args],
            input=json.dumps(input_json),
            capture_output=True,
            text=True,
            cwd="python",
        )
        assert result.returncode == 0, result.stderr
        return json.loads(result.stdout)

    def _envelope(self) -> dict:
        return {
            "trace": {
                "class": "com.example.Svc",
                "method": "doWork",
                "methodSignature": "<com.example.Svc: void doWork()>",
                "lineStart": 10,
                "lineEnd": 40,
                "blocks": [
                    {"id": "b0", "stmts": [{"line": 10}, {"line": 11}]},
                    {"id": "b1", "stmts": [{"line": 20}, {"line": 21}]},
                    {"id": "b2", "stmts": [{"line": 30}, {"line": 31}]},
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

    def test_includes_all_fields(self):
        method_sig = "<com.example.Svc: void doWork()>"
        output = self._run_intra_slice(
            ["--method", method_sig, "--from-line", "10", "--to-line", "30"],
            self._envelope(),
        )
        params = output["sliceParams"]
        assert params["fromClass"] == "com.example.Svc"
        assert params["fromLine"] == 10
        assert params["toClass"] == "com.example.Svc"
        assert params["toLine"] == 30
        assert params["method"] == method_sig

    def test_class_extracted_from_nested_signature(self):
        envelope = self._envelope()
        sig = "<org.foo.bar.Baz: java.lang.String process(int, boolean)>"
        envelope["trace"]["methodSignature"] = sig
        output = self._run_intra_slice(
            ["--method", sig, "--from-line", "10", "--to-line", "30"],
            envelope,
        )
        params = output["sliceParams"]
        assert params["fromClass"] == "org.foo.bar.Baz"
        assert params["toClass"] == "org.foo.bar.Baz"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd python && uv run pytest tests/test_ftrace_intra_slice.py::TestSliceParamsIntraSlice -v`
Expected: FAIL with `KeyError: 'sliceParams'`

- [ ] **Step 3: Implement sliceParams in `ftrace_intra_slice.py`**

Add a helper function at module level (after the imports, before `blocks_containing_line`):

```python
def class_from_signature(method_sig: str) -> str:
    """Extract the owning class from a method signature like '<pkg.Class: RetType method(args)>'."""
    return method_sig.split(":")[0].lstrip("<").strip()
```

Then in `main()`, replace the output assembly block (lines 222-232):

```python
    ref_sigs = collect_ref_signatures(sliced_cfg)
    full_ref_index: dict[str, MethodCFG] = envelope.get("refIndex", {})
    ref_index = {sig: full_ref_index[sig] for sig in ref_sigs if sig in full_ref_index}

    owning_class = class_from_signature(args.method)
    slice_params: dict[str, str | int] = {
        "fromClass": owning_class,
        "fromLine": args.from_line,
        "toClass": owning_class,
        "toLine": args.to_line,
        "method": args.method,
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

- [ ] **Step 4: Write a unit test for `class_from_signature`**

Add to `python/tests/test_ftrace_intra_slice.py`:

```python
from ftrace_intra_slice import class_from_signature


class TestClassFromSignature:
    def test_simple_signature(self):
        assert class_from_signature("<com.example.Svc: void doWork()>") == "com.example.Svc"

    def test_nested_package(self):
        assert class_from_signature("<org.foo.bar.Baz: java.lang.String process(int, boolean)>") == "org.foo.bar.Baz"

    def test_default_package(self):
        assert class_from_signature("<MyClass: void run()>") == "MyClass"
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd python && uv run pytest tests/test_ftrace_intra_slice.py -v`
Expected: ALL PASS

- [ ] **Step 6: Commit**

```bash
git add python/ftrace_intra_slice.py python/tests/test_ftrace_intra_slice.py
git commit -m "feat(ftrace-intra-slice): add sliceParams metadata to output envelope"
```

---

### Task 3: Verify downstream compatibility

**Files:**
- None modified — verification only

- [ ] **Step 1: Run full test suite**

Run: `cd python && uv run pytest -v`
Expected: ALL PASS

- [ ] **Step 2: Run E2E tests**

Run: `bash test-fixtures/run-e2e.sh`
Expected: ALL PASS

- [ ] **Step 3: Manual smoke test with real data**

```bash
B="./scripts/bytecode.sh"
UV="uv --directory python run"

$B --prefix com.example. test-fixtures/classes xtrace \
  --call-graph test-fixtures/out/callgraph.json \
  --from com.example.app.OrderService \
  --from-method processOrder \
  | $UV ftrace-inter-slice --from com.example.app.OrderService \
  | jq '.sliceParams'
```

Expected: `{"fromClass": "com.example.app.OrderService"}`

Verify downstream still works:

```bash
$B --prefix com.example. test-fixtures/classes xtrace \
  --call-graph test-fixtures/out/callgraph.json \
  --from com.example.app.OrderService \
  --from-method processOrder \
  | $UV ftrace-inter-slice --from com.example.app.OrderService \
  | $UV ftrace-expand-refs \
  | $UV ftrace-semantic \
  | $UV ftrace-semantic-to-dot --output /tmp/smoke-test.svg
```

Expected: SVG renders without errors. `sliceParams` is ignored by downstream tools.
