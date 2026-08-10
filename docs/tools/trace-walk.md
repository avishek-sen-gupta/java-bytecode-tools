# trace-walk — Agent NDJSON Trace to Invocation Tree

Turns the [`logging-agent`](logging-agent.md)'s flat NDJSON event stream into an invocation tree: one node per method invocation, carrying its ordered body of line steps and call sites, with callee invocations attached at the call site that produced them.

**Invocation:** `uv run --project python trace-walk [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | Trace NDJSON produced by the agent (reads stdin if omitted) |
| `--output <file>` | no | Write the walk JSON to file (writes stdout if omitted) |

## Input

A trace produced by `logging-agent` with both JSON and line tracing enabled:

```bash
# patterns.json: copy logging-agent/example-patterns.json and edit the patterns
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=patterns.json \
     -Xbootclasspath/a:logging-agent/target/logging-agent-1.0.jar \
     -Dlogging.agent.json=true -Dlogging.agent.trace=true \
     -cp classes demo.Demo 2> trace.ndjson
```

The walk needs `enter`/`exit`/`throw` events for the frame structure, `trace` events for line steps, `call` events for call sites, `class` events for the source-file mapping, and — when branch mode was on — `branch` events for conditional-jump outcomes. The agent writes these to stderr interleaved with its own banner lines and a `[J] ` prefix; both are stripped on read, so the raw stderr capture can be passed straight in.

## Output Schema

```json
{
  "sources": {"com.example.C": "C.java"},
  "roots": [
    {
      "method": {"cls": "com.example.C", "method": "work", "desc": "(I)V"},
      "exitKind": "normal",
      "body": [
        {"what": "step", "line": 14, "site": 0},
        {"what": "branch", "line": 14, "taken": true, "targetLine": 20},
        {"what": "call", "line": 15, "site": 1,
         "target": {"cls": "com/example/B", "method": "record", "desc": "(I)V"},
         "callees": [ { "…nested invocation…" } ]}
      ]
    }
  ]
}
```

`roots` is a list because a trace can contain several top-level invocations — a single root is a presentation concern, not a fact about the stream.

`exitKind` is one of `normal`, `threw`, or `unterminated`. An `unterminated` invocation is a frame still open when the stream ended: a hard kill loses the trace's buffered tail, and such frames are kept rather than dropped, because discarding them would hide exactly the execution being investigated.

`callees` holds zero or one invocation. It is empty when the target was not instrumented — there is no `enter` event for it, so there is nothing to attach.

A `branch` body item records one conditional jump: `taken` is that execution's outcome, and `targetLine` is the source line control reaches when the jump is taken (`0` when the target carries no line information). `targetLine` is a static property of the instruction — only `taken` varies between executions. Branch items appear **only** when the trace was captured with `-Dlogging.agent.branch=true`; without that flag the body contains steps and calls alone.

### `target.cls` and `method.cls` are different namings of different things

`target.cls` on a call site is the **slash-separated static owner** recorded at the call instruction. A callee invocation's own `method.cls` is the **dotted runtime class** of the object actually dispatched to. Under virtual dispatch the two legitimately differ:

```json
{"what": "call", "target": {"cls": "java/util/List", "method": "add"},
 "callees": [{"method": {"cls": "java.util.ArrayList", "method": "add"}}]}
```

A reader comparing the two naively — by string equality, or after normalising slashes — will conclude the walk has mismatched a callee to the wrong call site. It has not.

## Example

Given `Demo.java`:

```java
package demo;
public class Demo {
  int total = 0;
  void add(int n) { total += n; }
  void run(int limit) {
    for (int i = 0; i < limit; i++) {
      if (i % 2 == 0) { add(i); }
    }
  }
  public static void main(String[] args) {
    Demo d = new Demo();
    d.run(5);
    System.out.println(d.total);
  }
}
```

traced with `class_patterns` matching `demo\.Demo` and walked:

```bash
uv run --project python trace-walk --input trace.ndjson --output walk.json
```

the invocation tree is:

```
sources: {'demo.Demo': 'Demo.java'}
main([Ljava/lang/String;)V normal
  call@11/1 -> demo/Demo.<init>
    <init>()V normal
      call@2/1 -> java/lang/Object.<init>
  call@12/3 -> demo/Demo.run
    run(I)V normal
      call@7/2 -> demo/Demo.add
        add(I)V normal
      call@7/2 -> demo/Demo.add
        add(I)V normal
      call@7/2 -> demo/Demo.add
        add(I)V normal
  call@13/5 -> java/io/PrintStream.println
```

`add` appears three times — `i` is 0, 2 and 4 for `limit=5`. All three come from the same call site (line 7, site 2), each as its own entry. `java/lang/Object.<init>` and `java/io/PrintStream.println` are call sites with no callees: both lie outside the instrumented set.

Truncating the trace mid-execution leaves the open frames visible rather than dropping them:

```
main unterminated
  <init> normal
  run unterminated
    add unterminated
```
