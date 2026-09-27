# EL Resolution Fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Fix seven verified defects in the JSP EL resolution path so that EL bindings resolve to the Java methods they actually invoke, and so an unresolvable expression is reported rather than aborting the run.

**Architecture:** `ELMethodResolver` walks a `com.sun.el` AST against reflected bean classes and returns an `ElResolution` (kind, chain, terminal). `ElPrecompute` wraps it as a CLI emitting JSON; `jspmap.py` runs that CLI as a subprocess and grafts each resolved terminal onto a SootUp call graph. The fixes push every classification decision upstream into the Java resolver and reduce `jspmap` to reading it, so no rule is implemented twice.

**Tech Stack:** Java 21 (Maven, JUnit 5, picocli, Jackson, `com.sun.el`), Python 3.13+ (uv, pytest), bash E2E.

**Spec:** `docs/superpowers/specs/2026-09-27-el-resolution-fixes-design.md`

## Global Constraints

- Java 21; Python 3.13+. Build with Maven from `java/`, Python via `uv` from `python/`.
- **Never** `git commit --no-verify`. Hooks run Black, google-java-format, pyright, pip-audit, Talisman, both terminology guards and the full suite.
- Python: no `Optional`, no `X | None`, no `None` checks. Null object pattern — `{}`, `[]`, `""`, `False`.
- Python: no defensive `.get(key)` without a concrete default — `.get(key, "")`, `.get(key, [])`.
- Python: functional style. No `for` loops with mutation, no nested `for…if`. Comprehensions, `map`, `filter`.
- Python: `Enum` for fixed value sets, never raw strings at boundaries. **`StrEnum` is banned** — convert explicitly at serialisation boundaries.
- TDD is mandatory: write the test, watch it fail, then implement.
- Every commit leaves the full suite green. One logical unit per commit.
- Constants, not magic strings. Comments only for a subtlety a competent reader would miss.
- **Fatality table** (copied verbatim from the spec; `jspmap` must implement exactly this):

  | `reason_code` | `--on-unresolved error` | `skip` |
  |---|---|---|
  | `no_such_member` | **abort** | record |
  | `unknown_bean` | record | record |
  | `parse_error` | record | record |
  | `not_a_value_expression` | record | record |
  | `unresolvable_index` | record | record |
  | `no_member_referenced` | record | record |
  | `not_in_call_graph` | abort only if the graph is root-seeded (unchanged) | record |

- **Kind rule** (verbatim from the spec — a void terminal wins; there is no bracket clause):

  ```
  void return      -> ACTION
  get* / is* name  -> VALUE
  otherwise        -> AMBIGUOUS
  ```

## Review Focus

Five input classes the spec implies but does not name a test for. Each line's test is added to the task that owns the code.

1. **Overloaded method names.** `_graft_terminal` matches `f" {method_name}("` as a substring, so a bean with both `getFoo()` and `getFoo(int)` matches **both** signatures and emits two edges — and for an action, two traversals. Expected: only the no-arg signature is grafted. Test in Task 9.
2. **All bean classes fail to load.** A wrong `--classpath` resolves nothing, and every expression becomes `unknown_bean`, which is indistinguishable from an application with no EL. Expected: `bean_load_failures` is non-zero in `jspmap`'s own metadata so the run is visibly suspect. Test in Task 9.
3. **The same expression in many files.** Occurrences are per `(file, expression)` but resolutions are per unique expression. Expected: `unresolved_counts` counts occurrences, not uniques, and `checked` equals the occurrence total. Test in Task 9.
4. **`Map` subscripting with a literal key.** `#{bean.map['k']}` must resolve the `IndexStep` to the map's *value* type and terminate on `getMap`, not fall into `unresolvable_index`. Test in Task 3.
5. **Nested or non-leading ternaries.** `extractValueFromNode` returns the *first* `AstValue` it finds, so `#{c ? a.x + b.y : z}` silently loses `b.y` and a ternary nested inside a branch resolves arbitrarily. Expected: the branch reports `not_a_value_expression` rather than silently returning a partial chain. Test in Task 8.

---

### Task 1: `--output` accepts a bare filename

Fixes defect 5. Java only, no schema impact.

**Files:**
- Modify: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ElPrecompute.java:157-159`
- Test: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ElPrecomputeTest.java`

**Interfaces:**
- Consumes: nothing.
- Produces: `static Path outputParent(Path output)` — package-private on `ElPrecompute`, returns the directory that must exist before writing `output`.

- [ ] **Step 1: Write the failing test**

Add to `ElPrecomputeTest`:

```java
  @Test
  void outputParent_ofBareFilename_isTheWorkingDirectory() {
    assertEquals(
        Path.of("").toAbsolutePath(),
        ElPrecompute.outputParent(Path.of("el.json")),
        "a bare filename's parent is the working directory, not null");
  }

  @Test
  void outputParent_ofNestedPath_isThatDirectory(@TempDir Path tmp) {
    Path nested = tmp.resolve("a/b/el.json");
    assertEquals(tmp.resolve("a/b"), ElPrecompute.outputParent(nested));
  }
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=ElPrecomputeTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: FAIL — `outputParent` does not exist (compile error).

- [ ] **Step 3: Write minimal implementation**

In `ElPrecompute`, add the method and use it:

```java
  static Path outputParent(Path output) {
    return output.toAbsolutePath().getParent();
  }
```

Replace the write block:

```java
      if (output != null) {
        Files.createDirectories(outputParent(output));
        mapper.writeValue(output.toFile(), out);
        System.err.println("Output: " + output);
      } else {
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=ElPrecomputeTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: PASS.

- [ ] **Step 5: Verify the real CLI path**

Run:
```bash
cd /tmp && mkdir -p barecheck/jsps && cd barecheck \
  && printf '{"beans":{}}' > beans.json \
  && printf '<p>#{a.b}</p>' > jsps/x.jsp \
  && JBT_HOME=<repo> bash <repo>/scripts/bytecode.sh <repo>/test-fixtures/classes \
       el-precompute --bean-registry beans.json --jsps jsps --output el.json \
  && test -s el.json && echo "WROTE el.json"
```
Expected: `WROTE el.json` (before the fix: `Error: Cannot invoke "java.nio.file.Path.getFileSystem()"`).

- [ ] **Step 6: Commit**

```bash
git add java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ElPrecompute.java \
        java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ElPrecomputeTest.java
git commit -m "fix(bytecode-el): ElPrecompute --output accepts a bare filename

getParent() is null for a path with no directory component, so
Files.createDirectories NPE'd and el-precompute exited 1 for the most
obvious invocation. Extract outputParent() and absolutise first."
```

---

### Task 2: `--extensions` is forwarded and normalised

Fixes defect 4. Normalisation lives in `JspElScanner`, the one place the comparison happens.

**Files:**
- Modify: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/JspElScanner.java:16-22`
- Modify: `python/org/mojo/tools/j2ee/jspmap/jspmap.py:188-218` (`_run_elprecompute`), `:461` (call site)
- Test: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/JspElScannerTest.java`
- Test: `python/j2ee/jspmap/tests/test_jspmap_el_engine.py`

**Interfaces:**
- Consumes: nothing.
- Produces: `_run_elprecompute(classpath: str, jsps_root: Path, beans_path: Path, extensions: list[str]) -> dict` — four parameters; existing tests patch this symbol and must be updated to match.

- [ ] **Step 1: Write the failing Java test**

Add to `JspElScannerTest`:

```java
  @Test
  void extensions_areNormalised_forDotAndCase(@TempDir Path tmp) throws IOException {
    Path views = tmp.resolve("views");
    Files.createDirectories(views);
    Files.writeString(views.resolve("a.jsp"), "#{bean.one}");
    Files.writeString(views.resolve("b.jspf"), "#{bean.two}");

    // A leading dot, upper case, and surrounding space must all still match.
    List<ScannedExpression> found =
        new JspElScanner(Set.of(".JSP", " jspf ")).scanWithProvenance(views);

    assertEquals(
        Set.of("#{bean.one}", "#{bean.two}"),
        found.stream().map(ScannedExpression::expression).collect(Collectors.toSet()));
  }
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=JspElScannerTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: FAIL — 0 expressions found, because `".JSP"` never equals `"jsp"`.

- [ ] **Step 3: Normalise in the constructor**

```java
  private static final Set<String> DEFAULT_EXTENSIONS = Set.of("jsp", "jspf", "xhtml");

  private final Set<String> extensions;

  public JspElScanner(Set<String> extensions) {
    this.extensions =
        extensions.stream()
            .map(e -> e.trim().toLowerCase())
            .map(e -> e.startsWith(".") ? e.substring(1) : e)
            .filter(e -> !e.isEmpty())
            .collect(Collectors.toUnmodifiableSet());
  }

  public JspElScanner() {
    this(DEFAULT_EXTENSIONS);
  }
```

- [ ] **Step 4: Run it to verify it passes**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=JspElScannerTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: PASS.

- [ ] **Step 5: Write the failing Python test**

Add to `test_jspmap_el_engine.py`:

```python
class TestExtensionsForwarding:
    def test_extensions_reach_the_subprocess(self, tmp_path, monkeypatch):
        captured: dict = {}

        class _Done:
            returncode = 0
            stderr = b""

        def fake_run(argv, **kwargs):
            captured["argv"] = argv
            pathlib.Path(argv[argv.index("--output") + 1]).write_text("{}")
            return _Done()

        monkeypatch.setenv("JBT_HOME", str(tmp_path))
        monkeypatch.setattr(
            "org.mojo.tools.j2ee.jspmap.jspmap.subprocess.run", fake_run
        )
        from org.mojo.tools.j2ee.jspmap.jspmap import _run_elprecompute

        _run_elprecompute("app.jar", tmp_path, tmp_path / "beans.json", ["jspx", "tag"])

        argv = captured["argv"]
        assert "--extensions" in argv
        assert argv[argv.index("--extensions") + 1] == "jspx,tag"
```

- [ ] **Step 6: Run it to verify it fails**

Run: `cd python && uv run pytest j2ee/jspmap/tests/test_jspmap_el_engine.py::TestExtensionsForwarding -v`
Expected: FAIL — `TypeError: _run_elprecompute() takes 3 positional arguments but 4 were given`.

- [ ] **Step 7: Forward the flag**

In `jspmap.py`, change the signature and argv:

```python
def _run_elprecompute(
    classpath: str, jsps_root: Path, beans_path: Path, extensions: list[str]
) -> dict:
```

and inside the argv list, after `"--jsps", str(jsps_root),` add:

```python
                "--extensions",
                ",".join(extensions),
```

Update the call site in `run()`:

```python
    el_data = _run_elprecompute(classpath, jsps, bean_registry, extensions)
```

- [ ] **Step 8: Update the existing mocks**

In `test_jspmap_el_engine.py`, `test_jspmap.py`, `test_jspmap_recurse.py`, `test_jspmap_unresolved.py`, `test_jspmap_unresolved_beans.py`, `test_jspmap_method_universe.py`, every `_run_elprecompute` stub gains the fourth parameter:

```python
        def mock_run_elprecompute(classpath, jsps_root, beans_path, extensions):
            return output
```

Find them with: `cd python && grep -rn "def mock_run_elprecompute\|side_effect=.*elprecompute" j2ee/jspmap/tests/`

- [ ] **Step 9: Run the full Python suite**

Run: `cd python && uv run pytest j2ee/jspmap/tests -q`
Expected: PASS, 164+ tests.

- [ ] **Step 10: Prove the flag now bites**

Run:
```bash
cd python && JBT_HOME=<repo> uv run jspmap --jsp-dir <repo>/test-fixtures/jsp \
  --beans <repo>/test-fixtures/jsp/beans.json --call-graph <cg.json> \
  --classpath <repo>/test-fixtures/classes --extensions xyz \
  --on-unresolved skip --output /tmp/ext.json 2>/dev/null
jq '[.nodes[] | select(.node_type == "el_expression")] | length' /tmp/ext.json
```
Expected: `0` (before the fix: `1`).

- [ ] **Step 11: Commit**

```bash
git add java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/JspElScanner.java \
        java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/JspElScannerTest.java \
        python/org/mojo/tools/j2ee/jspmap/jspmap.py python/j2ee/jspmap/tests/
git commit -m "fix(jspmap): forward --extensions to ElPrecompute; normalise the values

run() accepted extensions and never used it, so the Java default always won
and a project whose views are .jspx had no way to ask for them. Activating
the flag would have shipped two silent-failure modes -- a leading dot and
upper case both matched nothing -- so JspElScanner normalises at the one
place the comparison happens."
```

---

### Task 3: Receiver-aware type bindings in `GenericTypeResolver`

Folded-in work: one missing mechanism behind both generic erasure and unresolvable `List<T>` indexes. Java only; changes `return_type`/`element_type` **values**, not the schema.

**Files:**
- Modify: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/GenericTypeResolver.java`
- Modify: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ELMethodResolver.java:176,193,309` (the three live `resolveElementType` call sites)
- Create: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/GenericTypeResolverTest.java`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `static Class<?> resolveReturnType(Class<?> receiver, Method getter)` — the getter's return type with type variables substituted; the erased type when substitution fails.
  - `static Class<?> resolveElementType(Class<?> receiver, Method getter)` — element type of a collection/array/`Map` value, with type variables substituted; `null` when not a collection.
  - The single-argument `resolveElementType(Method)` stays for now; Task 10 deletes it with the rest of the dead code.

- [ ] **Step 1: Write the failing tests**

Create `GenericTypeResolverTest.java`:

```java
package org.mojo.tools.bytecode.el;

import static org.junit.jupiter.api.Assertions.*;

import java.lang.reflect.Method;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class GenericTypeResolverTest {

  public static class Payload {
    public int getSize() {
      return 0;
    }
  }

  public static class Base<T> {
    public T getPayload() {
      return null;
    }

    public List<T> getMany() {
      return List.of();
    }
  }

  public static class Sub extends Base<Payload> {}

  public static class Holder {
    public Map<String, Payload> getIndex() {
      return Map.of();
    }
  }

  private Method m(Class<?> c, String name) throws Exception {
    return c.getMethod(name);
  }

  @Test
  void returnType_substitutesATypeVariableFromTheConcreteSuperclass() throws Exception {
    assertEquals(
        Payload.class,
        GenericTypeResolver.resolveReturnType(Sub.class, m(Sub.class, "getPayload")),
        "T is bound to Payload by 'Sub extends Base<Payload>'");
  }

  @Test
  void elementType_substitutesATypeVariableInsideACollection() throws Exception {
    assertEquals(
        Payload.class,
        GenericTypeResolver.resolveElementType(Sub.class, m(Sub.class, "getMany")),
        "List<T> where T is bound to Payload");
  }

  @Test
  void elementType_ofAMapIsTheValueType() throws Exception {
    assertEquals(
        Payload.class,
        GenericTypeResolver.resolveElementType(Holder.class, m(Holder.class, "getIndex")));
  }

  @Test
  void returnType_ofAnOrdinaryGetterIsUnchanged() throws Exception {
    assertEquals(
        int.class,
        GenericTypeResolver.resolveReturnType(Payload.class, m(Payload.class, "getSize")));
  }

  @Test
  void elementType_ofANonCollectionIsNull() throws Exception {
    assertNull(
        GenericTypeResolver.resolveElementType(Payload.class, m(Payload.class, "getSize")));
  }
}
```

- [ ] **Step 2: Run them to verify they fail**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=GenericTypeResolverTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: FAIL — the two-argument methods do not exist (compile error).

- [ ] **Step 3: Implement bindings and substitution**

Add to `GenericTypeResolver`:

```java
  public static Class<?> resolveReturnType(Class<?> receiver, Method getter) {
    Class<?> resolved =
        substitute(getter.getGenericReturnType(), bindings(receiver, getter.getDeclaringClass()));
    return resolved != null ? resolved : getter.getReturnType();
  }

  public static Class<?> resolveElementType(Class<?> receiver, Method getter) {
    Map<TypeVariable<?>, Type> env = bindings(receiver, getter.getDeclaringClass());
    Type returnType = getter.getGenericReturnType();

    if (returnType instanceof ParameterizedType pt && pt.getRawType() instanceof Class<?> raw) {
      Type[] args = pt.getActualTypeArguments();
      if (Map.class.isAssignableFrom(raw) && args.length >= 2) return substitute(args[1], env);
      if ((List.class.isAssignableFrom(raw)
              || Set.class.isAssignableFrom(raw)
              || Iterable.class.isAssignableFrom(raw))
          && args.length >= 1) {
        return substitute(args[0], env);
      }
    }
    Class<?> erased = resolveReturnType(receiver, getter);
    return erased.isArray() ? erased.getComponentType() : null;
  }

  /**
   * Type-variable bindings visible at {@code receiver} for variables declared by {@code target}.
   * Walks the generic superclass and interface chain, binding each parameterised ancestor's type
   * parameters to its actual arguments and substituting bindings already collected on the way down.
   */
  private static Map<TypeVariable<?>, Type> bindings(Class<?> receiver, Class<?> target) {
    Map<TypeVariable<?>, Type> env = new HashMap<>();
    Deque<Class<?>> queue = new ArrayDeque<>(List.of(receiver));
    Set<Class<?>> seen = new HashSet<>();
    while (!queue.isEmpty()) {
      Class<?> current = queue.poll();
      if (current == null || !seen.add(current)) continue;
      Stream.concat(
              Stream.ofNullable(current.getGenericSuperclass()),
              Arrays.stream(current.getGenericInterfaces()))
          .forEach(
              ancestor -> {
                if (ancestor instanceof ParameterizedType pt
                    && pt.getRawType() instanceof Class<?> raw) {
                  TypeVariable<?>[] params = raw.getTypeParameters();
                  Type[] args = pt.getActualTypeArguments();
                  for (int i = 0; i < Math.min(params.length, args.length); i++) {
                    Type bound = args[i];
                    env.put(
                        params[i],
                        bound instanceof TypeVariable<?> tv ? env.getOrDefault(tv, bound) : bound);
                  }
                  queue.add(raw);
                } else if (ancestor instanceof Class<?> raw) {
                  queue.add(raw);
                }
              });
    }
    return env;
  }

  private static Class<?> substitute(Type type, Map<TypeVariable<?>, Type> env) {
    if (type instanceof Class<?> c) return c == Object.class ? null : c;
    if (type instanceof TypeVariable<?> tv) {
      Type bound = env.get(tv);
      if (bound == null || bound == tv) return null;
      return substitute(bound, env);
    }
    if (type instanceof ParameterizedType pt) return substitute(pt.getRawType(), env);
    if (type instanceof GenericArrayType gat) {
      Class<?> component = substitute(gat.getGenericComponentType(), env);
      return component == null ? null : component.arrayType();
    }
    if (type instanceof WildcardType wt) {
      Type[] upper = wt.getUpperBounds();
      return upper.length == 0 ? null : substitute(upper[0], env);
    }
    return null;
  }
```

Add the imports: `java.lang.reflect.GenericArrayType`, `TypeVariable`, `WildcardType`, `java.util.ArrayDeque`, `Arrays`, `Deque`, `HashMap`, `HashSet`, `java.util.stream.Stream`.

- [ ] **Step 4: Run them to verify they pass**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=GenericTypeResolverTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: PASS, 5 tests.

- [ ] **Step 5: Thread the receiver through `ELMethodResolver`**

Replace `resolveElementTypeName(Method)` with a receiver-aware version and update its callers:

```java
  private String resolveElementTypeName(Class<?> receiver, Method m) {
    Class<?> el = GenericTypeResolver.resolveElementType(receiver, m);
    return el != null ? el.getName() : null;
  }
```

In `resolveChain` and `walkValue`, where `readMethod`/`m` is resolved against `currentType`, pass `currentType` as the receiver — for the property step's `elementType`, for the bracket step's `GenericTypeResolver.resolveElementType(...)`, and use `GenericTypeResolver.resolveReturnType(currentType, readMethod)` in place of `readMethod.getReturnType()` when computing both the emitted `returnType` and the `currentType` the walk continues with. Keep `void` detection on `readMethod.getReturnType() == void.class`, which erasure cannot affect.

- [ ] **Step 6: Add the Review Focus #4 test (Map literal subscript)**

Add to `ELMethodResolverChainTest`:

```java
  public static class MapBean {
    public java.util.Map<String, OrderItem> getIndex() {
      return java.util.Map.of();
    }
  }

  @Test
  void bracket_withALiteralKey_resolvesTheMapValueType() {
    ElResolution r =
        new ELMethodResolver(Map.of("mapBean", MapBean.class))
            .resolveChain("#{mapBean.index['k'].description}");
    assertEquals(ElKind.VALUE, r.kind());
    assertEquals(3, r.chain().size());
    var idx = assertInstanceOf(IndexStep.class, r.chain().get(1));
    assertEquals(OrderItem.class.getName(), idx.resolvedType());
  }
```

- [ ] **Step 7: Run the whole module and the full suite**

Run: `cd java && mvn -q -pl bytecode-el -am test` then `bash run-all-tests.sh`
Expected: PASS both.

- [ ] **Step 8: Commit**

```bash
git add java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/GenericTypeResolver.java \
        java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ELMethodResolver.java \
        java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/GenericTypeResolverTest.java \
        java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ELMethodResolverChainTest.java
git commit -m "feat(bytecode-el): resolve type variables against the receiver

resolveElementType took only a Method, so it had no bindings for a type
variable and fell through to null. A property declared T on a generic base
therefore reported java.lang.Object and any chain through it died, and
List<T> could not be indexed -- one missing mechanism, two symptoms."
```

---

### Task 4: The terminal comes from the chain

Fixes defect 2 — the bracket-terminal NPE that fails the whole run. Introduces the unified walker.

**Files:**
- Create: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/Terminal.java`
- Create: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ChainWalk.java`
- Modify: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ElResolution.java`
- Modify: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ELMethodResolver.java`
- Modify: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ElPrecompute.java:118-127`
- Test: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ELMethodResolverChainTest.java`

**Interfaces:**
- Consumes: `GenericTypeResolver.resolveReturnType/resolveElementType` from Task 3.
- Produces:
  - `record Terminal(String declaringClass, String methodName)`
  - `record ChainWalk(List<ChainStep> steps, UnresolvedReason reason, String detail)` — `reason` is `NONE` on success. `UnresolvedReason` is created in Task 7; until then `ChainWalk` carries `String reason` and `ChainWalk.OK` is `new ChainWalk(steps, "", "")`.
  - `ElResolution(ElKind kind, List<ChainStep> chain, Terminal terminal, String reason)` — `terminal` is `null` only for `CONDITIONAL` and `UNRESOLVED`.

- [ ] **Step 1: Write the failing test**

Add to `ELMethodResolverChainTest`:

```java
  @Test
  void bracketTerminal_resolvesToTheCollectionGetter() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.items[0]}");
    assertEquals(ElKind.VALUE, r.kind());
    assertEquals(2, r.chain().size());
    assertEquals(
        OrderBean.class.getName(),
        r.terminal().declaringClass(),
        "a chain ending in [i] terminates on the collection getter, not on null");
    assertEquals("getItems", r.terminal().methodName());
  }
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=ELMethodResolverChainTest#bracketTerminal_resolvesToTheCollectionGetter -Dsurefire.failIfNoSpecifiedTests=false`
Expected: FAIL — compile error on `declaringClass()`; after introducing `Terminal`, FAIL with `NullPointerException` from the null declaring class.

- [ ] **Step 3: Create the records**

`Terminal.java`:

```java
package org.mojo.tools.bytecode.el;

/** The Java method an EL expression ultimately binds to, by name. */
public record Terminal(String declaringClass, String methodName) {}
```

`ChainWalk.java`:

```java
package org.mojo.tools.bytecode.el;

import java.util.List;

/** The result of walking one AstValue chain: the steps, and why the walk stopped short. */
public record ChainWalk(List<ChainStep> steps, String reason, String detail) {
  public static ChainWalk ok(List<ChainStep> steps) {
    return new ChainWalk(steps, "", "");
  }

  public static ChainWalk failed(String reason, String detail) {
    return new ChainWalk(List.of(), reason, detail);
  }

  public boolean succeeded() {
    return reason.isEmpty();
  }
}
```

Change `ElResolution` to use `Terminal`:

```java
public record ElResolution(
    ElKind kind, List<ChainStep> chain, Terminal terminal, String reason) {
  public static ElResolution unresolved(String reason) {
    return new ElResolution(ElKind.UNRESOLVED, List.of(), null, reason);
  }
}
```

- [ ] **Step 4: Extract `walkChain` and derive the terminal from it**

In `ELMethodResolver`, replace the bodies of `resolveChain`'s loop and `walkValue` with one method, and derive the terminal from the last `PropertyStep`:

```java
  private ChainWalk walkChain(Node valueNode) {
    int childCount = valueNode.jjtGetNumChildren();
    if (childCount < 1) return ChainWalk.failed("empty expression", "");

    Node first = valueNode.jjtGetChild(0);
    if (!(first instanceof AstIdentifier)) {
      return ChainWalk.failed("does not start with identifier", "");
    }

    String beanName = first.getImage();
    Class<?> currentType = beanRegistry.get(beanName);
    if (currentType == null) return ChainWalk.failed("unknown bean", beanName);

    List<ChainStep> steps = new ArrayList<>();
    String lastPropertyName = null;
    Class<?> lastPropertyOwner = null;

    for (int i = 1; i < childCount; i++) {
      Node suffix = valueNode.jjtGetChild(i);
      if (suffix instanceof AstDotSuffix) {
        String prop = suffix.getImage();
        Method readMethod = findMethod(currentType, prop);
        if (readMethod == null) {
          return ChainWalk.failed("no such member", prop + " on " + currentType.getName());
        }
        Class<?> returnType = GenericTypeResolver.resolveReturnType(currentType, readMethod);
        steps.add(
            new PropertyStep(
                prop,
                currentType.getName(),
                readMethod.getName(),
                readMethod.getReturnType() == void.class ? "void" : returnType.getName(),
                resolveElementTypeName(currentType, readMethod)));
        lastPropertyName = prop;
        lastPropertyOwner = currentType;
        currentType = returnType;
      } else if (suffix instanceof AstBracketSuffix) {
        Class<?> elementClass =
            lastPropertyName == null
                ? null
                : GenericTypeResolver.resolveElementType(
                    lastPropertyOwner, findMethod(lastPropertyOwner, lastPropertyName));
        if (elementClass == null) {
          return ChainWalk.failed("unresolvable index", currentType.getName());
        }
        steps.add(new IndexStep(elementClass.getName()));
        currentType = elementClass;
        lastPropertyName = null;
        lastPropertyOwner = null;
      }
    }
    return steps.isEmpty() ? ChainWalk.failed("no member referenced", beanName) : ChainWalk.ok(steps);
  }

  private static PropertyStep lastPropertyStep(List<ChainStep> steps) {
    return steps.stream()
        .filter(PropertyStep.class::isInstance)
        .map(PropertyStep.class::cast)
        .reduce((first, second) -> second)
        .orElseThrow(
            () -> new IllegalStateException("a non-empty chain always has a property step"));
  }
```

`resolveChain` keeps its `AstChoice` early return, then:

```java
    Node valueNode = extractAstValue(ast);
    if (valueNode == null) return ElResolution.unresolved("not a value expression");

    ChainWalk walk = walkChain(valueNode);
    if (!walk.succeeded()) {
      return ElResolution.unresolved(walk.reason() + ": " + walk.detail());
    }
    PropertyStep last = lastPropertyStep(walk.steps());
    Terminal terminal = new Terminal(last.declaringClass(), last.getter());
    return new ElResolution(kindOf(last), walk.steps(), terminal, "");
```

`resolveBranch` becomes `walkChain(value).steps()`. `kindOf` keeps the **current** rule for now (bracket clause included) — Task 6 changes it. Because `walkChain` no longer tracks `hasBracket`, compute it in `resolveChain` as `walk.steps().stream().anyMatch(IndexStep.class::isInstance)` until Task 6 deletes that line.

- [ ] **Step 5: Update `ElPrecompute` for the record accessors**

```java
        if (r.terminal() != null) {
          entry.put(
              "terminal",
              Map.of(
                  "declaring_class", r.terminal().declaringClass(),
                  "method_name", r.terminal().methodName()));
        } else {
          entry.put("terminal", null);
        }
        if (!r.reason().isEmpty()) entry.put("reason", r.reason());
```

- [ ] **Step 6: Run the module tests**

Run: `cd java && mvn -q -pl bytecode-el -am test`
Expected: PASS. `ElResolutionTest` needs its `new ElResolution(...)` calls updated to the four-argument form with `""` for reason.

- [ ] **Step 7: Prove the whole-run crash is gone**

Run:
```bash
cd /tmp && mkdir -p brackets/jsps && cd brackets \
  && printf '{"beans":{"orderBean":{"fqcn":"com.example.app.CallSiteFixture"}}}' > beans.json \
  && printf '<p>#{orderBean.names[0]}</p>' > jsps/x.jsp \
  && JBT_HOME=<repo> bash <repo>/scripts/bytecode.sh <repo>/test-fixtures/classes \
       el-precompute --bean-registry beans.json --jsps jsps \
       --app-classpath <repo>/test-fixtures/classes --output out/el.json; echo "exit=$?"
```
Expected: `exit=0` (before: `exit=1` with a `NullPointerException` trace).

- [ ] **Step 8: Run the full suite and commit**

Run: `bash run-all-tests.sh`

```bash
git add java/bytecode-el/src/
git commit -m "fix(bytecode-el): derive the chain terminal from the chain

The terminal was rebuilt from lastPropertyOwner, a loop variable the bracket
branch sets to null, so #{bean.list[0]} produced a terminal with a null
declaring class and ElPrecompute NPE'd and exited 1 -- failing the entire run
over one expression. The last PropertyStep already carries both fields, which
makes the null unrepresentable. walkValue and resolveChain's loop become one
walkChain, so the next correction cannot land in only one of them."
```

---

### Task 5: Declarer identity

Fixes defect 3 — inherited members never match a Soot signature.

**Files:**
- Modify: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ELMethodResolver.java` (`walkChain`, `findMethod`)
- Test: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ELMethodResolverChainTest.java`

**Interfaces:**
- Consumes: `walkChain` from Task 4.
- Produces: `PropertyStep.declaringClass` now holds the declarer. `Terminal.declaringClass` follows from it.

- [ ] **Step 1: Write the failing tests**

Add to `ELMethodResolverChainTest`:

```java
  public static class BaseBean {
    public String getInherited() {
      return "";
    }

    public void inheritedAction() {}

    public Object getCovariant() {
      return null;
    }
  }

  public static class SubBean extends BaseBean {
    @Override
    public void inheritedAction() {}

    @Override
    public String getCovariant() {
      return "";
    }
  }

  private Map<String, Class<?>> subReg() {
    return Map.of("sub", SubBean.class);
  }

  @Test
  void inheritedGetter_reportsTheDeclaringClass() {
    ElResolution r = resolver(subReg()).resolveChain("#{sub.inherited}");
    assertEquals(BaseBean.class.getName(), r.terminal().declaringClass());
    assertEquals("getInherited", r.terminal().methodName());
  }

  @Test
  void overriddenAction_reportsTheSubclass() {
    ElResolution r = resolver(subReg()).resolveChain("#{sub.inheritedAction}");
    assertEquals(SubBean.class.getName(), r.terminal().declaringClass());
  }

  @Test
  void covariantOverride_doesNotReportItsBridgeMethod() {
    ElResolution r = resolver(subReg()).resolveChain("#{sub.covariant}");
    var step = assertInstanceOf(PropertyStep.class, r.chain().get(0));
    assertEquals(SubBean.class.getName(), step.declaringClass());
    assertEquals(
        "java.lang.String", step.returnType(), "the bridge method would report Object here");
  }

  @Test
  void implicitClassProperty_isNotABinding() {
    ElResolution r = resolver(subReg()).resolveChain("#{sub.class}");
    assertEquals(ElKind.UNRESOLVED, r.kind());
  }
```

- [ ] **Step 2: Run them to verify they fail**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=ELMethodResolverChainTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: FAIL — `inheritedGetter` reports `SubBean`, and `implicitClassProperty` resolves to `java.lang.Object.getClass`.

- [ ] **Step 3: Use the declarer, skip bridges, exclude `class`**

In `walkChain`, change the `PropertyStep` construction's second argument from `currentType.getName()` to `readMethod.getDeclaringClass().getName()`. Keep `currentType` as the *receiver* for `GenericTypeResolver` calls — the bindings come from the receiver, the identity from the declarer.

In `findMethod`:

```java
  private static final String IMPLICIT_CLASS_PROPERTY = "class";

  private Method findMethod(Class<?> clazz, String name) {
    if (IMPLICIT_CLASS_PROPERTY.equals(name)) return null;
    try {
      for (PropertyDescriptor pd : Introspector.getBeanInfo(clazz).getPropertyDescriptors()) {
        if (pd.getName().equals(name) && pd.getReadMethod() != null) {
          return pd.getReadMethod();
        }
      }
    } catch (IntrospectionException ignored) {
    }
    return Arrays.stream(clazz.getMethods())
        .filter(m -> m.getName().equals(name))
        .filter(m -> m.getParameterCount() == 0)
        .filter(m -> !m.isBridge() && !m.isSynthetic())
        .findFirst()
        .orElse(null);
  }
```

- [ ] **Step 4: Run them to verify they pass**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=ELMethodResolverChainTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: PASS.

- [ ] **Step 5: Run the full suite and commit**

Run: `bash run-all-tests.sh`

```bash
git add java/bytecode-el/src/
git commit -m "fix(bytecode-el): declaring_class is the declarer, not the receiver

The field held the type the walk was standing on, so an inherited member's
Soot signature was looked up under the subclass and never matched -- an
inherited action lost its entire forward traversal. Reflection already
returns the declarer, including the most-derived one for an override.

Two consequences handled here: findMethod's fallback could pick a covariant
bridge, which reports both the wrong declarer and Object as the return type;
and EL's implicit 'class' property resolves to java.lang.Object.getClass,
which is never an application method."
```

---

### Task 6: Kind is a property of the terminal

Fixes defect 6 — a bracket anywhere discarded a void terminal's traversal.

**Files:**
- Modify: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ELMethodResolver.java` (`kindOf`, `resolveChain`)
- Test: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ELMethodResolverChainTest.java`

**Interfaces:**
- Consumes: `walkChain`, `lastPropertyStep` from Task 4.
- Produces: `static ElKind classify(PropertyStep terminal)` — the single classification rule, reused per conditional branch in Task 8.

- [ ] **Step 1: Write the failing tests**

Add to `ELMethodResolverChainTest` (`OrderItem` gains a void method):

```java
  // Add to OrderItem:
  //   public void delete() {}

  @Test
  void voidTerminalBehindAnIndex_isAnAction() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.items[0].delete}");
    assertEquals(
        ElKind.ACTION,
        r.kind(),
        "a void method cannot be a value, however the chain reached it");
    assertEquals("delete", r.terminal().methodName());
  }

  @Test
  void nonGetterBehindAnIndex_isAmbiguous() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.items[0].status}");
    assertEquals(ElKind.AMBIGUOUS, r.kind());
  }

  @Test
  void getterBehindAnIndex_isStillAValue() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.items[0].description}");
    assertEquals(ElKind.VALUE, r.kind());
  }
```

Delete the `value_bracket_chain` assertion `assertEquals(ElKind.VALUE, r.kind())` — it encodes the defect. Keep the rest of that test, which pins the chain shape.

- [ ] **Step 2: Run them to verify they fail**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=ELMethodResolverChainTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: FAIL — both new kinds come back `VALUE`.

- [ ] **Step 3: Replace the rule**

```java
  private static final String VOID_RETURN = "void";

  static ElKind classify(PropertyStep terminal) {
    if (VOID_RETURN.equals(terminal.returnType())) return ElKind.ACTION;
    if (isGetterName(terminal.getter())) return ElKind.VALUE;
    return ElKind.AMBIGUOUS;
  }

  private static boolean isGetterName(String name) {
    return name.startsWith("get") || name.startsWith("is");
  }
```

In `resolveChain`, delete the `hasBracket` computation and call `classify(last)`.

- [ ] **Step 4: Run them to verify they pass**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=ELMethodResolverChainTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: PASS.

- [ ] **Step 5: Run the full suite and commit**

Run: `bash run-all-tests.sh`

```bash
git add java/bytecode-el/src/
git commit -m "fix(bytecode-el): classify on the terminal, not on how it was reached

The kind table tested hasBracket before the return type, so a terminal
returning void -- which cannot be a value -- came back 'value' whenever the
chain contained an index, and jspmap emitted a leaf edge instead of walking
the call graph. The clause is dropped rather than reordered: how a method was
navigated to says nothing about whether it is an action. A non-getter,
non-void terminal behind an index is now ambiguous, which jspmap already
attempts both ways."
```

---

### Task 7: Reason codes

Enables defect 1's fix. Additive to the JSON — `jspmap` is untouched and keeps working.

**Files:**
- Create: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/UnresolvedReason.java`
- Modify: `ChainWalk.java`, `ElResolution.java`, `ELMethodResolver.java`, `ElPrecompute.java`
- Test: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ELMethodResolverChainTest.java`, `ElPrecomputeTest.java`

**Interfaces:**
- Consumes: `ChainWalk` from Task 4.
- Produces:
  - `enum UnresolvedReason { NONE, UNKNOWN_BEAN, NO_SUCH_MEMBER, PARSE_ERROR, NOT_A_VALUE_EXPRESSION, UNRESOLVABLE_INDEX, NO_MEMBER_REFERENCED }` with `String json()` returning snake_case lowercase.
  - `ElResolution(ElKind, List<ChainStep>, Terminal, UnresolvedReason, String detail)`.
  - JSON: `unresolved_reason` on every resolution; `metadata.unresolved_by_reason` as a per-code count map.

- [ ] **Step 1: Write the failing tests**

```java
  @Test
  void unresolvedReasons_areReportedAsCodes() {
    var r = resolver(reg());
    assertEquals(UnresolvedReason.UNKNOWN_BEAN, r.resolveChain("#{nope.x}").reason());
    assertEquals(
        UnresolvedReason.NO_SUCH_MEMBER, r.resolveChain("#{orderBean.nosuch}").reason());
    assertEquals(UnresolvedReason.PARSE_ERROR, r.resolveChain("#{").reason());
    assertEquals(
        UnresolvedReason.NOT_A_VALUE_EXPRESSION,
        r.resolveChain("#{orderBean.name and orderBean.name}").reason());
    assertEquals(
        UnresolvedReason.NO_MEMBER_REFERENCED, r.resolveChain("#{orderBean}").reason());
    assertEquals(UnresolvedReason.NONE, r.resolveChain("#{orderBean.name}").reason());
  }

  @Test
  void rawCollectionIndex_isUnresolvableIndex() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.name[0]}");
    assertEquals(UnresolvedReason.UNRESOLVABLE_INDEX, r.reason());
  }
```

And in `ElPrecomputeTest`, extend `run_emitsFullSchema`:

```java
    assertEquals(
        "unknown_bean", res.get("#{unknownBean.action}").get("unresolved_reason").asText());
    assertEquals("none", res.get("#{orderBean.name}").get("unresolved_reason").asText());
    assertEquals(
        1, root.get("metadata").get("unresolved_by_reason").get("unknown_bean").asInt());
```

- [ ] **Step 2: Run them to verify they fail**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest='ELMethodResolverChainTest,ElPrecomputeTest' -Dsurefire.failIfNoSpecifiedTests=false`
Expected: FAIL — compile error; `reason()` returns `String`.

- [ ] **Step 3: Create the enum**

```java
package org.mojo.tools.bytecode.el;

/** Why an EL expression could not be resolved. NONE is the null object: the walk completed. */
public enum UnresolvedReason {
  NONE,
  UNKNOWN_BEAN,
  NO_SUCH_MEMBER,
  PARSE_ERROR,
  NOT_A_VALUE_EXPRESSION,
  UNRESOLVABLE_INDEX,
  NO_MEMBER_REFERENCED;

  public String json() {
    return name().toLowerCase();
  }
}
```

- [ ] **Step 4: Thread it through**

`ChainWalk` carries `UnresolvedReason reason` with `succeeded()` as `reason == UnresolvedReason.NONE`; `ChainWalk.failed(...)` takes the enum. `walkChain`'s string literals become the enum constants. `ElResolution` gains the enum and keeps `String detail` for the human-readable text; `unresolved(...)` becomes `unresolved(UnresolvedReason reason, String detail)`. `resolveChain`'s parse-error path returns `PARSE_ERROR`, and `extractAstValue == null` returns `NOT_A_VALUE_EXPRESSION`.

In `ElPrecompute`, always emit the code and count it:

```java
        entry.put("unresolved_reason", r.reason().json());
        if (!r.detail().isEmpty()) entry.put("reason", r.detail());
        byReason.merge(r.reason().json(), 1, Integer::sum);
```

Build `metadata` with a `LinkedHashMap` rather than `Map.of` — it is already at that factory's ten-pair ceiling, and the map also makes the key order deterministic:

```java
      Map<String, Object> metadata = new LinkedHashMap<>();
      metadata.put("tool", "el-precompute");
      metadata.put("jsps_root", jspsRoot.toString());
      metadata.put("bean_registry", beanRegistry);
      metadata.put("total_occurrences", occurrenceList.size());
      metadata.put("unique_expressions", uniqueExprs.size());
      metadata.put("resolved", resolvedCount);
      metadata.put("conditional", conditionalCount);
      metadata.put("unresolved", uniqueExprs.size() - resolvedCount - conditionalCount);
      metadata.put("unresolved_by_reason", byReason);
      metadata.put("bean_count", beanFqcns.size());
      metadata.put("bean_load_failures", loadFailures);
      out.put("metadata", metadata);
```

- [ ] **Step 5: Run them to verify they pass**

Run: `cd java && mvn -q -pl bytecode-el -am test`
Expected: PASS.

- [ ] **Step 6: Run the full suite and commit**

Run: `bash run-all-tests.sh`

```bash
git add java/bytecode-el/src/
git commit -m "feat(bytecode-el): emit a machine-readable unresolved_reason

Six causes were collapsed into one kind with a free-text reason, so the only
way to tell a dataTable var alias from a stale registry was to parse an
English sentence. Additive: the free-text reason stays, and jspmap is
unchanged until it buckets on the code."
```

---

### Task 8: Per-branch kind and terminal for conditionals

Fixes defect 7. **The one cross-language commit**: `true_branch`/`false_branch` change from array to object, which `jspmap` iterates today, so Java and Python must land together.

**Files:**
- Create: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/Branch.java`
- Modify: `ConditionalStep.java`, `ELMethodResolver.java`, `ElPrecompute.java:180-186`
- Modify: `python/org/mojo/tools/j2ee/jspmap/jspmap.py:221-275`
- Test: `ELMethodResolverChainTest.java`, `test_jspmap_el_engine.py`

**Interfaces:**
- Consumes: `classify` (Task 6), `UnresolvedReason` (Task 7), `Terminal` (Task 4).
- Produces:
  - `record Branch(ElKind kind, List<ChainStep> chain, Terminal terminal, UnresolvedReason reason, String detail)`
  - `record ConditionalStep(Branch trueBranch, Branch falseBranch) implements ChainStep`
  - JSON: `{"step":"conditional","true_branch":{"kind":…,"terminal":…,"chain":[…],"unresolved_reason":…},"false_branch":{…}}`
  - Python: `_terminals(resolution: dict) -> tuple[tuple[str, str, str], ...]` replaces `_collect_terminals`; `_infer_kind_from_step` and `_last_property_step` are deleted.

- [ ] **Step 1: Write the failing Java tests**

```java
  @Test
  void conditionalBranches_carryTheirOwnKindAndTerminal() {
    ElResolution r =
        resolver(reg()).resolveChain("#{true ? orderBean.submit : orderBean.name}");
    assertEquals(ElKind.CONDITIONAL, r.kind());
    var cond = assertInstanceOf(ConditionalStep.class, r.chain().get(0));
    assertEquals(ElKind.ACTION, cond.trueBranch().kind());
    assertEquals("submit", cond.trueBranch().terminal().methodName());
    assertEquals(ElKind.VALUE, cond.falseBranch().kind());
    assertEquals("getName", cond.falseBranch().terminal().methodName());
  }

  @Test
  void aBranchClassifiesIdenticallyToTheSameChainStandalone() {
    var r = resolver(reg());
    ElKind standalone = r.resolveChain("#{orderBean.items[0].delete}").kind();
    var cond =
        (ConditionalStep)
            r.resolveChain("#{true ? orderBean.items[0].delete : orderBean.name}")
                .chain()
                .get(0);
    assertEquals(standalone, cond.trueBranch().kind(), "one chain, one classification");
    assertEquals(ElKind.ACTION, standalone);
  }

  @Test
  void anUnresolvableBranch_reportsAReasonInsteadOfTruncating() {
    var cond =
        (ConditionalStep)
            resolver(reg())
                .resolveChain("#{true ? orderBean.nosuch : orderBean.name}")
                .chain()
                .get(0);
    assertEquals(ElKind.UNRESOLVED, cond.trueBranch().kind());
    assertEquals(UnresolvedReason.NO_SUCH_MEMBER, cond.trueBranch().reason());
    assertNull(cond.trueBranch().terminal());
  }

  // Review Focus #5
  @Test
  void aBranchThatIsNotAPlainChain_reportsNotAValueExpression() {
    var cond =
        (ConditionalStep)
            resolver(reg())
                .resolveChain("#{true ? orderBean.name == orderBean.name : orderBean.name}")
                .chain()
                .get(0);
    assertEquals(ElKind.UNRESOLVED, cond.trueBranch().kind());
    assertEquals(UnresolvedReason.NOT_A_VALUE_EXPRESSION, cond.trueBranch().reason());
  }
```

- [ ] **Step 2: Run them to verify they fail**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=ELMethodResolverChainTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: FAIL — `trueBranch()` returns `List<ChainStep>`.

- [ ] **Step 3: Create `Branch` and rebuild `resolveBranch`**

`Branch.java`:

```java
package org.mojo.tools.bytecode.el;

import java.util.List;

/** One arm of a ternary, classified in its own right. */
public record Branch(
    ElKind kind,
    List<ChainStep> chain,
    Terminal terminal,
    UnresolvedReason reason,
    String detail) {}
```

`ConditionalStep.java`:

```java
package org.mojo.tools.bytecode.el;

public record ConditionalStep(Branch trueBranch, Branch falseBranch) implements ChainStep {}
```

In `ELMethodResolver`:

```java
  private Branch resolveBranch(Node node) {
    Node value = node instanceof AstValue ? node : extractValueFromNode(node);
    if (value == null) {
      return new Branch(
          ElKind.UNRESOLVED,
          List.of(),
          null,
          UnresolvedReason.NOT_A_VALUE_EXPRESSION,
          "");
    }
    ChainWalk walk = walkChain(value);
    if (!walk.succeeded()) {
      return new Branch(
          ElKind.UNRESOLVED, List.of(), null, walk.reason(), walk.detail());
    }
    PropertyStep last = lastPropertyStep(walk.steps());
    return new Branch(
        classify(last),
        walk.steps(),
        new Terminal(last.declaringClass(), last.getter()),
        UnresolvedReason.NONE,
        "");
  }
```

`extractValueFromNode` must no longer return an `AstValue` from inside a comparison or arithmetic node, or Review Focus #5 silently keeps a partial chain. Restrict it to unwrapping a single-child wrapper:

```java
  private Node extractValueFromNode(Node node) {
    if (node instanceof AstValue) return node;
    return node.jjtGetNumChildren() == 1 ? extractValueFromNode(node.jjtGetChild(0)) : null;
  }
```

- [ ] **Step 4: Emit the new shape**

In `ElPrecompute.stepToMap`:

```java
      case ConditionalStep s ->
          Map.of(
              "step", "conditional",
              "true_branch", branchToMap(s.trueBranch()),
              "false_branch", branchToMap(s.falseBranch()));
```

```java
  private Map<String, Object> branchToMap(Branch b) {
    Map<String, Object> m = new LinkedHashMap<>();
    m.put("kind", b.kind().name().toLowerCase());
    m.put("unresolved_reason", b.reason().json());
    m.put(
        "terminal",
        b.terminal() == null
            ? null
            : Map.of(
                "declaring_class", b.terminal().declaringClass(),
                "method_name", b.terminal().methodName()));
    m.put("chain", b.chain().stream().map(this::stepToMap).toList());
    if (!b.detail().isEmpty()) m.put("reason", b.detail());
    return m;
  }
```

- [ ] **Step 5: Write the failing Python test**

```python
CONDITIONAL_OUTPUT = {
    "resolutions": {
        "#{true ? orderBean.submit : orderBean.name}": {
            "kind": "conditional",
            "terminal": None,
            "chain": [
                {
                    "step": "conditional",
                    "true_branch": {
                        "kind": "action",
                        "unresolved_reason": "none",
                        "terminal": {
                            "declaring_class": "com.example.web.OrderBean",
                            "method_name": "submit",
                        },
                        "chain": [],
                    },
                    "false_branch": {
                        "kind": "value",
                        "unresolved_reason": "none",
                        "terminal": {
                            "declaring_class": "com.example.web.OrderBean",
                            "method_name": "getName",
                        },
                        "chain": [],
                    },
                }
            ],
        }
    },
    "occurrences": [
        {"file": "c.xhtml", "expression": "#{true ? orderBean.submit : orderBean.name}"}
    ],
    "metadata": {},
}


class TestConditionalBranches:
    def test_branch_kind_is_read_from_the_data_not_re_derived(self, tmp_path):
        ws = _make_workspace(tmp_path)
        result = _run_with_mock_elprecompute(ws, CONDITIONAL_OUTPUT)
        sigs = {c["to"] for c in result["calls"]}
        # action branch: traversal runs, so the callee is reached
        assert "<com.example.svc.OrderService: void place()>" in sigs
        # value branch: leaf edge only
        assert "<com.example.web.OrderBean: java.lang.String getName()>" in sigs
```

- [ ] **Step 6: Run it to verify it fails**

Run: `cd python && uv run pytest j2ee/jspmap/tests/test_jspmap_el_engine.py::TestConditionalBranches -v`
Expected: FAIL — `_last_property_step` iterates a dict's keys and raises `AttributeError: 'str' object has no attribute 'get'`.

- [ ] **Step 7: Replace the Python derivation with a projection**

Delete `_infer_kind_from_step`, `_last_property_step` and `_collect_terminals`. Add:

```python
_STEP_CONDITIONAL = "conditional"
_KIND_CONDITIONAL = "conditional"


def _branch_terminals(chain: list[dict]) -> tuple[tuple[str, str, str], ...]:
    return tuple(
        (branch["kind"], branch["terminal"]["declaring_class"], branch["terminal"]["method_name"])
        for step in chain
        if step.get("step", "") == _STEP_CONDITIONAL
        for branch in (step["true_branch"], step["false_branch"])
        if branch.get("terminal", {})
    )


def _terminals(resolution: dict) -> tuple[tuple[str, str, str], ...]:
    """(kind, declaring_class, method_name) per binding, as ElPrecompute classified it."""
    kind = resolution.get("kind", "")
    if kind == _KIND_CONDITIONAL:
        return _branch_terminals(resolution.get("chain", []))
    terminal = resolution.get("terminal", {})
    if not terminal:
        return ()
    return ((kind, terminal["declaring_class"], terminal["method_name"]),)
```

In `_graft_occurrence`, replace `terminals = _collect_terminals(resolution)` with `terminals = _terminals(resolution)`.

- [ ] **Step 8: Run both suites**

Run: `cd python && uv run pytest j2ee/jspmap/tests -q` and `cd java && mvn -q -pl bytecode-el -am test`
Expected: PASS both.

- [ ] **Step 9: Run the full suite and commit**

Run: `bash run-all-tests.sh`

```bash
git add java/bytecode-el/src/ python/org/mojo/tools/j2ee/jspmap/jspmap.py \
        python/j2ee/jspmap/tests/test_jspmap_el_engine.py
git commit -m "fix(bytecode-el,jspmap): classify conditional branches once, upstream

Conditionals emitted terminal:null and no per-branch kind, so jspmap
re-derived it -- a second copy of the rule that omitted the bracket clause.
The copies already disagreed: #{bean.rows[0].delete} was 'value' standalone
and 'action' inside a ternary, and the Python copy was the correct one.

Java now classifies each branch with the same classify() the whole chain
uses, and jspmap reads it. true_branch/false_branch change from array to
object, which jspmap iterates, so this lands as one cross-language commit."
```

---

### Task 9: `jspmap` buckets on the reason code

Fixes defect 1 — the default mode aborting on a `dataTable` `var` alias. Carries Review Focus #1, #2 and #3.

**Files:**
- Modify: `python/org/mojo/tools/j2ee/jspmap/jspmap.py:278-410` (`_graft_terminal`, `_graft_occurrence`), `:484-547` (metadata)
- Test: `python/j2ee/jspmap/tests/test_jspmap_unresolved.py`, `test_jspmap_unresolved_beans.py`, `test_jspmap_el_engine.py`

**Interfaces:**
- Consumes: `unresolved_reason` from Task 7; `_terminals` from Task 8.
- Produces:
  - `class UnresolvedReason(Enum)` in `jspmap.py` with members matching the Java enum plus `NOT_IN_CALL_GRAPH`, and `_FATAL_REASONS: frozenset[UnresolvedReason]` containing only `NO_SUCH_MEMBER`.
  - `metadata["unresolved_expressions"]` entries gain `reason_code`; `metadata["unresolved_counts"]` maps each code to a count plus `checked`.
  - `metadata["bean_count"]`, `metadata["bean_load_failures"]` copied from `ElPrecompute`.

- [ ] **Step 1: Write the failing tests**

```python
_ALIAS = {
    "kind": "unresolved",
    "unresolved_reason": "unknown_bean",
    "reason": "unknown bean: row",
    "chain": [],
    "terminal": None,
}
_TYPO = {
    "kind": "unresolved",
    "unresolved_reason": "no_such_member",
    "reason": "no such member: typo on com.example.web.OrderBean",
    "chain": [],
    "terminal": None,
}


class TestFatality:
    def _output(self, extra_resolutions, extra_occurrences, metadata=None):
        return {
            "resolutions": {**EL_PRECOMPUTE_OUTPUT["resolutions"], **extra_resolutions},
            "occurrences": [*EL_PRECOMPUTE_OUTPUT["occurrences"], *extra_occurrences],
            "metadata": metadata or {},
        }

    def _run(self, ws, el_output, on_unresolved):
        def mock(classpath, jsps_root, beans_path, extensions):
            return el_output

        with patch(
            "org.mojo.tools.j2ee.jspmap.jspmap._run_elprecompute", side_effect=mock
        ):
            return run(
                jsps=ws["jsp_dir"],
                bean_registry=ws["registry"],
                call_graph_path=ws["cg"],
                classpath="app.jar",
                on_unresolved=on_unresolved,
            )

    def test_unknown_bean_does_not_abort_the_default_mode(self, tmp_path):
        ws = _make_workspace(tmp_path)
        el = self._output(
            {"#{row.name}": _ALIAS}, [{"file": "list.jsp", "expression": "#{row.name}"}]
        )
        result = self._run(ws, el, "error")
        codes = {
            u["reason_code"] for u in result["metadata"]["unresolved_expressions"]
        }
        assert codes == {"unknown_bean"}

    def test_no_such_member_still_aborts_the_default_mode(self, tmp_path):
        ws = _make_workspace(tmp_path)
        el = self._output(
            {"#{orderBean.typo}": _TYPO},
            [{"file": "o.jsp", "expression": "#{orderBean.typo}"}],
        )
        with pytest.raises(ValueError, match="no_such_member"):
            self._run(ws, el, "error")

    def test_counts_are_per_occurrence_and_carry_the_population(self, tmp_path):
        ws = _make_workspace(tmp_path)
        el = self._output(
            {"#{row.name}": _ALIAS},
            [
                {"file": "a.jsp", "expression": "#{row.name}"},
                {"file": "b.jsp", "expression": "#{row.name}"},
            ],
        )
        result = self._run(ws, el, "skip")
        counts = result["metadata"]["unresolved_counts"]
        assert counts["unknown_bean"] == 2, "one entry per occurrence, not per expression"
        assert counts["checked"] == 4

    def test_bean_load_failures_are_visible(self, tmp_path):
        ws = _make_workspace(tmp_path)
        el = self._output({}, [], metadata={"bean_count": 40, "bean_load_failures": 40})
        result = self._run(ws, el, "skip")
        assert result["metadata"]["bean_load_failures"] == 40
        assert result["metadata"]["bean_count"] == 40


class TestOverloads:
    def test_only_the_no_arg_signature_is_grafted(self, tmp_path):
        ws = _make_workspace(tmp_path)
        cg = {
            "callees": {
                "<com.example.web.OrderBean: java.lang.String getName()>": [],
                "<com.example.web.OrderBean: java.lang.String getName(int)>": [],
            },
            "callsites": {},
            "methodLines": {},
        }
        ws["cg"].write_text(json.dumps(cg))
        el = {
            "resolutions": {
                "#{orderBean.name}": EL_PRECOMPUTE_OUTPUT["resolutions"][
                    "#{orderBean.name}"
                ]
            },
            "occurrences": [{"file": "d.xhtml", "expression": "#{orderBean.name}"}],
            "metadata": {},
        }

        def mock(classpath, jsps_root, beans_path, extensions):
            return el

        with patch(
            "org.mojo.tools.j2ee.jspmap.jspmap._run_elprecompute", side_effect=mock
        ):
            result = run(
                jsps=ws["jsp_dir"],
                bean_registry=ws["registry"],
                call_graph_path=ws["cg"],
                classpath="app.jar",
                on_unresolved="skip",
            )
        targets = [c["to"] for c in result["calls"] if "getName" in c["to"]]
        assert targets == ["<com.example.web.OrderBean: java.lang.String getName()>"]
```

Note: the `#{orderBean.name}` fixture's `terminal.method_name` must be `getName`, not `name` — Task 5 made the terminal carry the resolved method name. Fix that fixture in `EL_PRECOMPUTE_OUTPUT` as part of this task.

- [ ] **Step 2: Run them to verify they fail**

Run: `cd python && uv run pytest j2ee/jspmap/tests/test_jspmap_el_engine.py -k "Fatality or Overloads" -v`
Expected: FAIL — `test_unknown_bean_does_not_abort` raises `ValueError`; `reason_code` and `unresolved_counts` do not exist; the overload test grafts two edges.

- [ ] **Step 3: Implement the enum and the fatality table**

```python
class UnresolvedReason(Enum):
    UNKNOWN_BEAN = "unknown_bean"
    NO_SUCH_MEMBER = "no_such_member"
    PARSE_ERROR = "parse_error"
    NOT_A_VALUE_EXPRESSION = "not_a_value_expression"
    UNRESOLVABLE_INDEX = "unresolvable_index"
    NO_MEMBER_REFERENCED = "no_member_referenced"
    NOT_IN_CALL_GRAPH = "not_in_call_graph"

    @classmethod
    def of(cls, code: str) -> "UnresolvedReason":
        return _BY_CODE.get(code, cls.NOT_A_VALUE_EXPRESSION)


_BY_CODE = {r.value: r for r in UnresolvedReason}
_FATAL_REASONS = frozenset({UnresolvedReason.NO_SUCH_MEMBER})
```

In `_graft_occurrence`, replace the `kind == "unresolved"` block:

```python
    if kind == _KIND_UNRESOLVED:
        reason = UnresolvedReason.of(resolution.get("unresolved_reason", ""))
        detail = resolution.get("reason", "")
        if on_unresolved == _ON_UNRESOLVED_ERROR and reason in _FATAL_REASONS:
            raise ValueError(
                f"could not resolve '{expr}' in {file_path} [{reason.value}]: {detail}"
            )
        unresolved_exprs.append(
            {
                "file": file_path,
                "expression": expr,
                "reason_code": reason.value,
                "reason": detail,
            }
        )
        return
```

In `_graft_terminal`, tag the call-graph miss and match only the no-arg signature:

```python
    prefix = f"<{declaring_class}:"
    name_pat = f" {method_name}()"
    matching = sorted(
        sig for sig in methods if sig.startswith(prefix) and sig.endswith(name_pat + ">")
    )

    if not matching:
        if on_unresolved == _ON_UNRESOLVED_ERROR:
            _assert_resolvable_on_seeded(
                cg_data, file_path, expr, declaring_class, method_name
            )
        unresolved_exprs.append(
            {
                "file": file_path,
                "expression": expr,
                "reason_code": UnresolvedReason.NOT_IN_CALL_GRAPH.value,
                "reason": f"could not resolve '{declaring_class}.{method_name}' "
                "against this call graph",
            }
        )
        return
```

In `run()`, add the counts and propagate the bean numbers:

```python
    el_metadata = el_data.get("metadata", {})
    metadata["bean_count"] = el_metadata.get("bean_count", 0)
    metadata["bean_load_failures"] = el_metadata.get("bean_load_failures", 0)
```

and after the grafting loop:

```python
    metadata["unresolved_counts"] = {
        **{
            code: sum(1 for u in unresolved_exprs if u["reason_code"] == code)
            for code in sorted({u["reason_code"] for u in unresolved_exprs})
        },
        "checked": len(occurrences),
    }
    if unresolved_exprs:
        metadata["unresolved_expressions"] = unresolved_exprs
```

- [ ] **Step 4: Run them to verify they pass**

Run: `cd python && uv run pytest j2ee/jspmap/tests -q`
Expected: PASS. Existing tests in `test_jspmap_unresolved.py` and `test_jspmap_unresolved_beans.py` that assert an unknown bean aborts must be **inverted** — they encoded defect 1. Read each before changing it and keep the ones asserting `no_such_member` behaviour.

- [ ] **Step 5: Prove the default mode now survives real input**

Run:
```bash
cd python && JBT_HOME=<repo> uv run jspmap --jsp-dir <scratch>/jsp \
  --beans <repo>/test-fixtures/jsp/beans.json --call-graph <cg.json> \
  --classpath <repo>/test-fixtures/classes --output /tmp/alias.json 2>&1 | tail -2
echo "exit=$?"
```
with `<scratch>/jsp` containing a `#{row.name}` alias. Expected: `exit=0` (before: `exit=1`).

- [ ] **Step 6: Run the full suite and commit**

Run: `bash run-all-tests.sh`

```bash
git add python/
git commit -m "fix(jspmap): bucket unresolved EL on the reason code

Every unresolved expression was fatal under the default mode, so one
dataTable var alias -- which can never be a registered bean -- aborted the
whole run. Only no_such_member is fatal now: it is the one cause that means
a stale registry or a typo. Counts arrive with their population, and
bean_load_failures is propagated so a wrong --classpath cannot look like an
application whose EL resolves to nothing.

_graft_terminal now matches the no-arg signature exactly; ' name(' as a
substring also matched every overload."
```

---

### Task 10: Remove the dead code

**Files:**
- Modify: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ELMethodResolver.java`, `GenericTypeResolver.java`, `JspElScanner.java`
- Modify: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ElResolutionTest.java`

**Interfaces:**
- Consumes: everything above.
- Produces: nothing new.

- [ ] **Step 1: Confirm each is unreferenced**

Run:
```bash
cd /home/dev/code/java-bytecode-tools
for s in resolveWithGenerics findProperty resolveStep resolveCollectionElement \
         resolvePropertyThenElement resolveProperty; do
  echo "--- $s: $(grep -rn "$s" --include='*.java' java/ | grep -v '/target/' | wc -l) reference(s)"
done
grep -rn "\.scan(" --include='*.java' java/bytecode-el | grep -v '/target/'
grep -rn "resolveElementType(" --include='*.java' java/ | grep -v '/target/'
```
Expected: each name appears only at its own declaration (and `resolveProperty`/`resolveCollectionElement`/`resolvePropertyThenElement` only from the methods also being deleted). `JspElScanner.scan` has no callers.

- [ ] **Step 2: Delete them**

From `ELMethodResolver`: `resolve`, `resolveWithGenerics`, `findProperty`, `resolveProperty`, `resolveStep`, `resolveCollectionElement`, `resolvePropertyThenElement`, and the now-unused `BeanInfo` import. From `GenericTypeResolver`: the single-argument `resolveElementType(Method)` and `toClass`. From `JspElScanner`: `scan(Path)`.

From `ElResolutionTest`: delete `propertyStep_fields`, `indexStep_fields`, `conditionalStep_fields`, `scannedExpression_fields` — they assert that the compiler generates record accessors — and `elResolution_action_hasTerminal`, which asserts `ACTION` while passing a null terminal, contradicting the type's own invariant. Keep `elResolution_unresolved_hasNullTerminal`, updated to the new constructor.

- [ ] **Step 3: Confirm it still compiles and passes**

Run: `cd java && mvn -q -pl bytecode-el -am test`
Expected: PASS.

- [ ] **Step 4: Run the full suite and commit**

Run: `bash run-all-tests.sh`

```bash
git add java/bytecode-el/src/
git commit -m "refactor(bytecode-el): delete the unreachable resolver paths

resolve and resolveWithGenerics were kept 'for backward compat with callers
outside ElPrecompute'; there were none, and ResolvedMethod's Class<?> field
existed only for them -- which is how a null declaring class reached the
serialiser. Also drops four ElResolutionTest cases that assert the compiler
generates record accessors, and a fifth that asserts ACTION with a null
terminal."
```

---

### Task 11: Style debt and the ambiguity log

**Files:**
- Modify: `python/org/mojo/tools/j2ee/jspmap/jspmap.py`
- Test: `python/j2ee/jspmap/tests/test_jspmap_el_engine.py`

**Interfaces:**
- Consumes: everything above.
- Produces: `@dataclass(frozen=True) class GraftContext` — the read-only grafting context, replacing seven positional parameters on `_graft_occurrence` and `_graft_terminal`.

- [ ] **Step 1: Write the failing test**

```python
class TestAmbiguityIsLogged:
    def test_ambiguous_kind_is_logged(self, tmp_path, caplog):
        ws = _make_workspace(tmp_path)
        el = {
            "resolutions": {
                "#{orderBean.submitNow}": {
                    "kind": "ambiguous",
                    "unresolved_reason": "none",
                    "chain": [],
                    "terminal": {
                        "declaring_class": "com.example.web.OrderBean",
                        "method_name": "submitNow",
                    },
                }
            },
            "occurrences": [{"file": "a.xhtml", "expression": "#{orderBean.submitNow}"}],
            "metadata": {},
        }
        cg = {
            "callees": {"<com.example.web.OrderBean: java.lang.String submitNow()>": []},
            "callsites": {},
            "methodLines": {},
        }
        ws["cg"].write_text(json.dumps(cg))
        with caplog.at_level(logging.WARNING):
            _run_with_mock_elprecompute(ws, el)
        assert any("ambiguous" in r.message.lower() for r in caplog.records)
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd python && uv run pytest j2ee/jspmap/tests/test_jspmap_el_engine.py::TestAmbiguityIsLogged -v`
Expected: FAIL — nothing is logged.

- [ ] **Step 3: Log it, and clean the signatures**

In `_graft_terminal`, before the traversal:

```python
        if kind == _KIND_AMBIGUOUS:
            log.warning(
                "ambiguous EL binding %s in %s: %s.%s is neither void nor a getter; "
                "grafting as both an action and a value",
                expr,
                file_path,
                declaring_class,
                method_name,
            )
```

Add the context type and use it in both functions:

```python
@dataclass(frozen=True)
class GraftContext:
    call_graph: dict
    methods: frozenset
    callsites: CallSites
    method_lines: dict
    cg_data: Mapping
    pattern: re.Pattern
    on_unresolved: str
```

`_graft_occurrence(occ, resolutions, ctx, nodes, calls, visited, unresolved_exprs)` and `_graft_terminal(el_key, kind, declaring_class, method_name, ctx, nodes, calls, visited, unresolved_exprs, file_path, expr)`. The mutable accumulators stay separate parameters — they are the imperative shell.

Change `run()`'s signature so neither required argument is nullable:

```python
def run(
    jsps: Path,
    call_graph_path: Path,
    bean_registry: Path,
    classpath: str,
    pattern: str = ".",
    extensions: list[str] = (),
    ...
```

with `extensions` defaulting to an empty tuple and `run` using `list(extensions) or _DEFAULT_EXTENSIONS`, which removes the shared mutable default. Delete the two `if … is None: raise ValueError` guards — argparse marks both required, and the checks were dead.

- [ ] **Step 4: Run it to verify it passes**

Run: `cd python && uv run pytest j2ee/jspmap/tests -q`
Expected: PASS.

- [ ] **Step 5: Confirm the type checker is happy**

Run: `cd python && uv run --with pyright pyright org/mojo/tools/j2ee/jspmap/jspmap.py`
Expected: `0 errors`.

- [ ] **Step 6: Run the full suite and commit**

Run: `bash run-all-tests.sh`

```bash
git add python/
git commit -m "refactor(jspmap): log the ambiguity; bundle the grafting context

The superseded spec asked for the ambiguity to be logged and it never was.
Also collapses seven repeated positional parameters into a frozen
GraftContext, and drops the '| None' hints and dead None-guards from run()'s
two required arguments."
```

---

### Task 12: E2E coverage against real bytecode

The suite currently exercises one expression on one path, so the present evidence is a fixture agreeing with itself. No E2E test asserts an exact fixture class count — verified with `grep -rn "classes" test-fixtures/tests/` — so new fixture classes are safe to add.

**Files:**
- Create: `test-fixtures/src/com/example/app/ElFixtureBase.java`
- Create: `test-fixtures/src/com/example/app/ElFixture.java`
- Modify: `test-fixtures/jsp/beans.json`
- Create: `test-fixtures/jsp/elkinds.jsp`
- Modify: `test-fixtures/tests/test_jspmap_e2e.sh`

**Interfaces:**
- Consumes: the whole pipeline.
- Produces: nothing consumed by other tasks.

- [ ] **Step 1: Add the fixture beans**

`ElFixtureBase.java`:

```java
package com.example.app;

import java.util.List;

/** Base class: the inherited-action case that declarer identity has to reach. */
public class ElFixtureBase<T> {

  private final List<T> rows = new java.util.ArrayList<>();

  /** Declared HERE, not on the subclass — the Soot signature is ElFixtureBase's. */
  public void inheritedAction() {
    new OrderService().placeOrder("inherited");
  }

  public List<T> getRows() {
    return rows;
  }
}
```

`ElFixture.java`:

```java
package com.example.app;

/** EL kind fixture: one bean covering value, action, bracket and generic-base cases. */
public class ElFixture extends ElFixtureBase<ElRow> {

  public String getTitle() {
    return "title";
  }
}
```

Add `ElRow.java`:

```java
package com.example.app;

/** Row type reached only through ElFixtureBase's type variable. */
public class ElRow {

  public String getLabel() {
    return "label";
  }

  /** void, behind an index — the defect-6 case. */
  public void delete() {
    new OrderService().placeOrder("deleted");
  }
}
```

- [ ] **Step 2: Register the bean and write the JSP**

Add to `test-fixtures/jsp/beans.json`'s `beans` object:

```json
    "elFixture": {
      "fqcn": "com.example.app.ElFixture",
      "scope": "request",
      "framework": "jsf",
      "wiring": {},
      "metadata": {"entry_points": []}
    }
```

`test-fixtures/jsp/elkinds.jsp`:

```jsp
<%@ taglib uri="http://java.sun.com/jsf/html" prefix="h" %>
<html>
<body>
  <h:outputText value="#{elFixture.title}" />
  <h:commandButton action="#{elFixture.inheritedAction}" value="Inherited" />
  <h:dataTable value="#{elFixture.rows}" var="row">
    <h:column><h:outputText value="#{row.label}" /></h:column>
  </h:dataTable>
  <h:outputText value="#{elFixture.rows[0].label}" />
  <h:commandButton action="#{elFixture.rows[0].delete}" value="Delete" />
</body>
</html>
```

- [ ] **Step 3: Add the assertions**

Append to `test-fixtures/tests/test_jspmap_e2e.sh`, before `report`:

```bash
# The default mode must survive a dataTable var alias (#{row.label}): the bean 'row' is not
# registered and never can be. Before the reason-code split this exited 1.
JBT_HOME="$REPO_ROOT" uv run jspmap \
    --jsp-dir "$JSP_DIR" \
    --beans "$JSP_DIR/beans.json" \
    --call-graph "$OUT/callgraph.json" \
    --classpath "$CP" \
    --output "$OUT/jspmap-default.json" 2>/dev/null
if [ -s "$OUT/jspmap-default.json" ]; then
    pass "the DEFAULT --on-unresolved mode survives a dataTable var alias"
else
    fail "default mode aborted on an unregisterable var alias" "no output produced"
fi

assert_json_contains "$OUT/jspmap-default.json" \
    '[.metadata.unresolved_expressions[] | select(.reason_code == "unknown_bean")] | length > 0' \
    "the var alias is recorded as unknown_bean, not fatal"

assert_json_contains "$OUT/jspmap-default.json" \
    '.metadata.unresolved_counts.checked > 0' \
    "unresolved counts carry the population that was checked"

# Declarer identity: inheritedAction is declared on ElFixtureBase, so the Soot signature is
# ElFixtureBase's. Looked up under ElFixture it matched nothing and the traversal was lost.
assert_json_contains "$OUT/jspmap-default.json" \
    '[.calls[] | select(.to | contains("ElFixtureBase: void inheritedAction"))] | length > 0' \
    "an action declared on a BASE class resolves through the real call graph"

assert_json_contains "$OUT/jspmap-default.json" \
    '[.calls[] | select(.to | contains("OrderService: void placeOrder"))] | length > 0' \
    "and its forward traversal reaches the service it calls"

# Defect 6: delete() returns void behind an index. Classified 'value' it got a leaf edge and
# no traversal at all.
assert_json_contains "$OUT/jspmap-default.json" \
    '[.nodes[] | select(.node_type == "el_expression")
      | select(.method == "#{elFixture.rows[0].delete}") | select(.kind == "action")] | length == 1' \
    "a void terminal behind an index is an action, not a value"

# Generic base: rows is List<T> with T bound to ElRow by 'ElFixture extends ElFixtureBase<ElRow>'.
assert_json_contains "$OUT/jspmap-default.json" \
    '[.nodes[] | select(.method == "#{elFixture.rows[0].label}")
      | .chain[] | select(.step == "index")
      | select(.resolved_type == "com.example.app.ElRow")] | length > 0' \
    "a type variable bound by the concrete superclass resolves"
```

- [ ] **Step 4: Run the E2E test**

Run: `bash test-fixtures/tests/test_jspmap_e2e.sh`
Expected: PASS, all assertions.

- [ ] **Step 5: Run the full suite and commit**

Run: `bash run-all-tests.sh`

```bash
git add test-fixtures/
git commit -m "test(e2e): cover EL kinds, declarer identity and generics on real bytecode

The suite exercised one expression on one path -- AMBIGUOUS -- so its
evidence was a fixture agreeing with itself. Adds a bean hierarchy with a
generic base and asserts, against real buildcg output: the default mode
surviving a dataTable var alias, an action declared on a base class reaching
its service, a void terminal behind an index classified as an action, and a
type variable bound by the concrete superclass."
```

---

### Task 13: Documentation

**Files:**
- Modify: `docs/tools/jspmap.md:167-270`
- Modify: `CHEATSHEET.md:436-443,636-714`

**Interfaces:**
- Consumes: the final behaviour of every task above.
- Produces: nothing.

- [ ] **Step 1: Confirm what is stale**

Run:
```bash
cd /home/dev/code/java-bytecode-tools
grep -rn -- "--classpath" CHEATSHEET.md docs/tools/jspmap.md   # expect: no hits
grep -rn "unresolved_actions\|total_el_actions\|bean_name" CHEATSHEET.md docs/tools/jspmap.md
```
Expected: `--classpath` absent from both, and three stale schema names present.

- [ ] **Step 2: Fix the options table**

In `docs/tools/jspmap.md`, add to the options table after `--jsp-dir`:

```markdown
| `--classpath <paths>` | yes | Colon-separated JARs and class directories — the same classpath passed to [`buildcg`](buildcg.md). Used both as SootUp's view of the application and as the classloader reflection resolves bean classes against. No glob expansion: `WEB-INF/lib/*` must be expanded into colon-separated entries. |
```

and correct the `--extensions` row to note the values are bare extensions, matched case-insensitively with any leading dot ignored.

- [ ] **Step 3: Rewrite the Unresolved EL section**

Replace the "Two different things can go wrong" section with the reason-code contract: the seven codes, the fatality table copied from the spec, the one-list `metadata.unresolved_expressions` shape with `reason_code`, `metadata.unresolved_counts` including `checked`, and `bean_count`/`bean_load_failures` as the signal that a `--classpath` is wrong. Correct the `--unresolved-output` example to the real keys:

```json
{
  "unresolved": [
    {"file": "admin/orders.jsp", "expression": "#{fooBean.bar}",
     "reason_code": "unknown_bean", "reason": "unknown bean: fooBean"}
  ],
  "metadata": {"total_occurrences": 34676, "unresolved_count": 22562}
}
```

- [ ] **Step 4: Document the kind rule**

Add a short section stating that `kind` is a function of the terminal method — `void` is an action, a `get*`/`is*` name is a value, anything else is ambiguous and grafted both ways — and that the chain's shape, including any `[i]`, does not affect it.

- [ ] **Step 5: Add `--classpath` to every CHEATSHEET invocation**

Every `jspmap` example in `CHEATSHEET.md` gains `--classpath "$CP" \`, and line 708's `jq '.metadata.unresolved_actions'` becomes:

```bash
jq '.metadata.unresolved_counts' jspmap.json
jq '.metadata.unresolved_expressions[] | select(.reason_code == "no_such_member")' jspmap.json
```

- [ ] **Step 6: Verify every documented invocation actually runs**

Run each `jspmap` example from the docs against the fixtures, substituting fixture paths. Expected: exit 0 for all. A documented command that fails is the defect this task exists to fix.

- [ ] **Step 7: Commit**

```bash
git add docs/tools/jspmap.md CHEATSHEET.md
git commit -m "docs: document --classpath and the EL reason-code contract

--classpath has been required since ElPrecompute replaced classify_el and was
documented nowhere, so every documented jspmap invocation failed. Also
replaces the unresolved_actions/total_el_actions/bean_name schema names with
what the tool emits, and states the kind rule."
```

---

### Task 14: Walkthrough and breakdown

Requested by the repo owner: a detailed understanding of the design and the code after implementation. Not a commit — a deliverable.

**Files:**
- Read: every file touched by Tasks 1-13.
- Reference: `docs/superpowers/specs/2026-09-27-el-resolution-fixes-design.md`

**Interfaces:**
- Consumes: the finished branch.
- Produces: a narrated walkthrough, and a written page if the owner wants one to revisit.

- [ ] **Step 1: Collect the per-commit record**

For each of the twelve commits, capture: the defect it closes, the before/after behaviour with the command that demonstrates it, the test that pins it, and the test that had to be **inverted or deleted** because it encoded the defect. Gather with:

```bash
git log --oneline a659a98..HEAD
git log -p a659a98..HEAD -- java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ELMethodResolver.java
```

- [ ] **Step 2: Assemble the three through-lines**

The walkthrough is organised by the three ideas the seven defects share, not by commit order:

1. **Identity** — what names the Java method: receiver versus declarer (defect 3), and a terminal derived from cleared loop state versus from the chain (defect 2).
2. **Classification** — where the decision is made: a rule applied twice with divergent copies (defect 7), keyed on the wrong signal (defect 6).
3. **Reporting** — what a failure is allowed to do: one fatal bucket versus six codes with one fatal (defect 1), and counts that carry their population.

Defects 4 and 5 are ordinary flag bugs and get a line each.

- [ ] **Step 3: Verify every claim before presenting it**

Each before/after claim in the walkthrough must be reproducible by a command in it. Re-run each one against `a659a98` and against `HEAD`, and record both outputs. A claim that cannot be demonstrated is cut.

- [ ] **Step 4: Present it, and offer the page**

Walk the owner through the three through-lines with the diff open, then offer a published page holding the same material plus the before/after table, for revisiting later.

---

## Self-Review

**Spec coverage.** Every spec section maps to a task: reason codes → 7, 9; one list with counts → 9; terminal from the chain → 4; declarer identity → 5; kind classification → 6; one chain walker → 4; type-variable bindings → 3; dead code → 10; flags → 1, 2; style debt → 11; testing → every task plus 12; docs → 13. The spec's "one atomic commit" is deliberately refined into eight separately-committable units, because every Java change except the conditional-branch shape is additive or value-only; that one exception is Task 8, which lands Java and Python together.

**Type consistency.** `Terminal(declaringClass, methodName)` is used with those accessor names in Tasks 4, 5, 6, 8. `ChainWalk` carries `String reason` in Task 4 and becomes `UnresolvedReason reason` in Task 7 — called out in both tasks' Interfaces blocks. `classify(PropertyStep)` is introduced in Task 6 and reused in Task 8. Python `_terminals` (Task 8) is consumed by `_graft_occurrence` in Tasks 8, 9 and 11.

**Review Focus coverage.** #1 overloads → Task 9 `TestOverloads`; #2 bean-load failure → Task 9 `test_bean_load_failures_are_visible`; #3 per-occurrence counting → Task 9 `test_counts_are_per_occurrence_and_carry_the_population`; #4 `Map` literal subscript → Task 3 Step 6; #5 non-leading ternary → Task 8 `aBranchThatIsNotAPlainChain_reportsNotAValueExpression`.

**Known ordering constraint.** Task 9's fixtures depend on Task 5 having changed `terminal.method_name` from the EL property name to the resolved method name; Task 9 Step 1 says so explicitly. Tasks 1-3 are independent of each other and of 4-13.
