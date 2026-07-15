# java-src-cfg: Class-Scoped Method Lookup — Design

**Date:** 2026-07-15
**Status:** Approved for planning

## Problem

`java-src-cfg` builds an intraprocedural CFG for a named `(class, method)`. It resolves the method
by NAME across the WHOLE FILE and ignores the class entirely — so it can build the wrong class's
method and label it with the class you asked for. No error.

`build_method_cfg(root, source, class_name, method_name, line_hint=0)` passes `class_name` only to
`builder.to_cfg(class_name, ...)` — an **output label**. Selection is
`_find_all_methods(root, method_name)`, a DFS over the entire tree that, for `"<init>"`, matches
**every** `constructor_declaration` regardless of class, and for a normal name matches **every**
`method_declaration` with that name. With no `line_hint`, it returns `matches[0]` — first in DFS
order.

Verified, all silent (no error, wrong graph under the requested label):

```
file: class Outer { Outer(){ outerInit(); }  static class Inner { Inner(){ innerInit(); } } }

build_method_cfg(class='Outer',       '<init>')  -> outerInit();   labelled Outer
build_method_cfg(class='Outer.Inner', '<init>')  -> outerInit();   labelled Outer.Inner   WRONG
build_method_cfg(class='Inner',       '<init>')  -> outerInit();   labelled Inner         WRONG
```

**Wider than "nested constructors."** The same name-only match hits:
- regular methods (`Outer.run()` and `Inner.run()` both resolve to `matches[0]`),
- sibling **top-level** classes in one `.java` file (legal for non-public classes),
- and it is inherited by `find_method_overload_lines`, so the UI's overload picker lists sibling
  classes' same-named methods as if they were overloads of the class you clicked.

Constructors merely trigger it most: any file with a nested class has ≥2 `<init>` nodes.

## A second, separate bug this blocks on

Through the web UI, a nested class never even reaches the selector. `find_source_file(source_root,
cls)` maps the class to a path with `cls.replace(".", "/") + ".java"`, so `com.example.Outer$Inner`
becomes `com/example/Outer$Inner.java`, which does not exist — a nested class lives in `Outer.java`.
The UI fails at source discovery before selection runs.

So the selection fix alone repairs the **CLI** (`--source-file` is passed directly) but does nothing
for the **UI**, java-src-cfg's main consumer. Both are in scope.

## What is NOT broken (do not touch)

The **bytecode** call-graph tools (`buildcg`, `cfg-index`) resolve nested classes correctly — they
key on full SootUp signatures (`Outer$Inner`). This bug is confined to the tree-sitter **source**
CFG path and its UI. `line_hint` (`--line`) already disambiguates soundly and stays the precise
override.

## Design

### 1. Class-scoping, two pure helpers

```
_class_chain(node) -> list[str]
```
Walk `node`'s ancestors; for each enclosing `class_declaration` / `record_declaration` /
`enum_declaration` / `interface_declaration`, prepend its `name` field's text. Result is the nesting
chain outermost-first, e.g. `["Outer", "Inner"]`. A method inside an **anonymous** class (an
`object_creation_expression` body, which has no name) yields a chain that cannot be addressed by
class name, so it never matches a request — correct: you cannot ask for it by class.

```
_class_matches(requested: str, chain: list[str]) -> bool
```
Split `requested` on BOTH `.` and `$` into segments; drop the package by comparing only the
**trailing** segments against `chain`. True iff `chain`'s tail equals `requested`'s simple-name tail.

- `"com.example.Outer$Inner"`, `"Outer.Inner"`, `"Inner"` → all match `["Outer","Inner"]`
- `"Outer"` → matches `["Outer"]`, NOT `["Outer","Inner"]`

Separator-agnostic (`.` == `$`), package-agnostic. The trailing-segment rule means a bare `"Inner"`
matches any class whose innermost name is `Inner`; a fully-qualified or `Outer.Inner` request pins it
exactly.

### 2. `_find_all_methods` gains `class_name`

```
_find_all_methods(root, method_name, class_name="") -> list[Node]
```
Same DFS, but a candidate is kept only if `class_name == ""` (unfiltered — preserves every existing
caller's behaviour) OR `_class_matches(class_name, _class_chain(candidate))`. All three entry points
below pass the class through.

### 3. `build_method_cfg` — scope, then fail loud on residual ambiguity

```
matches = _find_all_methods(root, method_name, class_name)
if not matches:            raise ValueError(f"{method_name} not found in class {class_name}")
if line_hint > 0:          pick the match at that line (else raise: line not a declaration of it)
elif len(matches) == 1:    build it
else:                      raise ValueError listing each candidate's line + "pass --line <n>"
```

The common case (one class, one method, no overloads) is exactly one match — unchanged. The
fail-loud path fires only on genuine ambiguity after class-scoping (real overloads, or two same-simple-name
classes in one file). A plausible wrong CFG is worse than an error.

`_find_method` (the first-match helper) is **test-only** — no production caller (verified: it appears
only in `test_java_src_cfg.py`). It gains the optional `class_name=""` parameter for consistency and
threads it into `_find_all_methods`; with the default it behaves exactly as today, so existing tests
are unaffected. No new behaviour is designed for it.

### 4. `find_method_overload_lines` gains `class_name`

```
find_method_overload_lines(root, method_name, class_name="") -> list[int]
```
So the UI's overload picker lists ONLY the requested class's overloads. `ui/cfg_lookup.py`'s
`find_overload_lines(source_file, cls, method)` already receives `cls` and currently drops it — it
now forwards it.

### 5. `find_source_file` — resolve from the top-level class

A nested class lives in its top-level class's file. Strip the nested tail before mapping to a path:
take the class name up to the first `$` (and, for a source-form `Outer.Inner`, the segment before the
first uppercase-nested segment is ambiguous with packages — so **only `$` is stripped**; the UI
receives bytecode-form sigs from the call graph, which use `$`). `com.example.Outer$Inner` →
`com/example/Outer.java`.

This is the minimal change to let a nested class reach the (now class-scoped) selector via the UI.
Anonymous-class addressing and multiple-top-level-classes-per-file source discovery are out of scope.

### 6. The CLI `--method` help text

Currently "Method name (first match)". Update to reflect that lookup is now class-scoped and
ambiguous overloads require `--line`, so the help does not advertise the removed silent-first-match.

## Testing

Reproductions from the analysis, each asserting the built body matches the requested class AND the
label matches the graph:

- Outer/Inner **constructors** in one file → `(Outer,'<init>')`→outer body, `(Inner,'<init>')`→inner
  body, `(Outer.Inner,'<init>')`→inner body. Today all three return the outer body — this is the
  headline RED.
- Outer/Inner **regular methods** (`run()`) → same.
- **Sibling top-level** classes `A`/`B` each with `foo()` in one file → `(A,'foo')` and `(B,'foo')`
  select their own.
- Separator-agnostic: `Outer$Inner`, `Outer.Inner`, `Inner` select the same node.
- **Fail-loud guard**: overloaded `process(int)`/`process(String)` in one class, no `line_hint` →
  raises, message names BOTH declaration lines. With `line_hint` → the right one. PROVE the raise
  fires (it is the guard; a test that never sees it fire is worthless).
- **Anonymous class**: a method inside an anonymous class is not selectable by class name (no false
  match).
- **Regression**: single-class/single-method file unchanged; unfiltered `_find_all_methods(root, m)`
  (class_name="") still returns all matches, so any existing internal caller is unaffected; full
  `test_java_src_cfg.py` passes.
- **Source discovery**: `find_source_file(root, "com.example.Outer$Inner")` resolves to
  `.../Outer.java`; a plain `com.example.Outer` still resolves to `Outer.java`.
- **UI**: `find_overload_lines(file, "Inner", "<init>")` returns only Inner's constructor line(s),
  not Outer's.

## Consumers

`java_src_cfg_to_dot`, `ui/cfg_dot.py`, `ui/cfg_server.py` consume the CFG generically — no schema
change. The visible effect is: correct CFGs for nested/sibling classes, an honest overload picker,
and a loud error instead of a silently-wrong graph on true ambiguity.
