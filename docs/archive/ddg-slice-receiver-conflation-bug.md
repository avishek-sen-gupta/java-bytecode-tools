# DDG Slice Bug: Receiver-Expression Constants Leak Into an Unrelated Argument's Slice

> **Archived investigation.** Status: superseded — the diagnosis was wrong; the symptom is fixed in `8c1261d` (follow value flow, not receiver identity).

## Status

**Superseded.** The diagnosis in this document was wrong, and the fix it proposed would have broken
legitimate slices. The corrected analysis, with reproductions and measurements, is
`docs/superpowers/specs/2026-09-30-ddg-slice-value-flow-design.md`. The field report that follows — the symptom
and the shape it was found in — stands, and is reproduced by a synthetic fixture,
`ReceiverConflationFixture`, which lands with the first unit of the fix (a fixture with no test
that exercises it cannot be committed on its own).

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

## Original diagnosis (incorrect)

This document originally attributed the conflation to `LocalEdge`, `ParamEdge` and `ReturnEdge` not
recording which target-side local they are a reaching-definition for, and proposed tagging them with
a `targetLocal` and filtering the slicer's `incoming` list against the local being tracked.

That does not hold. At a visited node the tracked local is the one that node **defines**, while its
incoming edges are reaching-definitions of the locals it **uses**. Those never coincide at an
assignment, so the proposed filter prunes almost everything:

| slice | current | with the proposed filter |
|---|---|---|
| `Remote.dao(pgm)` — the reported bug | 26 nodes | 4 nodes |
| `Delegate.getData($stack4)` — control | 26 nodes | **2 nodes** |
| `Delegate.getData(remote)` — control | 10 nodes | **2 nodes** |

Both controls collapse. It appears to fix the reported case only because the literal `"PGM001"`
matches no local name, so expansion halts by accident.

## What the causes actually are

Three, independent:

1. **Rendered statement text parsed as a data format.** `InterProcEdgeBuilder.extractArgLocal`
   splits the Jimple argument list on `,`, so a string literal containing a comma truncates one
   constant and drops the next entirely. A live, silently lossy defect, unrelated to slicing.
2. **A literal stored where a local name belongs.** `DdgSliceBuilder` sets the tracked local to
   `ConstParamEdge.value()` and then expands that call-site node anyway, despite the comment saying
   the flow stops there. Its RETURN edge descends back into the callee, which is what sweeps in the
   receiver's chain — 22 of the 26 nodes in the reproduction.
3. **A question mismatch, not a defect.** On a field read or an assign-invoke, following the
   receiver is *correct* backward dataflow: the value does depend on which object produced it. The
   edges are right. What is wrong is that "what influences this value" and "what value reached this
   argument" are different questions answered by one traversal. No edge-model change fixes this.

Cause 3 is the reported symptom; cause 2 is how the traversal gets there. The fix is therefore to
make CONST_PARAM terminal and to exclude locals used solely as a base or receiver, with all facts
derived from the SootUp AST in the producers rather than parsed out of statement text downstream.
See the spec for the design and its measurements.
