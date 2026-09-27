# EL resolution via real EL engine in jspmap

Date: 2026-09-27

## Problem

`jspmap` resolves EL expressions by text — `classify_el` pulls the first identifier and
the first dot-segment out of the raw expression string. `#{bean.list[0].prop}` becomes
`(bean, list)`. Everything after the first dot is dropped. Chain depth, collection
indexing, ternary branches, and generic element types are invisible.

The consequence is that `jspmap` can only graft `bean.member` one level deep and relies
entirely on naming convention (`get*`/`is*` vs bare name) to distinguish action methods
from getters. A three-deep chain like `#{bean.manager.doAction}` grafts at `manager`, not
at `doAction`. A ternary `#{cond ? bean.doA : bean.doB}` resolves to nothing — the `?`
breaks `classify_el` before the first dot.

`bytecode-el` has `ELMethodResolver` — a Java class that uses the real
`com.sun.el.parser` AST plus `java.beans.Introspector` and generics reflection to walk
arbitrary property chains to their terminal method. It already handles bracket notation
(`List<T>[i]`) via `GenericTypeResolver`. `ElPrecompute` wraps it as a CLI that scans JSP
files and emits `{expression → {declaring_class, method_name}}` JSON. Neither tool is
wired into `jspmap`.

## Scope

Replace `classify_el` in `jspmap` with the real EL engine. `jspmap` grows `--classpath`
(the application JARs already available from `buildcg`) and invokes `ElPrecompute` as an
internal subprocess. The string-parsing EL path is deleted, not gated.

Out of scope: changes to the call graph traversal logic beyond what the new resolution
data requires; changes to `calltree`, `buildcg`, or any other tool; re-running the
full corpus pipeline.

## Design

### 1. `ElResolution` — the new return type from `ELMethodResolver`

Currently `ELMethodResolver.resolve()` returns `ResolvedMethod(declaringClass, methodName)`.
The new type carries the full chain and a kind label.

```java
public record ElResolution(
    ElKind kind,
    List<ChainStep> chain,   // ordered from bean root to terminal
    ResolvedMethod terminal  // null when kind == UNRESOLVED
) {}

public enum ElKind {
    ACTION,       // terminal returns void, or naming is non-getter
    VALUE,        // terminal is a getter, or chain has a bracket step
    AMBIGUOUS,    // non-getter name, non-void return — cannot classify without JSF context
    CONDITIONAL,  // AstChoice at root; chain holds two ConditionalStep branches
    UNRESOLVED    // unknown bean, no getter found, or parse failure
}
```

`ChainStep` is a sealed interface:

```java
public sealed interface ChainStep
    permits PropertyStep, IndexStep, ConditionalStep {}

public record PropertyStep(
    String property,
    String declaringClass,
    String getter,        // the actual method name used (getSomething / isSomething / something)
    String returnType,    // FQCN of return type
    String elementType    // FQCN of generic element type, null when not a generic collection
) implements ChainStep {}

public record IndexStep(
    String resolvedType   // FQCN of element type after bracket dereference
) implements ChainStep {}

public record ConditionalStep(
    List<ChainStep> trueBranch,
    List<ChainStep> falseBranch
) implements ChainStep {}
```

**Kind determination** — derived from AST structure and reflection result:

| Signal | Kind |
|---|---|
| `AstChoice` at root | `CONDITIONAL` |
| Any `AstBracketSuffix` in chain | `VALUE` (collection indexing is not an action) |
| Terminal return type is `void` | `ACTION` |
| Terminal getter naming (`get*` / `is*`) | `VALUE` |
| Terminal non-getter name, non-void return | `AMBIGUOUS` |
| Bean not in registry, no getter found, parse error | `UNRESOLVED` |

`CONDITIONAL` runs both branches independently. Each branch has its own `ElKind` encoded
in the `ConditionalStep` via its branch chains; the kind of the whole expression is
`CONDITIONAL`.

### 2. `JspElScanner` — add file provenance

Currently returns `Set<String>` (unique expression texts). Changed to return
`List<ScannedExpression>`:

```java
public record ScannedExpression(
    String file,        // relative path from the scanned root
    String expression   // raw EL text, e.g. "#{bean.submit}"
) {}
```

Tag and attribute are not captured. The `kind` derived from the EL AST and reflection
replaces the need for JSF attribute context for classification. Tag and attribute can be
added in a later pass when needed for display provenance; they are not needed for the
call graph work this design covers.

Deduplication of expression text is still done at resolution time (`ElPrecompute` resolves
each unique expression once), but all occurrences with their file paths are preserved in
the output.

### 3. `ElPrecompute` — full provenance output

The output schema changes from `{expression → {declaring_class, method_name}}` to:

```json
{
  "metadata": {
    "tool": "el-precompute",
    "jsps_root": "/path/to/WebContent",
    "bean_registry": "/path/to/beans.json",
    "total_occurrences": 1842,
    "unique_expressions": 643,
    "resolved": 229,
    "unresolved": 414
  },
  "resolutions": {
    "#{exampleBean.detailList[0].fieldName}": {
      "kind": "value",
      "chain": [
        {
          "step": "property",
          "property": "wrDetBean",
          "declaring_class": "com.example.backing.ExampleBackingBean",
          "getter": "getWrDetBean",
          "return_type": "java.util.List",
          "element_type": "com.example.backing.ExampleBackingBeanDetails"
        },
        {
          "step": "index",
          "resolved_type": "com.example.backing.ExampleBackingBeanDetails"
        },
        {
          "step": "property",
          "property": "ahgMonthsWorked",
          "declaring_class": "com.example.backing.ExampleBackingBeanDetails",
          "getter": "getAhgMonthsWorked",
          "return_type": "java.lang.String",
          "element_type": null
        }
      ],
      "terminal": {
        "declaring_class": "com.example.backing.ExampleBackingBeanDetails",
        "method_name": "getAhgMonthsWorked"
      }
    },
    "#{pc_ExampleView.onPageLoadBegin}": {
      "kind": "action",
      "chain": [
        {
          "step": "property",
          "property": "onPageLoadBegin",
          "declaring_class": "com.example.pagecode.ExampleView",
          "getter": "onPageLoadBegin",
          "return_type": "void",
          "element_type": null
        }
      ],
      "terminal": {
        "declaring_class": "com.example.pagecode.ExampleView",
        "method_name": "onPageLoadBegin"
      }
    },
    "#{someBean.unknownProp}": {
      "kind": "unresolved",
      "reason": "no getter found for 'unknownProp' on com.example.SomeBean",
      "chain": [],
      "terminal": null
    }
  },
  "occurrences": [
    {
      "file": "ExampleView.xhtml",
      "expression": "#{exampleBean.detailList[0].fieldName}"
    }
  ]
}
```

Every expression — resolved or not — appears in `resolutions`. Nothing is silently
dropped. `occurrences` is a flat list, one entry per `(file, expression)` pair;
the same expression in two files produces two occurrence entries.

### 4. `jspmap` — new `--classpath` flag; `ElPrecompute` invoked internally

`jspmap` gains `--classpath` (colon-separated JARs, same value passed to `buildcg`).
When present, it invokes `ElPrecompute` as a subprocess before the grafting loop, writes
the output to a temp file or directly pipes it, and reads the resolution map.

The `--classpath` flag is required. Without it `jspmap` cannot resolve EL expressions.
There is no fallback to `classify_el`.

**Deleted:** `parse_jsps`, `classify_el`, `_candidate_names`, `_entry_sigs_for`,
`ELAction` (the Python dataclass). `jsp_parser.py` is deleted entirely — JSP scanning
is now Java's responsibility via `JspElScanner`.

**`_graft_action` is rewritten** around the resolution map:

For each occurrence `{file, expression}` in `ElPrecompute` output:

- Look up `resolutions[expression]`
- `kind: "action"` — find Soot sigs matching `{declaring_class, method_name}` in the CG
  method universe; create `jsp → el_expression → java_method` edges; traverse call graph
  forward from the java_method (unchanged from today)
- `kind: "value"` — create `jsp → el_expression → java_method` leaf edge; no call graph
  traversal
- `kind: "conditional"` — resolve both branch terminals; apply action/value logic per
  branch independently
- `kind: "ambiguous"` — attempt action path first; if no matching Soot sig found, attempt
  value path; log the ambiguity
- `kind: "unresolved"` — record in `metadata.unresolved_expressions`; the JSP node is
  still emitted

The `el_expression` node gains a `chain` field carrying the full resolution chain from
`ElPrecompute` output, for consumer use in data provenance, impact analysis, etc.:

```json
{
  "node_type": "el_expression",
  "class": "/ExampleView.xhtml",
  "method": "#{exampleBean.detailList[0].fieldName}",
  "methodSignature": "el:/ExampleView.xhtml##{...}",
  "kind": "value",
  "chain": [...]
}
```

The `{nodes, calls}` graph schema is otherwise unchanged. Downstream consumers of
`jspmap` output that only read nodes and calls are unaffected; consumers that inspect
`el_expression` node fields gain the new `kind` and `chain` fields.

### 5. Invocation

```bash
# Build bean registry (unchanged)
bean-registry --web-xml WEB-INF/web.xml > beans.json

# Map JSP EL through the call graph (classpath replaces classify_el)
jspmap \
  --beans beans.json \
  --classpath app.jar:WEB-INF/lib/* \
  --call-graph cg.json \
  --jsp-dir WebContent/
```

`ElPrecompute` does not need to be invoked separately. `jspmap` manages the subprocess
call, temp file lifetime, and stderr relay.

## Files touched

**Java (`bytecode-el`):**

| File | Change |
|---|---|
| `ELMethodResolver.java` | New `resolveChain(String)` returning `ElResolution`; existing `resolve`/`resolveWithGenerics` kept for backward compat with callers outside `ElPrecompute` |
| `ElPrecompute.java` | Use `resolveChain`; emit new schema |
| `JspElScanner.java` | Return `List<ScannedExpression>` instead of `Set<String>` |
| `ElResolution.java` | New record |
| `ChainStep.java` | New sealed interface + record implementations |
| `ScannedExpression.java` | New record |

**Python (`j2ee/jspmap`):**

| File | Change |
|---|---|
| `jspmap.py` | Add `--classpath`; add `ElPrecompute` subprocess invocation; rewrite `_graft_action`; delete `_entry_sigs_for`, `_candidate_names` |
| `jsp_parser.py` | Deleted |
| `chain_builder.py` | Unchanged |
| `protocols.py` | `BeanInfo` unchanged |
| `annotation_bean_map.py`, `jsf_bean_map.py`, `spring_bean_map.py` | Unchanged |

## Testing

**Java unit tests** (`bytecode-el`):

- `ELMethodResolver`: one test per kind — literal action (`void` return), getter (`String`
  return, `get*` name), deep chain (`bean.a.b`), bracket chain (`bean.list[0].prop`),
  ternary (`#{c ? a.x : b.y}`), unresolvable bean, unresolvable property
- `JspElScanner`: verify `ScannedExpression` carries file path alongside expression text
- `ElPrecompute`: integration test against a small fixture WAR; verify schema shape and
  that all expressions (resolved and unresolved) appear in output

**Python unit tests** (`jspmap`):

- `_graft_action` with mock resolution map: action kind → call graph traversal triggered;
  value kind → leaf edge only; conditional → both branches handled; unresolved → no edge,
  appears in `metadata.unresolved_expressions`
- Full `jspmap` run with `ElPrecompute` subprocess mocked to return fixture JSON: output
  graph matches expected `{nodes, calls}`

## Open question

`ELMethodResolver.resolveChain` needs to handle `AstChoice` (ternary), `AstOr`/`AstAnd`,
`AstNot`, and comparison nodes to collect all `AstValue` sub-expressions. These are not
handled today. The implementation order: `AstChoice` first (most common, 197 occurrences
in genvoucher), then the boolean operators (74), then `AstNot` (12). Each adds a branch
to the recursive descent — no new infrastructure required, just new cases.
