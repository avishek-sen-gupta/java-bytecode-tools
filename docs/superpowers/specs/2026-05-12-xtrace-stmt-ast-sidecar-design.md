# Xtrace Statement-AST Sidecar Design

Date: 2026-05-12

## Goal

Extend `xtrace` so it produces two coordinated artifacts in a single run:

1. A CFG artifact containing the existing `{trace, refIndex}` envelope, augmented with statement IDs.
2. A statement-AST sidecar keyed by those same statement IDs, carrying structured Jimple and best-effort source-name recovery metadata.

This design is intended to support a future `reaching-conditions` implementation that consumes the `xtrace -> ftrace-*` path instead of reading live SootUp CFGs directly.

## Why This Design

The current `xtrace` output is intentionally lightweight: per-statement entries only include `line` plus optional `call`, `assign`, and `branch` summaries. That is enough for CFG slicing and semantic rendering, but not enough for analyses that need statement-level Jimple semantics such as:

- distinguishing `JIfStmt` from other statements without reparsing strings
- identifying field dereferences that imply implicit null conditions
- recovering variable names that were anonymized in Jimple

Inlining a full Jimple AST into the main `xtrace` schema would bloat the core CFG artifact and force every downstream consumer to tolerate a much richer payload. Emitting the rich statement representation as a separate sidecar keeps the CFG artifact focused while still giving advanced consumers a canonical source of statement semantics.

Generating both artifacts from the same `xtrace` invocation solves the main consistency problem: statement IDs are assigned once from the same live `Stmt` objects and reused for both outputs.

## Scope

In scope:

- change `xtrace` CLI outputs from one artifact to two explicit file outputs
- assign deterministic statement IDs during `xtrace` emission
- add `stmtId` to emitted CFG statement entries
- write a separate statement-AST sidecar keyed by `stmtId`
- include best-effort source-name recovery metadata in sidecar entries
- preserve the existing CFG envelope shape aside from additive `stmtId`

Out of scope:

- changing `reaching-conditions` in this spec
- changing Python slicing/semantic tools to consume the sidecar
- embedding the sidecar payload inside the CFG artifact
- generating the sidecar from `buildcg` or any separate command
- requiring source-name recovery to succeed for every statement

## CLI Contract

`xtrace` stops behaving like a stdout-style Unix filter and becomes a dual-artifact producer.

### New flags

- `--cfg-output <file>`: required path for the CFG envelope
- `--stmt-ast-output <file>`: required path for the statement-AST sidecar

### Removed behavior

- the current `--output` flag is removed
- `xtrace` no longer uses stdout as its primary output contract

### First-version strictness

The first implementation is intentionally strict:

- both `--cfg-output` and `--stmt-ast-output` are mandatory
- invocation fails fast if either is omitted
- there is no deprecation window for `--output`

This keeps the contract unambiguous and avoids mixing streamed and file-based output modes.

## Artifact Shapes

### 1. CFG artifact

The CFG artifact keeps the existing `xtrace` envelope shape:

```json
{
  "trace": { "...": "..." },
  "refIndex": { "...": "..." }
}
```

The only additive schema change required by this design is that each emitted statement under `blocks[].stmts[]` gets a `stmtId`:

```json
{
  "line": 20,
  "stmtId": "<com.example.Foo: void bar()>#s0",
  "branch": "x <= 0"
}
```

Existing lightweight fields such as `call`, `assign`, and `branch` remain unchanged.

### 2. Statement-AST sidecar

The sidecar is a separate JSON document keyed by statement ID:

```json
{
  "metadata": {
    "tool": "xtrace-stmt-ast",
    "root": "<com.example.Foo: void bar()>"
  },
  "statements": {
    "<com.example.Foo: void bar()>#s0": {
      "stmtId": "<com.example.Foo: void bar()>#s0",
      "methodSignature": "<com.example.Foo: void bar()>",
      "line": 20,
      "stmtKind": "JIfStmt",
      "jimple": "if x <= 0 goto label1",
      "ast": { "...": "..." },
      "sourceNames": {
        "$stack2": "x"
      }
    }
  }
}
```

The sidecar is statement-centric and self-contained. Each statement entry must include enough information for an isolated consumer to understand the statement without loading unrelated method-level metadata.

## Statement ID Scheme

The design uses one ID only: a deterministic global statement ID.

Shape:

`<methodSignature>#sN`

Examples:

- `<com.example.Foo: void bar()>#s0`
- `<com.example.Foo: void bar()>#s1`

Properties:

- globally unique within the artifact space because the method signature scopes the ordinal
- deterministic across repeated runs on unchanged bytecode, provided statement numbering uses one canonical helper
- readable in fixtures, logs, and debugging output

No separate local statement ID or opaque GUID is used.

## Canonical Statement Ordering

The determinism of statement IDs depends entirely on one canonical statement-ordering helper shared inside `xtrace`.

Requirements:

- one helper computes statement order for a `SootMethod`
- the same helper is used for:
  - CFG statement emission
  - statement-AST sidecar emission
- statement numbering must not be independently recomputed in two different ways

This helper is the source of truth for assigning `s0`, `s1`, `s2`, and so on within a method.

The implementation may choose the underlying traversal strategy, but the spec requires it to be singular, shared, and deterministic for unchanged bytecode.

## Structured Jimple Payload

The sidecar carries a structured Jimple AST for each statement. The design does not require full round-trip deserialization back into native SootUp objects. It does require preserving enough structure for downstream analyses to inspect semantics without reparsing strings.

Each statement entry must include:

- `stmtKind`: concrete Jimple statement kind such as `JIfStmt` or `JAssignStmt`
- `jimple`: stringified Jimple text for debugging and diagnostics
- `ast`: structured representation of the statement and any nested expressions/refs needed by downstream analyses

The exact internal AST shape may mirror SootUp’s class structure closely, but the contract for this feature is semantic rather than reflective: consumers should be able to distinguish statement kinds and inspect nested operands and refs reliably.

## Source-Name Recovery

The sidecar must carry best-effort source-name recovery metadata for anonymized locals.

### Shape

The mapping is per statement, not per method. Each statement entry includes only the mappings relevant to locals referenced in that statement.

Example:

```json
"sourceNames": {
  "$stack2": "order",
  "$r1": "result"
}
```

### Behavior

- recovery is best-effort only
- missing mappings are allowed
- the implementation must not guess source names when recovery fails
- if a source name cannot be recovered, the statement entry should simply omit that mapping or encode its absence explicitly in a consistent way

This choice keeps each statement entry self-describing and avoids forcing downstream consumers to load a method-wide symbol table.

## Data Flow

The `xtrace` run performs these steps:

1. Discover reachable methods from the chosen entry point.
2. For each emitted method body, compute canonical statement ordering.
3. Assign deterministic global statement IDs from that ordering.
4. Emit the CFG artifact, including `stmtId` on each statement entry.
5. Emit the statement-AST sidecar keyed by those same `stmtId` values.

The CFG artifact remains the transport for control-flow and call-tree structure. The sidecar becomes the transport for statement semantics.

## Downstream Expectations

This design intentionally minimizes disruption to existing consumers.

### Existing CFG-only consumers

Existing Python tools that consume `{trace, refIndex}` should remain unaffected because:

- the envelope shape is unchanged
- `blocks[].stmts[]` gain only an additive `stmtId` field
- no existing field is removed from statement entries

### Future rich consumers

Future consumers such as an `xtrace`-powered `reaching-conditions` implementation can:

1. read the CFG artifact to enumerate paths
2. collect `stmtId` values encountered on those paths
3. load the corresponding sidecar entries
4. inspect Jimple semantics from the sidecar instead of reparsing strings or reopening SootUp CFGs directly

## Error Handling

`xtrace` should fail fast for contract violations:

- missing `--cfg-output`
- missing `--stmt-ast-output`
- failure to write either output file

Best-effort source-name recovery failures are not fatal. They must not abort the run as long as the CFG artifact and sidecar can still be emitted.

If a statement’s rich metadata cannot be fully populated, the sidecar entry should still be emitted with whatever information is available, unless the failure prevents creation of a structurally valid entry.

## Testing Strategy

### Java unit/integration coverage

Add tests covering:

- `xtrace` CLI parse requirements for mandatory `--cfg-output` and `--stmt-ast-output`
- emitted CFG statements include `stmtId`
- sidecar entries are keyed by the same `stmtId` values
- repeated runs on unchanged fixtures produce the same statement IDs
- best-effort source-name mappings appear when debug metadata exists
- missing source-name mappings do not fail the run

### End-to-end fixture coverage

Add or update fixture tests so they verify:

- both output files are created
- every CFG stmt ID has a corresponding sidecar entry for emitted methods
- branch statements and field-dereference statements have sidecar entries rich enough for later `reaching-conditions` use

## Risks

### Statement ordering drift

If statement IDs are derived from two different traversals or helpers, CFG and sidecar joins will break. The implementation must centralize statement ordering and reuse it for both outputs.

### Over-coupling to SootUp internals

If the sidecar mirrors every internal field of SootUp objects too literally, the schema may become brittle across SootUp upgrades. The implementation should encode semantically relevant structure, not every incidental object detail.

### CLI breakage

Removing `--output` is a deliberate breaking change. The implementation and docs must be updated together so the new dual-output contract is clear.

## Success Criteria

The feature is successful when:

- `xtrace` requires and writes both artifacts
- CFG statements carry deterministic `stmtId` values
- the stmt-AST sidecar uses the same IDs and carries structured Jimple plus best-effort source-name recovery metadata
- existing CFG-focused pipeline tools continue to work with only additive schema changes
- the artifacts are sufficient to support a later `reaching-conditions` implementation over the `xtrace` path
