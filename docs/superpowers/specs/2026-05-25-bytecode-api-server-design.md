# Bytecode Analysis API Server

## Context

The existing tools (xtrace/ftrace, fw-calltree, rev-calltree, ddg-var, reaching-conditions) are CLI programs that each initialize SootUp from scratch on every invocation. This makes them slow to start and impossible to compose interactively. This design creates an API server that loads SootUp once at bootstrap and exposes the same analysis capabilities as HTTP endpoints returning JSON. The Python tools (fw-calltree, rev-calltree, ftrace-intra-slice, ftrace-inter-slice, ftrace-expand-refs) are ported to Java so the server is self-contained.

---

## Architecture

### New Maven module: `bytecode-api`

Added to `java/pom.xml` modules list alongside `bytecode-cli`. Depends on `bytecode-analysis` and `bytecode-model`. Produces an executable fat JAR via the Maven Shade plugin.

```
java/bytecode-api/
  src/main/java/tools/bytecode/api/
    ApiServer.java           # main() — Javalin setup, reads --classpath/--prefix/--port
    AnalysisContext.java     # holds shared BytecodeTracer; passed to all handlers
    handlers/
      FtraceHandler.java
      FwCallTreeHandler.java
      RevCallTreeHandler.java
      DdgVarHandler.java
      ReachingConditionsHandler.java
  pom.xml
```

### New Java classes in `bytecode-analysis`

These port the Python tools' logic and operate on the in-memory SootUp `JavaView`:

| Class | Ports | Description |
|---|---|---|
| `ForwardCallTreeBuilder` | `fw_calltree.py` | BFS/DFS from entry method, follows callees via SootUp invoke statements |
| `ReverseCallTreeBuilder` | `rev_calltree.py` | Scans all loaded classes for call chains leading to a target method/line |
| `TraceInterSlicer` | `ftrace_inter_slice.py` | Extracts subtree of a MethodCFG rooted at first occurrence of a target class |
| `TraceIntraSlicer` | `ftrace_intra_slice.py` | Filters a MethodCFG to blocks covering a source line range |
| `TraceRefExpander` | `ftrace_expand_refs.py` | Inline-expands `ref: true` nodes using the `refIndex`; cycle-safe |

### Startup

```
java -jar bytecode-api.jar \
  --classpath <colon-separated-paths> \
  [--prefix <pkg.prefix>] \
  [--port 8080]
```

1. Parse args (picocli)
2. Instantiate `BytecodeTracer(classpath, prefix, null)` — loads `JavaView`, warm SootUp
3. Wrap in `AnalysisContext`
4. Start Javalin on `--port` (default 8080)

`BytecodeTracer` is held as a singleton for the server lifetime. It is read-only after construction; all endpoints are safe to serve concurrently.

---

## Endpoints

All endpoints accept `Content-Type: application/json` and return `Content-Type: application/json`. Jackson ObjectMapper with `SNAKE_CASE` and `INDENT_OUTPUT` (same config as `BaseCommand`).

### `POST /ftrace`

Forward interprocedural trace from an entry point. Corresponds to the `xtrace` CLI command, with optional slicing and ref-expansion.

**Request:**
```json
{
  "from_class": "com.example.OrderService",
  "from_method": "processOrder",
  "from_line": null,
  "to_line": null,
  "to_class": null,
  "expand_refs": false
}
```

- `from_method` or `from_line` required (not both)
- `to_line` present → intra-slice mode (delegate to `TraceIntraSlicer` after trace)
- `to_class` present → inter-slice mode (delegate to `TraceInterSlicer` after trace)
- `to_line` and `to_class` are mutually exclusive
- `expand_refs: true` → run `TraceRefExpander` on result; response `ref_index` will be empty

**Response:** `{ "trace": <MethodCFG>, "ref_index": { "<sig>": <MethodCFG> } }`

**Implementation:** `FtraceHandler` calls `ForwardTracer.traceForwardArtifacts()` (already exists in `bytecode-analysis`). `ForwardTracer` must be modified to resolve callees on-demand via SootUp's `JavaView` rather than consulting a pre-built call graph file. Callee resolution per call site: look up the invoke target's declared class and method signature in `JavaView`, follow the type hierarchy if virtual.

---

### `POST /fw-calltree`

Forward call topology from an entry method.

**Request:**
```json
{
  "from_class": "com.example.OrderService",
  "from_method": "processOrder",
  "patterns": ["com\\.example\\..*"],
  "max_depth": 0
}
```

- `patterns`: list of regex strings ORed together; default = all
- `max_depth`: 0 = unlimited

**Response:** `{ "nodes": { "<sig>": <MethodNode> }, "calls": [ <CallEdge> ], "metadata": { ... } }`

**Implementation:** `FwCallTreeHandler` delegates to `ForwardCallTreeBuilder`. This builder iterates the entry method's body via SootUp, finds all invoke statements, resolves callees via `MethodResolver`, and recurses. Filters by prefix (from `AnalysisContext`) and patterns.

---

### `POST /rev-calltree`

Reverse call chains leading to a target method or line.

**Request:**
```json
{
  "to_class": "com.example.PaymentService",
  "to_line": 87,
  "from_class": null,
  "from_line": null,
  "max_depth": 0,
  "max_chains": 0
}
```

**Response:** `{ "nodes": { "<sig>": <MethodNode> }, "calls": [ <CallEdge> ], "metadata": { ... } }`

**Implementation:** `RevCallTreeHandler` delegates to `ReverseCallTreeBuilder`. On-demand: scans all classes in `JavaView` (filtered by prefix) for invoke statements targeting the resolved method. BFS backward to find full chains. No pre-built reverse index; computed per request.

---

### `POST /ddg-var`

Interprocedural data-dependency slice for a local variable. Internally computes the full call tree and DDG (equivalent to piping through `fw-calltree` → `ddg-inter-cfg`), then slices by the seed variable.

**Request:**
```json
{
  "entry_class": "com.example.OrderService",
  "entry_method": "processOrder",
  "seed_method": "<com.example.PaymentService: void charge(int)>",
  "local_var": "amount",
  "unbounded": false
}
```

**Response:** `{ "nodes": [ <DdgNode> ], "edges": [ <DdgEdge> ] }`

**Implementation:** `DdgVarHandler`:
1. Build call tree via `ForwardCallTreeBuilder` (reuses the same new class as `/fw-calltree`)
2. Build `Artifact` via existing `DdgInterCfgArtifactBuilder` (already in `bytecode-analysis`)
3. Slice via existing `DdgSliceBuilder` (already in `bytecode-analysis`)

Steps 2 and 3 already exist; only step 1 is new.

---

### `POST /reaching-conditions`

Enumerate path conditions from an entry method to a target line.

**Request:**
```json
{
  "from_class": "com.example.OrderService",
  "from_method": "processOrder",
  "to_line": 87
}
```

**Response:** `[ { "path_index": 0, "conditions": [ <Condition> ] } ]`

**Implementation:** `ReachingConditionsHandler` directly reuses `ReachingConditionsCommand`'s existing logic (extract into a callable method on `BytecodeTracer` or a dedicated `ReachingConditionsAnalyzer`).

---

## Error Handling

All errors return JSON:
```json
{ "error": "class not found: com.example.Missing", "detail": "<optional stack trace excerpt>" }
```

| Condition | HTTP status |
|---|---|
| Missing required field | 400 |
| Class or method not found in SootUp | 404 |
| Analysis error (e.g. timeout, NPE) | 500 |

---

## No whole-program analysis under the API surface

`CallGraphBuilder` (used by the `buildcg` CLI command) is not invoked by the server at all. All endpoints operate only on the subgraph reachable from or relevant to their input params:

- **`/ftrace`, `/fw-calltree`, `/ddg-var`**: traverse callees on-demand by inspecting method bodies in `JavaView`. Only the reachable subgraph from the given entry point is touched.
- **`/rev-calltree`**: scans all prefix-matching classes in `JavaView` per request to find callers. No pre-built reverse index.
- **`/reaching-conditions`**: intra-method analysis only; no call graph needed.

`ForwardTracer` must be refactored to drop its `callGraphCache` dependency and resolve callees directly from `JavaView`.

---

## Dependencies (`bytecode-api/pom.xml`)

```xml
<dependencies>
  <dependency>
    <groupId>tools.bytecode</groupId>
    <artifactId>bytecode-analysis</artifactId>
  </dependency>
  <dependency>
    <groupId>tools.bytecode</groupId>
    <artifactId>bytecode-model</artifactId>
  </dependency>
  <dependency>
    <groupId>io.javalin</groupId>
    <artifactId>javalin</artifactId>
    <version>6.x</version>
  </dependency>
  <dependency>
    <groupId>info.picocli</groupId>
    <artifactId>picocli</artifactId>
  </dependency>
  <dependency>
    <groupId>com.fasterxml.jackson.core</groupId>
    <artifactId>jackson-databind</artifactId>
  </dependency>
</dependencies>
```

Fat JAR via `maven-shade-plugin` with `Main-Class: tools.bytecode.api.ApiServer`.

---

## TDD and Verification

Implementation follows strict TDD: for every new class and every endpoint handler, write a failing test first, then write the minimum code to make it pass. No production code without a prior failing test.

**Order of work per unit:**
1. Write JUnit test(s) against the existing `test-fixtures/classes/` compiled subjects — assert specific fields and shapes, not just non-null
2. See the test fail
3. Implement the production class
4. See the test pass
5. Commit (tests + implementation together)

**Units requiring tests before implementation:**
- `ForwardCallTreeBuilder` — assert nodes, calls, and metadata for a known entry method in test fixtures
- `ReverseCallTreeBuilder` — assert correct reverse chains for a known target class/line
- `TraceInterSlicer` — assert subtree is rooted at the correct target class node
- `TraceIntraSlicer` — assert only blocks within the given line range survive
- `TraceRefExpander` — assert ref nodes are replaced by their full bodies; assert cycle does not infinite-loop
- `ForwardTracer` (modified) — existing tests must still pass; add a test confirming it works without a call graph file
- Each handler — use Javalin's `JavalinTest` (test mode) to POST a request and assert response JSON fields

**Integration tests:** `test-fixtures/tests/test_api_server.sh` — starts the server against test fixtures classpath, curls each endpoint, asserts key fields via `jq`. Added as part of the E2E suite in `run-e2e.sh`.
