# trace-walk — Agent NDJSON Trace to Invocation Graph

Turns the [`logging-agent`](logging-agent.md)'s flat NDJSON event stream into an invocation graph: one node per method invocation, carrying its ordered body of line steps and call sites, with edges linking each call site to its callee.

**Invocation:** `uv run --project python trace-walk [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | no | Trace NDJSON produced by the agent (reads stdin if omitted) |
| `--output <file>` | no | Write the walk NDJSON to file (writes stdout if omitted) |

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

NDJSON: one node or edge per line, in **post-order**. A callee's node line and the `call` edge naming it both precede the caller's node line, so every consumer can process the stream in a single pass without sorting or building the full tree in memory.

The discriminator (`n` or `e`) is written first on every line, so a reader can classify without parsing the whole record.

### Node lines

Three kinds: `inv` (invocation), `sql` (SQL emission), `hook` (hook invocation).

**Invocation:**
```json
{"n": "inv", "id": 42, "depth": 3, "method": {"cls": "demo.Demo", "method": "run", "desc": "(I)V"}, "file": "Demo.java", "exitKind": "normal", "body": [...]}
```

- `id` — unique node id, from 1. Zero is reserved as NO_ID.
- `depth` — call stack depth (0 for roots).
- `method.cls` — **runtime class** (dotted), the class actually dispatched to.
- `file` — source file, one per node. The old `sources` map dissolved into per-node `file` fields; it is reconstructable by collecting `(cls, file)` pairs. Safe in one pass because the agent emits a `class` event when it transforms the class, which necessarily precedes any invocation of that class.
- `exitKind` — one of `normal`, `threw`, or `unterminated`. An `unterminated` invocation is a frame still open when the stream ended: a hard kill loses the trace's buffered tail, and such frames are kept rather than dropped, because discarding them would hide exactly the execution being investigated.
- `body` — ordered list of steps, branches, calls. `body` keeps its call items but **drops `callees`**; the `call` edge carries that linkage instead.

**SQL:**
```json
{"n": "sql", "id": 57, "line": 2430, "method": "prepareStatement", "text": "select * from demo_orders"}
```

SQL events used to be silently discarded (`EventKind` had no member for them). They are now nodes. Their body item in the caller's invocation is `{"what": "sql", "line": 2430}`, and the SQL text lives on the node because it can run to kilobytes and has no business inflating a body that a loop pass indexes into. Attribution is to the innermost open frame.

**Hook:**
```json
{"n": "hook", "id": 58, "line": 430, "target": "com/example/Base.process", "payload": {"map": "Screen001"}}
```

Hook events used to be silently discarded. They are now nodes. Their body item in the caller's invocation is `{"what": "hook", "line": 430}`, and the payload lives on the node. Attribution is to the innermost open frame, matching how `trace`, `branch` and `call` events are attributed.

### Edge lines

Three kinds: `call` (call site to callee), `emits` (frame to SQL), `hooks` (frame to hook).

**Call:**
```json
{"e": "call", "from": 42, "to": 40, "slot": 2}
```

- `from` — caller's node id.
- `to` — callee's node id. Zero when the target was not instrumented.
- `slot` — index of the call item within the caller's `body`. Every edge's `slot` indexes a real body item — that invariant is what preserves *where in the execution* the callee happened.

**Emits / Hooks:**
```json
{"e": "emits", "from": 56, "to": 57, "slot": 9}
{"e": "hooks", "from": 56, "to": 58, "slot": 11}
```

Same structure as `call`. An empty `to` (0) means the edge could not be linked.

A `branch` body item records one conditional jump: `taken` is that execution's outcome, and `targetLine` is the source line control reaches when the jump is taken (`0` when the target carries no line information). `targetLine` is a static property of the instruction — only `taken` varies between executions. Branch items appear **only** when the trace was captured with `-Dlogging.agent.branch=true`; without that flag the body contains steps and calls alone.

### Post-order is a guarantee

`trace-walk` gets post-order for free: a frame is complete exactly at its `exit` event, and its children have all exited already. Every consumer relies on this property, so no consumer has to sort or buffer the full graph.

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
uv run --project python trace-walk --input trace.ndjson --output walk.ndjson
```

the invocation graph is emitted as post-order NDJSON. Node ids run from 1, and a callee's node always precedes its caller's. `add` appears three times — `i` is 0, 2 and 4 for `limit=5` — each with its own node and `call` edge, all from the same call site (line 7, site 2). `java/lang/Object.<init>` and `java/io/PrintStream.println` are call sites with `to: 0` edges: both lie outside the instrumented set.

Truncating the trace mid-execution leaves the open frames visible rather than dropping them: their `exitKind` is `unterminated`.
