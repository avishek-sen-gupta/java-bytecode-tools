# Class-file fallback: resolving members a missing dependency hides

Date: 2026-09-27

Builds on `2026-09-27-el-resolution-fixes-design.md`, which made a missing transitive
dependency non-fatal. This one makes it non-lossy.

## Problem

An application classpath handed to `jspmap` is routinely incomplete. Today that costs
every member of an affected bean, not just the members that need the absent type.

Measured, not assumed. With a bean whose getter returns a type deleted from the classpath:

| Reflective call | Result |
|---|---|
| `Introspector.getBeanInfo(clazz)` | throws `NoClassDefFoundError` |
| `clazz.getMethods()` | throws |
| `clazz.getDeclaredMethods()` | throws |
| `clazz.getMethod("getName")` — a clean getter | throws |
| `clazz.getDeclaredMethod("getName")` — a clean getter | throws |
| `clazz.getName()`, `clazz.getSuperclass()` | succeed |

**The JVM refuses the member list as a whole, not member by member.** So the current
behaviour — report `unresolvable_class` and carry on — is the most reflection can do:

```
Loaded 1 bean classes (1 failed)
Resolving 4 unique expressions...
Resolved 0 / 4 expressions
  #{demoBean.name}            unresolved  unresolvable_class   <- getName() returns String
  #{demoBean.thing.label}     unresolved  unresolvable_class
  #{demoBean.things[0].label} unresolved  unresolvable_class
  #{subBean.own}              unresolved  unknown_bean         <- superclass absent: never loaded
```

Two distinct losses are visible there:

1. **`#{demoBean.name}` is lost although nothing about it is unresolvable.** `getName()`
   returns `String`; only `getThing()` needs the absent type.
2. **`#{subBean.own}` reports `unknown_bean`.** `SubBean` extends the absent type, so
   `Class.forName` failed during linking and the bean never entered the registry map —
   making it indistinguishable from a `dataTable` `var` alias, which is a different thing
   entirely and is the one cause a sweep triages by ignoring. A registered bean reported as
   an unregistrable alias is a wrong diagnostic, not merely a missing one. `SubBean.class`
   is on disk the whole time, and `getOwn()` is in its method table.

A class file states its members as **strings**: the method table holds a name and a
descriptor per method, and neither requires loading the types they name. `getName`'s
descriptor is `()Ljava/lang/String;` whether or not `MissingDep` is anywhere on disk.

## Scope

Read the class file when reflection cannot serve. Three decisions, taken with the repo
owner:

- **Walk supertypes by file.** A member absent from the bean's own class file is looked
  up in its `super_class` and interfaces, read the same way. Inherited actions on a
  page-code base class are the common shape, and were the subject of defect 3 in the
  superseding spec.
- **Parse the `Signature` attribute**, so `List<Payload>` yields `Payload` and an indexed
  chain resolves on an affected bean too.
- **Rescue beans whose supertype is absent.** `Class.forName` fails for several reasons
  and only one of them is rescuable, so this is worth stating exactly:

  | Why the load failed | Own class file | Rescuable |
  |---|---|---|
  | a supertype or interface is not on the classpath | present | **yes** — its own declared members are all readable |
  | a static initialiser threw | present | yes, by the same route; the file does not care |
  | the bean's own class file is not on the classpath | absent | no: there is nothing to read |
  | the class file is corrupt, or a major version ASM does not know | present but unusable | no |

  Only the first two are a rescue. The others are reported honestly rather than rescued —
  see the registry states below, because today they are reported as something they are not.

Out of scope: changing the call-graph traversal, `calltree`, `buildcg`, or the resolution
schema beyond the reason codes named below.

## Design

### The abstraction is forced, not chosen

A type recovered from a class file has no `Class<?>`; it may be unloadable by definition.
`ELMethodResolver` currently threads `Class<?>` through `walkChain`, so it cannot express
this. It walks a `TypeModel` instead:

```java
public interface TypeModel {
  String name();
  Member findNoArgMember(String property);   // Member.NONE when absent
  TypeModel returnTypeOf(Member member);     // TypeModel.UNKNOWN when unnameable
  TypeModel elementTypeOf(Member member);    // TypeModel.UNKNOWN when not a collection
  boolean isVoid(Member member);
  boolean complete();                        // false when a supertype could not be read
}
```

`Member` and `TypeModel` both carry null objects (`Member.NONE`, `TypeModel.UNKNOWN`), so
no call site tests for null. Two implementations:

- **`ReflectedType`** wraps `Class<?>` and is exactly today's behaviour, including the
  `Introspector`-then-`getMethod` order, bridge skipping and declarer identity, delegating
  to `GenericTypeResolver` for return and element types so the type-variable work already
  done is not duplicated. It is the fast path and stays the path taken for every bean on a
  complete classpath.
- **`ClassFileType`** wraps an ASM `ClassReader` over the class's bytes.

`ELMethodResolver`'s constructor changes from `Map<String, Class<?>>` to
`Map<String, TypeModel>`. `ElPrecompute` is its only caller.

### Three registry states, so a bean is never mistaken for an alias

Every registered bean gets an entry in the registry, whatever happened to it. The entry is
the null object that makes the diagnostic honest:

| State | Entry | What its expressions report |
|---|---|---|
| loaded and reflectable | `ReflectedType` | resolves as today |
| did not load, own class file readable | `ClassFileType` | resolves from the file; members inherited from the absent supertype report `unresolvable_class` |
| no readable class file at all | `UnreadableType` | `unresolvable_class` |

The third row is the fix for the wrong diagnostic, and it needs no rescue machinery: a
registered bean that cannot be read is simply not the same thing as a name nobody
registered. `unknown_bean` goes back to meaning only what it says — a name that is not in
the registry, which is overwhelmingly a `var` alias.

### `ClassFileIndex`

Maps a fully-qualified name to bytes across the `--app-classpath` entries. The current
code never does this: it hands the classpath to a `URLClassLoader` and lets the JVM
resolve. Entries are directories **and jars**, so the index opens jars and keeps them open
for the run.

A name it cannot find yields no bytes; that is the terminal state that `unresolvable_class`
comes to mean.

### `ClassFileType`

- **Members** come from the method table: name plus descriptor. A no-arg member is one
  whose descriptor starts `()`. Property lookup applies the same `get*` / `is*` / bare-name
  rule the reflective path uses, so the two agree.
- **Declaring class** is the class file the member was found in — which is the declarer by
  construction, the thing defect 3 was about.
- **Return type** is read from the descriptor, a string. `()Ljava/lang/String;` gives
  `java.lang.String` without loading anything.
- **Element type** is read from the `Signature` attribute with ASM's `SignatureReader`, so
  `()Ljava/util/List<LPayload;>;` gives `Payload`. A member with no `Signature` attribute
  is not generic and yields `TypeModel.UNKNOWN`.
- **Supertypes** are followed by reading `super_class` and `interfaces` through the index.
  A supertype the index cannot supply sets `complete() == false` for that walk.

### What the codes come to mean

The fallback lets the resolver distinguish two things it currently cannot, which makes
`no_such_member` — the single fatal code — more trustworthy rather than less:

| Situation | Code | Fatal |
|---|---|---|
| member absent, and every supertype was readable | `no_such_member` | yes, unchanged |
| member absent, but a supertype could not be read | `unresolvable_class` | no |
| the bean's own class file could not be read either | `unresolvable_class` | no |

The second row is new and matters: today a truncated view of a type hierarchy can only
report "no such member", which asserts something the tool does not actually know. After
this, `no_such_member` is claimed only when the whole chain was visible.

### Metadata

`bean_load_failures` currently counts beans `Class.forName` refused. With the rescue, that
number stops meaning "beans we cannot use", so it is replaced by three that add up:

```json
"bean_count": 40,
"beans_reflected": 36,
"beans_read_from_class_file": 3,
"beans_unreadable": 1
```

A count of zero has to be earned: `beans_unreadable` is the number that means the classpath
is genuinely wrong, and the abort in `--on-unresolved error` moves onto it.

## Files touched

| File | Change |
|---|---|
| `TypeModel.java`, `Member.java` | New — the abstraction and its null objects |
| `ReflectedType.java` | New — today's reflective behaviour, moved behind the interface |
| `ClassFileType.java` | New — ASM-backed member table, supertype walk, `Signature` |
| `ClassFileIndex.java` | New — FQCN to bytes across directories and jars |
| `UnreadableType.java` | New — the registry's null object for a bean with no readable class file |
| `ELMethodResolver.java` | Walks `TypeModel` rather than `Class<?>`; registry becomes `Map<String, TypeModel>` |
| `GenericTypeResolver.java` | Unchanged; `ReflectedType` delegates to it |
| `ElPrecompute.java` | Build the index; rescue failed loads; the three bean counts |
| `UnresolvedReason.java` | `unresolvable_class` widens as described above |
| `jspmap.py` | The three bean counts; the abort moves onto `beans_unreadable` |
| `java/bytecode-el/pom.xml`, `java/pom.xml` | `org.ow2.asm:asm`, version managed in the parent |

## Testing

The existing `MissingDependencyTest` already builds the situation deterministically with a
classloader that refuses one type, and needs no fixture files; it extends to assert
recovery rather than only that nothing throws.

- **`ClassFileIndex`**: finds a class in a directory; in a jar; reports absence for a name
  in neither. A jar and a directory both containing the name resolve in classpath order.
- **`ClassFileType`**: a no-arg getter's return type from its descriptor; a `void` action;
  an inherited member found in the supertype's file, reporting the **supertype** as the
  declarer; an overridden member reporting the **subclass**; `List<Payload>`'s element type
  from `Signature`; a member that does not exist anywhere yielding `Member.NONE`; a class
  file whose supertype is absent reporting `complete() == false`.
- **Agreement**: the same fixture bean resolved through `ReflectedType` and through
  `ClassFileType` produces the same chain, terminal and kind. This is the test that keeps
  the two paths from drifting, which is the failure mode the superseding spec's defect 7
  was about — a rule implemented twice.
- **`ELMethodResolver`**: `#{broken.name}` resolves to `getName` on a bean whose other
  getter needs an absent type; `#{broken.things[0].label}` resolves through the generic
  element type; a member missing from a truncated hierarchy reports `unresolvable_class`
  and **not** `no_such_member`.
- **Too-new class file**: ASM rejects a major version it does not know. A fixture with a
  bumped version byte must degrade to `unresolvable_class`, not throw — the same failure
  shape this whole line of work exists to remove.
- **E2E**: a fixture jar is built, a bean compiled against it, and the jar withheld from
  `--classpath`. The run resolves the members that do not need it.

## Units

Independently committable, in order. Each leaves the suite green.

1. **`ClassFileIndex`** with its tests. Touches nothing else.
2. **`TypeModel` + `ReflectedType`, `ELMethodResolver` rewired onto them.** A pure
   refactor: no behaviour changes, and the ~45 existing module tests are the proof. If any
   of them needs editing, that is a finding, not an expected cost.
3. **`ClassFileType`** with its tests, including the agreement test. Not yet wired in.
4. **Wire the fallback**: on `LinkageError`, and for beans that failed to load. The reason
   codes widen and the three bean counts replace `bean_load_failures`. Java and Python
   together, since the metadata crosses the boundary.
5. **Docs and e2e.**

## Risks

- **ASM version versus class-file version.** ASM throws `IllegalArgumentException` for a
  major version newer than it knows. Legacy J2EE bytecode is old and safe; a modern jar on
  the same classpath is not. Every `ClassReader` construction is guarded and degrades to
  `unresolvable_class`.
- **A partial supertype walk must not misattribute a declarer.** If the walk stops at an
  absent supertype, the member was not found — it must not be attributed to the last class
  that *was* readable. That is defect 3 in a new costume, and the `complete()` flag exists
  to make the distinction explicit rather than implied.
- **Two paths for one question.** `ReflectedType` and `ClassFileType` answer the same
  questions by different means, which is the shape that let defect 7 hide. The agreement
  test in unit 3 is the mitigation and should be treated as load-bearing.

## Not in scope

- Reading members from a class file when reflection *succeeds*. The reflective path stays
  authoritative, so behaviour on a complete classpath is unchanged.
- Recovering a bean whose own class file is absent. There is nothing to read; it is
  reported accurately instead of being mistaken for an alias.
- Field-backed properties, or anything EL resolves that is not a no-arg member.
- `symbol-types`' JavaParser dependency, which is a separate question about a separate tool.
