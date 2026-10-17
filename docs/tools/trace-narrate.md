# trace-narrate — The folded trace as pseudocode

What did the program actually do, in readable form? `trace-narrate` renders [`trace-fold`](trace-fold.md) output as indented pseudocode: each call, each decision and which way it went, with loop passes shown as runs. Every number on the page comes from the fold.

## Quick use

```bash
mkdir -p agent-run
javac --release 21 -g -d agent-run test-fixtures/src/com/example/app/TraceDemo.java
cat > agent-run/patterns.json <<'JSON'
{"class_patterns": ["com\\.example\\.app\\.TraceDemo"], "opaque_call_patterns": ["java\\..*"]}
JSON
AGENT=logging-agent/target/logging-agent-1.0.jar
java -javaagent:"$AGENT"=class_patterns=agent-run/patterns.json -Xbootclasspath/a:"$AGENT" \
  -Dlogging.agent.json=true -Dlogging.agent.trace=true \
  -Dlogging.agent.output=agent-run/trace.ndjson -cp agent-run com.example.app.TraceDemo
uv run --project python trace-walk --input agent-run/trace.ndjson \
  | uv run --project python trace-project --source-dir test-fixtures/src \
  | uv run --project python trace-fold \
  | uv run --project python trace-narrate --output narrative.txt
cat narrative.txt
```

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | `trace-fold` NDJSON. Reads stdin if omitted. |
| `--output <file>` | Write the rendering here instead of stdout. |

## Output

From the Quick use (start):

```text
com.example.app.TraceDemo.main([Ljava/lang/String;)V
  call
    com.example.app.TraceDemo.<init>()V
      call java/lang/Object.<init>()V [uninstrumented]
  call
    com.example.app.TraceDemo.run(I)V
      loop:for (i < limit) @20 ×100
        passes 1-37
          if (i == 37) @21 → else
          call
            com.example.app.TraceDemo.step(I)V
        pass 38
          if (i == 37) @21 → then
```

## Known limitations

- **Same control flow is not the same computation** — inherited from [`trace-fold`](trace-fold.md).

## Related tools

- [`trace-fold`](trace-fold.md) — produces the input.
- [`trace-md`](trace-md.md) — a browsable view of the raw trace instead.
- Recipe: [what actually ran at runtime](../recipes.md#what-actually-ran-at-runtime).

## Details

### Input

A `trace-fold` output. Beyond the runs themselves, the renderer reads the `items` each run and each loop names in the enclosing invocation's `body` — that is how a call is shown inside the pass it happened in, and how a loop's hundred calls avoid being listed a second time at the method's own level.

### The format

Two spaces per level. Nesting depth is the only visual dimension, because nesting is the thing being shown.

```
demo.Demo.main([Ljava/lang/String;)V
  call demo.Demo.<init>()V [no source]
    call java/lang/Object.<init>()V [uninstrumented]
  call demo.Demo.run(I)V
    loop:for @7 ×100
      passes 1-37
        if @8 → else
        call demo.Demo.step(I)V
      pass 38
        if @8 → then
        call demo.Demo.hiccup(I)V
      passes 39-100
        if @8 → else
        call demo.Demo.step(I)V
```

| Line | Meaning |
|---|---|
| `Thread <name> (<tid>)` | Heads each thread's roots when the run used more than one thread; the roots are indented under it. |
| `cls.method desc` | An invocation. Roots sit at the left margin. |
| `call cls.method desc` | A call, named by the invocation that **answered** it — the runtime class, which is what the signature covers, not the call site's static type. |
| `sql @line method text...` | An SQL emission, shown at its body item's position. Line is where the call happened, method is the JDBC method (`prepareStatement`, `executeQuery`, etc), and text is the SQL (truncated if long). |
| `hook @line target payload` | A hook invocation, shown at its body item's position. Line is where the hook fired, target is the hook method, and payload is the hook's data (e.g. `map=Screen001`). |
| `… [threw <exception class>]` | The invocation ended by an exception leaving it. |
| `… [unterminated]` | The trace ran out while the frame was still open — a fact about the capture, not the program. |
| `… [no source]` | `sourceMissing`: the source could not be read, so calls are shown but no constructs. |
| `… [uninstrumented]` | The call had no traced callee. The static target is named instead. |
| `kind @line ×N` | A loop and its iteration count, followed by its runs. |
| `passes N-M` / `pass N` | One run. A single-pass run says `pass`. Bounds are **1-based and inclusive**. |
| `kind @line → arm` | A non-loop construct and the arm it took, or `→ (not taken)` when it never ran. |
| `×N (N distinct passes — not folded)` | The fold declined to summarise this loop; no runs are printed because there are none worth printing. |

Reading the runs: `pass 38` is the pass where `i` is 37, because `i` starts at 0 and passes are counted from 1.

### The whole pipeline

`trace-narrate` is the last of five stages. Every stage reads stdin when `--input` is omitted and
writes stdout when `--output` is, so the four chain directly — diagnostics go to stderr and do not
corrupt the pipe.

<!-- not-run -->
```bash
# 1. capture — patterns.json: copy logging-agent/example-patterns.json and edit the patterns
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=patterns.json \
     -Xbootclasspath/a:logging-agent/target/logging-agent-1.0.jar \
     -Dlogging.agent.json=true -Dlogging.agent.trace=true \
     -Dlogging.agent.output=trace.ndjson -cp classes demo.Demo

# 2-5. events -> invocation graph -> per-construct decisions -> folded runs -> text
uv run --project python trace-walk --input trace.ndjson \
  | uv run --project python trace-project --source-dir src \
  | uv run --project python trace-fold \
  | uv run --project python trace-narrate
```

`-Dlogging.agent.trace=true` implies branch capture, so no separate flag is needed: a construct
whose arms share a source line is settled from branch events. Passing
`-Dlogging.agent.branch=false` disables them and leaves those constructs unresolved.

Each stage also takes `--output`, which is what you want when inspecting an intermediate — the
projected NDJSON is how a subtree-duplication bug was found that the rendered text could not show:

<!-- not-run -->
```bash
uv run --project python trace-walk    --input trace.ndjson    --output walk.ndjson
uv run --project python trace-project --input walk.ndjson --source-dir src --output projected.ndjson
uv run --project python trace-fold    --input projected.ndjson --output folded.ndjson
uv run --project python trace-narrate --input folded.ndjson    --output narrated.txt
```

### Worked example

The fixture the pipeline exists for — a hundred iterations, one of them different:

```java
package demo;
public class Demo {
  int total = 0;
  void step(int n) { total = total + n; }
  void hiccup(int n) { total = total - n; }
  void run(int limit) {
    for (int i = 0; i < limit; i++) {
      if (i == 37) { hiccup(i); } else { step(i); }
    }
  }
  public static void main(String[] a) { new Demo().run(100); }
}
```

Running the five commands above on it produces exactly the block shown under [The format](#the-format): fourteen lines standing for 816 trace events and 103 invocations, with the one anomalous iteration named by its position.

Changing the condition to `i == -1` — never true — and re-running the same pipeline collapses the loop to a single run, which is how the rendering demonstrates it is reporting the trace rather than the shape of the source:

```
demo.Demo.main([Ljava/lang/String;)V
  call demo.Demo.<init>()V [no source]
    call java/lang/Object.<init>()V [uninstrumented]
  call demo.Demo.run(I)V
    loop:for @7 ×100
      passes 1-100
        if @8 → else
        call demo.Demo.step(I)V
```

### The limit: same control flow is not same computation

The rendering inherits [`trace-fold`](trace-fold.md)'s limit. The trace carries no values, so `passes 1-37` says those thirty-seven passes made the same decisions and the same calls — not that they computed the same thing. A loop summing an array renders identically regardless of what it summed.
