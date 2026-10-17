# logging-agent — Record what a JVM actually executes

What really ran — which lines, which branch arms, which calls? `logging-agent` is a Java agent that
rewrites bytecode at class-load time and logs execution events, without changing source. Feed its
output to [`trace-walk`](trace-walk.md) or [`trace-md`](trace-md.md).

## Quick use

`./build.sh` builds the agent at `logging-agent/target/logging-agent-1.0.jar`.

```bash
mkdir -p agent-run
javac --release 21 -g -d agent-run test-fixtures/src/com/example/app/TraceDemo.java
cat > agent-run/patterns.json <<'JSON'
{
  "class_patterns": ["com\\.example\\.app\\.TraceDemo"],
  "opaque_call_patterns": ["java\\..*"],
  "method_patterns": ["prepareStatement"]
}
JSON
AGENT=logging-agent/target/logging-agent-1.0.jar
java -javaagent:"$AGENT"=class_patterns=agent-run/patterns.json -Xbootclasspath/a:"$AGENT" \
  -Dlogging.agent.json=true -Dlogging.agent.trace=true \
  -Dlogging.agent.output=agent-run/trace.ndjson \
  -cp agent-run com.example.app.TraceDemo
jq -r '.t' agent-run/trace.ndjson | sort | uniq -c
```

`logging-agent/example-patterns.json` is a fuller patterns file to copy.

## Options

The agent argument `class_patterns=<file>` names a required JSON config:

| Key | Meaning |
|---|---|
| `class_patterns` | Required, non-empty. Regexes over dot-notation class names to instrument. |
| `opaque_call_patterns` | Required (may be `[]`). Regexes over a call target's owner; matching calls get a call probe. Use for code you are *not* instrumenting (e.g. `java\\..*`), whose calls would otherwise be invisible. An owner in both lists is fatal. |
| `method_patterns` | Optional; non-empty if present. Method names whose first `String` argument `enabled` mode logs. |

System properties, all off by default and freely combinable:

| Property | Effect |
|---|---|
| `-Dlogging.agent.trace=true` | Log every executed source line and call site (implies `branch`). |
| `-Dlogging.agent.branch=true` | Log every conditional jump with operand values and outcome, and every `switch` with its key and arm. |
| `-Dlogging.agent.enabled=true` | Log the first `String` argument of each `method_patterns` call (e.g. SQL). |
| `-Dlogging.agent.json=true` | JSON events instead of text. |
| `-Dlogging.agent.stack=true` | Add the call stack (up to 12 frames) to every JSON event. |
| `-Dlogging.agent.output=<path>` | Write events to this file instead of stderr. |
| `-Dlogging.agent.hook=<FQCN>` | Load a [call hook](#call-hook) that adds its own records at chosen call sites. |
| `-Dlogging.agent.jfr=true` | Record every thrown exception with JDK Flight Recorder ([details](#jfr-exception-recording)). |
| `-Dlogging.agent.jfr.output=<path>` | JFR recording path. Default `jfr-exceptions.jfr`. |
| `-Dlogging.agent.jfr.json.output=<path>` | Filtered JSON summary path. Default `jfr-throws.json`. |

Always add `-Xbootclasspath/a:<agent jar>`: it is harmless, and required whenever
`class_patterns` matches a JDK class (otherwise the first probe dies with `NoClassDefFoundError`).

## Output

| Properties | Goes to | Looks like |
|---|---|---|
| (text) | stderr | `[Branch] com.example.MyClass::myMethod:58 IFEQ val=0 → TAKEN @D=1 T=1` |
| `json` | stderr | `[J] {"t":"branch",...}` |
| `output` | file | the text form |
| `output` + `json` | file | `{"t":"branch",...}` — bare NDJSON, `jq` reads it directly |

Event types (`t`): `thread`, `class`, `enter`, `exit`, `trace`, `call`, `branch`, `sql`, `throw`, `hook`.
Every event carries `tid`; every event except `class` and `thread` also carries `depth`. The fields are under [Event reference](#event-reference).

## Known limitations

- **A method pushed past the 64K bytecode limit halts the JVM** — deliberately, rather than load the
  class silently untraced. The `-D` properties gate output, not weaving, so they do not help. Narrow
  `opaque_call_patterns` (call-heavy methods) or drop the class from `class_patterns` (long ones).
- **`kill -9` loses the tail of an `output` file.** Writes are buffered and flushed by a shutdown
  hook, which survives normal exit, `SIGTERM` and uncaught exceptions only.
- **An unopenable `output` path aborts the JVM**; parent directories are not created.
- **`java.lang.*` and `java.util.*` cannot be instrumented** — the agent's own logging path uses
  them and recurses. `java.sql` is safe.
- **Interfaces have no bodies.** To trace JDBC, instrument the driver's classes, not
  `java.sql.Connection`.
- **A call probe sees the declared owner.** A method inherited from an uninstrumented class looks
  instrumented; exclude that owner explicitly.
- **Lines before `super(...)` or `this(...)` in a constructor belong to the caller's frame.** An
  exception thrown while evaluating the `super(...)` arguments produces neither an enter nor an
  exit for that constructor.
- **A `StackOverflowError` (or other `Error`) raised inside the agent's own exit or unwind probe**
  can leave an enter without its exit, or produce a second exit for the same frame. Every later exit
  on that thread then closes the wrong frame, as when tracing runaway recursion.
- **Branch events are not joined to the static CFG** — nothing downstream links them to
  `cfg-root`'s `T`/`F` edges.

## Related tools

- [`trace-walk`](trace-walk.md) → [`trace-project`](trace-project.md) →
  [`trace-fold`](trace-fold.md) → [`trace-narrate`](trace-narrate.md) — turn the trace into
  pseudocode; [`trace-md`](trace-md.md) — a browsable outline of the raw trace.
- Recipe: [what actually ran at runtime](../recipes.md#what-actually-ran-at-runtime).

## Details

### Event reference

```text
[J] {"t":"thread","tid":1,"name":"main"}
[J] {"t":"class","tid":1,"cls":"com.example.MyClass","file":"MyClass.java"}
[J] {"t":"enter","tid":1,"cls":"com.example.MyClass","m":"myMethod","desc":"(I)Ljava/lang/String;","depth":1}
[J] {"t":"trace","tid":1,"cls":"com.example.MyClass","m":"myMethod","l":42,"site":3,"depth":1}
[J] {"t":"call","tid":1,"cls":"com.example.MyClass","m":"myMethod","l":88,"site":4,"targetOwner":"com/example/B","targetName":"record","targetDesc":"(ILjava/lang/String;J)Ljava/lang/String;","depth":2}
[J] {"t":"branch","tid":1,"cls":"...","m":"...","l":58,"site":3,"op":"IFEQ","val":0,"taken":true,"targetLine":63,"depth":1}
[J] {"t":"branch","tid":1,"cls":"...","m":"...","l":96,"site":3,"op":"IFNONNULL","ref_null":false,"taken":true,"targetLine":104,"depth":1}
[J] {"t":"branch","tid":1,"cls":"...","m":"...","l":111,"site":3,"op":"IF_ICMPNE","lhs":10,"rhs":6,"taken":true,"targetLine":118,"depth":1}
[J] {"t":"branch","tid":1,"cls":"...","m":"...","l":72,"site":3,"op":"TABLESWITCH","key":2,"arm":1,"targetLine":86,"depth":1}
[J] {"t":"branch","tid":1,"cls":"...","m":"...","l":81,"site":3,"op":"LOOKUPSWITCH","key":22,"arm":-1,"targetLine":95,"depth":1}
[J] {"t":"sql","tid":1,"method":"prepareStatement","sql":"SELECT ...","depth":1}
[J] {"t":"exit","tid":1,"cls":"com.example.MyClass","m":"myMethod","desc":"(I)Ljava/lang/String;","depth":1,"outcome":"return"}
[J] {"t":"exit","tid":1,"cls":"com.example.MyClass","m":"myMethod","desc":"(I)Ljava/lang/String;","depth":1,"outcome":"throw","exc":"java.lang.IllegalStateException"}
[J] {"t":"throw","tid":1,"cls":"com.example.MyClass","m":"myMethod","l":123,"desc":"(I)Ljava/lang/String;","depth":1}
```

- **`thread`** is emitted once per thread, before that thread's first event, naming
  the thread `tid` identifies. It has no `depth`. Text mode has no such line.
- **`tid`** is `Thread.threadId()`, unique for the JVM's lifetime and never reused.
- **`class`** is emitted once per instrumented class at transform time, naming its source file.
  Classes compiled without debug info have no `SourceFile` and get no `class` event. Text form:
  `[Class] com.example.MyClass MyClass.java T=1`.
- **`desc`** on `enter`, `exit` and `throw` is the JVM descriptor, telling overloads, lambdas and
  synthetic methods apart.
- **`exit`** closes every `enter` exactly once. `outcome` is `return` or `throw`; `exc` is the
  fully qualified exception class, present only for `throw`. A `throw` event marks where an
  exception was raised and does not end the method; the exit does.
- **`site`** on `trace` and `call` is a per-method probe ordinal from 0, shared by both, in bytecode
  order (a for-loop's condition comes after its body). It separates several probes on one line —
  each operand of a short-circuit condition, or `g` and `f` in `f(g(x))`, emitted inner first. It
  is not a bytecode offset. JSON only.
- **`call`** precedes every invoke in an instrumented method; `targetOwner`/`targetName`/
  `targetDesc` are the static target as javac wrote it, while the callee's own `enter` carries the
  runtime class. Emitted only in trace mode.
- **`branch`**: `taken` (jumps) or `key`/`arm` (switches; `arm` `-1` is the default label).
  `targetLine` is where a taken jump goes (`0` for a synthetic target; for a switch, the default
  label's line) — a static property of the instruction, so `taken: false` means fell through,
  whatever javac's polarity. JSON only.
- **`lhs_ref`/`rhs_ref`** on an `IF_ACMPEQ`/`IF_ACMPNE` branch are `SimpleName@identityHash`,
  followed by `=value` only for a `String` (first 80 characters), a JDK number, `Character`,
  `Boolean`, an enum constant's `name()` or a `Class`'s name. The agent never calls an
  application object's `toString()`, which could query, mutate or throw.
- **`sql`** is a legacy name: it carries the first `String` argument of any `method_patterns`
  match, not necessarily SQL.
- `stk` (with `stack`) is an array of up to 12 frame strings.

Text-mode lines:

```text
[Enter] com.example.MyClass::myMethod @D=1 T=1
[Trace] com.example.MyClass::myMethod:42 @D=1 T=1
[Call] com.example.MyClass::myMethod:88 → com/example/B.record @D=2 T=1
[Branch] com.example.MyClass::myMethod:58 IFEQ val=0 → TAKEN @D=1 T=1
[Branch] com.example.MyClass::myMethod:72 TABLESWITCH key=2 → ARM 1 @D=1 T=1
[SQL] com.example.MyClass::myMethod:89 prepareStatement → SELECT ... @D=1 T=1
[Exit] com.example.MyClass::myMethod @D=1 T=1
[Exit] com.example.MyClass::myMethod threw java.lang.IllegalStateException @D=1 T=1
```

### Threads

Every event names its thread by `tid`, even in a filtered trace; the `thread` event supplies the
name. Each event is one `println`, so lines from different threads never interleave mid-line.
Text lines end ` T=<tid>`.

### Switch events are bytecode-level

- `arm` indexes the bytecode label array, not source `case` order: for `case 1..3` compiled to a
  `TABLESWITCH` with `min=1`, `case 1` is `arm 0`.
- A `String` switch compiles to a `hashCode()` `LOOKUPSWITCH`, an `equals` chain and a second
  switch, so it logs **two** events and the first `key` is a hash code.
- An enum switch dispatches on a synthetic `$SwitchMap$` index, not `ordinal()`.

### Instrumenting JDK classes

A probe woven into, say, `java.sql.DriverManager` calls back into
`tools.bytecode.agent.LoggingAgent`, which the platform classloader cannot see unless the agent jar
is also on the boot classpath — hence `-Xbootclasspath/a:`. Such probes are woven into the callee,
so they record the call whoever made it; callers you did not instrument are absent, so those
`enter` events have no parent.

### Call hook

`-Dlogging.agent.hook=<FQCN>` loads a class from the system classpath that observes chosen call
sites in instrumented classes and appends its own records. It implements no interface; it needs
exactly these two public methods (and a public no-arg constructor):

```java
public boolean interestedIn(String owner, String name, String descriptor)
public Map<String, String> onCall(String owner, String name, String descriptor, Object[] args)
```

- `interestedIn` runs at transform time, once per invoke instruction; `true` weaves argument
  capture at that site. `onCall` runs at runtime at those sites only.
- `args` are the boxed arguments in descriptor order, receiver excluded. An empty map emits
  nothing.
- Fields are emitted under `"h"`, keys sorted. An exception from `onCall` propagates into the
  application.
- The hook loads during `premain` and is never instrumented itself; keep its imports JDK-only. A
  missing class, constructor or method aborts the JVM at startup.

```java
package demo;

import java.util.LinkedHashMap;
import java.util.Map;

public class DemoHook {
  public boolean interestedIn(String owner, String name, String descriptor) {
    return name.equals("record");
  }

  public Map<String, String> onCall(String owner, String name, String descriptor, Object[] args) {
    Map<String, String> f = new LinkedHashMap<>();
    f.put("id", String.valueOf(args[0]));
    f.put("label", String.valueOf(args[1]));
    return f;
  }
}
```

With `-Dlogging.agent.json=true -Dlogging.agent.hook=demo.DemoHook`, stderr shows
`[LoggingAgent] call hook → demo.DemoHook`, then per accepted call:

```text
[J] {"t":"hook","tid":1,"cls":"demo.Child","m":"work","l":5,"depth":2,"target":"demo/Base.record","h":{"id":"7","label":"abc"}}
[Hook] demo.Child::work:5 target=demo/Base.record id=7 label=abc T=1
```

`target` is the call instruction's static owner and name. The site is woven in the *calling*
class, so the callee need not match `class_patterns` — here only `demo.Child` is instrumented.

### JFR exception recording

`-Dlogging.agent.jfr=true` does not rewrite classes: it runs a Flight Recorder recording of
`jdk.JavaExceptionThrow` and `jdk.JavaErrorThrow` (with stacks) for the JVM's lifetime, catching
every exception, including implicit NPEs that never reach a `catch`. At shutdown it keeps events
whose stack touches a `class_patterns` class and writes them as JSON (`[]` if none):

```json
[
  {
    "type": "java.lang.NullPointerException",
    "message": "Cannot invoke \"String.length()\" because \"s\" is null",
    "stackTrace": [
      {"class": "com.example.MyClass", "method": "myMethod", "line": 42},
      {"class": "com.example.Caller", "method": "run", "line": 17}
    ]
  }
]
```

Both paths are logged to stderr. The agent uses ASM 9.10.1 (bytecode up to Java 27, major
version 71). `class_patterns` also accepts slash notation.
