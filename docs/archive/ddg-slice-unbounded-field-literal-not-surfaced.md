# Findings: `ddg-slice` can reach a field's literal initializer via `--unbounded`, but never surfaces it as a constant

> **Archived investigation.** Status: fixed in `d280573` — see [ddg-slice: where literals are reported](../tools/ddg-slice.md#where-literals-are-reported).

**Resolution (2026-10-06):** fixed along the lines of candidate direction 1, generalised. A slice
node now carries `constant` (the literal operand, verbatim from `right_op`/`return_op`) wherever the
walk reaches a statement that wrote a literal down, whichever edge led there: `HEAP`, `RETURN` or
`LOCAL`. Static fields now get `HEAP` edges too, and an argument with several reaching definitions
gets a `PARAM` edge from each. `--unbounded` is still opt-in. See
`docs/tools/ddg-slice.md#where-literals-are-reported` and `test-fixtures/tests/test_const_terminal_slice.sh`.

**Status (as filed):** diagnosed, root cause confirmed via a from-scratch synthetic reproduction (full
pipeline, real `bytecode.sh` invocations, included below verbatim); fix direction has a
clear recommendation but the exact edge/node shape is a design call for whoever owns
`ddg-inter-cfg`/`ddg-slice`'s output schema, so it is **not** shipped here.

All identifiers below are genericized (`com.example.app.*`). This is not specific to any
one project's class or module names — the shape is a generic "singleton DTO with a
field defaulted to a literal, exposed through a getter" idiom, which is common enough in
enterprise Java codebases that it will recur for any consumer resolving string constants
through `ddg-slice`, not just the one that found it.

## Symptom (as observed downstream)

A downstream tool resolves the literal value of a string argument at a cross-system
bridge call (a DAO → remote-bean-delegate → RMI-stub chain, the same shape as the one in
[`ddg-slice-receiver-conflation-bug.md`](ddg-slice-receiver-conflation-bug.md)) by
backward-slicing that argument with `ddg-slice`, then extracting string constants from
the resulting slice artifact. For one call site this failed outright: the slice came back
with real nodes — a clean, 5-hop interprocedural walk across three method boundaries —
but zero string constants, and the tool raised a hard error ("cannot determine program
name") instead of a wrong answer.

The slice's last node, the one with no further incoming edge, was a field read:

```json
{
  "method": "<com.example.app.dto.RequestDto: java.lang.String getProgramCode()>",
  "stmt": "$stack1 = this.<com.example.app.dto.RequestDto: java.lang.String programCode>",
  "kind": "ASSIGN"
}
```

Reading the source directly answered the question a human would ask next: the field has
exactly one assignment anywhere in the class, a default initializer with a literal, and no
setter is ever called on it anywhere in the corpus:

```java
public class RequestDto {
    String programCode = "PGM0042";
    public String getProgramCode() { return programCode; }
}
```

So the value **is** statically determined — `"PGM0042"`, unconditionally — the slice just
stops one hop short of the statement that proves it.

## Root cause

Two independent, additive gaps. Fixing only one leaves the symptom unchanged.

### Gap 1 — field-sensitivity exists, but opt-in and not reached by this consumer

`ddg-inter-cfg --unbounded` already adds `HEAP` edges for field read/write pairs
(conservative may-alias), documented in `docs/tools/ddg-inter-cfg.md`. Without the flag
(the default), field reads and field writes are both still recorded as `ddg.nodes[]` —
every Jimple statement becomes a node regardless — but **no edge connects a field's write
to its read**, so a backward slice seeded at the read has nowhere to go. This alone fully
explains the symptom: the consumer that hit this never passes `--unbounded`.

### Gap 2 — even with the edge, the literal is unstructured text, not a value

This is the one that matters generically, because it is **not** fixed by passing
`--unbounded`. With the flag, `ddg-inter-cfg` emits the `HEAP` edge and `ddg-slice`'s
backward walk **does** correctly cross it — confirmed below — bringing the write
statement into the slice as a node:

```json
{
  "method": "<com.example.app.dto.RequestDto: void <init>()>",
  "stmt": "this.<com.example.app.dto.RequestDto: java.lang.String programCode> = \"PGM0042\"",
  "kind": "ASSIGN"
}
```

The literal is right there — but only as a substring of the rendered Jimple statement
text. `ddg-inter-cfg`'s own node already carries this same fact **structurally**
(`left_op`/`right_op`, with `right_op.kind == "string_constant"`, `value == "PGM0042"` —
see `docs/tools/ddg-inter-cfg.md`'s output schema), but `ddg-slice`'s node schema is a
reduced projection — confirmed by direct inspection, a slice node is exactly
`{method, stmt_id, stmt, local_var, line, kind}` — and drops `left_op`/`right_op`
entirely. A consumer that wants "is this node's value a literal" has no field to read; it
has to parse `.stmt`'s rendered text with a regex to recover a fact `ddg-inter-cfg`
already computed and then threw away.

This is the exact anti-pattern `ddg-slice-receiver-conflation-bug.md` already identified
and rejected once in this same tool, as cause 1 of that bug ("Rendered statement text
parsed as a data format... a live, silently lossy defect, unrelated to slicing") and
whose superseding design spec states the governing rule directly: facts should be
"derived from the SootUp AST in the producers rather than parsed out of statement text
downstream." `CONST_PARAM` already follows that rule — it carries its literal as a
structured `edge_info.value`, not as text to re-parse. A `HEAP`-terminated literal is the
same kind of fact, arrived at a different way, and currently does not get the same
treatment.

Two symptoms follow directly from this gap, independent of any specific consumer:

- A consumer has to write its own ad hoc parser for `this.<Class: Type Field> = "..."`
  (and `= 123`, `= true`, `= null`, ...) to recognize a field-literal terminal at all —
  duplicating, in every consumer, logic `ddg-inter-cfg` already has in one place.
- Any such parser is working from **rendered text**, so it inherits the same class of
  risk the receiver-conflation doc already catalogued for `return "..."` parsing: a
  literal containing an escaped quote, a `uXXXX` char in a `makeConcatWithConstants`
  template, or any other case where the renderer's text does not round-trip cleanly back
  into the exact runtime value.

## Reproduction (synthetic, from-scratch, fully reproducible)

Five classes, no framework, no corpus checkout required — compiled directly with `javac`
and run through the real `bytecode.sh` CLI, nothing mocked.

```java
// com/example/app/RequestDto.java
package com.example.app;
public class RequestDto {
    String programCode = "PGM0042";
    public String getProgramCode() { return programCode; }
}

// com/example/app/Bridge.java
package com.example.app;
public class Bridge {
    public static String send(String programCode, String payload, int length) {
        return "ack:" + programCode + ":" + length;
    }
}

// com/example/app/RemoteService.java
package com.example.app;
public class RemoteService {
    public String send(String programCode, String payload, int length) {
        return Bridge.send(programCode, payload, length);
    }
}

// com/example/app/ServiceDelegate.java
package com.example.app;
public class ServiceDelegate {
    RemoteService remote = new RemoteService();
    public String dispatch(String payload) {
        RequestDto dto = new RequestDto();
        return remote.send(dto.getProgramCode(), payload, 10);
    }
}

// com/example/app/EntryController.java
package com.example.app;
public class EntryController {
    ServiceDelegate delegate = new ServiceDelegate();
    public void handleRequest(String payload) {
        delegate.dispatch(payload);
    }
}
```

```bash
javac -g -d classes src/com/example/app/*.java   # -g: keep param/local names, matching
                                                  # how the real corpus that found this
                                                  # was compiled

scripts/bytecode.sh --prefix com.example. classes buildcg --output cg.json

uv run --project python calltree \
  --callgraph cg.json \
  --from com.example.app.EntryController#handleRequest \
  --pattern 'com\.example' \
  --output calltree.json

# --- without --unbounded (today's default; what the downstream consumer passes) ---
scripts/bytecode.sh --prefix com.example. classes ddg-inter-cfg \
  --input calltree.json --output ddg-bounded.json

scripts/bytecode.sh --prefix com.example. classes ddg-slice \
  --input ddg-bounded.json \
  --method '<com.example.app.Bridge: java.lang.String send(java.lang.String,java.lang.String,int)>' \
  --local-var programCode \
  --output slice-bounded.json
```

`slice-bounded.json` — 5 nodes, terminates on the field read, **zero string constants
anywhere in the artifact**:

```
IDENTITY  Bridge.send           programCode := @parameter0
IDENTITY  RemoteService.send    programCode := @parameter0
ASSIGN_INVOKE ServiceDelegate.dispatch  $stack5 = virtualinvoke ...getProgramCode()
RETURN    RequestDto.getProgramCode    return $stack1
ASSIGN    RequestDto.getProgramCode    $stack1 = this.<RequestDto: programCode>   ← dead end
```

This reproduces the production symptom exactly, same node kinds in the same order,
confirming the shape is generic and not an artifact of the original corpus.

```bash
# --- with --unbounded ---
scripts/bytecode.sh --prefix com.example. classes ddg-inter-cfg --unbounded \
  --input calltree.json --output ddg-unbounded.json

scripts/bytecode.sh --prefix com.example. classes ddg-slice \
  --input ddg-unbounded.json \
  --method '<com.example.app.Bridge: java.lang.String send(java.lang.String,java.lang.String,int)>' \
  --local-var programCode \
  --output slice-unbounded.json
```

`ddg-unbounded.json` has exactly the `HEAP` edge needed:

```json
{
  "from": "<com.example.app.RequestDto: void <init>()>#s3",
  "to":   "<com.example.app.RequestDto: java.lang.String getProgramCode()>#s2",
  "edge_info": { "kind": "HEAP", "field": "<com.example.app.RequestDto: java.lang.String programCode>" }
}
```

and `slice-unbounded.json` **does** cross it — the slice now has 6 nodes, with the write
statement included:

```
...same 5 nodes as above...
ASSIGN  RequestDto.<init>  this.<RequestDto: programCode> = "PGM0042"   ← now reached
```

So the dataflow analysis is already fully correct and fully generic — `--unbounded`
alone turns a 5-node dead-end slice into a 6-node slice that reaches the literal. The
remaining problem is representational: that sixth node has no field a consumer can read
to learn `"PGM0042"` without parsing `.stmt`. Printing `jq '.nodes[0] | keys'` against
either slice artifact gives exactly `["kind","line","local_var","method","stmt","stmt_id"]`
— no `left_op`/`right_op`, in either artifact, with or without `--unbounded`.

## Why this matters generically

- **Not an edge case.** "A DTO/record class with a field defaulted to a literal, read
  through a getter, passed through one or more pass-through parameters to a sink" is an
  extremely ordinary Java idiom — it is how a huge fraction of hand-written
  constant-via-object-field code looks, independent of any particular framework or
  codebase. Any consumer resolving a string argument backward through `ddg-slice` will
  hit this exact wall the first time the literal in question happens to live in a field
  instead of being passed as a bare argument.
- **Silent at the wrong layer.** `ddg-inter-cfg --unbounded` and `ddg-slice` both do
  their job correctly and completely — the graph has the edge, the slice crosses it. The
  gap only appears one layer up, in whatever a consumer does with the result, and it
  looks like a consumer bug ("my regex doesn't match") rather than a producer gap,
  which is exactly backwards: the producer already has the structured fact and discards
  it before the consumer gets a chance to see it.
- **Two consumers of this same bridge-call shape have now independently hit two
  different `ddg-slice` representational gaps** — this one, and the receiver-conflation
  bug. Both point at the same underlying rule this tool has already written down once but
  not yet applied everywhere: a fact `ddg-inter-cfg` derives from the SootUp AST should
  stay structured all the way to the consumer, not get rendered to text and re-parsed.

## Candidate directions — not decided, needs a design call

1. **(Recommended)** Give `ddg-slice`'s node output the same structured constant
   surface `CONST_PARAM` edges already have. Concretely: when a node's `right_op` (as
   already computed by `ddg-inter-cfg`) is a constant kind (`string_constant`, and
   presumably the numeric/boolean/null kinds `CONST_PARAM` already recognizes), carry
   that onto the slice node — either keep `right_op` verbatim (simplest, most
   future-proof, costs a few bytes per node) or add a narrower `constant` field
   populated only in that case. Either way, a consumer's check becomes `node.right_op.kind
   == "string_constant"` — the same shape it already uses for `CONST_PARAM.value` — and
   the regex-over-rendered-text class of bug (this one, and receiver-conflation's cause 1)
   stops being something every consumer has to avoid independently.
2. **Synthesize an explicit terminal edge/marker**, analogous to how a constant argument
   already gets its own `CONST_PARAM` edge kind instead of being inferred from an
   `IDENTITY` statement's shape. E.g. a `HEAP_CONST` edge kind, running from the call/use
   site straight to the literal, carrying `value` the same way `CONST_PARAM` does. More
   invasive than option 1 (new edge kind, new place in the walk to detect "this HEAP
   edge's source is a constant write" and special-case it) but mirrors the existing
   `CONST_PARAM` precedent exactly, including the property that both are "terminal" and
   should probably stop expansion past them (recall `CONST_PARAM` was itself found to
   need `make CONST_PARAM terminal` in the receiver-conflation fix — a `HEAP_CONST` would
   need the same discipline from the start).
3. **Make `--unbounded` the default for `ddg-inter-cfg`**, or at least document loudly
   that any consumer resolving string constants by slicing should pass it. Necessary
   regardless of 1 or 2 — a structured constant on a node nobody reaches is no better
   than an unstructured one. Low risk by the tool's own description (`HEAP` is already
   "conservative may-alias", i.e. designed to be safe to over-include); the main cost is
   graph size on large corpora, which is presumably why it is opt-in today — worth
   checking before flipping the default.

None of these are shipped here. 1 is recommended because it is the smallest change, it
is strictly additive (no existing consumer reads a field that would need to change
shape), and it is the direction this repo already committed to in writing after the last
time a consumer had to parse `ddg-slice` text to recover a fact the producer already
had. 2 is more consistent with precedent at the edge-model level but is a bigger lift for
the same payoff. 3 is orthogonal and worth doing either way, but is a tuning knob, not a
representational fix — without 1 or 2 it only produces more nodes, not more answers.
