# EL resolution fixes: reason codes, declarer identity, terminal derivation, type bindings

Date: 2026-09-27

Supersedes the resolution-identity, kind-classification and unresolved-handling parts of
`2026-09-27-el-resolution-real-engine-design.md`. That spec's scanning model and chain
shape stand; this one corrects seven defects in how the chain's terminal is identified, how
an expression is classified, and how unresolved expressions are reported.

## Problem

Seven defects, each reproduced before being written down.

### 1. Every unresolved expression is fatal by default

`_graft_occurrence` raises on `kind == "unresolved"` whenever `on_unresolved == "error"`,
and `ElPrecompute` collapses six distinct causes into that one kind with a free-text
`reason`. A `dataTable` `var` alias is the commonest EL in any JSF codebase and can never
be a registered bean, so the default mode aborts on essentially all real input:

```
ERROR: could not resolve expression '#{row.name}' in alias.jsp: unknown bean: row
$ echo $?
1
```

Before this change that cause was a separate, never-fatal bucket. `docs/tools/jspmap.md`
still describes the two-bucket contract and explains why: "A great many of these are
`dataTable` `var` aliases, which are not beans and never will be." The buckets were
collapsed without anyone naming what the old split guaranteed.

### 2. The terminal is reconstructed from cleared loop state

`resolveChain` builds the terminal as `new ResolvedMethod(lastPropertyOwner, last.getter())`.
`lastPropertyOwner` is a loop variable that the `AstBracketSuffix` branch sets to `null`, so
any expression *ending* in a bracket — `#{bean.list[0]}`, `#{bean.map['k']}` — yields a
terminal with a null declaring class, which `ElPrecompute` then dereferences:

```
java.lang.NullPointerException: Cannot invoke "java.lang.Class.getName()"
  because "this.declaringClass" is null
```

`run()` catches that at the top and calls `System.exit(1)`, so **one such expression
anywhere in the tree fails the entire run**, not that one expression.

### 3. `declaring_class` holds the static receiver type, not the declarer

`PropertyStep.declaringClass` is assigned the type the walk was standing on, not
`readMethod.getDeclaringClass()`. A Soot signature is keyed on the declarer and
`_graft_terminal` matches `sig.startswith(f"<{declaring_class}:")`, so an inherited member
never matches:

| | reflection says | call graph holds | `<Sub:` matches? |
|---|---|---|---|
| getter declared on `Base` | `Base` | `<Base: … getInherited()>` | no |
| action declared on `Base` | `Base` | `<Base: void inheritedAction()>` | no |
| action overridden in `Sub` | `Sub` | `<Sub: void inheritedAction()>` | yes, by luck |

Reproduced: an action reaching a service through the call graph produced **0 java method
edges**, losing the whole forward traversal. This hits the superseded spec's own worked
example, `#{pc_ExampleView.onPageLoadBegin}` — page-code base classes are exactly where
such methods are declared. Reflection already returns the right answer, including the
most-derived declaration for an override.

### 4. `--extensions` is accepted and ignored

`run()` takes `extensions` and never uses it; `_run_elprecompute` passes four of
`ElPrecompute`'s five options and omits `--extensions`, so the Java default always wins.
`jspmap --extensions xyz` still returns EL from a `.jsp`. A project whose views are `.jspx`
has no way to ask for them, and the failure looks like an empty directory.

### 5. `--output` with a bare filename crashes

`Files.createDirectories(output.getParent())` — `getParent()` is null for a path with no
directory component, and `el-precompute` is a registered subcommand invoked directly:

```
Error: Cannot invoke "java.nio.file.Path.getFileSystem()" because "path" is null
```

### 6. A bracket anywhere discards a void terminal's traversal

The kind table tests `hasBracket` before the return type, so a terminal that returns void —
which cannot be a value — is classified `value` when the chain contains an index:

```
#{bean.plainAction}      kind=ACTION
#{bean.rows[0].delete}   kind=VALUE     <- delete() returns void
```

`jspmap` traverses the call graph for `action` and emits a leaf edge for `value`, so this
silently drops the entire forward traversal of an action. Same loss as defect 3.

### 7. The classifier exists twice, and the copies already disagree

Conditionals emit `terminal: null` and no per-branch kind, so `jspmap` re-derives a branch's
kind in `_infer_kind_from_step` — a second copy of the Java rule that omits the bracket
clause. The two therefore return different answers for one chain:

| `#{bean.rows[0].delete}` | classified |
|---|---|
| standalone, by `ELMethodResolver` | `value` — no traversal |
| inside a ternary, by `_infer_kind_from_step` | `action` — traversal runs |

The duplicate is not a drift risk; it is already a live contradiction, and the Python copy
is the one that happens to be correct. Also in `_collect_terminals`: an `action` branch uses
the EL property name rather than the resolved method name. Those coincide for void methods
today, so it is a latent trap rather than a live defect — stated as such, and removed with
the rest.

### Adjacent work folded in

Not separate defects, but in the code this work rewrites, so deferring them would mean
editing these functions twice:

- **Generic erasure.** `GenericTypeResolver.resolveElementType(Method)` takes no receiver,
  so it has no type-variable bindings: `toClass` falls through to null for a `TypeVariable`.
  A property declared `T` on a generic base reports `return_type: java.lang.Object` and any
  chain continuing through it dies; `List<T>` cannot be indexed. One missing mechanism, two
  symptoms.
- **The unimplemented "log the ambiguity"** the superseded spec asked for.
- **Style debt** in the functions being rewritten: `X | None` hints on `run()`, the
  16-argument grafting signatures, `_collect_terminals`, and `ElResolutionTest`'s four
  record-accessor tests.

## Design

### Reason codes replace free-text sniffing (defect 1)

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

`NONE` is the null object: no nullable reason field exists. Serialised snake_case lowercase
as `unresolved_reason`, with the free-text `reason` beside it, since that names the class and
property a code cannot. `jspmap` adds `not_in_call_graph` for its own case.

| `reason_code` | `--on-unresolved error` | `skip` |
|---|---|---|
| `no_such_member` | **abort** | record |
| `unknown_bean` | record | record |
| `parse_error` | record | record |
| `not_a_value_expression` | record | record |
| `unresolvable_index` | record | record |
| `no_member_referenced` | record | record |
| `not_in_call_graph` | abort only if the graph is root-seeded (unchanged) | record |

Among the EL-level codes only `no_such_member` aborts, because only it means the registry is
stale or the JSP has a typo — something a person can act on. `not_in_call_graph` keeps its
existing root-seeded rule, which is a statement about the graph rather than the EL. The
other five are all things real JSPs contain and no registry can fix: `var` aliases,
`#{a.b and c.d}`, unresolvable indexes, EL the parser rejects, bare bean references. Making
any of them fatal reproduces defect 1 one axis over.

### One list, with counts (defect 1)

`metadata.unresolved_expressions` stays a single list; each entry gains `reason_code`. There
are three causes and not two once the call-graph case is counted, and one list keeps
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

`checked` carries the population, so a zero is a result rather than a claim. `jspmap` also
copies `bean_count` and `bean_load_failures` through from `ElPrecompute`: without them these
counts are untrustworthy, because a wrong `--classpath` loads no bean classes at all and the
output is then indistinguishable from an application whose EL resolves to nothing.
`ElPrecompute`'s metadata gains the same per-reason breakdown; its `Map.of` is already at
that factory's ten-pair ceiling, so it becomes a `LinkedHashMap`, which also makes the key
order deterministic instead of hash order.

### The terminal comes from the chain (defect 2)

The last `PropertyStep` already carries both fields the terminal needs, so deriving it from
the chain rather than from loop state makes the null unrepresentable:

```java
PropertyStep last = lastPropertyStep(steps);
Terminal terminal = new Terminal(last.declaringClass(), last.getter());
```

`ElResolution.terminal` becomes `Terminal(String declaringClass, String methodName)`.
`ELMethodResolver.ResolvedMethod`, which held a `Class<?>` and was the only reason a null
class could reach the serialiser, is deleted with its unreferenced callers (below). For
`#{bean.list[0]}` the terminal is `getList` — the only method the container invokes.

The `"chain ends in non-property step"` branch is removed rather than kept as a guard: an
`IndexStep` is appended only inside a branch requiring a preceding `PropertyStep`, so a
non-empty chain always contains one. The conditional early-return stays ahead of this
derivation, because a conditional's chain is a single `ConditionalStep` with no top-level
property.

### Declarer identity (defect 3)

`PropertyStep.declaringClass` becomes `readMethod.getDeclaringClass().getName()` — what the
field is named, what the superseded spec's example shows, and what a Soot signature is keyed
on. The static receiver type is not added as a field; it stays recoverable without one: for
step 0 it is the bean's `fqcn` from the registry, and for step *i* it is step *i-1*'s
`return_type`, or its `element_type` across an `IndexStep`.

`findMethod`'s direct-lookup fallback skips bridge and synthetic methods. A covariant
override leaves a bridge returning `Object` on the subclass, and picking it would report
both the wrong declarer and the wrong return type — the same two fields this defect is
about.

EL's implicit `class` property is excluded. `Introspector` exposes it with read method
`java.lang.Object.getClass`, which is never an application method, so under declarer
identity every `#{bean.class}` would otherwise become a `not_in_call_graph` entry polluting
the counts above.

### Kind is a property of the terminal (defects 6 and 7)

The bracket clause is dropped rather than reordered. How a method was navigated to says
nothing about whether it is an action — `#{list[0].doSomething}` is an ordinary action
binding on a row object — and the clause's only effect was to lose traversals:

```java
ElKind classify(PropertyStep terminal) {
  if ("void".equals(terminal.returnType())) return ElKind.ACTION;
  if (isGetterName(terminal.getter()))      return ElKind.VALUE;
  return ElKind.AMBIGUOUS;
}
```

| expression | before | after |
|---|---|---|
| `#{bean.rows[0].delete}` (void) | `value` | `action` |
| `#{bean.rows[0].submit}` (returns `String`) | `value` | `ambiguous` |
| `#{bean.rows[0].getLabel}` | `value` | `value` |
| `#{bean.rows[0]}` | `value` | `value` |

`ambiguous` already attempts both paths in `jspmap`, so the second row gains a traversal
that may be real rather than losing one that is. Because classification is now a pure
function of one step, `ConditionalStep` carries a `kind` and a `terminal` per branch, and
`_infer_kind_from_step` and the hand-rolled `_collect_terminals` are deleted: the decision
is made once, upstream, and passed through as data.

### One chain walker (defects 2, 3, 6, 7)

`walkValue` is a second live copy of the same loop, reached for ternary branches, with its
own error handling — it truncates and records no reason. Every defect above lives in the
loop being rewritten, so leaving two copies guarantees the next correction lands in one of
them:

```java
private ChainWalk walkChain(Node valueNode)   // steps, reason, detail

resolveChain()   -> walkChain + classify + terminal
resolveBranch()  -> walkChain + classify + terminal, per branch
```

`ChainWalk` carries no `hasBracket`, since nothing classifies on it any more.

### Type-variable bindings (folded in)

`GenericTypeResolver` becomes receiver-aware. The receiver is what supplies the bindings a
`Method` alone cannot:

```java
public static Class<?> resolveReturnType(Class<?> receiver, Method getter)
public static Class<?> resolveElementType(Class<?> receiver, Method getter)
```

Bindings are built by walking `getGenericSuperclass()` and `getGenericInterfaces()` from the
receiver down to the method's declaring class, binding each `ParameterizedType`'s raw class
type parameters to its actual arguments and substituting bindings already known. Resolution
of a `Type` against that map handles `Class`, `TypeVariable` (recursively),
`ParameterizedType` (raw class, or its arguments for an element type), `GenericArrayType` and
`WildcardType` (upper bound); anything still unresolved stays `null`, which is today's
behaviour for the cases this does not reach. `PropertyStep.returnType` becomes the
substituted type, so `#{bean.payload.length}` resolves where it currently dies, and
`List<T>` becomes indexable. The single-argument `resolveElementType(Method)` is deleted;
all three call sites have the receiver in hand.

### Dead code removed (defect 2)

Unreferenced anywhere in the repo, and the reason `ResolvedMethod` still existed:
`ELMethodResolver.resolve`, `resolveWithGenerics`, `findProperty`, `resolveProperty`,
`resolveStep`, `resolveCollectionElement`, `resolvePropertyThenElement`, and
`JspElScanner.scan` (the pre-provenance `Set<String>` variant). The superseded spec kept
`resolve`/`resolveWithGenerics` "for backward compat with callers outside `ElPrecompute`";
there are none.

### Flags (defects 4 and 5)

`_run_elprecompute` grows an `extensions` parameter and passes
`--extensions ",".join(extensions)`. Activating a flag that has never run would otherwise
ship two fresh silent-failure modes, so `ElPrecompute` normalises each entry — trimmed,
lowercased, leading `.` stripped — at the one place the comparison happens; `--extensions
.JSP` then means what it looks like instead of matching nothing. `ElPrecompute` uses
`output.toAbsolutePath().getParent()`, and the same pattern is checked for elsewhere in
`java/`.

### Style debt (folded in)

Confined to what this work already rewrites: `run()`'s `bean_registry` and `classpath` lose
`| None` and their pointless `None` defaults, since argparse marks both required; the
sixteen positional parameters threaded through `_graft_occurrence` and `_graft_terminal`
become one frozen dataclass holding the graph-building context; `ElResolutionTest`'s four
record-accessor tests go, as does its fifth, which asserts `ACTION` while passing a null
terminal. `_graft_terminal` logs at warning when it takes the `ambiguous` path.

## Files touched

| File | Change |
|---|---|
| `UnresolvedReason.java` | New enum |
| `Terminal.java` | New record, replaces `ELMethodResolver.ResolvedMethod` |
| `ChainWalk.java` | New record, the shared walk result |
| `ELMethodResolver.java` | Extract `walkChain` and `classify`; terminal from chain; declarer identity; skip bridges; exclude `class`; reason codes; delete ~190 dead lines |
| `ElResolution.java` | `terminal` type; `reason` becomes `UnresolvedReason` + detail |
| `ConditionalStep.java` | Per-branch `kind` and `terminal` |
| `GenericTypeResolver.java` | Receiver-aware `resolveReturnType` / `resolveElementType`; type-variable bindings |
| `ElPrecompute.java` | `unresolved_reason`; per-reason metadata; `LinkedHashMap`; normalise extensions; `--output` parent |
| `JspElScanner.java` | Delete `scan(Path)` |
| `jspmap.py` | Bucket on `reason_code`; fatality table; `unresolved_counts`; propagate bean counts; forward `--extensions`; consume per-branch kind; context dataclass; drop `| None` |
| `docs/tools/jspmap.md`, `CHEATSHEET.md` | `--classpath` (required, undocumented); rewritten Unresolved EL section; corrected `--unresolved-output` schema; the new kind table |

## Testing

Written first and seen failing; three fail by crashing, which is the point.

**Java.** Bracket terminal `#{bean.list[0]}` resolves to `(declarer, getList)` with no NPE.
Inherited getter reports the base class; an overridden action reports the subclass; a
covariant override does not report its bridge. A void terminal behind an index classifies
`action`, and the same chain inside a ternary classifies identically — the assertion that
pins defects 6 and 7 together. One test per `UnresolvedReason`, asserting the code, not the
sentence. A property declared `T` on a generic base resolves to its bound type, and
`List<T>` indexes. `ElPrecompute` metadata carries the per-reason breakdown, and `--output`
with a bare filename writes the file — via a package-private `outputParent(Path)`, so the
assertion does not depend on the working directory.

**Python.** `unknown_bean` survives the default mode while `no_such_member` still aborts it —
both abort today, so this test inverts current behaviour. An inherited declarer resolves to a
call-graph signature and its traversal runs. A conditional branch's `kind` is read from the
data, with no Python-side derivation left to test. `--extensions` reaches the subprocess.
`unresolved_counts` totals equal the list length and `checked` equals the occurrence count.

**E2E.** The suite currently exercises one expression on one path, `AMBIGUOUS`, so the
present evidence is a fixture agreeing with itself. Added: a value expression, a bracket
terminal, a `var` alias (proving the default mode survives real input), an action declared on
a base class (proving declarer identity reaches a real call graph), a void action behind an
index (proving defect 6 against real bytecode), and a generic base-class property. This needs
fixture beans with a superclass and a generic superclass; some E2E tests assert fixture class
counts, so those are checked and updated in the same commit.

## Commits

Five, in order. The first three are independent and small.

1. `ElPrecompute --output` accepts a bare filename.
2. `jspmap` forwards `--extensions`; `ElPrecompute` normalises the values.
3. Type-variable bindings in `GenericTypeResolver`. Java-only: it changes `return_type` and
   `element_type` values, not the schema, and nothing in Python reads them before commit 4.
4. Reason codes, declarer identity, terminal derivation, walker unification, kind
   classification, per-branch kind and terminal, dead-code removal, and the docs. **One
   commit**: it changes a schema across Java and Python, the pre-commit hook runs both
   suites, and CLAUDE.md forbids splitting such a change.
5. Style debt and the ambiguity log.

## Not in scope

- **The client term** in the superseded spec, which the terminology blocklist does not
  currently match — the repo owner's call.
