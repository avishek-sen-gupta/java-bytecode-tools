# EL resolution fixes: reason codes, declarer identity, terminal derivation

Date: 2026-09-27

Supersedes the resolution-identity and unresolved-handling parts of
`2026-09-27-el-resolution-real-engine-design.md`. That spec's scanning, chain and kind
model stand; this one corrects five defects in how the chain's terminal is identified,
how unresolved expressions are classified, and two flags that do not work.

## Problem

Five defects, each reproduced before being written down. The first three are
schema-level; the last two are self-contained.

### 1. Every unresolved expression is fatal by default

`_graft_occurrence` raises on `kind == "unresolved"` whenever `on_unresolved == "error"`,
and `ElPrecompute` collapses six distinct causes into that one kind with a free-text
`reason`. A `dataTable` `var` alias is the commonest EL in any JSF codebase and can never
be a registered bean, so the default mode aborts on essentially all real input:

```
$ jspmap --jsp-dir ... --beans ... --call-graph ... --classpath ...
ERROR: could not resolve expression '#{row.name}' in alias.jsp: unknown bean: row
$ echo $?
1
```

Before this change that cause was a separate, never-fatal bucket —
`docs/tools/jspmap.md` still describes the two-bucket contract, and explains why:
"A great many of these are `dataTable` `var` aliases, which are not beans and never will
be." The buckets were collapsed without anyone naming what the old split guaranteed.

### 2. The terminal is reconstructed from cleared loop state

`resolveChain` builds the terminal as `new ResolvedMethod(lastPropertyOwner, last.getter())`.
`lastPropertyOwner` is a loop variable that the `AstBracketSuffix` branch sets to `null`.
So any expression *ending* in a bracket — `#{bean.list[0]}`, `#{bean.map['k']}` — produces
a terminal whose declaring class is null, and `ElPrecompute` dereferences it:

```
java.lang.NullPointerException: Cannot invoke "java.lang.Class.getName()"
  because "this.declaringClass" is null
```

`ElPrecompute` catches that at the top of `run()` and calls `System.exit(1)`, so **one such
expression anywhere in the tree fails the entire run**, not that one expression.

### 3. `declaring_class` holds the static receiver type, not the declarer

`PropertyStep.declaringClass` is assigned the type the chain walk was standing on, not
`readMethod.getDeclaringClass()`. A Soot signature is keyed on the declarer, and
`_graft_terminal` matches with `sig.startswith(f"<{declaring_class}:")`, so an inherited
member never matches:

| | reflection says | call graph holds | `<Sub:` prefix matches? |
|---|---|---|---|
| getter declared on `Base` | `Base` | `<Base: … getInherited()>` | no — looked up `<Sub:` |
| action declared on `Base` | `Base` | `<Base: void inheritedAction()>` | no |
| action overridden in `Sub` | `Sub` | `<Sub: void inheritedAction()>` | yes, by luck |

Reproduced: an action that reaches a service through the call graph produced **0 java
method edges** and lost the whole forward traversal. This hits the earlier spec's own
worked example, `#{pc_ExampleView.onPageLoadBegin}` — page-code base classes are exactly
where such methods are declared. Reflection already returns the right answer, including
the most-derived declaration for an override; the value was simply never asked for.

### 4. `--extensions` is accepted and ignored

`run()` takes `extensions` and never uses it; `_run_elprecompute` passes four of
`ElPrecompute`'s five options and omits `--extensions`, so the Java default always wins:

```
$ jspmap --extensions xyz ...
el_expression nodes found: 1   -> ['#{callSiteFixture.sameLineTwiceAction}']   # a .jsp
```

A project whose views are `.jspx` has no way to ask for them, and the failure looks like
an empty directory.

### 5. `--output` with a bare filename crashes

`Files.createDirectories(output.getParent())` — `getParent()` is null for a path with no
directory component, and `el-precompute` is a registered subcommand users invoke directly:

```
$ bytecode.sh <cp> el-precompute --bean-registry beans.json --jsps jsps --output el.json
Error: Cannot invoke "java.nio.file.Path.getFileSystem()" because "path" is null
```

## Design

### Reason codes replace free-text sniffing (defect 1)

A new enum carries *why* an expression is unresolved, so the consumer branches on data
rather than re-deriving intent from a sentence:

```java
public enum UnresolvedReason {
  NONE,                    // the walk completed
  UNKNOWN_BEAN,            // bean name absent from the registry
  NO_SUCH_MEMBER,          // bean resolved; no readable property, no no-arg method
  PARSE_ERROR,             // the EL parser rejected the text
  NOT_A_VALUE_EXPRESSION,  // parsed, but the root is not an AstValue chain
  UNRESOLVABLE_INDEX,      // [i] where the element type cannot be determined
  NO_MEMBER_REFERENCED     // bare #{bean} — known bean, no member named
}
```

`NONE` is the null object: there is no nullable reason field. Serialised snake_case
lowercase as `unresolved_reason`. The free-text `reason` stays beside it, because it names
the class and property that a code cannot.

`jspmap` adds `not_in_call_graph` for its own case — resolved to a `(declaring_class,
method_name)` that no Soot signature matches — and keeps one flat list. Fatality:

| `reason_code` | `--on-unresolved error` | `skip` |
|---|---|---|
| `no_such_member` | **abort** | record |
| `unknown_bean` | record | record |
| `parse_error` | record | record |
| `not_a_value_expression` | record | record |
| `unresolvable_index` | record | record |
| `no_member_referenced` | record | record |
| `not_in_call_graph` | abort only if the graph is root-seeded (unchanged) | record |

Among the EL-level codes only `no_such_member` aborts, because only it means the registry
is stale or the JSP has a typo — something a person can act on. `not_in_call_graph` keeps
its existing root-seeded rule, which is a statement about the graph rather than the EL.
The other five are all things real JSPs contain and
no registry can fix: `var` aliases, `#{a.b and c.d}`, raw-typed `list[0]`, EL the parser
rejects, and bare bean references. Making any of them fatal reproduces defect 1 one axis
over.

### One list, with counts (defect 1)

`metadata.unresolved_expressions` stays a single list; each entry gains `reason_code`.
There are three causes and not two once the call-graph case is counted, and one list keeps
`--unresolved-output`'s shape stable.

```json
"unresolved_expressions": [
  {"file": "list.jsp", "expression": "#{row.name}",
   "reason_code": "unknown_bean", "reason": "unknown bean: row"}
],
"unresolved_counts": {
  "unknown_bean": 412, "no_such_member": 3, "not_in_call_graph": 17,
  "checked": 1842
}
```

`checked` carries the population, so a zero is a result rather than a claim.

`jspmap` also copies `bean_count` and `bean_load_failures` through from `ElPrecompute` into
its own `metadata`. Without them the counts above are untrustworthy: a wrong `--classpath`
loads no bean classes at all, and the output is then indistinguishable from an application
whose EL genuinely resolves to nothing.

`ElPrecompute`'s own metadata gains the same per-reason breakdown. Its `Map.of` is already
at that factory's ten-pair ceiling, so it becomes a `LinkedHashMap` — which also makes the
emitted key order deterministic instead of hash order.

### The terminal comes from the chain (defect 2)

The last `PropertyStep` already carries both fields the terminal needs. Deriving it from
the chain rather than from loop state makes the null unrepresentable:

```java
PropertyStep last = lastPropertyStep(steps);
Terminal terminal = new Terminal(last.declaringClass(), last.getter());
```

`ElResolution.terminal` becomes `Terminal(String declaringClass, String methodName)`.
`ELMethodResolver.ResolvedMethod`, which held a `Class<?>` and was the only reason a null
class could reach the serialiser, is deleted along with its unreferenced callers (below).

For `#{bean.list[0]}` the terminal is `getList` — the only method the container invokes —
and the kind stays `value`.

The `"chain ends in non-property step"` branch is removed rather than kept as a guard: an
`IndexStep` is appended only inside a branch that requires a preceding `PropertyStep`, so a
non-empty chain always contains one. The conditional early-return must stay ahead of this
derivation, because a conditional's chain is a single `ConditionalStep` with no top-level
property.

### Declarer identity (defect 3)

`PropertyStep.declaringClass` becomes `readMethod.getDeclaringClass().getName()` — what the
field is named, what the superseded spec's own example shows, and what a Soot signature is
keyed on. The static receiver type is not added as a field; it stays recoverable without
one: for step 0 it is the bean's `fqcn` from the registry, and for step *i* it is step
*i-1*'s `return_type`, or its `element_type` across an `IndexStep`.

### One chain walker (defects 2 and 3)

`walkValue` is a second live copy of the same loop, reached for ternary branches, with its
own error handling — it returns a truncated chain and records no reason. Both defects above
live in the loop being rewritten, so leaving two copies means the next correction lands in
one of them. The shared loop is extracted:

```java
private ChainWalk walkChain(Node valueNode)      // steps, hasBracket, reason, detail

resolveChain()   -> walkChain + kind + terminal
resolveBranch()  -> walkChain, steps only
```

Ternary branches gain real reason codes as a consequence. Per-branch `kind` and terminals
remain out of scope — see Not in scope.

### Dead code removed (defect 2)

Unreferenced anywhere in the repo, and the reason `ResolvedMethod` still existed:
`ELMethodResolver.resolve`, `resolveWithGenerics`, `findProperty`, `resolveProperty`,
`resolveStep`, `resolveCollectionElement`, `resolvePropertyThenElement`, and
`JspElScanner.scan` (the pre-provenance `Set<String>` variant). The superseded spec kept
`resolve`/`resolveWithGenerics` "for backward compat with callers outside `ElPrecompute`";
there are none.

### Flags (defects 4 and 5)

`_run_elprecompute` grows an `extensions` parameter and passes `--extensions
",".join(extensions)`. Activating a flag that has never run would otherwise ship two fresh
silent-failure modes, so `ElPrecompute` normalises each entry — trimmed, lowercased, a
leading `.` stripped — at the one place the comparison happens. `--extensions .JSP` then
means what it looks like instead of matching nothing.

`ElPrecompute` uses `output.toAbsolutePath().getParent()`. The same pattern is checked for
elsewhere in `java/` and fixed where found.

## Files touched

| File | Change |
|---|---|
| `UnresolvedReason.java` | New enum |
| `Terminal.java` | New record, replaces `ELMethodResolver.ResolvedMethod` |
| `ChainWalk.java` | New record, the shared walk result |
| `ELMethodResolver.java` | Extract `walkChain`; terminal from chain; declarer identity; reason codes; delete ~190 dead lines |
| `ElResolution.java` | `terminal` type; `reason` becomes `UnresolvedReason` + detail |
| `ElPrecompute.java` | Emit `unresolved_reason`; per-reason metadata; `LinkedHashMap`; normalise extensions; `--output` parent |
| `JspElScanner.java` | Delete `scan(Path)` |
| `jspmap.py` | Bucket on `reason_code`; fatality table; `unresolved_counts`; propagate bean counts; forward `--extensions` |
| `docs/tools/jspmap.md`, `CHEATSHEET.md` | `--classpath` (required, undocumented); rewritten Unresolved EL section; corrected `--unresolved-output` schema |

## Testing

Written first, and each must be seen failing against the current commit — three of them
fail by crashing, which is the point.

**Java.** Bracket terminal `#{bean.list[0]}` resolves to `(declarer, getList)` with kind
`value` and no NPE. Inherited getter reports the base class; an overridden action reports
the subclass. One test per `UnresolvedReason`, asserting the code and not the sentence.
Ternary branch with an unresolvable member records a reason instead of truncating.
`ElPrecompute` metadata carries the per-reason breakdown, and `--output` with a bare
filename writes the file — via a package-private `outputParent(Path)` so the assertion does
not depend on the working directory.

**Python.** `unknown_bean` survives the default mode; `no_such_member` still aborts it —
both abort today, so this test inverts current behaviour. An inherited declarer resolves to
a call-graph signature and its forward traversal runs. `--extensions` reaches the
subprocess. `unresolved_counts` totals equal the list length, and `checked` equals the
occurrence count.

**E2E.** The suite currently exercises one expression on one path — `AMBIGUOUS` — so a
fixture agreeing with itself is the present state of the evidence. Added: a value
expression, a bracket terminal, a `var` alias (proving the default mode survives real
input), and an action declared on a base class (proving the declarer fix reaches a real
call graph). This needs a fixture bean with a superclass; some E2E tests assert fixture
class counts, so those assertions are checked and updated in the same commit.

## Commits

Three, in order. The first two are independent and small.

1. `ElPrecompute --output` accepts a bare filename.
2. `jspmap` forwards `--extensions`; `ElPrecompute` normalises the values.
3. Reason codes, declarer identity, terminal derivation, walker unification, dead-code
   removal, and the docs. **One commit**: it changes a schema across Java and Python, the
   pre-commit hook runs both suites, and CLAUDE.md forbids splitting such a change.

## Not in scope

Named so a later reader does not mistake them for oversights:

- **Per-branch `kind` and terminals for conditionals.** Branches gain reason codes here;
  `jspmap` still re-derives a branch's kind in `_infer_kind_from_step`, and that duplicate
  of the Java classification — missing the bracket rule — stays.
- **`ElKind` precedence.** A bracket anywhere forces `value`, so `#{bean.list[0].doAction}`
  is `value` even with a void terminal. Faithful to the superseded spec; arguably wrong.
- **The unimplemented "log the ambiguity"** of `AMBIGUOUS` handling.
- **Generic erasure.** A property declared as `T` on a generic base class reports
  `return_type: java.lang.Object`, so chains continuing through it are `no_such_member`.
  Pre-existing, unchanged by the declarer fix, and named here because the two look alike.
  `#{bean.class}` resolving to `java.lang.Object.getClass` is the same shape.
- **Style debt in `jspmap.py`**: `X | None` hints, the 16-argument grafting signatures,
  `_collect_terminals`' nested loop, and `ElResolutionTest`'s five record-accessor tests.
- **The client term** in the superseded spec, and installing the pre-commit hooks — both
  awaiting the repo owner.
