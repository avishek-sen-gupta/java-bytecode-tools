# Agent Call Hook — user-supplied extension point at call sites

**Date:** 2026-08-06
**Module:** `logging-agent`

## Problem

`LoggingAgent` has a fixed set of instrumentation modes. Adding a behaviour that the core agent does
not have — inspecting a particular method call and its arguments, and emitting a derived record
into the event stream — currently means editing the agent.

The motivating case: an instrumented class `C` invokes a method `foo` declared on its base class
`B`, which is **not** in the instrumented set. The invocation instruction lives in `C`, so it is
reachable by call-site weaving; `B` itself is never touched. The user wants to observe that call's
arguments and append a line of their own construction to the agent's NDJSON output.

## Contract

The hook is a user-supplied class, resolved **by shape, not by type** (duck typing). It implements
no interface and has no compile-time knowledge of the agent.

```java
public boolean interestedIn(String owner, String name, String descriptor)

public Map<String, String> onCall(String owner, String name, String descriptor, Object[] args)
```

- `interestedIn` runs at **transform time**, once per `INVOKE*` instruction the agent visits while
  weaving a class. Returning `true` causes the capture sequence to be woven at that site.
- `onCall` runs at **runtime**, only at sites `interestedIn` accepted. An empty map emits nothing.
- `args` holds the resolved arguments only, boxed, in descriptor order:
  `args.length == Type.getArgumentTypes(descriptor).length`. The receiver is **excluded** — `args[i]`
  is parameter *i*, always.

Splitting selection (cold, once per class load) from observation (hot, per execution) is what makes
"the hook sees every call instruction" affordable. The hook is consulted about every `INVOKE*` in
every instrumented class, but nothing is paid at runtime for the sites it declines.

### Why duck typing

An interface would require the hook to see `tools.bytecode.agent.CallHook` at compile time. That is
achievable — the JVM appends the `-javaagent:` jar to the system classpath, so the type is visible
to the loader that loads the hook — but it forces a `provided`-scope build dependency on the app,
and a bundled second copy of the agent classes yields two distinct `CallHook` types and a
`ClassCastException` at load.

Duck typing keeps the entire change inside the agent: the hook is a throwaway class in the app, and
the app's build is untouched. The cost is that signature mismatches surface at startup rather than
at compile time, and there is a reflective `Method.invoke` on the runtime path — negligible at the
volume a selective hook produces.

Promotion path if the hook outlives the experiment: introduce the interface, add `implements
CallHook` plus a `provided` dependency, and the agent-side reflection collapses to a direct call.
The method shapes do not change.

## Loading

New system property, consistent with the existing `-D` family:

```
-Dlogging.agent.hook=com.example.MyHook
```

In `premain`, after config parsing: `Class.forName(fqcn)` on the system class loader, no-arg
constructor, then `getMethod` for both signatures above. A missing class, missing no-arg
constructor, or either method absent with the exact signature throws out of `premain` and aborts the
JVM, with a message naming the expected shape. This matches the agent's existing deliberate stance
that an unopenable sink path aborts rather than degrades.

The hook class is loaded by the system loader during `premain`, which **permanently excludes it and
its transitive dependencies from instrumentation** — a class loaded before the transformer is
registered is never transformed, and the manifest sets `Can-Retransform-Classes: false`. This is
accepted: the hook is expected to be JDK-only in its imports.

When the property is absent the field holds a null-object `NoCallHook` whose `interestedIn` returns
`false` and `onCall` returns `Map.of()`. No null checks anywhere, no weaving, and an unconfigured
agent behaves exactly as it does today.

### Class loader visibility

Woven bytecode calls `LoggingAgent.onCallHook(...)` via `INVOKESTATIC`, and `LoggingAgent` dispatches
to the hook. The instrumented class therefore never references the hook class, so the hook only ever
needs to be visible to the agent — the usual agent-helper visibility problem does not arise.

`static` is forced on the dispatcher because woven bytecode can only `INVOKESTATIC`. The hook itself
is an instance, so user logic is ordinary instance code.

## Weaving

In `LoggingClassVisitor.visitMethodInsn`, before delegating to `super`, when `interestedIn` accepts:

1. Pop the arguments in reverse into scratch locals — the trick the existing multi-arg Mode 1 path
   already uses, but at base slot **600** so the two cannot collide when both fire on one
   instruction (Mode 1 uses base 500).
2. `LDC` owner, name, descriptor; build the `Object[]` via `ANEWARRAY` and per-argument
   `DUP` / index / load / box / `AASTORE`. Primitives box through `Integer.valueOf` and friends.
3. `INVOKESTATIC LoggingAgent.onCallHook(String,String,String,[Ljava/lang/Object;,String,int)V`,
   the trailing two arguments being the visitor's existing `locationLabel` and `currentLine`.
4. Reload the arguments from the locals in order, restoring the operand stack exactly as it was.
5. `super.visitMethodInsn(...)` emits the original call.

The receiver sits below the arguments and is never disturbed. `ClassWriter.COMPUTE_FRAMES` is
already enabled and the sequence introduces no branches, so no stack-map work is required.

A hook that throws from `interestedIn` is caught by the transformer's existing `catch (Throwable)`,
which prints the class name and exception and leaves the class uninstrumented. No special case is
added for it.

## Output

`onCallHook` invokes the hook and, on a non-empty map, emits through the existing `JsonEvent`
builder:

```json
{"t":"hook","cls":"com.example.C","m":"doWork","l":88,"depth":2,
 "target":"com/example/B.foo","h":{"sql":"SELECT ...","rows":"3"}}
```

Hook fields are nested under `"h"` rather than merged flat: a hook field named `t` or `cls` merged
into the envelope would produce a duplicate key. The envelope's `cls` / `m` / `l` / `depth` are what
let a hook line be joined against the `trace` and `branch` events surrounding it.

In text mode:

```
[Hook] com.example.C::doWork:88 target=com/example/B.foo sql=... rows=3
```

An empty map emits nothing at all.

A hook throwing inside `onCall` propagates into the traced application. This is deliberate: a hook
that silently swallowed exceptions would let conclusions be drawn from a stream with unmarked holes
in it.

## Testing

Fixture: an instrumented class `C` invoking a method declared on an un-instrumented base `B`, with
mixed `int` / `String` / `long` parameters so boxing and two-slot types are both exercised.

- **Stack integrity** — with the hook woven in, `B.foo` receives the exact arguments and `C`
  receives the exact return value. This is what catches a botched pop/rebuild sequence, and it is
  written first.
- Exact NDJSON line for a single call, asserting the complete object rather than the presence of
  fields.
- `interestedIn` returning `false` → no woven call and no events.
- `onCall` returning an empty map → no line emitted.
- No `-Dlogging.agent.hook` set → output byte-identical to an un-hooked run.
- A hook class whose method signatures do not match → `premain` aborts with a message naming the
  expected shape.
