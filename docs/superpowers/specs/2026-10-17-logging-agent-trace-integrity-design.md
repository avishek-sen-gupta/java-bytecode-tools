# Logging Agent: Trace Integrity Across Threads, Exceptions and Large Methods

## Problem

Five defects in `logging-agent` corrupt a trace without any error. The tools that read it then
build wrong call trees.

| Defect | Where | Effect |
|---|---|---|
| No thread identity on events | `LoggingAgent.java` event emitters | Concurrent threads interleave into one call tree in `trace_walk` and `trace_md` |
| No exit when an exception passes through a method | `visitInsn` weaves exits only before `*RETURN` | The frame never closes; every later event attaches to it |
| `throw` decrements depth | `logThrow` | A throw caught in the same method drops the depth while the method keeps running |
| Integers pushed with `SIPUSH` | `visitLineNumber`, branch and throw probes | Line numbers, probe-site ids and target lines above 32767 are silently truncated |
| Scratch locals at fixed slots 500+ and 600+ | call-hook and probe weaving | A method using that many local slots has its own variables overwritten |

The consumers also disagree with each other: `trace_walk` closes a frame on `throw`, while
`trace_md` closes frames only on `exit`.

## Goals

- Every `enter` is matched by exactly one `exit`, however the method ends.
- Each event can be attributed to its thread, even after the trace is filtered or truncated.
- Every integer the agent records comes through exactly, at any size.
- Weaving never reuses a local slot the method already uses.

Old traces are not supported. `tid` and `outcome` are required fields, so a trace from the
current agent fails to parse. No code is added to accept or reject it.

## Design

### Agent

The woven method visitor is rebased on ASM's `AdviceAdapter`, which extends `GeneratorAdapter`
and `LocalVariablesSorter`. This one change provides:

- `push(int)`, which picks the cheapest of `ICONST_*`, `BIPUSH`, `SIPUSH` and `LDC` for each value.
  Using `LDC` for everything would add a constant-pool entry per distinct line number and enlarge
  every probe. That matters because the agent halts the JVM when a woven method exceeds 64K of
  bytecode.
- `newLocal()`, which replaces the fixed scratch slots.
- `onMethodEnter`, which for constructors fires after the `super(...)` or `this(...)` call.

**Exits.**

- `logEnter` moves to `onMethodEnter`, which also opens a try range over the rest of the body.
- Before each `*RETURN`, `logExit` emits `{"t":"exit",…,"outcome":"return"}`.
- At `visitMaxs`, one catch-all handler is added. It calls `logUnwind(location, desc, throwable)`
  and rethrows. `logUnwind` emits `{"t":"exit",…,"outcome":"throw","exc":"<exception class FQCN>"}`.
- Both exits decrement depth.
- `logThrow` still records the throw site and line, but no longer changes depth.

**Constructors.** The enter event comes after `super(...)`, so the try range starts there too.

- An exception thrown while evaluating arguments to `super(...)` produces neither an enter nor an
  exit for that constructor, so its events stay paired.
- The line events before `super(...)` are attributed to the caller's frame.

The alternative is a handler that covers the uninitialized `this`. That is legal bytecode, but
javac never emits it, and ASM frame computation and some verifiers handle it badly. It was
rejected for that reason.

**Threads.**

- Every event carries `"tid"`, from `Thread.currentThread().threadId()`. The value is unique for
  the JVM's lifetime, never reused, and valid for virtual threads.
- The first event a thread emits is preceded by `{"t":"thread","tid":…,"name":…}`. A `ThreadLocal`
  flag records that the thread has been announced.
- The text format appends ` T=<tid>` to each line.
- Lines from different threads cannot tear, because every event is written by a single
  `PrintStream.println`, which is synchronized.

Two alternatives were rejected:

- A marker event only when the thread switches. Filtering or truncating the trace would break
  attribution for everything after the cut.
- One output file per thread. The global ordering between threads would be lost.

**Exit outcome.** An exit records its outcome as a field on `exit`, not as a separate event type.
Every invocation ends exactly once, and returning and unwinding are two outcomes of that one end.

- One event kind makes "one enter, one exit" hold by construction.
- A consumer that ignores `outcome` still nests frames correctly. A consumer that ignored a separate
  `unwind` type would corrupt every frame after it.

**Risk.** The visitor's pre-pass indexes jump targets in instruction order (`takeJumpTarget`).
`AdviceAdapter` inserts instructions of its own, so the implementation must confirm that the
index still counts only the original jumps.

### Consumers

**`trace_walk`**

- Keeps one stack per `tid`, and a map from `tid` to thread name built from `thread` events.
- `throw` becomes a body item, `{"what":"throw","line":…}`, in the current frame.
- `exit` closes the frame. `outcome:"throw"` sets `exitKind: threw` and stores `exception` on the
  invocation node.
- Every invocation node carries `tid`. Root invocations also carry `thread: {"tid":…,"name":…}`.
- At end of stream, frames still open are closed as UNTERMINATED, per thread.

**`trace_md`**

- Keeps one stack per `tid`.
- The outline has one top-level group per thread, headed `Thread <name> (<tid>)`.
- A trace with a single thread keeps the current layout, with no header.

**`trace_narrate`**

- Groups roots under the same thread headers.
- An unwound frame renders as `[threw <exception class>]`.

**`trace_project` and `trace_fold`**

- No logic change: they work on one invocation at a time, and `tid` passes through.
- Fold signatures leave `tid` out, so the same loop on two threads folds the same way.

## Testing

**Agent (JUnit)**

1. **Unwinding.** A calls B calls C; C throws and A catches. B and C each get an exit with
   `outcome:"throw"` and the exception class. A continues, and depth returns to its starting value.
2. **Throw caught in the same method.** One `throw` event and no exit. Later lines stay at the same
   depth, and the method then gets exactly one `return` exit.
3. **Constructors.** One throwing after `super(...)` gets an enter and an unwinding exit. One whose
   `super(...)` argument throws gets neither.
4. **Two threads.** Their `tid`s differ, and each thread gets exactly one `thread` event carrying
   its name.
5. **Large integers.** An ASM-generated method with line 40000 and more than 32,768 probe sites.
   The trace records the exact line numbers and probe-site ids.
6. **Many locals.** An ASM-generated method using more than 600 local slots. Its values are
   unchanged after instrumentation.

**Python (pytest)**

- `trace_walk`:
  - An interleaved two-thread stream gives two root trees.
  - `throw` stays a body item.
  - An unwound frame gets `exitKind: threw` and `exception`.
- `trace_md`: one group per thread, and no header when there is a single thread.
- `trace_narrate`: thread headers and `[threw <class>]`.

**End to end.** The agent runs on a small fixture with two threads and an exception that crosses
frames. The trace goes through `trace-walk` and `trace-narrate`, and the narrated output is
compared with the expected text.

## Documentation

Updated in the same commits as the code:

- the event-format block in `LoggingAgent.java`'s header
- `docs/tools/logging-agent.md`
- the trace-walk, trace-md and trace-narrate tool pages

## Commits

1. **Rebase the method visitor onto `AdviceAdapter`.** Uses `push(int)` and `newLocal()`. The
   trace format is unchanged. Tests 5 and 6.
2. **Exception-safe exits.** Adds `outcome` and `exc` to `exit`; `throw` stops changing depth. The
   agent and its consumers change together because the format changes. Tests 1–3.
3. **Thread identity.** Adds `tid` and `thread` events, and per-thread stacks in the consumers.
   Test 4 and the end-to-end run.
