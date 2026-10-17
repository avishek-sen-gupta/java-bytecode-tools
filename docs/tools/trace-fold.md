# trace-fold — Collapse repeated invocations and loop passes

A hundred loop passes, one different — which one? `trace-fold` signs every invocation by its control flow and folds loop passes into runs, so `1-37`, `38`, `39-100` is what you read instead of a hundred copies.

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
  | uv run --project python trace-fold --output folded.ndjson
```

## Options

| Option | Meaning |
|---|---|
| `--input <file>` | `trace-project` NDJSON. Reads stdin if omitted. |
| `--output <file>` | Write here instead of stdout. |
| `--split-ratio <float>` | Declare a loop degraded when distinct runs exceed this fraction of its passes. Default 0.5. |

## Output

The stream with each invocation signed and each loop's passes grouped into `runs`. Stderr
summarises, e.g. on the Quick use:

```text
104 invocations signed, 6 distinct / 104 signatures, 1 folded / 1 outer loops, 0 degraded / 1 outer loops
```

## Known limitations

- **Same control flow is not the same computation.** Two passes that took the same branches fold
  together even if their values differed.
- **A loop with too many distinct runs is reported as degraded, not summarised** — tune
  `--split-ratio` if needed.

## Related tools

- [`trace-project`](trace-project.md) — produces the input.
- [`trace-narrate`](trace-narrate.md) — render it.

## Details

### Input

A `trace-project` output. Each body item and each loop decision's `passes` — their `decisions` and the `items` they name in the invocation's `body` — are what the fold reads; both are produced by `trace-project` and require nothing extra at capture time beyond what that tool already demands.

### Output Schema

The projected stream, with `signature` added to every invocation node and each decision's `passes` replaced by `runs`, `degraded` and `distinctPasses`:

```json
{
  "n": "inv",
  "id": 42,
  "depth": 3,
  "tid": 1,
  "method": {
    "cls": "demo.Demo",
    "method": "run",
    "desc": "(I)V"
  },
  "file": "Demo.java",
  "exitKind": "normal",
  "exception": "",
  "signature": "0f5a2c9e17b3d004",
  "body": [
    "…"
  ],
  "decisions": [
    {
      "kind": "loop:for",
      "line": 7,
      "taken": [
        "header",
        "body"
      ],
      "iterations": 100,
      "degraded": false,
      "distinctPasses": 3,
      "items": [
        2,
        3,
        4,
        7,
        8,
        9
      ],
      "runs": [
        {
          "first": 1,
          "last": 37,
          "signature": "8752ac36638ce77a",
          "items": [
            2,
            3,
            4
          ],
          "decisions": [
            "…"
          ]
        },
        {
          "first": 38,
          "last": 38,
          "signature": "ea9dc7b57d8b227a",
          "items": [
            187,
            188,
            189
          ],
          "decisions": [
            "…"
          ]
        },
        {
          "first": 39,
          "last": 100,
          "signature": "8752ac36638ce77a",
          "items": [
            192,
            193,
            194
          ],
          "decisions": [
            "…"
          ]
        }
      ],
      "children": [
        "…folded decisions…"
      ]
    }
  ],
  "sourceMissing": false
}
```

- `signature` — a 16-hex-character digest of the invocation's whole execution shape.
- `runs` — one entry per maximal stretch of consecutive passes sharing a pass signature. A pass signature covers the decisions the pass made **and the calls it made**, read from the body items the pass names in `items`: two passes that took the same arm but called different methods are not the same pass, and a decisions-only signature would fold them into one run and delete the difference from the output. `first` and `last` are **1-based and inclusive**, so they read the way a person counts iterations. `decisions` holds the folded decisions of the run's first pass, which by construction are the decisions of every pass in it. Empty for a construct with no loop body, and empty when `degraded`.
- `items` — on a run, the body indices of its **first** pass, which by construction stand for every pass in it; on the decision, every index its passes covered, kept even when `degraded`. Both are what say these items ran *inside* the loop rather than beside it: [`trace-narrate`](trace-narrate.md) shows a call under the pass it happened in, and shows it once.
- `degraded` — `true` when the fold **declined to summarise**. It does not mean the loop was uniform; it means the opposite, and `runs` is empty for that reason rather than for lack of iterations.
- `distinctPasses` — the number of runs the loop would have produced, reported whether or not they were emitted, so a degraded loop still says how badly it fragmented.

### What the signature covers, and what it deliberately excludes

Signing is **bottom-up and deep**: an invocation's signature covers its own decisions and, recursively, the signatures of everything it called. Two invocations share a signature only when the whole subtree beneath them matched, so "a hundred identical iterations" is a claim that has been checked rather than one that merely looks true from the top.

Included:

- the invocation's **runtime class**, taken from its own `method.cls` — never from a call site's `target.cls`, which is the static type. Folding `ArrayList.add` together with `LinkedList.add` would be the most misleading thing this tool could do.
- `exitKind`, so returning and throwing along the same path never fold together.
- every decision's `kind`, `line`, `taken` arms, and nested children.
- for a call with instrumented callees, those callees' shapes; for a call with none, the static target triple, so two different uninstrumented callees stay apart.
- the order of calls.

Excluded, on purpose:

- **Trip-count magnitude.** Only a ran/did-not-run bit is kept. With counts in the signature, `process(10 items)` and `process(11 items)` never fold, and since almost every real loop is data-dependent, almost nothing would fold at all. Zero-versus-nonzero is a shape difference; ten-versus-eleven is a magnitude, and it stays visible in `iterations`.
- **Step lines and site ordinals.** Steps are implied by the decisions; including them would split invocations that made identical decisions merely because a step landed on a different line.
- **SQL and hook nodes.** A signature is a control-flow identity, and SQL text is data. Hook payloads naming screens are arguably control flow — an open question deliberately settled as "excluded for now".

### The limit: same control flow is not same computation

The trace carries **no values**. Two passes that made identical decisions fold together even if they computed entirely different things — a loop summing an array signs the same on every pass regardless of what it summed. The signature answers "same control flow", not "same computation". Reading a run as "these 62 iterations did the same work" is an over-reading of what the data supports.

### Degradation is a refusal, not a summary

When a loop's passes nearly all differ — a stateful accumulator, a loop over heterogeneous input — there is no summary worth printing. Emitting a thousand runs drowns the reader; folding them as though uniform lies. So the fold declines: `degraded: true`, `runs: []`, and `distinctPasses` saying how many there would have been.

The threshold is `distinct runs > split_ratio × passes`. The default of `0.5` **has no evidence behind it** — it is a guess that half the passes differing is already too many to be a summary. `--split-ratio` exists because that guess should be adjustable.

### Example

The fixture the tool exists for: a uniform loop with a single anomalous pass.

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

<!-- not-run -->
```bash
# patterns.json: copy logging-agent/example-patterns.json and edit the patterns
java -javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=patterns.json \
     -Xbootclasspath/a:logging-agent/target/logging-agent-1.0.jar \
     -Dlogging.agent.json=true -Dlogging.agent.trace=true \
     -Dlogging.agent.output=trace.ndjson -cp classes demo.Demo

uv run --project python trace-walk    --input trace.ndjson    --output walk.ndjson
uv run --project python trace-project --input walk.ndjson --source-dir src --output projected.ndjson
uv run --project python trace-fold    --input projected.ndjson --output folded.ndjson
# 103 invocations signed, 5 distinct / 103 signatures, 1 folded / 1 outer loops, 0 degraded / 1 outer loops
```

`run`'s loop folds to:

```
loop:for@7 iterations=100 degraded=False distinctPasses=3
  runs 1-37   sig=0c7549062eedbc44  [('if', ('else',))]
  runs 38-38  sig=d6028d802574c435  [('if', ('then',))]
  runs 39-100 sig=0c7549062eedbc44  [('if', ('else',))]
```

The first and third runs share a signature; the middle one differs. **Note the off-by-one against the source:** the anomaly is at `i == 37`, but it is the **38th** pass, because `i` starts at 0 and passes are numbered from 1. Bounds of `(1,36)/(37,37)/(38,100)` would mean the numbering had gone 0-based.

Changing the condition to `i == -1` — never true — and re-running the same pipeline collapses the loop to a single run, which is how the fold demonstrates it is discriminating rather than always splitting:

```
loop:for@7 iterations=100 degraded=False distinctPasses=1
  runs 1-100  sig=9ee3ee8cb488695b  [('if', ('else',))]
```

That run's own stderr summary reads `103 invocations signed, 4 distinct / 103 signatures, …` — one distinct signature fewer than the `i == 37` case, because `hiccup` never ran.

The run summary on stderr is the tool's own honesty check. A loop nested inside another loop's body is deliberately not counted; the population is the outer loops, chosen because it is invariant under `--split-ratio` where the all-decisions count was not.
