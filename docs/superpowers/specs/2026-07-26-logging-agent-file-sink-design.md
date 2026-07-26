# logging-agent File Sink — Design

**Date:** 2026-07-26
**Status:** Approved

## Problem

The agent emits every event to `System.err`. That stream is shared three ways: the agent's own
banner (`LoggingAgent.java:204-213`), its instrumentation warnings (`:258-266`), and the traced
application's own output. Because the stream is shared, JSON events carry a `[J] ` prefix
(`:577`) so a consumer can tell which lines are the agent's.

Measured on a demo run: 32 stderr lines, 23 of them events. Feeding that stream to `jq` fails on
line 1 (`parse error: Invalid numeric literal at line 1, column 14`). The documented workaround is
`grep '^\[J\]' | sed 's/^\[J\]//' | jq .` — where the `sed` exists only to undo the `grep` key.

The prefix compensates for a sink choice. Given a destination the agent owns outright, the framing
is unnecessary and the output is real NDJSON.

## Solution

Add `-Dlogging.agent.output=<path>`. It selects the **destination**; the existing
`-Dlogging.agent.json` continues to select the **format**. The two are orthogonal:

| Flags | Destination | Content |
|---|---|---|
| neither | stderr | `[Branch] demo::grade:5 TABLESWITCH key=2 → ARM 1 @D=1` |
| `json` | stderr | `[J] {"t":"branch",...}` |
| `output` | file | `[Branch] demo::grade:5 TABLESWITCH key=2 → ARM 1 @D=1` |
| `output` + `json` | file | `{"t":"branch",...}` |

`output` is a pure redirect. It does not imply or require `json`.

### The `[J] ` prefix is a property of the stderr sink, not of the event

With `output` set, JSON events are written **bare**, so the file is valid NDJSON:

```bash
jq -c 'select(.t=="branch")' trace.ndjson    # no grep, no sed
```

The `[Branch]` / `[Trace]` / `[Enter]` tags in text mode **do** appear in the file. Those are the
human-readable format itself, not stream framing.

### Sink is exclusive

With `output` set, **no events go to stderr**. Stderr keeps carrying, unchanged:

- the `[LoggingAgent] ...` startup banner
- instrumentation warnings (`skipped <class> (bytecode too large)`, etc.)
- the traced application's own output

Diagnostics to stderr, events to the sink.

## Implementation

### Sink state

Two static fields on `LoggingAgent`:

- `OUT` — a `PrintStream`, **defaulting to `System.err`**. A null-object default, so no call site
  performs a null check (per CLAUDE.md).
- `FILE_SINK` — a boolean, consulted **only** by the JSON path to decide the `[J] ` prefix.

`premain` parses `PROP_OUTPUT` alongside the existing property reads and, when set, calls
`openSink(Path)`.

```java
static void openSink(Path path) throws IOException {
    OUT = new PrintStream(new BufferedOutputStream(new FileOutputStream(path.toFile())), false);
    FILE_SINK = true;
}
```

`autoFlush = false` gives the chosen buffering. `PrintStream.println` is internally synchronized,
so concurrent application threads are safe — the same guarantee `System.err` already provides.

### Call sites

The ~10 event-emitting `System.err.println` calls (`logCallSite`, `logEnter`, `logThrow`,
`logExit`, `logLine`, `logBranch`, `logNullBranch`, `logRefCmpBranch`, `logCmpBranch`,
`emitSwitch`) become `OUT.println`. Mechanical; the line content is unchanged.

`JsonEvent.emit()` becomes the one place the prefix decision lives:

```java
void emit() {
    String json = sb + "}";
    OUT.println(FILE_SINK ? json : "[J] " + json);
}
```

The banner and instrumentation-warning `System.err.println` calls are **left alone**.

### Lifecycle

A shutdown hook flushes and closes the sink, reusing the pattern already at `:221`. Buffered
content therefore survives normal exit, `SIGTERM`, and uncaught exceptions.

**Known limitation, to be documented:** shutdown hooks do not run on `SIGKILL` or
`Runtime.halt()`, so a hard kill loses the buffered tail. Accepted deliberately — the line probe
fires on every executed source line, and a write syscall per line is too expensive on that path.

### No failure handling

If the path cannot be opened, `new FileOutputStream(...)` throws, the exception propagates out of
`premain` (already declared `throws Exception`), and the JVM aborts. No try/catch, no fallback to
stderr, no directory creation. The failure is immediate and loud, and costs zero lines.

## Testing

`openSink(Path)` / `closeSink()` are package-private so tests can drive the sink directly —
`premain` requires an `Instrumentation` instance and is not callable from a unit test.

Unit tests (`@TempDir`), extending the existing `SwitchInstrumentationTest` harness:

- JSON mode + `output` — file lines carry **no** `[J] ` prefix and each parses as standalone JSON
- text mode + `output` — file contains `[Branch] ...` lines
- with `output` set, **zero** events reach stderr (captured `System.err` is empty of events)
- buffered content is present in the file after `closeSink()`
- default (no `output`) — behaviour unchanged, events on stderr with `[J] `

The last is a regression guard on the existing contract, not new behaviour.

End-to-end with the real agent jar: run the demo class with `-Dlogging.agent.output`, then pipe
the file **straight into `jq`** with no `grep` and no `sed`, and assert the event count. Confirm
the banner is still on stderr and the file contains no `[LoggingAgent]` lines.

## Out of scope

- Rotating or size-capped output files.
- A binary or columnar trace format.
- Any consumer of the trace. Nothing in `python/` or `scripts/` reads agent events today; this
  change makes a consumer *easier* to write but does not write one.
- The stale `prefix=com/example` agent arg still documented in the class Javadoc and
  `CHEATSHEET.md:715,722,739`; the parser has only ever accepted `class_patterns=` (`:190`).
