# logging-agent — ASM Bytecode Instrumentation Agent

A self-contained Java instrumentation agent that rewrites bytecode at class-load time to capture runtime behavior without modifying source code. Complements the static analysis tools: where `cfg-index` + `cfg-root` reason about structure, the logging agent records what actually executes.

**Artifact:** `logging-agent/target/logging-agent-1.0.jar`

## Build

```bash
cd logging-agent && mvn package
# produces: logging-agent/target/logging-agent-1.0.jar (ASM shaded in)
```

## Attach

```bash
java -javaagent:logging-agent/target/logging-agent-1.0.jar=prefix=com/example \
     -jar your-app.jar
```

`prefix` is **required** — the agent instruments nothing and warns if it is not set.

### Multiple prefixes

```bash
java -javaagent:logging-agent.jar=prefix=com/example,com/other \
     -jar your-app.jar
```

### Via system property (takes precedence over agent arg)

```bash
-Dlogging.agent.prefix=com/example
```

## Feature Flags (all default off)

| Flag | Mode |
|------|------|
| `-Dlogging.agent.enabled=true` | SQL call-site logging — logs the first String arg of configured JDBC methods |
| `-Dlogging.agent.trace=true` | Line execution trace — logs every source line executed |
| `-Dlogging.agent.branch=true` | Branch decision trace — logs every conditional jump with runtime operand values and TAKEN/NOT TAKEN outcome |
| `-Dlogging.agent.json=true` | JSON output — replaces human-readable text with newline-delimited JSON prefixed `[J]` |
| `-Dlogging.agent.stack=true` | Include call stack (up to 12 frames) in every JSON event |

Modes compose: you can combine `trace`, `branch`, and `json` in a single run.

### Additional agent arg

`methods=prepareStatement,executeQuery` — JDBC methods to intercept (default: `prepareStatement`).

## JSON Event Schema

All events are written to stderr, one per line, prefixed `[J]`:

```
[J] {"t":"enter","cls":"com.example.MyClass","m":"myMethod","depth":1}
[J] {"t":"trace","cls":"com.example.MyClass","m":"myMethod","l":42,"depth":1}
[J] {"t":"branch","cls":"...","m":"...","l":58,"op":"IFEQ","val":0,"taken":true,"depth":1}
[J] {"t":"branch","cls":"...","m":"...","l":96,"op":"IFNONNULL","ref_null":false,"taken":true,"depth":1}
[J] {"t":"branch","cls":"...","m":"...","l":111,"op":"IF_ICMPNE","lhs":10,"rhs":6,"taken":true,"depth":1}
[J] {"t":"sql","method":"prepareStatement","sql":"SELECT ...","depth":1}
[J] {"t":"exit","cls":"com.example.MyClass","m":"myMethod","depth":1}
```

The `depth` field tracks call nesting. The optional `stk` field is an array of up to 12 frame strings (requires `-Dlogging.agent.stack=true`).

## Examples

```bash
# JSON trace with call stacks
java -javaagent:logging-agent/target/logging-agent-1.0.jar=prefix=com/example \
    -Dlogging.agent.json=true -Dlogging.agent.stack=true \
    -jar myapp.jar

# Human-readable line + branch trace
java -javaagent:logging-agent/target/logging-agent-1.0.jar=prefix=com/example \
    -Dlogging.agent.trace=true -Dlogging.agent.branch=true \
    -jar myapp.jar

# SQL audit only
java -javaagent:logging-agent/target/logging-agent-1.0.jar=prefix=com/example \
    -Dlogging.agent.enabled=true \
    -jar myapp.jar

# Parse JSON events
java -javaagent:logging-agent/target/logging-agent-1.0.jar=prefix=com/example \
    -Dlogging.agent.branch=true \
    -Dlogging.agent.json=true \
    -jar myapp.jar \
  | grep '^\[J\]' | sed 's/^\[J\]//' | jq .
```

## Notes

- `prefix` uses slash-separated internal class name format (`com/example`, not `com.example`)
- Bytecode compatibility: the agent uses ASM 9.7 which supports up to Java 23 (bytecode major version 67). Classes compiled with Java 24+ are silently skipped.
