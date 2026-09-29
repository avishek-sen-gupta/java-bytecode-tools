# DDG Slice Bug: Receiver-Expression Constants Leak Into an Unrelated Argument's Slice

## Summary

`DdgSliceBuilder`'s backward walk tracks a single local variable, but the
underlying edge model has no way to say which local an edge is *for*. When a
statement has more than one relevant local — most commonly a call's receiver
expression alongside one of its arguments — walking backward from the
argument also pulls in the receiver's entire, unrelated construction history.
Downstream consumers that extract string constants from the resulting slice
get real answers mixed with false positives, with no signal distinguishing
the two.

This was found while resolving a target string argument passed into a
cross-system bridge call several layers below a UI action, through a
DAO → remote-bean-delegate → RMI stub chain typical of EJB-backed remote
calls.

## How it was found

A downstream tool resolves the value of a specific string argument at a
bridge-call site by backward-slicing that argument with `ddg-slice`, then
extracting string constants from the resulting slice artifact. For one call
site, the slice yielded **two** distinct string constants instead of one:

- The correct value: a literal passed directly at the top-level call site
  (`"PGM001"` in the reconstructed example below).
- An unrelated value: a JNDI lookup name (`"ejb/example/service/RemoteHome"`)
  used several stack frames away, inside the machinery that constructs the
  *receiver* object for an entirely different call in the same chain.

Both were reported as equally valid candidates. Nothing in the slice
artifact flagged the second one as suspect — it arrived via the same kind of
edge (`CONST_PARAM`) as the correct answer.

## Reconstructed example

```java
// Caller
void load() {
    Delegate d = new Delegate();
    String result = d.getData("PGM001", input, length);   // <-- real target
}

class Delegate {
    String getData(String programName, String input, int length) {
        Remote remote = getRemoteBean();                    // <-- unrelated receiver chain
        return remote.getData(programName, input, length);  // programName passed through unchanged
    }

    Remote getRemoteBean() {
        return (Remote) ServiceLocator.getInstance()
            .create("ejb/example/service/RemoteHome");      // <-- unrelated constant
    }
}
```

Backward-slicing `programName` from the DAO layer at the bottom of this
chain must cross `Delegate.getData`'s call to `remote.getData(programName,
...)`. That statement has two locals with independent reaching-definitions:
`remote` (the receiver) and `programName` (the argument actually being
traced). The slice should only ever follow `programName`'s chain. It follows
both.

## Diagnosis

`DdgEdge` is `(from, to, EdgeInfo)`. Of the `EdgeInfo` variants:

```java
public record LocalEdge() implements EdgeInfo { ... }   // no fields
public record ParamEdge() implements EdgeInfo { ... }    // no fields
public record ReturnEdge() implements EdgeInfo { ... }   // no fields
public record HeapEdge(String field) implements EdgeInfo { ... } // field name only
```

None of `LocalEdge`, `ParamEdge`, or `ReturnEdge` records which *target-side
local variable* the edge is a reaching-definition for. `HeapEdge` comes
closest (it at least names the field) but still doesn't identify a plain
local.

`DdgSliceBuilder.build()`'s worklist walk:

```java
List<DdgEdge> incoming = incomingEdges(artifact.ddg().edges(), item.nodeId());
...
for (DdgEdge edge : incoming) {
    ...
    worklist.add(new WorklistItem(edge.from(), fromLocal));
}
```

`incomingEdges` filters purely by target **node id** (i.e. by statement),
never by which local the caller is currently tracking (`item.localVar()`).
So for a statement with multiple used-locals, *every* incoming edge into
that statement — regardless of which local it belongs to — gets walked,
because the edge itself carries no way to check "is this edge for the local
I'm tracking?"

This is not a one-off. Any traced value that reaches a call site where it's
passed as one argument alongside a non-trivially-constructed receiver
expression is at risk of exactly this conflation. That shape — object
receiver plus passthrough argument — is common wherever remote/delegate
indirection sits between a caller and the eventual call that matters
(EJB stubs, service locators, DAO factories, and similar layering).

## Proposed fix

Tag `LocalEdge`, `ParamEdge`, and `ReturnEdge` with the target-side local
variable name the edge is a reaching-definition for, the same way `HeapEdge`
already tags its field:

```java
public record LocalEdge(String targetLocal) implements EdgeInfo { ... }
public record ParamEdge(String targetLocal) implements EdgeInfo { ... }
public record ReturnEdge(String targetLocal) implements EdgeInfo { ... }
```

Then in `DdgSliceBuilder.build()`, filter `incoming` to only edges whose
`targetLocal` matches `item.localVar()` before walking them:

```java
List<DdgEdge> incoming = incomingEdges(artifact.ddg().edges(), item.nodeId())
    .stream()
    .filter(e -> targetLocalOf(e.edgeInfo()).equals(item.localVar()))
    .toList();
```

This requires the edge-construction side (wherever intraprocedural
reaching-defs get turned into `DdgEdge` instances, and the interprocedural
`PARAM`/`RETURN` edge builder) to know which local it's building an edge
*for* when it emits one — which it already must know internally to compute
the reaching-definition in the first place; the gap is only that this fact
is discarded before it reaches the serialized edge.

## Scope of the fix

Touches the core `DdgEdge`/`EdgeInfo` model and every place that
constructs these edges (the intraprocedural reaching-defs pass and the
interprocedural `PARAM`/`RETURN` edge builder), plus `DdgSliceBuilder`'s
walk. This is a change to a data model consumed throughout the toolchain,
not a local patch — it should go through a proper design pass (data model
change, migration of existing serialized artifacts if any are persisted
long-term, and a full test-suite pass across every consumer of `DdgEdge`)
before implementation, rather than being patched ad hoc.

A narrower, purely defensive stopgap is possible at the consumer side
(reject extracted constants that are implausible as the target identifier
being resolved — e.g. containing `/`, matching a JNDI-style path, etc.) but
that only hides the symptom for this one shape of false positive; it does
not fix the underlying conflation, which can produce other kinds of wrong
answers depending on what happens to sit on an unrelated receiver's
construction chain.
