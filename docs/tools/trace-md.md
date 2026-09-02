# trace-md — A Raw Agent Trace as a Collapsible Outline

Reads a [`logging-agent`](logging-agent.md) NDJSON trace and writes an outline of it: Markdown for reading top to bottom, and a self-contained HTML page whose every frame is a nested `<details>`, so a reader opens only the path that matters. Each frame advertises how many events lie below it, which is how the expensive branch of a run is found without reading the cheap ones.

It reads the agent's output **directly** — no `trace-walk`, no `trace-project`, no `trace-fold` — and does its own folding on the way past. That is a deliberate duplication; see [Overlap with the folding pipeline](#overlap-with-the-folding-pipeline).

**Invocation:** `uv run --project python trace-md <trace.ndjson> --output-html report.html [options]`

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `<trace.ndjson>` | yes | Input NDJSON trace (positional) |
| `--output-md <file>` | at least one of the two | Markdown outline, with summary sections |
| `--output-html <file>` | at least one of the two | Self-contained collapsible HTML page |
| `--source-root <dir>` | no | Source root for resolving a class to its `.java`, to annotate branches with the condition text |
| `--sql-only-class <regex>` | no | Class whose SQL is kept and whose other events are dropped (repeatable) |
| `--exclude-class <regex>` | no | Class to drop entirely (repeatable) |
| `--exclude-method <regex>` | no | Method to drop entirely, matched on the bare name (repeatable) |
| `--program-entry <regex>` | no | Method that starts a program, matched on the bare name or on `class.method`; matching frames are labelled `PROGRAM` and ruled off with a banner (repeatable) |
| `--max-sql-chars <n>` | no | Statement length shown in the outline body; `0` disables (default `120`) |
| `--max-period <n>` | no | Longest repeating unit the collapser looks for, in outline items (default `16`) |

Passing neither output exits `2` rather than doing work nobody asked for.

## Input

Bare NDJSON from the agent, or a whole build log containing it. Lines are accepted with or without the `[J] ` prefix, and non-JSON lines are skipped, so a Maven log can be passed in unfiltered.

```bash
JAVA_TOOL_OPTIONS="-javaagent:logging-agent/target/logging-agent-1.0.jar=class_patterns=patterns.json \
  -Dlogging.agent.enabled=true -Dlogging.agent.trace=true -Dlogging.agent.branch=true \
  -Dlogging.agent.json=true -Dlogging.agent.output=trace.ndjson" \
mvn -o test -pl <module> -Dtest='<Class>#<method>' -DskipTests=false
```

Without `-Dlogging.agent.output=`, the agent writes to **stderr**, so a plain `> file` captures the build log and none of the events. `2> file` works and needs no filtering. Check the capture with `wc -l` before rendering: a few hundred lines means the events went elsewhere.

## The five reductions

Applied in this order, each reporting what it removed:

1. **Select** — `--sql-only-class`, `--exclude-class`, `--exclude-method`. SQL is captured at the *call site*, so the framework class that issues the queries is usually worth reducing to its SQL rather than excluding outright: exclude it and the statements go too.
2. **Fold** — each contiguous run of line events inside one method becomes one `CODE` block naming its line span. A query does not split the run; it is absorbed into the block that issued it, which is the only surviving record of which code ran the SQL.
3. **Group** — queries issued before any traced code have no block to attach to, so a run of them becomes one `SQL BEFORE ANY TRACED CODE` node instead of dozens of flat lines ahead of the first real structure.
4. **Mark** — frames matching `--program-entry` are labelled `PROGRAM` and ruled off with a full-width banner, pulled back out of the tree's indentation. Nothing is marked unless asked: a method called `main` is a convention, not a fact about every trace.
5. **Collapse** — runs of structurally identical items become one `REPEAT xN`. The comparison is structural, so a repeated *call* collapses whole rather than only the lines inside it. An entry point and an ordinary call to the same method never collapse together.

The header of both outputs carries events read, events kept and outline lines, so a filter that quietly discarded everything is visible rather than silent. **An unmatched `--exclude-class` fails silently** — a kept count far above what was expected means a regex did not match.

## Branch polarity is inverted from the source

At an `IFEQ` the jump is taken when the source condition was **false**, so `taken=True` usually means the guarded block was *skipped*. Both outputs repeat this warning, because reading it the other way inverts every decision on the page.

## What the HTML does that the Markdown cannot

The Markdown outline is a flat tree: reading past a subtree means scrolling past every line in it. The HTML page loads nothing — no script, stylesheet or font — so it opens straight from a filesystem path, and:

- every `CALL` and `REPEAT` carries the event count below it, a collapsed loop counting its body times its iterations;
- a `CODE` block that issued SQL is expandable and reports its query count; blocks that issued none stay flat, so the page is not full of disclosure arrows revealing nothing;
- clicking a SQL line reveals the whole statement, whatever `--max-sql-chars` clipped;
- the top level starts expanded and everything below starts closed — except a `PROGRAM` frame, which is expanded wherever it sits, along with every frame on the path down to it, since a closed ancestor would hide it.

## Overlap with the folding pipeline

[`trace-fold`](trace-fold.md) already folds, and does it better: its signatures are deep and bottom-up, so "a hundred identical iterations" is a checked claim rather than a structural resemblance. `trace-md`'s own fold is shallower — signature equality over one level of outline items, capped at `--max-period`.

The duplication persists because the folded stream does not carry what this outline is built from. To delete `trace-md`'s fold and render from `trace-fold` output instead, the pipeline would first have to carry:

- **SQL attached to the code block that issued it.** `trace-fold` excludes SQL from signatures on the grounds that a signature is a control-flow identity and SQL text is data — correct for signing, but the attachment itself is what connects a statement to the code that ran it.
- **Branch polarity and resolved source text.** `taken` arms survive the projection; the condition's source line is resolved here from `--source-root`.
- **Program-entry marking.** A property of the traced system, decided from a caller-supplied pattern.

Until then the two are separate answers to separate questions: `trace-md` is one command over a raw capture, `trace-fold` is a stage in a pipeline that has already parsed source and projected the walk.

## Measured

On a 2,174,844-event capture with one `--sql-only-class`, one `--exclude-method` and one `--exclude-class`: **1,730,676 events kept**, both outputs written in **48s** wall (58M of Markdown, 60M of HTML). Reductions are only as strong as the filter set — a capture dominated by generated classes falls to a few percent of its events, and one without them barely moves.

The whole input is read into memory before anything is folded, so peak memory scales with the capture, not with the outline.
