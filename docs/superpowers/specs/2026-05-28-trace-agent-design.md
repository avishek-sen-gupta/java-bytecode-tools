# trace-agent Design

## Context

Given a static source→sink path produced by `xtrace-src-flat-paths`, we want to run an existing
JUnit test and record which source lines were actually executed — in order — then diff the two
sequences to find the exact point of divergence.

This spec covers the **trace agent** only: the JVM instrumentation component that records actual
execution. The diff tool is a separate concern.

---

## Approach

A JVM agent (`-javaagent:trace-agent.jar`) that intercepts class loading and inserts line-level
probes using ASM. Instrumentation is scoped to exactly the classes present in the static path,
keeping startup overhead negligible and the output trace small.

---

## Input

The agent reads the JSON output of `xtrace-src-flat-paths` — a list of paths, each a list of step
dicts:

```json
[
  [
    {"line": 10, "class": "com.example.Foo", "source": "if (x != null)", "branchOutcome": "True"},
    {"line": 15, "class": "com.example.Foo", "source": "doSomething()"},
    {"line": 42, "class": "com.example.Bar", "source": "return result"}
  ]
]
```

The agent selects one path by index and extracts the unique class names to build the
instrumentation whitelist.

---

## Agent args

```
path=/tmp/path.json,path_index=0,output=/tmp/trace.json
```

- `path`: path to the `xtrace-src-flat-paths` JSON output
- `path_index`: which path to select (0-based, default 0)
- `output`: where to write the execution trace JSON

---

## Output

An ordered JSON array written at JVM shutdown:

```json
[
  {"class": "com.example.Foo", "line": 10},
  {"class": "com.example.Foo", "line": 11},
  {"class": "com.example.Foo", "line": 15},
  {"class": "com.example.Bar", "line": 42}
]
```

One entry per probe hit, in execution order.

---

## Module structure

New Maven module `java/trace-agent/` in `java-bytecode-tools`. Produces a self-contained
`trace-agent.jar` with `Premain-Class` and `Can-Redefine-Classes: true` in its manifest.

### Classes

**`TraceAgent`** — `premain(String agentArgs, Instrumentation inst)`
1. Parse args string into `path`, `path_index`, `output`.
2. Read and parse path JSON; select path at `path_index`.
3. Extract unique dotted class names → convert to internal names (`.` → `/`).
4. Build `String[] classIdToName` array and `Map<String, Integer> nameToClassId`.
5. Register `LineProbeTransformer` with the whitelist and class ID map.
6. Register `TraceCollector` shutdown hook.

**`LineProbeTransformer`** — implements `ClassFileTransformer`
- `transform(...)`: if the class internal name is in the whitelist, use ASM `ClassReader` /
  `ClassWriter` to walk every method's `InsnList`.
- For each `LineNumberNode`, insert `INVOKESTATIC TraceCollector.record(int classId, int line)`
  immediately after it.
- Returns the modified bytecode; returns `null` (no-op) for non-whitelisted classes.

**`TraceCollector`** — static singleton
- `static ArrayList<int[]> trace` — each entry is `[classId, line]`.
- `static void record(int classId, int line)` — appends to the list. Called from injected probes.
- Shutdown hook: iterate trace, map classIds back to names via `classIdToName`, write JSON array
  to `output` path.

---

## Usage

```bash
# Build agent
cd java && mvn package -pl trace-agent -q

# Run test with agent
mvn test -pl my-app \
  -Dtest=SomeExistingTest \
  -DargLine="-javaagent:/path/to/trace-agent.jar=path=/tmp/path.json,path_index=0,output=/tmp/trace.json"

# Trace output
cat /tmp/trace.json
```

---

## Dependencies

- `org.ow2.asm:asm` — already a transitive dependency via SootUp; declare explicitly in module
- `com.fasterxml.jackson.core:jackson-databind` — for reading path JSON and writing trace JSON;
  must be shaded into the agent jar to avoid classpath conflicts

---

## Testing

One integration test: instrument a small test-fixtures class with a known method, run it in a
subprocess with the agent attached, assert the trace JSON contains the expected ordered
`(class, line)` entries.
