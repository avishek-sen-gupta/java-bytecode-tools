# logging-agent — ASM Bytecode Instrumentation Agent

A self-contained Java instrumentation agent that rewrites bytecode at class-load time to capture runtime behavior without modifying source code. Complements the static analysis tools: where `cfg-root` reasons about structure, the logging agent records what actually executes.

**Artifact:** `logging-agent/target/logging-agent-1.0.jar`

## Build

```bash
cd logging-agent && mvn package
# produces: logging-agent/target/logging-agent-1.0.jar (ASM shaded in)
```

## Config File (required)

The agent requires a JSON config file. It is the single source of truth for all instrumentation
parameters. A working one is committed at `logging-agent/example-patterns.json` — copy it and edit
the patterns; every command below assumes you have saved yours as `patterns.json`.

```json
{
  "class_patterns": [
    "com\\.example\\.app\\..*",
    "com\\.example\\.service\\.(Order|Payment).*"
  ],
  "opaque_call_patterns": [
    "java\\..*",
    "javax\\..*",
    "com\\.vendor\\.lib\\..*"
  ],
  "method_patterns": [
    "prepareStatement",
    "executeQuery"
  ]
}
```

- `opaque_call_patterns` — required. Java regexes matched against a **call target's owner**, in dot notation. Only matching owners carry an invoke probe.

  A call probe is the only evidence available for a callee you are not instrumenting: it emits no `enter` event, so without the probe the call is invisible. For a callee you *are* instrumenting the probe is redundant — its own `enter` already records the call. Probing every call site is also what pushes a call-heavy method past the 64K bytecode limit, so the choice is made explicitly rather than defaulted into.

  Nothing is opaque by default, the JDK included — list `java\..*` and friends if you want to see those calls:

  ```json
  {"class_patterns": ["com\\.acme\\..*"], "opaque_call_patterns": ["java\\..*", "javax\\..*"]}
  ```

  An empty list is legal and means no call probes at all.

  Listing an owner in **both** lists is fatal: it asks for the same call to be recorded twice.

  Caveat: the signal is the call site's *declared* owner, which is not always where the method lives. A call to a method inherited from a class you are not instrumenting looks instrumented here and is not; exclude such an owner explicitly.
- `class_patterns` — required, non-empty. Java regexes matched against FQCNs in dot notation.
- `method_patterns` — optional. If present, must be non-empty. Method names intercepted by `enabled` mode.

## Attach

```bash
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=/path/to/patterns.json \
     -Xbootclasspath/a:logging-agent/target/logging-agent-1.0.jar \
     -jar your-app.jar
```

The agent fails with an error if no config file is provided.

**`-Xbootclasspath/a:` is not optional if `class_patterns` matches a JDK class.** A probe woven into,
say, `java.sql.DriverManager` calls back into `tools.bytecode.agent.LoggingAgent`, which the platform
classloader cannot see on the application classpath — the class is instrumented, the run then dies
with `NoClassDefFoundError: tools/bytecode/agent/LoggingAgent` the moment a probe fires. Putting the
agent jar on the bootstrap search path as well is the whole fix. It is harmless when you are
instrumenting only application classes, so every example in these docs carries it.

Two things this does *not* buy you:

- **Interfaces have no bodies.** `java.sql.Connection`, `Statement` and `ResultSet` are interfaces.
  The code that runs belongs to the JDBC driver's implementation classes, which are ordinary
  application-classpath classes — name those in `class_patterns` and no bootstrap trick is needed.
- **Going deeper than the platform is a different problem.** `java.sql` is safe because nothing on
  the agent's own write path uses it. `java.lang.*` and `java.util.*` are not: probes fire during VM
  startup, and anything the logging path itself touches recurses.

Instrumenting a JDK class this way is caller-independent, which a call probe is not: `enter`/`exit`
is woven into the callee, so it records the call whoever made it — including callers you never
instrumented. Their frames are absent from the trace, so such an `enter` has no parent.

## Feature Flags (all default off)

| Flag | Mode |
|------|------|
| `-Dlogging.agent.enabled=true` | Call-site logging — logs the first String arg of every method listed in `method_patterns` |
| `-Dlogging.agent.trace=true` | Line execution trace — logs every source line executed |
| `-Dlogging.agent.branch=true` | Branch decision trace (**implied by `trace`** — set explicitly only to get branches without line events) — logs every conditional jump with runtime operand values and TAKEN/NOT TAKEN outcome, and every `switch` with its runtime key and selected arm |
| `-Dlogging.agent.json=true` | JSON output — replaces human-readable text with newline-delimited JSON events prefixed `[J]` |
| `-Dlogging.agent.stack=true` | Include call stack (up to 12 frames) in every JSON event |
| `-Dlogging.agent.output=<path>` | Write events to a file instead of stderr. NDJSON when combined with `json` |
| `-Dlogging.agent.hook=<fqcn>` | Call hook — a user class on the system classpath observes selected call sites and appends its own records (see below) |
| `-Dlogging.agent.jfr=true` | JFR exception recording — records every exception thrown (including implicit NPEs) via the JDK Flight Recorder |
| `-Dlogging.agent.jfr.output=<path>` | JFR binary output path (default: `jfr-exceptions.jfr`) |
| `-Dlogging.agent.jfr.json.output=<path>` | JSON summary output path (default: `jfr-throws.json`) |

Modes compose freely: `enabled`, `trace`, `branch`, `json`, `stack`, `hook`, and `jfr` can be combined in any combination.

## Call Hook (Mode 7)

`-Dlogging.agent.hook=<fqcn>` loads a user class from the system classpath and lets it observe
selected call sites inside instrumented classes, appending its own records to the agent's stream.

The class implements no interface and needs no build dependency on the agent — it is resolved by
method shape:

```java
public boolean interestedIn(String owner, String name, String descriptor)
public Map<String, String> onCall(String owner, String name, String descriptor, Object[] args)
```

The two methods run at different times:

- `interestedIn` runs at **transform time**, once per `INVOKE*` instruction visited while weaving a
  class. Returning true causes the argument-capture sequence to be woven at that site.
- `onCall` runs at **runtime**, only at the sites `interestedIn` accepted.

`args` holds the resolved arguments, boxed, in descriptor order. The **receiver is excluded**, so
`args[i]` is parameter *i* and `args.length` equals the descriptor's argument count. An empty map
emits nothing, which is how a hook declines an individual call after seeing its arguments.

Hook fields are emitted under `"h"` with **keys sorted**, so output is stable across runs whatever
`Map` implementation the hook returns.

An exception thrown by `onCall` **propagates into the traced application**. A hook that swallowed
its own failures would leave unmarked holes in the event stream.

The hook class and its transitive dependencies are loaded during `premain` and are therefore never
themselves instrumented — keep its imports JDK-only. A missing class, a missing public no-arg
constructor, or either method absent with the exact signature aborts the JVM at startup rather than
degrading silently.

Example hook:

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

```bash
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=patterns.json \
     -Xbootclasspath/a:logging-agent/target/logging-agent-1.0.jar \
    -Dlogging.agent.json=true \
    -Dlogging.agent.hook=demo.DemoHook \
    -cp . demo.Child
```

Stderr carries `[LoggingAgent] call hook → demo.DemoHook`, then one event per accepted call:

```
[J] {"t":"hook","cls":"demo.Child","m":"work","l":5,"depth":2,"target":"demo/Base.record","h":{"id":"7","label":"abc"}}
```

Text mode writes the same fields flat, in the same sorted order:

```
[Hook] demo.Child::work:5 target=demo/Base.record id=7 label=abc
```

`target` is the call instruction's owner and method name, taken from the bytecode: it is the
qualifying expression's static type as javac emitted it, not necessarily the declaring class. The
call site is woven inside the *calling* class, so the callee need not match `class_patterns` and is
never itself transformed — in the example above only `demo.Child` is instrumented while
`demo.Base.record` is the observed target.

## Output

Without `json=true`, events are human-readable lines on stderr:

```
[Enter] com.example.MyClass::myMethod @D=1
[Trace] com.example.MyClass::myMethod:42 @D=1
[Call] com.example.MyClass::myMethod:88 → com/example/B.record @D=2
[Branch] com.example.MyClass::myMethod:58 IFEQ val=0 → TAKEN @D=1
[Branch] com.example.MyClass::myMethod:72 TABLESWITCH key=2 → ARM 1 @D=1
[Branch] com.example.MyClass::myMethod:81 LOOKUPSWITCH key=22 → DEFAULT @D=1
[SQL] com.example.MyClass::myMethod:89 prepareStatement → SELECT ... @D=1
[Exit] com.example.MyClass::myMethod @D=1
```

With `json=true`, each event is a JSON object on stderr, prefixed `[J]`:

```
[J] {"t":"class","cls":"com.example.MyClass","file":"MyClass.java"}
[J] {"t":"enter","cls":"com.example.MyClass","m":"myMethod","desc":"(I)Ljava/lang/String;","depth":1}
[J] {"t":"trace","cls":"com.example.MyClass","m":"myMethod","l":42,"site":3,"depth":1}
[J] {"t":"call","cls":"com.example.MyClass","m":"myMethod","l":88,"site":4,"targetOwner":"com/example/B","targetName":"record","targetDesc":"(ILjava/lang/String;J)Ljava/lang/String;","depth":2}
[J] {"t":"branch","cls":"...","m":"...","l":58,"site":3,"op":"IFEQ","val":0,"taken":true,"targetLine":63,"depth":1}
[J] {"t":"branch","cls":"...","m":"...","l":96,"site":3,"op":"IFNONNULL","ref_null":false,"taken":true,"targetLine":104,"depth":1}
[J] {"t":"branch","cls":"...","m":"...","l":111,"site":3,"op":"IF_ICMPNE","lhs":10,"rhs":6,"taken":true,"targetLine":118,"depth":1}
[J] {"t":"branch","cls":"...","m":"...","l":72,"site":3,"op":"TABLESWITCH","key":2,"arm":1,"targetLine":86,"depth":1}
[J] {"t":"branch","cls":"...","m":"...","l":81,"site":3,"op":"LOOKUPSWITCH","key":22,"arm":-1,"targetLine":95,"depth":1}
[J] {"t":"sql","method":"prepareStatement","sql":"SELECT ...","depth":1}
[J] {"t":"exit","cls":"com.example.MyClass","m":"myMethod","desc":"(I)Ljava/lang/String;","depth":1}
[J] {"t":"throw","cls":"com.example.MyClass","m":"myMethod","l":123,"desc":"(I)Ljava/lang/String;","depth":1}
```

The `class` event is emitted at transform time from the class visitor rather than from woven
bytecode: the source file name is a property of the class, not of any execution of it. It therefore
appears exactly once per instrumented class, however many times the class is used. A class compiled
without debug information carries no `SourceFile` attribute and produces no `class` event — there is
no source file to name. Its human-readable form is `[Class] com.example.MyClass MyClass.java`.

The `targetLine` field on `branch` is the source line control reaches when the jump is taken, and
`0` when the jump's target carries no line information (a synthetic tail). For a switch it is the
line of the `default` label — the per-arm destinations are already conveyed by `arm`. It is a
**static property of the instruction**: two executions of the same branch always report the same
`targetLine`, and only `taken` varies. That removes the need to assume a jump polarity downstream —
`taken: true` means control went to `targetLine`, `taken: false` means it fell through — which
matters because javac's polarity is construct-dependent: an `if` and a `while` jump away from the
guarded block, while a `do { } while (c)` back-edge jumps into it. `targetLine` is JSON-only; the
human-readable branch line is unchanged.

The `desc` field on `enter`, `exit` and `throw` is the JVM method descriptor of the method the event
came from, so overloads, lambdas and synthetic methods sharing a name are told apart without guessing.

The `site` field on `trace` is a per-method probe ordinal, counted from 0 at the start of each
method. It distinguishes several probes reporting the same source line — a short-circuit condition
emits one per operand — and is meaningful only together with the enclosing method. It is assigned in
bytecode order, not source order: javac emits a for-loop's condition after its body. It is **not** a
bytecode offset; `Label.getOffset()` is unresolved during a `ClassReader`-driven visit, so a true
offset is unavailable without ASM's tree API. `site` is JSON-only; the human-readable trace line is
unchanged.

A `call` event is emitted before every `INVOKE*` instruction in an instrumented method, naming the
call target as `targetOwner`, `targetName` and `targetDesc`. That triple is the call site's *static*
type as javac emitted it, so it names the instruction rather than the method actually dispatched to;
the callee's own `enter` event carries the runtime class. This makes caller→callee linkage observed
rather than reconstructed from "the last line seen before the callee's enter", an inference that
cannot order the two calls in `f(g(x))`. The `site` field distinguishes them: both report the same
line, and emission order is inner-then-outer. `call` shares the per-method `site` counter with
`trace`, so a site is unique across both within one method. It is gated on trace mode, exactly as
`trace` is — with `-Dlogging.agent.trace` unset, no `call` events appear. It is unrelated to the
Mode 1 `sql` event, which logs a String *argument* of selected methods rather than a call identity.

Note: the `"t":"sql"` event type and `"sql"` field name are legacy from the original JDBC use case — they carry the first String arg of any matched method, not necessarily SQL.

The `depth` field tracks call nesting. The optional `stk` field is an array of up to 12 frame strings (requires `-Dlogging.agent.stack=true`).

## Writing to a file

`-Dlogging.agent.output=<path>` sends events to a file instead of stderr. It selects the
**destination**; `-Dlogging.agent.json` continues to select the **format**. The two are orthogonal:

| Flags | Destination | Content |
|-------|-------------|---------|
| neither | stderr | `[Branch] com.example.MyClass::myMethod:58 IFEQ val=0 → TAKEN @D=1` |
| `json` | stderr | `[J] {"t":"branch",...}` |
| `output` | file | `[Branch] com.example.MyClass::myMethod:58 IFEQ val=0 → TAKEN @D=1` |
| `output` + `json` | file | `{"t":"branch",...}` |

**The `[J] ` prefix is dropped in the file.** It exists to make events greppable on stderr, which
the agent shares with its own banner, its instrumentation warnings, and the traced application's
output. A file belongs to the agent alone, so events are written bare and the result is valid
NDJSON that `jq` reads directly:

```bash
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=patterns.json \
     -Xbootclasspath/a:logging-agent/target/logging-agent-1.0.jar \
    -Dlogging.agent.branch=true -Dlogging.agent.json=true \
    -Dlogging.agent.output=trace.ndjson \
    -jar myapp.jar

jq -c 'select(.t=="branch")' trace.ndjson    # no grep, no sed
```

The `[Branch]` / `[Trace]` / `[Enter]` tags in text mode **do** appear in the file — those are the
human-readable format itself, not stream framing.

The sink is exclusive: with `output` set, no events reach stderr. Stderr keeps carrying the
`[LoggingAgent]` banner, instrumentation warnings, and the application's own output.

Two behaviours worth knowing:

- **Writes are buffered**, flushed by a JVM shutdown hook. The trace survives normal exit,
  `SIGTERM`, and uncaught exceptions — but `kill -9` and `Runtime.halt()` do not run shutdown
  hooks, so a hard kill loses the buffered tail. This is deliberate: the line probe fires on every
  executed source line, and a write syscall per line would be far too expensive.
- **An unopenable path is fatal.** The agent does not create parent directories and does not fall
  back to stderr; `premain` throws and the JVM aborts. Failing to write a trace you explicitly
  asked for is worse than failing to start.

### Switch events

`TABLESWITCH` and `LOOKUPSWITCH` are not jump instructions and so carry `key` / `arm` instead of
the jump family's operand fields and `taken`:

- `key` — the runtime int on the stack that the switch dispatched on.
- `arm` — index of the selected arm, or **`-1` when the default label was taken**. Like `taken`,
  it is recomputed inside the probe (from `[min..max]` for `TABLESWITCH`, from the key list for
  `LOOKUPSWITCH`), not observed from control flow.

Three things about `arm` are bytecode-level facts, not source-level ones, and will surprise you if
you read the trace as if it described the `switch` you wrote:

- `arm` indexes the **bytecode label array**, not source `case` order. For `case 1..3` compiled to
  a `TABLESWITCH` with `min=1`, `case 1` is `arm 0`.
- `switch` on a `String` compiles to a `hashCode()` `LOOKUPSWITCH` plus an `equals` chain plus a
  second switch over a synthetic index — so you get **two** switch events per execution, and the
  first one's `key` is a **hash code**, not the string.
- `switch` on an enum compiles to a switch over a synthetic `$SwitchMap$` index, so `key` is that
  index, not the constant's `ordinal()`.

These events are producer-only: nothing in the Python pipeline consumes `"t":"branch"` today. The
static `T`/`F` CFG edge labels emitted by `cfg-root` are a separate representation and are not
joined to this runtime trace.

## Mode 5: JFR Exception Recording

`-Dlogging.agent.jfr=true` is independent of the bytecode-instrumentation modes above — instead
of rewriting classes, it starts a JDK Flight Recorder (JFR) recording scoped to
`jdk.JavaExceptionThrow` and `jdk.JavaErrorThrow` events (with stack traces enabled) for the
lifetime of the JVM. This captures **every** exception thrown, including implicit ones (e.g.
`NullPointerException`) that never reach a `catch` block and would be invisible to the other
modes.

On JVM shutdown, the recording is stopped and filtered down to events whose stack trace touches
at least one class matching `class_patterns`, then written as JSON.

Flags:

| Flag | Description |
|------|-------------|
| `-Dlogging.agent.jfr=true` | Enable JFR exception recording |
| `-Dlogging.agent.jfr.output=<path>` | Where to write the raw JFR binary recording (default: `jfr-exceptions.jfr`) |
| `-Dlogging.agent.jfr.json.output=<path>` | Where to write the filtered JSON summary (default: `jfr-throws.json`) |

Output — a JSON array, one object per matching thrown exception:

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

If no matching exceptions were thrown, the JSON file contains `[]`. Both output paths are also
logged to stderr (`[LoggingAgent] JFR recording started → ...` and `... JFR recording written to
...`).

## Examples

```bash
# JSON trace with call stacks
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=patterns.json \
     -Xbootclasspath/a:logging-agent/target/logging-agent-1.0.jar \
    -Dlogging.agent.json=true -Dlogging.agent.stack=true \
    -jar myapp.jar

# Human-readable line + branch trace
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=patterns.json \
     -Xbootclasspath/a:logging-agent/target/logging-agent-1.0.jar \
    -Dlogging.agent.trace=true -Dlogging.agent.branch=true \
    -jar myapp.jar

# Call-site argument logging
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=patterns.json \
     -Xbootclasspath/a:logging-agent/target/logging-agent-1.0.jar \
    -Dlogging.agent.enabled=true \
    -jar myapp.jar

# Parse JSON events
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=patterns.json \
     -Xbootclasspath/a:logging-agent/target/logging-agent-1.0.jar \
    -Dlogging.agent.branch=true \
    -Dlogging.agent.json=true \
    -jar myapp.jar \
  | grep '^\[J\]' | sed 's/^\[J\]//' | jq .

# JFR exception recording (independent of the other modes)
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=patterns.json \
     -Xbootclasspath/a:logging-agent/target/logging-agent-1.0.jar \
    -Dlogging.agent.jfr=true \
    -Dlogging.agent.jfr.output=/tmp/myapp-exceptions.jfr \
    -Dlogging.agent.jfr.json.output=/tmp/myapp-throws.json \
    -jar myapp.jar
```

## Notes

- Bytecode compatibility: the agent uses ASM 9.10.1 which supports up to Java 27 (bytecode major version 71).
- `class_patterns` regexes are matched against dot-separated FQCNs; slash notation is also accepted.

## When a method exceeds the 64K bytecode limit

Instrumentation adds bytecode: a probe per source line, per conditional, and per call site. On a
long or call-heavy method that can push it past the JVM's 64K per-method limit.

The agent **halts the JVM** rather than loading the class untransformed. A transformer that throws
is ignored by the JVM, so the run would otherwise continue and produce a trace missing every event
from that class, with nothing in the output to say so — a partial trace that looks complete.

The `-D` flags gate *output*, not weaving: line and branch probes are woven whether or not you
enable trace mode, so turning it off does not shrink the method. Two things do:

- `opaque_call_patterns` — narrowing it removes call probes for owners you can step into. Helps a
  call-heavy method; will not help one that is simply very long.
- `class_patterns` — stop instrumenting the class. The only option when the length is the problem.
