# trace-agent — Line-Level Execution Trace Agent

A JVM agent that instruments matching classes with ASM line probes and records every executed source line to a JSON file on JVM shutdown. Designed for tracing test execution to produce an ordered sequence of `(class, line)` events — useful for cross-referencing against `ftrace-src-flat-paths` output to detect path divergences.

**Artifact:** `java/trace-agent/target/trace-agent-1.0-SNAPSHOT.jar`

## Build

```bash
cd java && mvn package -pl trace-agent -am -q
# produces: java/trace-agent/target/trace-agent-1.0-SNAPSHOT.jar (ASM shaded in)
```

## Agent Args

Passed as `key=value` pairs separated by commas after the JAR path:

| Arg | Required | Description |
|-----|----------|-------------|
| `path=<file>` | yes | Path JSON file specifying which classes to instrument |
| `path_index=<n>` | no | Which path entry to use from the JSON array (default: `0`) |
| `output=<file>` | no | Output trace JSON file path (default: `/tmp/trace.json`) |

## Path JSON Format

The path file is a JSON array of paths, each path being an array of steps. Each step must have a `"class"` key with a fully-qualified dot-separated class name:

```json
[
  [
    {"class": "com.example.app.OrderService"},
    {"class": "com.example.app.JdbcOrderRepository"}
  ]
]
```

All unique class names in the selected path entry are instrumented. `path_index` selects which top-level entry to use (useful when the file contains multiple candidate paths from `ftrace-src-flat-paths`).

## Output Schema

Written to the `output` file on JVM shutdown:

```json
[
  {"class": "com.example.app.OrderService", "line": 17},
  {"class": "com.example.app.OrderService", "line": 18},
  {"class": "com.example.app.JdbcOrderRepository", "line": 7}
]
```

One entry per executed line probe hit, in execution order.

## Attach to a JVM Process

```bash
java -javaagent:java/trace-agent/target/trace-agent-1.0-SNAPSHOT.jar=path=/tmp/paths.json,output=/tmp/trace.json \
     -jar your-app.jar
```

## Run a Maven Test with the Trace Agent

The `trace` profile in `java/bytecode-analysis/pom.xml` wires the agent through Surefire:

```bash
# Step 1: create the path JSON
cat > /tmp/path.json <<'EOF'
[[{"class": "tools.bytecode.FrameBuilder"}]]
EOF

# Step 2: run the test with the agent attached
cd java && mvn test -pl bytecode-analysis -Ptrace \
  -Dtest=FrameBuilderTest \
  -Dtrace.path=/tmp/path.json \
  -Dtrace.output=/tmp/fb-trace.json \
  -q

# Step 3: inspect the trace
jq '. | length' /tmp/fb-trace.json
jq '.[0:10]' /tmp/fb-trace.json
```

## Notes

- Instrumentation is scoped to the classes listed in the path JSON — all other classes pass through unchanged
- The agent uses ASM 9.7, which supports up to Java 23 bytecode (major version 67). Test fixtures must be compiled with `--release 21` (or lower) to be instrumentable — see `run-all-tests.sh`
- Unlike `logging-agent`, this agent records only line hits (no branch values, no call stacks, no SQL)
- The output file is written atomically on JVM shutdown via a registered shutdown hook
