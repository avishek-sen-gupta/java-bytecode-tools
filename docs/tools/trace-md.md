# trace-md — Browse a raw agent trace as a collapsible outline

Where did this run spend its events? `trace-md` reads the agent's NDJSON directly — no walk, project or fold — and writes a Markdown outline and/or a self-contained HTML page where every frame is collapsible and says how many events lie beneath it.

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
uv run --project python trace-md agent-run/trace.ndjson --source-root test-fixtures/src \
  --output-md report.md --output-html report.html
head -20 report.md
```

## Options

| Option | Meaning |
|---|---|
| `<trace.ndjson>` | Required positional. The agent's NDJSON. |
| `--output-md <file>` | Markdown outline with summary sections. |
| `--output-html <file>` | Self-contained collapsible HTML page. |
| `--source-root <dir>` | Resolve classes to `.java` files to annotate branches with their condition text. |
| `--sql-only-class <regex>` | Keep only SQL from matching classes. Repeatable. |
| `--exclude-class <regex>` | Drop matching classes entirely. Repeatable. |
| `--exclude-method <regex>` | Drop matching methods (bare name). Repeatable. |
| `--program-entry <regex>` | Label matching frames `PROGRAM` and rule them off. Matches the bare name or `class.method`. Repeatable. |
| `--max-sql-chars <n>` | SQL length shown in the outline; 0 disables. Default 120. |
| `--max-period <n>` | Longest repeating unit the collapser looks for, in outline items. Default 16. |

At least one of `--output-md` and `--output-html` is required.

## Output

An outline of `CALL`, `CODE`, branch and SQL lines, with straight-line runs folded into blocks, loop iterations collapsed, and every frame annotated with the events below it — which is how the expensive branch of a run is found without reading the cheap ones. A run with several threads shows one `Thread <name> (<tid>)` group per thread; a single-thread run looks as before.

## Known limitations

- **Branch polarity reads inverted from the source** — see Details.
- **Traces from an agent older than thread tagging are rejected** — every agent event must carry a
  `tid`, and one without it fails with `KeyError: 'tid'`. Re-capture with the current agent.
- **No folding by signature** — for loop runs and pseudocode, use the [walk/project/fold/narrate pipeline](trace-narrate.md).

## Related tools

- [`logging-agent`](logging-agent.md) — produces the input.
- [`trace-narrate`](trace-narrate.md) — the folded alternative.

## Details

### Input

Bare NDJSON from the agent, or a whole build log containing it. Lines are accepted with or without the `[J] ` prefix, and non-JSON lines are skipped, so a Maven log can be passed in unfiltered.

<!-- not-run -->
```bash
JAVA_TOOL_OPTIONS="-javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=patterns.json \
  -Dlogging.agent.enabled=true -Dlogging.agent.trace=true -Dlogging.agent.branch=true \
  -Dlogging.agent.json=true -Dlogging.agent.output=trace.ndjson" \
mvn -o test -pl <module> -Dtest='<Class>#<method>' -DskipTests=false
```

Without `-Dlogging.agent.output=`, the agent writes to **stderr**, so a plain `> file` captures the build log and none of the events. `2> file` works and needs no filtering. Check the capture with `wc -l` before rendering: a few hundred lines means the events went elsewhere.

### The five reductions

Applied in this order, each reporting what it removed:

1. **Select** — `--sql-only-class`, `--exclude-class`, `--exclude-method`. SQL is captured at the *call site*, so the framework class that issues the queries is usually worth reducing to its SQL rather than excluding outright: exclude it and the statements go too.
2. **Fold** — each contiguous run of line events inside one method becomes one `CODE` block naming its line span. A query does not split the run; it is absorbed into the block that issued it, which is the only surviving record of which code ran the SQL.
3. **Group** — queries issued before any traced code have no block to attach to, so a run of them becomes one `SQL BEFORE ANY TRACED CODE` node instead of dozens of flat lines ahead of the first real structure.
4. **Mark** — frames matching `--program-entry` are labelled `PROGRAM` and ruled off with a full-width banner, pulled back out of the tree's indentation. Nothing is marked unless asked: a method called `main` is a convention, not a fact about every trace.
5. **Collapse** — runs of structurally identical items become one `REPEAT xN`. The comparison is structural, so a repeated *call* collapses whole rather than only the lines inside it. An entry point and an ordinary call to the same method never collapse together.

The header of both outputs carries events read, events kept and outline lines, so a filter that quietly discarded everything is visible rather than silent. **An unmatched `--exclude-class` fails silently** — a kept count far above what was expected means a regex did not match.

### Branch polarity is inverted from the source

At an `IFEQ` the jump is taken when the source condition was **false**, so `taken=True` usually means the guarded block was *skipped*. Both outputs repeat this warning, because reading it the other way inverts every decision on the page.

### What the HTML does that the Markdown cannot

The Markdown outline is a flat tree: reading past a subtree means scrolling past every line in it. The HTML page loads nothing — no script, stylesheet or font — so it opens straight from a filesystem path, and:

- every `CALL` and `REPEAT` carries the event count below it, a collapsed loop counting its body times its iterations;
- a `CODE` block that issued SQL is expandable and reports its query count; blocks that issued none stay flat, so the page is not full of disclosure arrows revealing nothing;
- clicking a SQL line reveals the whole statement, whatever `--max-sql-chars` clipped;
- the top level starts expanded and everything below starts closed — except a `PROGRAM` frame, which is expanded wherever it sits, along with every frame on the path down to it, since a closed ancestor would hide it.

### Overlap with the folding pipeline

[`trace-fold`](trace-fold.md) already folds, and does it better: its signatures are deep and bottom-up, so "a hundred identical iterations" is a checked claim rather than a structural resemblance. `trace-md`'s own fold is shallower — signature equality over one level of outline items, capped at `--max-period`.

The duplication persists because the folded stream does not carry what this outline is built from. To delete `trace-md`'s fold and render from `trace-fold` output instead, the pipeline would first have to carry:

- **SQL attached to the code block that issued it.** `trace-fold` excludes SQL from signatures on the grounds that a signature is a control-flow identity and SQL text is data — correct for signing, but the attachment itself is what connects a statement to the code that ran it.
- **Branch polarity and resolved source text.** `taken` arms survive the projection; the condition's source line is resolved here from `--source-root`.
- **Program-entry marking.** A property of the traced system, decided from a caller-supplied pattern.

Until then the two are separate answers to separate questions: `trace-md` is one command over a raw capture, `trace-fold` is a stage in a pipeline that has already parsed source and projected the walk.

### Measured

On a 2,174,844-event capture with one `--sql-only-class`, one `--exclude-method` and one `--exclude-class`: **1,730,676 events kept**, both outputs written in **48s** wall (58M of Markdown, 60M of HTML). Reductions are only as strong as the filter set — a capture dominated by generated classes falls to a few percent of its events, and one without them barely moves.

The whole input is read into memory before anything is folded, so peak memory scales with the capture, not with the outline.
