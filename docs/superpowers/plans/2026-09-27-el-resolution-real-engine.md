# EL Resolution via Real EL Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace `jspmap`'s regex-based EL parsing with the real `com.sun.el.parser` AST engine, emitting full property-chain provenance and kind labels for every EL expression.

**Architecture:** Java (`bytecode-el`) grows new types (`ElResolution`, `ChainStep`, `ScannedExpression`) and a new `ELMethodResolver.resolveChain()` method; `ElPrecompute` emits a richer JSON schema; Python `jspmap` drops `classify_el`/`jsp_parser.py` entirely, adds `--classpath`, invokes `ElPrecompute` as a subprocess, and rewrites `_graft_action` around the resolved chain output.

**Tech Stack:** Java 17+, JUnit 5 (`org.junit.jupiter`), Maven (`mvn test` in `java/bytecode-el`); Python 3.13, pytest (`uv run pytest` in `python/`); `com.sun.el.parser` (already a dependency of `bytecode-el`).

**Spec:** `docs/superpowers/specs/2026-09-27-el-resolution-real-engine-design.md`

## Global Constraints

- All Java files: package `org.mojo.tools.bytecode.el`; test package same.
- Java test run: `cd java && mvn test -pl bytecode-el` from the repo root.
- Python test run: `cd python && uv run pytest j2ee/jspmap/tests/ -x` from the repo root.
- `ELMethodResolver.resolve()` and `resolveWithGenerics()` are kept unchanged — other callers depend on them. Only `ElPrecompute` switches to `resolveChain()`.
- `jsp_parser.py` is deleted in full; `test_jsp_parser.py` is deleted with it.
- No new Maven dependencies — `com.sun.el.parser` is already present via the existing `javax.el` / Tomcat EL jar in `bytecode-el`'s dependency set.
- Python: no new pip dependencies.

---

### Task 1: New Java types — `ElKind`, `ChainStep`, `ElResolution`, `ScannedExpression`

**Files:**
- Create: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ElKind.java`
- Create: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ChainStep.java`
- Create: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ElResolution.java`
- Create: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ScannedExpression.java`
- Create: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ElResolutionTest.java`

**Interfaces:**
- Produces: `ElKind` enum with values `ACTION, VALUE, AMBIGUOUS, CONDITIONAL, UNRESOLVED`; `ChainStep` sealed interface with `PropertyStep`, `IndexStep`, `ConditionalStep` records; `ElResolution` record; `ScannedExpression` record — all consumed by Tasks 2 and 3.

- [ ] **Step 1: Write the failing compilation test**

```java
// ElResolutionTest.java
package org.mojo.tools.bytecode.el;

import org.junit.jupiter.api.Test;
import java.util.List;
import static org.junit.jupiter.api.Assertions.*;

class ElResolutionTest {
  @Test void elResolution_unresolved_hasNullTerminal() {
    ElResolution r = new ElResolution(ElKind.UNRESOLVED, List.of(), null, "bean not found");
    assertNull(r.terminal());
    assertEquals(ElKind.UNRESOLVED, r.kind());
    assertEquals("bean not found", r.reason());
  }

  @Test void elResolution_action_hasTerminal() {
    var step = new PropertyStep("submit", "com.example.Bean", "submit", "void", null);
    var terminal = new ELMethodResolver.ResolvedMethod(com.example.Bean.class, "submit");
    // ResolvedMethod.class is not loadable here; use a real class as a stand-in
    var r = new ElResolution(ElKind.ACTION, List.of(step), null, null);
    assertEquals(ElKind.ACTION, r.kind());
    assertEquals(1, r.chain().size());
    assertInstanceOf(PropertyStep.class, r.chain().get(0));
  }

  @Test void propertyStep_fields() {
    var s = new PropertyStep("name", "com.Foo", "getName", "java.lang.String", null);
    assertEquals("name", s.property());
    assertEquals("com.Foo", s.declaringClass());
    assertEquals("getName", s.getter());
    assertEquals("java.lang.String", s.returnType());
    assertNull(s.elementType());
  }

  @Test void indexStep_fields() {
    var s = new IndexStep("com.example.Item");
    assertEquals("com.example.Item", s.resolvedType());
  }

  @Test void conditionalStep_fields() {
    var t = List.<ChainStep>of(new PropertyStep("a", "C", "getA", "void", null));
    var f = List.<ChainStep>of(new PropertyStep("b", "C", "getB", "void", null));
    var s = new ConditionalStep(t, f);
    assertEquals(1, s.trueBranch().size());
    assertEquals(1, s.falseBranch().size());
  }

  @Test void scannedExpression_fields() {
    var e = new ScannedExpression("views/Order.xhtml", "#{orderBean.submit}");
    assertEquals("views/Order.xhtml", e.file());
    assertEquals("#{orderBean.submit}", e.expression());
  }
}
```

- [ ] **Step 2: Run to verify it fails**

```bash
cd java && mvn test -pl bytecode-el -Dtest=ElResolutionTest 2>&1 | grep -E "FAIL|ERROR|cannot find"
```
Expected: compilation failure — types don't exist yet.

- [ ] **Step 3: Create `ElKind.java`**

```java
package org.mojo.tools.bytecode.el;

public enum ElKind {
  ACTION,
  VALUE,
  AMBIGUOUS,
  CONDITIONAL,
  UNRESOLVED
}
```

- [ ] **Step 4: Create `ChainStep.java`** (sealed interface + three record implementations)

```java
package org.mojo.tools.bytecode.el;

import java.util.List;

public sealed interface ChainStep permits PropertyStep, IndexStep, ConditionalStep {}

record PropertyStep(
    String property,
    String declaringClass,
    String getter,
    String returnType,
    String elementType
) implements ChainStep {}

record IndexStep(String resolvedType) implements ChainStep {}

record ConditionalStep(
    List<ChainStep> trueBranch,
    List<ChainStep> falseBranch
) implements ChainStep {}
```

- [ ] **Step 5: Create `ElResolution.java`**

```java
package org.mojo.tools.bytecode.el;

import java.util.List;

public record ElResolution(
    ElKind kind,
    List<ChainStep> chain,
    ELMethodResolver.ResolvedMethod terminal,
    String reason   // non-null only when kind == UNRESOLVED
) {
  public static ElResolution unresolved(String reason) {
    return new ElResolution(ElKind.UNRESOLVED, List.of(), null, reason);
  }
}
```

- [ ] **Step 6: Create `ScannedExpression.java`**

```java
package org.mojo.tools.bytecode.el;

public record ScannedExpression(String file, String expression) {}
```

- [ ] **Step 7: Fix the test — remove the `com.example.Bean` reference**

The test in step 1 references a class that doesn't exist. Simplify:

```java
@Test void elResolution_action_hasTerminal() {
  var step = new PropertyStep("submit", "com.example.Bean", "submit", "void", null);
  var r = new ElResolution(ElKind.ACTION, List.of(step), null, null);
  assertEquals(ElKind.ACTION, r.kind());
  assertEquals(1, r.chain().size());
  assertInstanceOf(PropertyStep.class, r.chain().get(0));
}
```

- [ ] **Step 8: Run tests**

```bash
cd java && mvn test -pl bytecode-el -Dtest=ElResolutionTest
```
Expected: all 6 tests pass.

- [ ] **Step 9: Commit**

```bash
cd java && git add bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ElKind.java \
  bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ChainStep.java \
  bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ElResolution.java \
  bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ScannedExpression.java \
  bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ElResolutionTest.java
git commit -m "feat(bytecode-el): add ElResolution, ChainStep, ElKind, ScannedExpression types"
```

---

### Task 2: `ELMethodResolver.resolveChain()` — full chain resolution

**Files:**
- Modify: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ELMethodResolver.java`
- Create: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ELMethodResolverChainTest.java`

**Interfaces:**
- Consumes: `ElResolution`, `ElKind`, `ChainStep`, `PropertyStep`, `IndexStep`, `ConditionalStep` from Task 1.
- Produces: `ELMethodResolver.resolveChain(String expression) → ElResolution` — consumed by Task 3 (`ElPrecompute`).

The test fixtures define simple Java classes inline as static members (inner classes). The `beanRegistry` map is populated with those classes directly.

- [ ] **Step 1: Write the failing tests**

```java
// ELMethodResolverChainTest.java
package org.mojo.tools.bytecode.el;

import org.junit.jupiter.api.Test;
import java.util.List;
import java.util.Map;
import static org.junit.jupiter.api.Assertions.*;

class ELMethodResolverChainTest {

  // --- Fixture bean classes ---

  public static class OrderBean {
    public void submit() {}
    public String getName() { return ""; }
    public List<OrderItem> getItems() { return List.of(); }
    public OrderItem getItem() { return null; }
  }

  public static class OrderItem {
    public String getDescription() { return ""; }
    public String status() { return ""; }  // non-getter, non-void → AMBIGUOUS
  }

  private ELMethodResolver resolver(Map<String, Class<?>> registry) {
    return new ELMethodResolver(registry);
  }

  private Map<String, Class<?>> reg() {
    return Map.of("orderBean", OrderBean.class);
  }

  // --- ACTION: void terminal ---

  @Test void action_void_terminal() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.submit}");
    assertEquals(ElKind.ACTION, r.kind());
    assertEquals(1, r.chain().size());
    var step = assertInstanceOf(PropertyStep.class, r.chain().get(0));
    assertEquals("submit", step.property());
    assertEquals(OrderBean.class.getName(), step.declaringClass());
    assertEquals("submit", step.getter());
    assertEquals("void", step.returnType());
    assertNull(step.elementType());
    assertNotNull(r.terminal());
    assertEquals("submit", r.terminal().getMethodName());
  }

  // --- VALUE: getter terminal ---

  @Test void value_getter_terminal() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.name}");
    assertEquals(ElKind.VALUE, r.kind());
    var step = assertInstanceOf(PropertyStep.class, r.chain().get(0));
    assertEquals("getName", step.getter());
    assertEquals("java.lang.String", step.returnType());
  }

  // --- VALUE: deep chain (two property steps) ---

  @Test void value_deep_chain() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.item.description}");
    assertEquals(ElKind.VALUE, r.kind());
    assertEquals(2, r.chain().size());
    var first = assertInstanceOf(PropertyStep.class, r.chain().get(0));
    assertEquals("getItem", first.getter());
    assertEquals(OrderItem.class.getName(), first.returnType());
    var second = assertInstanceOf(PropertyStep.class, r.chain().get(1));
    assertEquals("getDescription", second.getter());
    assertEquals(OrderItem.class.getName(), second.declaringClass());
  }

  // --- VALUE: bracket step (List<OrderItem>[0].description) ---

  @Test void value_bracket_chain() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.items[0].description}");
    assertEquals(ElKind.VALUE, r.kind());
    assertEquals(3, r.chain().size());
    assertInstanceOf(PropertyStep.class, r.chain().get(0));
    var idx = assertInstanceOf(IndexStep.class, r.chain().get(1));
    assertEquals(OrderItem.class.getName(), idx.resolvedType());
    var last = assertInstanceOf(PropertyStep.class, r.chain().get(2));
    assertEquals("getDescription", last.getter());
  }

  // --- AMBIGUOUS: non-getter, non-void ---

  @Test void ambiguous_non_getter_non_void() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.item.status}");
    assertEquals(ElKind.AMBIGUOUS, r.kind());
    assertEquals(2, r.chain().size());
  }

  // --- CONDITIONAL: AstChoice branches ---

  @Test void conditional_both_branches_resolved() {
    // #{flag ? orderBean.submit : orderBean.name}
    // flag is a boolean literal for simplicity — EL parser accepts it
    ElResolution r = resolver(reg()).resolveChain("#{true ? orderBean.submit : orderBean.name}");
    assertEquals(ElKind.CONDITIONAL, r.kind());
    assertEquals(1, r.chain().size());
    var cond = assertInstanceOf(ConditionalStep.class, r.chain().get(0));
    assertEquals(1, cond.trueBranch().size());
    assertEquals(1, cond.falseBranch().size());
    var trueStep = assertInstanceOf(PropertyStep.class, cond.trueBranch().get(0));
    assertEquals("submit", trueStep.getter());
    var falseStep = assertInstanceOf(PropertyStep.class, cond.falseBranch().get(0));
    assertEquals("getName", falseStep.getter());
  }

  // --- UNRESOLVED: unknown bean ---

  @Test void unresolved_unknown_bean() {
    ElResolution r = resolver(reg()).resolveChain("#{unknownBean.action}");
    assertEquals(ElKind.UNRESOLVED, r.kind());
    assertNull(r.terminal());
    assertNotNull(r.reason());
  }

  // --- UNRESOLVED: known bean, missing property ---

  @Test void unresolved_missing_property() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.nonExistentProp}");
    assertEquals(ElKind.UNRESOLVED, r.kind());
    assertNull(r.terminal());
  }

  // --- UNRESOLVED: parse error ---

  @Test void unresolved_parse_error() {
    ElResolution r = resolver(reg()).resolveChain("not an EL expression");
    assertEquals(ElKind.UNRESOLVED, r.kind());
  }
}
```

- [ ] **Step 2: Run to verify tests fail**

```bash
cd java && mvn test -pl bytecode-el -Dtest=ELMethodResolverChainTest 2>&1 | grep -E "FAIL|ERROR|resolveChain"
```
Expected: compilation failure — `resolveChain` doesn't exist yet.

- [ ] **Step 3: Implement `resolveChain` in `ELMethodResolver.java`**

Add after the existing `resolveWithGenerics` method:

```java
public ElResolution resolveChain(String expression) {
  Node ast;
  try {
    ELParser parser = new ELParser(new StringReader(expression));
    ast = parser.CompositeExpression();
  } catch (ParseException e) {
    return ElResolution.unresolved("parse error: " + e.getMessage());
  }

  // Handle AstChoice (ternary) at the top level
  if (ast.jjtGetNumChildren() > 0) {
    Node wrapped = ast.jjtGetChild(0);
    if (wrapped instanceof AstDeferredExpression || wrapped instanceof AstDynamicExpression) {
      if (wrapped.jjtGetNumChildren() > 0 && wrapped.jjtGetChild(0) instanceof AstChoice) {
        return resolveConditional(wrapped.jjtGetChild(0));
      }
    }
  }

  // Walk the AstValue chain
  Node valueNode = extractAstValue(ast);
  if (valueNode == null) return ElResolution.unresolved("not a value expression");

  int childCount = valueNode.jjtGetNumChildren();
  if (childCount < 1) return ElResolution.unresolved("empty expression");

  Node first = valueNode.jjtGetChild(0);
  if (!(first instanceof AstIdentifier)) return ElResolution.unresolved("does not start with identifier");

  String beanName = first.getImage();
  Class<?> currentType = beanRegistry.get(beanName);
  if (currentType == null) return ElResolution.unresolved("unknown bean: " + beanName);

  List<ChainStep> steps = new ArrayList<>();
  boolean hasBracket = false;
  String lastPropertyName = null;
  Class<?> lastPropertyOwner = null;

  for (int i = 1; i < childCount; i++) {
    Node suffix = valueNode.jjtGetChild(i);
    if (suffix instanceof AstDotSuffix) {
      String prop = suffix.getImage();
      Class<?> owner = currentType;
      PropertyDescriptor pd = findProperty(currentType, prop);
      if (pd == null || pd.getReadMethod() == null) {
        return ElResolution.unresolved("no getter for '" + prop + "' on " + currentType.getName());
      }
      Method readMethod = pd.getReadMethod();
      Class<?> returnType = readMethod.getReturnType();
      String elementType = null;
      if (returnType != Object.class) {
        // Try to resolve generic element type for the NEXT bracket step
        elementType = resolveElementTypeName(readMethod);
      }
      steps.add(new PropertyStep(
          prop,
          owner.getName(),
          readMethod.getName(),
          returnType == void.class ? "void" : returnType.getName(),
          elementType));
      lastPropertyName = prop;
      lastPropertyOwner = owner;
      if (returnType == void.class || returnType == Object.class) {
        currentType = returnType;
      } else {
        currentType = returnType;
      }
    } else if (suffix instanceof AstBracketSuffix) {
      hasBracket = true;
      Class<?> elementClass = null;
      if (lastPropertyName != null && lastPropertyOwner != null) {
        PropertyDescriptor pd = findProperty(lastPropertyOwner, lastPropertyName);
        if (pd != null && pd.getReadMethod() != null) {
          elementClass = GenericTypeResolver.resolveElementType(pd.getReadMethod());
        }
      }
      if (elementClass == null) {
        return ElResolution.unresolved("cannot resolve element type after [i] on " + currentType.getName());
      }
      steps.add(new IndexStep(elementClass.getName()));
      currentType = elementClass;
      lastPropertyName = null;
      lastPropertyOwner = null;
    }
  }

  if (steps.isEmpty()) return ElResolution.unresolved("no chain steps resolved");

  // Determine terminal and kind
  PropertyStep last = null;
  for (int i = steps.size() - 1; i >= 0; i--) {
    if (steps.get(i) instanceof PropertyStep ps) { last = ps; break; }
  }
  if (last == null) return ElResolution.unresolved("chain ends in non-property step");

  ResolvedMethod terminal = new ResolvedMethod(currentType, last.property());
  ElKind kind;
  if (hasBracket) {
    kind = ElKind.VALUE;
  } else if ("void".equals(last.returnType())) {
    kind = ElKind.ACTION;
  } else if (last.getter().startsWith("get") || last.getter().startsWith("is")) {
    kind = ElKind.VALUE;
  } else {
    kind = ElKind.AMBIGUOUS;
  }

  return new ElResolution(kind, steps, terminal, null);
}

private ElResolution resolveConditional(Node choiceNode) {
  // AstChoice has 3 children: condition, true-expr, false-expr
  if (choiceNode.jjtGetNumChildren() < 3) {
    return ElResolution.unresolved("malformed ternary");
  }
  // Wrap each branch in a synthetic CompositeExpression for resolveChain
  // Simpler: resolve the true and false branch nodes directly
  List<ChainStep> trueSteps = resolveBranch(choiceNode.jjtGetChild(1));
  List<ChainStep> falseSteps = resolveBranch(choiceNode.jjtGetChild(2));
  List<ChainStep> chain = List.of(new ConditionalStep(trueSteps, falseSteps));
  return new ElResolution(ElKind.CONDITIONAL, chain, null, null);
}

private List<ChainStep> resolveBranch(Node node) {
  // Extract the AstValue from this branch node and walk it
  // Branch children are typically AstValue or wrapped in AstDeferredExpression
  Node value = node instanceof AstValue ? node : extractValueFromNode(node);
  if (value == null) return List.of();
  // Reuse logic: synthesize a minimal expression string and re-resolve
  // Simpler: call the recursive walk inline
  return walkValue(value);
}

private Node extractValueFromNode(Node node) {
  for (int i = 0; i < node.jjtGetNumChildren(); i++) {
    Node child = node.jjtGetChild(i);
    if (child instanceof AstValue) return child;
    Node found = extractValueFromNode(child);
    if (found != null) return found;
  }
  return null;
}

private List<ChainStep> walkValue(Node valueNode) {
  int childCount = valueNode.jjtGetNumChildren();
  if (childCount < 1) return List.of();
  Node first = valueNode.jjtGetChild(0);
  if (!(first instanceof AstIdentifier)) return List.of();
  String beanName = first.getImage();
  Class<?> currentType = beanRegistry.get(beanName);
  if (currentType == null) return List.of();
  List<ChainStep> steps = new ArrayList<>();
  Class<?> lastOwner = null;
  String lastProp = null;
  for (int i = 1; i < childCount; i++) {
    Node suffix = valueNode.jjtGetChild(i);
    if (suffix instanceof AstDotSuffix) {
      String prop = suffix.getImage();
      PropertyDescriptor pd = findProperty(currentType, prop);
      if (pd == null || pd.getReadMethod() == null) return steps;
      Method m = pd.getReadMethod();
      Class<?> ret = m.getReturnType();
      String elType = resolveElementTypeName(m);
      steps.add(new PropertyStep(prop, currentType.getName(), m.getName(),
          ret == void.class ? "void" : ret.getName(), elType));
      lastOwner = currentType;
      lastProp = prop;
      currentType = ret;
    } else if (suffix instanceof AstBracketSuffix) {
      if (lastProp != null && lastOwner != null) {
        PropertyDescriptor pd = findProperty(lastOwner, lastProp);
        if (pd != null && pd.getReadMethod() != null) {
          Class<?> el = GenericTypeResolver.resolveElementType(pd.getReadMethod());
          if (el != null) { steps.add(new IndexStep(el.getName())); currentType = el; }
        }
      }
      lastOwner = null; lastProp = null;
    }
  }
  return steps;
}

private PropertyDescriptor findProperty(Class<?> clazz, String name) {
  try {
    for (PropertyDescriptor pd : Introspector.getBeanInfo(clazz).getPropertyDescriptors()) {
      if (pd.getName().equals(name)) return pd;
    }
  } catch (IntrospectionException ignored) {}
  return null;
}

private String resolveElementTypeName(Method m) {
  Class<?> el = GenericTypeResolver.resolveElementType(m);
  return el != null ? el.getName() : null;
}
```

Also add `import java.util.ArrayList;` and `import java.lang.reflect.Method;` to the imports in `ELMethodResolver.java`.

- [ ] **Step 4: Run tests**

```bash
cd java && mvn test -pl bytecode-el -Dtest=ELMethodResolverChainTest
```
Expected: all 9 tests pass.

- [ ] **Step 5: Run all bytecode-el tests to confirm no regressions**

```bash
cd java && mvn test -pl bytecode-el
```
Expected: all pass.

- [ ] **Step 6: Commit**

```bash
cd java && git add bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ELMethodResolver.java \
  bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ELMethodResolverChainTest.java
git commit -m "feat(bytecode-el): add resolveChain() with full provenance and kind classification"
```

---

### Task 3: `JspElScanner` returns `List<ScannedExpression>`; `ElPrecompute` emits new schema

**Files:**
- Modify: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/JspElScanner.java`
- Modify: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ElPrecompute.java`
- Create: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/JspElScannerTest.java`
- Create: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ElPrecomputeTest.java`

**Interfaces:**
- Consumes: `ScannedExpression` (Task 1), `ElResolution` / `resolveChain` (Task 2).
- Produces: `JspElScanner.scanWithProvenance(Path) → List<ScannedExpression>`; `ElPrecompute` JSON schema with `metadata`, `resolutions`, `occurrences` — consumed by Task 4 (Python).

- [ ] **Step 1: Write failing scanner test**

```java
// JspElScannerTest.java
package org.mojo.tools.bytecode.el;

import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import static org.junit.jupiter.api.Assertions.*;

class JspElScannerTest {

  @Test void scanWithProvenance_returnsFileAndExpression(@TempDir Path tmp) throws IOException {
    Path views = tmp.resolve("views");
    Files.createDirectories(views);
    Files.writeString(views.resolve("Order.xhtml"),
        "<h:commandButton action=\"#{orderBean.submit}\" />");

    JspElScanner scanner = new JspElScanner();
    List<ScannedExpression> results = scanner.scanWithProvenance(views);

    assertEquals(1, results.size());
    assertEquals("Order.xhtml", results.get(0).file());
    assertEquals("#{orderBean.submit}", results.get(0).expression());
  }

  @Test void scanWithProvenance_sameExpressionInTwoFiles_twoOccurrences(@TempDir Path tmp)
      throws IOException {
    Path views = tmp.resolve("v");
    Files.createDirectories(views);
    Files.writeString(views.resolve("A.xhtml"), "#{bean.prop}");
    Files.writeString(views.resolve("B.xhtml"), "#{bean.prop}");

    List<ScannedExpression> results = new JspElScanner().scanWithProvenance(views);
    assertEquals(2, results.size());
    assertTrue(results.stream().allMatch(e -> e.expression().equals("#{bean.prop}")));
    assertEquals(2, results.stream().map(ScannedExpression::file).distinct().count());
  }

  @Test void scanWithProvenance_nestedBraces(@TempDir Path tmp) throws IOException {
    Path views = tmp.resolve("v");
    Files.createDirectories(views);
    // Nested EL inside a composite attribute
    Files.writeString(views.resolve("A.xhtml"), "value=\"#{bean.list[#{idx}].prop}\"");

    List<ScannedExpression> results = new JspElScanner().scanWithProvenance(views);
    // The outer expression is one token; inner is a separate scan hit
    assertFalse(results.isEmpty());
  }
}
```

- [ ] **Step 2: Run to verify failure**

```bash
cd java && mvn test -pl bytecode-el -Dtest=JspElScannerTest 2>&1 | grep -E "FAIL|ERROR|scanWithProvenance"
```
Expected: compilation failure.

- [ ] **Step 3: Add `scanWithProvenance` to `JspElScanner.java`**

Add this method alongside the existing `scan(Path root)` method:

```java
/** Scan a directory tree and return all EL expression occurrences with file provenance. */
public List<ScannedExpression> scanWithProvenance(Path root) throws IOException {
  List<ScannedExpression> results = new ArrayList<>();
  Files.walkFileTree(
      root,
      new SimpleFileVisitor<>() {
        @Override
        public FileVisitResult visitFile(Path file, BasicFileAttributes attrs) {
          String name = file.getFileName().toString().toLowerCase();
          int dot = name.lastIndexOf('.');
          if (dot >= 0 && extensions.contains(name.substring(dot + 1))) {
            try {
              String content = Files.readString(file, StandardCharsets.ISO_8859_1);
              String rel = root.relativize(file).toString();
              for (String expr : extractExpressions(content)) {
                results.add(new ScannedExpression(rel, expr));
              }
            } catch (IOException e) {
              System.err.println("Warning: could not read " + file + ": " + e.getMessage());
            }
          }
          return FileVisitResult.CONTINUE;
        }
      });
  return results;
}
```

Add `import java.util.ArrayList;` to imports.

- [ ] **Step 4: Run scanner tests**

```bash
cd java && mvn test -pl bytecode-el -Dtest=JspElScannerTest
```
Expected: all pass.

- [ ] **Step 5: Write failing `ElPrecompute` integration test**

```java
// ElPrecomputeTest.java
package org.mojo.tools.bytecode.el;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import picocli.CommandLine;
import java.nio.file.Files;
import java.nio.file.Path;
import static org.junit.jupiter.api.Assertions.*;

class ElPrecomputeTest {

  private static final ObjectMapper MAPPER = new ObjectMapper();

  @Test void run_emitsFullSchema(@TempDir Path tmp) throws Exception {
    // Bean registry JSON (UnifiedBeans format)
    String registry = """
        {"beans":{"orderBean":{"fqcn":"%s","scope":"session","framework":"jsf",
        "wiring":{},"metadata":{"entry_points":[]}}}}
        """.formatted(ELMethodResolverChainTest.OrderBean.class.getName());
    Path regFile = tmp.resolve("beans.json");
    Files.writeString(regFile, registry);

    // JSP dir
    Path views = tmp.resolve("views");
    Files.createDirectories(views);
    Files.writeString(views.resolve("Order.xhtml"),
        "<h:commandButton action=\"#{orderBean.submit}\" />");
    Files.writeString(views.resolve("Display.xhtml"),
        "<h:outputText value=\"#{orderBean.name}\" />");
    Files.writeString(views.resolve("Broken.xhtml"),
        "<h:outputText value=\"#{unknownBean.action}\" />");

    Path out = tmp.resolve("el.json");
    new CommandLine(new ElPrecompute()).execute(
        "--bean-registry", regFile.toString(),
        "--jsps", views.toString(),
        "--output", out.toString()
    );

    JsonNode root = MAPPER.readTree(out.toFile());

    // metadata
    assertTrue(root.has("metadata"));
    assertEquals("el-precompute", root.get("metadata").get("tool").asText());
    assertTrue(root.get("metadata").get("total_occurrences").asInt() >= 3);

    // resolutions contains all three expressions
    JsonNode res = root.get("resolutions");
    assertTrue(res.has("#{orderBean.submit}"));
    assertTrue(res.has("#{orderBean.name}"));
    assertTrue(res.has("#{unknownBean.action}"));

    // submit is action
    assertEquals("action", res.get("#{orderBean.submit}").get("kind").asText());
    assertNotNull(res.get("#{orderBean.submit}").get("terminal"));
    assertEquals(1, res.get("#{orderBean.submit}").get("chain").size());

    // name is value
    assertEquals("value", res.get("#{orderBean.name}").get("kind").asText());

    // unknownBean is unresolved
    assertEquals("unresolved", res.get("#{unknownBean.action}").get("kind").asText());
    assertNull(res.get("#{unknownBean.action}").get("terminal").isNull()
        ? res.get("#{unknownBean.action}").get("terminal") : null);

    // occurrences flat list
    JsonNode occ = root.get("occurrences");
    assertTrue(occ.isArray());
    assertTrue(occ.size() >= 3);
  }
}
```

- [ ] **Step 6: Run to verify failure**

```bash
cd java && mvn test -pl bytecode-el -Dtest=ElPrecomputeTest 2>&1 | grep -E "FAIL|ERROR|AssertionError" | head -5
```
Expected: failure because `ElPrecompute` still emits the old schema.

- [ ] **Step 7: Rewrite `ElPrecompute.run()` to use `resolveChain` and emit new schema**

Replace the entire `run()` method body with:

```java
@Override
public void run() {
  try {
    // 1. Load bean registry
    @SuppressWarnings("unchecked")
    Map<String, Object> registryData = "-".equals(beanRegistry)
        ? mapper.readValue(System.in, Map.class)
        : mapper.readValue(Files.readString(Path.of(beanRegistry)), Map.class);
    @SuppressWarnings("unchecked")
    Map<String, Map<String, String>> beans =
        (Map<String, Map<String, String>>) registryData.get("beans");
    Map<String, String> beanFqcns = new LinkedHashMap<>();
    for (var e : beans.entrySet()) beanFqcns.put(e.getKey(), e.getValue().get("fqcn"));
    System.err.printf("Loaded %d beans from registry%n", beanFqcns.size());

    // 2. Load bean classes
    Map<String, Class<?>> beanClasses = new LinkedHashMap<>();
    int loadFailures = 0;
    for (var e : beanFqcns.entrySet()) {
      try { beanClasses.put(e.getKey(), Class.forName(e.getValue())); }
      catch (ClassNotFoundException | NoClassDefFoundError | ExceptionInInitializerError ex) {
        loadFailures++;
      }
    }
    System.err.printf("Loaded %d bean classes (%d failed)%n", beanClasses.size(), loadFailures);

    // 3. Scan JSPs for occurrences
    Set<String> exts = new LinkedHashSet<>(Arrays.asList(extensions.split(",")));
    JspElScanner scanner = new JspElScanner(exts);
    List<ScannedExpression> occurrenceList = scanner.scanWithProvenance(jspsRoot);
    System.err.printf("Found %d EL occurrences%n", occurrenceList.size());

    // 4. Resolve each unique expression
    ELMethodResolver resolver = new ELMethodResolver(beanClasses);
    Set<String> uniqueExprs = new LinkedHashSet<>();
    for (ScannedExpression occ : occurrenceList) uniqueExprs.add(occ.expression());
    System.err.printf("Resolving %d unique expressions...%n", uniqueExprs.size());

    Map<String, Object> resolutions = new LinkedHashMap<>();
    int resolvedCount = 0;
    for (String expr : uniqueExprs) {
      ElResolution r = resolver.resolveChain(expr);
      Map<String, Object> entry = new LinkedHashMap<>();
      entry.put("kind", r.kind().name().toLowerCase());
      entry.put("chain", r.chain().stream().map(this::stepToMap).toList());
      if (r.terminal() != null) {
        entry.put("terminal", Map.of(
            "declaring_class", r.terminal().getDeclaringClass().getName(),
            "method_name", r.terminal().getMethodName()));
      } else {
        entry.put("terminal", null);
      }
      if (r.reason() != null) entry.put("reason", r.reason());
      resolutions.put(expr, entry);
      if (r.kind() != ElKind.UNRESOLVED) resolvedCount++;
    }
    System.err.printf("Resolved %d / %d expressions%n", resolvedCount, uniqueExprs.size());

    // 5. Build output
    Map<String, Object> out = new LinkedHashMap<>();
    out.put("metadata", Map.of(
        "tool", "el-precompute",
        "jsps_root", jspsRoot.toString(),
        "bean_registry", beanRegistry,
        "total_occurrences", occurrenceList.size(),
        "unique_expressions", uniqueExprs.size(),
        "resolved", resolvedCount,
        "unresolved", uniqueExprs.size() - resolvedCount,
        "bean_count", beanFqcns.size(),
        "bean_load_failures", loadFailures));
    out.put("resolutions", resolutions);
    out.put("occurrences", occurrenceList.stream()
        .map(o -> Map.of("file", o.file(), "expression", o.expression()))
        .toList());

    if (output != null) {
      Files.createDirectories(output.getParent());
      mapper.writeValue(output.toFile(), out);
      System.err.println("Output: " + output);
    } else {
      System.out.println(mapper.writeValueAsString(out));
    }

  } catch (Exception e) {
    System.err.println("Error: " + e.getMessage());
    e.printStackTrace(System.err);
    System.exit(1);
  }
}

private Map<String, Object> stepToMap(ChainStep step) {
  return switch (step) {
    case PropertyStep s -> {
      Map<String, Object> m = new LinkedHashMap<>();
      m.put("step", "property");
      m.put("property", s.property());
      m.put("declaring_class", s.declaringClass());
      m.put("getter", s.getter());
      m.put("return_type", s.returnType());
      m.put("element_type", s.elementType());
      yield m;
    }
    case IndexStep s -> Map.of("step", "index", "resolved_type", s.resolvedType());
    case ConditionalStep s -> Map.of(
        "step", "conditional",
        "true_branch", s.trueBranch().stream().map(this::stepToMap).toList(),
        "false_branch", s.falseBranch().stream().map(this::stepToMap).toList());
  };
}
```

Add `import org.mojo.tools.bytecode.el.ElKind;` and other missing imports.

- [ ] **Step 8: Run tests**

```bash
cd java && mvn test -pl bytecode-el -Dtest="JspElScannerTest,ElPrecomputeTest"
```
Expected: all pass.

- [ ] **Step 9: Run all bytecode-el tests**

```bash
cd java && mvn test -pl bytecode-el
```
Expected: all pass.

- [ ] **Step 10: Commit**

```bash
cd java && git add bytecode-el/
git commit -m "feat(bytecode-el): JspElScanner emits provenance; ElPrecompute emits full chain schema"
```

---

### Task 4: Rebuild `jspmap` Python — `--classpath`, `ElPrecompute` subprocess, rewrite `_graft_action`

**Files:**
- Modify: `python/org/mojo/tools/j2ee/jspmap/jspmap.py`
- Delete: `python/org/mojo/tools/j2ee/jspmap/jsp_parser.py`
- Delete: `python/j2ee/jspmap/tests/test_jsp_parser.py`
- Modify: `python/j2ee/jspmap/tests/test_jspmap.py`
- Modify: `python/j2ee/jspmap/tests/test_jspmap_unresolved.py`

**Interfaces:**
- Consumes: `ElPrecompute` JSON schema from Task 3: `{metadata, resolutions: {expr → {kind, chain, terminal}}, occurrences: [{file, expression}]}`.
- Produces: same `{nodes, calls, metadata}` graph schema as today, with `el_expression` nodes gaining `kind` and `chain` fields.

- [ ] **Step 1: Write new tests that assert ElPrecompute-driven behaviour**

Add a new test file. The existing `test_jspmap.py` imports `_candidate_names` which will be deleted — update those imports first.

```python
# python/j2ee/jspmap/tests/test_jspmap_el_engine.py
"""Tests for jspmap driven by ElPrecompute JSON instead of classify_el."""
import json
import pathlib
import subprocess
from unittest.mock import patch

import pytest

from org.mojo.tools.j2ee.jspmap.jspmap import run

# --- Minimal fixtures ---

BEAN_REGISTRY = {
    "beans": {
        "orderBean": {
            "fqcn": "com.example.web.OrderBean",
            "scope": "session",
            "framework": "jsf",
            "wiring": {},
            "metadata": {"entry_points": []},
        }
    }
}

CALL_GRAPH = {
    "callees": {
        "<com.example.web.OrderBean: void submit()>": [
            "<com.example.svc.OrderService: void place()>"
        ],
        "<com.example.svc.OrderService: void place()>": [],
        "<com.example.web.OrderBean: java.lang.String getName()>": [],
    },
    "callsites": {},
    "methodLines": {},
}

# ElPrecompute output for two expressions
EL_PRECOMPUTE_OUTPUT = {
    "metadata": {
        "tool": "el-precompute",
        "total_occurrences": 2,
        "unique_expressions": 2,
        "resolved": 2,
        "unresolved": 0,
    },
    "resolutions": {
        "#{orderBean.submit}": {
            "kind": "action",
            "chain": [
                {
                    "step": "property",
                    "property": "submit",
                    "declaring_class": "com.example.web.OrderBean",
                    "getter": "submit",
                    "return_type": "void",
                    "element_type": None,
                }
            ],
            "terminal": {
                "declaring_class": "com.example.web.OrderBean",
                "method_name": "submit",
            },
        },
        "#{orderBean.name}": {
            "kind": "value",
            "chain": [
                {
                    "step": "property",
                    "property": "name",
                    "declaring_class": "com.example.web.OrderBean",
                    "getter": "getName",
                    "return_type": "java.lang.String",
                    "element_type": None,
                }
            ],
            "terminal": {
                "declaring_class": "com.example.web.OrderBean",
                "method_name": "name",
            },
        },
    },
    "occurrences": [
        {"file": "order.xhtml", "expression": "#{orderBean.submit}"},
        {"file": "display.xhtml", "expression": "#{orderBean.name}"},
    ],
}


def _make_workspace(tmp_path: pathlib.Path) -> dict:
    registry = tmp_path / "beans.json"
    registry.write_text(json.dumps(BEAN_REGISTRY))
    cg = tmp_path / "cg.json"
    cg.write_text(json.dumps(CALL_GRAPH))
    jsp_dir = tmp_path / "jsps"
    jsp_dir.mkdir()
    # JSP files not scanned by Python anymore — ElPrecompute handles scanning
    # but jspmap still needs --jsp-dir to pass to ElPrecompute
    return {"registry": registry, "cg": cg, "jsp_dir": jsp_dir, "tmp": tmp_path}


def _run_with_mock_elprecompute(ws, el_output=None):
    """Run jspmap with ElPrecompute mocked to return el_output."""
    output = el_output or EL_PRECOMPUTE_OUTPUT

    def mock_run_elprecompute(classpath, jsps_root, beans_path):
        return output

    with patch(
        "org.mojo.tools.j2ee.jspmap.jspmap._run_elprecompute",
        side_effect=mock_run_elprecompute,
    ):
        return run(
            jsps=ws["jsp_dir"],
            bean_registry=ws["registry"],
            call_graph_path=ws["cg"],
            classpath="app.jar",
        )


class TestElEngineGrafting:
    def test_action_expression_traverses_call_graph(self, tmp_path):
        ws = _make_workspace(tmp_path)
        result = _run_with_mock_elprecompute(ws)
        sigs = {c["to"] for c in result["calls"]}
        assert "<com.example.web.OrderBean: void submit()>" in sigs
        assert "<com.example.svc.OrderService: void place()>" in sigs

    def test_value_expression_leaf_edge_only(self, tmp_path):
        ws = _make_workspace(tmp_path)
        result = _run_with_mock_elprecompute(ws)
        # getName is in the graph as a leaf edge
        sigs = {c["to"] for c in result["calls"]}
        assert "<com.example.web.OrderBean: java.lang.String getName()>" in sigs
        # but OrderService is NOT reachable from getName
        froms_to_service = [
            c for c in result["calls"]
            if c["to"] == "<com.example.svc.OrderService: void place()>"
            and "getName" in c.get("from", "")
        ]
        assert froms_to_service == []

    def test_el_expression_node_carries_kind_and_chain(self, tmp_path):
        ws = _make_workspace(tmp_path)
        result = _run_with_mock_elprecompute(ws)
        el_nodes = {
            k: v for k, v in result["nodes"].items()
            if v.get("node_type") == "el_expression"
        }
        submit_node = next(
            (v for v in el_nodes.values() if "submit" in v.get("method", "")), None
        )
        assert submit_node is not None
        assert submit_node["kind"] == "action"
        assert len(submit_node["chain"]) == 1
        assert submit_node["chain"][0]["getter"] == "submit"

    def test_unresolved_expression_recorded_in_metadata(self, tmp_path):
        ws = _make_workspace(tmp_path)
        el_output = {
            **EL_PRECOMPUTE_OUTPUT,
            "resolutions": {
                **EL_PRECOMPUTE_OUTPUT["resolutions"],
                "#{unknownBean.action}": {
                    "kind": "unresolved",
                    "chain": [],
                    "terminal": None,
                    "reason": "unknown bean: unknownBean",
                },
            },
            "occurrences": [
                *EL_PRECOMPUTE_OUTPUT["occurrences"],
                {"file": "broken.xhtml", "expression": "#{unknownBean.action}"},
            ],
        }
        result = _run_with_mock_elprecompute(ws, el_output)
        unresolved = result["metadata"].get("unresolved_expressions", [])
        assert any("unknownBean" in str(u) for u in unresolved)

    def test_classpath_required(self, tmp_path):
        ws = _make_workspace(tmp_path)
        with pytest.raises((ValueError, TypeError)):
            run(
                jsps=ws["jsp_dir"],
                bean_registry=ws["registry"],
                call_graph_path=ws["cg"],
                # no classpath
            )
```

- [ ] **Step 2: Run to verify failure**

```bash
cd python && uv run pytest j2ee/jspmap/tests/test_jspmap_el_engine.py -x 2>&1 | tail -10
```
Expected: `ImportError` or `TypeError` — `run()` doesn't accept `classpath` yet.

- [ ] **Step 3: Delete `jsp_parser.py` and its test**

```bash
rm python/org/mojo/tools/j2ee/jspmap/jsp_parser.py
rm python/j2ee/jspmap/tests/test_jsp_parser.py
```

- [ ] **Step 4: Update `test_jspmap.py` — remove `_candidate_names` import and tests that depend on `classify_el`**

Remove the import of `_candidate_names` from `test_jspmap.py` (line 8). Delete any test that calls `classify_el` directly or tests `_candidate_names`. Tests that call `run()` will be fixed after `jspmap.py` is rewritten.

- [ ] **Step 5: Rewrite `jspmap.py`**

Replace the content of `run()` and its helpers. The key changes:

**Add `--classpath` to the `main()` argument parser:**
```python
parser.add_argument("--classpath", required=True, metavar="PATH",
                    help="Colon-separated JARs for ElPrecompute (same classpath used for buildcg)")
```

**Add `_run_elprecompute` function** (the internal subprocess call — this is what the tests mock):
```python
import subprocess, tempfile, sys

def _run_elprecompute(classpath: str, jsps_root: Path, beans_path: Path) -> dict:
    """Invoke ElPrecompute as a subprocess. Returns the parsed JSON output."""
    jbt_home = _jbt_home()  # reuse existing helper or derive from env
    bytecode_sh = str(Path(jbt_home) / "scripts" / "bytecode.sh")
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        out_path = f.name
    try:
        subprocess.run(
            [
                bytecode_sh, classpath,
                "el-precompute",   # NOTE: this subcommand must be registered in CLI.java
                "--bean-registry", str(beans_path),
                "--jsps", str(jsps_root),
                "--output", out_path,
            ],
            check=True,
            capture_output=True,
            env={**os.environ, "BYTECODE_JAVA_OPTS": "-Xss4m -Xmx4g"},
        )
        return json.loads(Path(out_path).read_text())
    except subprocess.CalledProcessError as e:
        sys.stderr.write(e.stderr.decode(errors="replace"))
        raise
    finally:
        Path(out_path).unlink(missing_ok=True)
```

**Rewrite `run()` core grafting loop:**

Replace the `parse_jsps` + `_graft_action` loop with:

```python
def run(jsps, call_graph_path, bean_registry=None, classpath=None,
        pattern=".", extensions=None, jsp_filter="", recurse=False,
        on_unresolved="error", unresolved_output=None):
    if bean_registry is None:
        raise ValueError("--bean-registry is required")
    if classpath is None:
        raise ValueError("--classpath is required")

    pat = re.compile(pattern)
    log.info("jspmap starting: jsps=%s", jsps)

    log.info("Running ElPrecompute via Java...")
    el_data = _run_elprecompute(classpath, jsps, bean_registry)
    resolutions = el_data.get("resolutions", {})
    occurrences = el_data.get("occurrences", [])
    log.info("ElPrecompute: %d occurrences, %d unique expressions",
             len(occurrences), len(resolutions))

    if jsp_filter:
        occurrences = [o for o in occurrences if o["file"] == jsp_filter
                       or (recurse and _file_in_set(o["file"], jsps, jsp_filter))]

    log.info("Loading call graph from %s...", call_graph_path)
    cg_data = json.loads(Path(call_graph_path).read_text())
    _assert_not_seeded_to(cg_data)
    call_graph = cg_data.get("callees", cg_data)
    callsites = cg_data.get("callsites", {})
    method_lines = cg_data.get("methodLines", {})
    methods = method_universe(cg_data)

    nodes: dict = {}
    calls: list = []
    visited: set = set()
    unresolved_exprs: list = []

    for occ in occurrences:
        _graft_occurrence(
            occ, resolutions, call_graph, methods, callsites,
            method_lines, cg_data, pat, nodes, calls, visited,
            unresolved_exprs, on_unresolved,
        )

    metadata = {
        "tool": "jspmap",
        "jsps_root": str(jsps),
        "bean_registry": str(bean_registry),
        "call_graph": str(call_graph_path),
    }
    if unresolved_exprs:
        metadata["unresolved_expressions"] = unresolved_exprs

    log.info("Done: %d nodes, %d edges", len(nodes), len(calls))
    return {"nodes": nodes, "calls": calls, "metadata": metadata}
```

**New `_graft_occurrence` function:**

```python
def _graft_occurrence(occ, resolutions, call_graph, methods, callsites,
                      method_lines, cg_data, pat, nodes, calls, visited,
                      unresolved_exprs, on_unresolved):
    file_path = occ["file"]
    expr = occ["expression"]
    resolution = resolutions.get(expr, {"kind": "unresolved", "reason": "not in resolutions"})
    kind = resolution.get("kind", "unresolved")
    chain = resolution.get("chain", [])

    jsp_key = _jsp_node_key(file_path)
    nodes[jsp_key] = _make_jsp_node(file_path)

    el_key = _el_node_key(file_path, expr)
    nodes[el_key] = {
        **_make_el_node(file_path, expr),
        "kind": kind,
        "chain": chain,
    }
    calls.append({"from": jsp_key, "to": el_key, "edge_info": {"edge_type": "el_call"}})

    if kind == "unresolved":
        unresolved_exprs.append({
            "file": file_path,
            "expression": expr,
            "reason": resolution.get("reason", ""),
        })
        return

    terminals = _collect_terminals(resolution)
    for terminal_kind, declaring_class, method_name in terminals:
        _graft_terminal(
            el_key, terminal_kind, declaring_class, method_name,
            call_graph, methods, callsites, method_lines, cg_data,
            pat, nodes, calls, visited, unresolved_exprs, on_unresolved,
            file_path, expr,
        )


def _collect_terminals(resolution):
    """Return list of (kind, declaring_class, method_name) tuples.
    A conditional resolution returns two terminals, one per branch.
    """
    kind = resolution["kind"]
    if kind == "conditional":
        results = []
        for step in resolution.get("chain", []):
            if step.get("step") == "conditional":
                for branch_steps in (step.get("true_branch", []), step.get("false_branch", [])):
                    last_prop = _last_property_step(branch_steps)
                    if last_prop:
                        branch_kind = _infer_kind_from_step(last_prop)
                        results.append((branch_kind, last_prop["declaring_class"], last_prop["property"]))
        return results
    terminal = resolution.get("terminal")
    if terminal:
        return [(kind, terminal["declaring_class"], terminal["method_name"])]
    return []


def _last_property_step(steps):
    for step in reversed(steps):
        if step.get("step") == "property":
            return step
    return None


def _infer_kind_from_step(step):
    if step.get("return_type") == "void":
        return "action"
    getter = step.get("getter", "")
    if getter.startswith("get") or getter.startswith("is"):
        return "value"
    return "ambiguous"


def _graft_terminal(el_key, kind, declaring_class, method_name,
                    call_graph, methods, callsites, method_lines, cg_data,
                    pat, nodes, calls, visited, unresolved_exprs, on_unresolved,
                    file_path, expr):
    prefix = f"<{declaring_class}:"
    name_pat = f" {method_name}("
    matching = sorted(sig for sig in methods
                      if sig.startswith(prefix) and name_pat in sig)

    if not matching:
        msg = f"no Soot sig for {declaring_class}.{method_name}"
        if on_unresolved == "error":
            _assert_resolvable_on_seeded(cg_data, file_path, expr, declaring_class, method_name)
        unresolved_exprs.append({"file": file_path, "expression": expr, "reason": msg})
        return

    for sig in matching:
        if sig not in nodes:
            nodes[sig] = {"node_type": NodeType.JAVA_METHOD.value,
                          "class": declaring_class, "method": method_name,
                          "methodSignature": sig}
        calls.append({"from": el_key, "to": sig, "edge_info": {"edge_type": "method_call"}})

        if kind in ("action", "ambiguous") and sig not in visited:
            assert_can_answer(cg_data, sig)
            _calltree_build_graph(
                sig, call_graph, pat, set(), visited,
                nodes, calls, callsites, method_lines, "", 0,
                {"visited": 0, "max_depth": 0},
            )
```

Delete: `_entry_sigs_for`, `_candidate_names`, `_graft_action`, `parse_jsps` call, `_actions_from_value`, all `ELAction` usage.

- [ ] **Step 6: Register `el-precompute` as a subcommand in Java `CLI.java`**

Open `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CLI.java` and add `ElPrecompute.class` to the `@Command(subcommands = {...})` annotation, alongside the other commands.

- [ ] **Step 7: Rebuild the Java JAR**

```bash
cd java && mvn package -pl bytecode-cli -am -DskipTests
```
Expected: BUILD SUCCESS.

- [ ] **Step 8: Run the new Python tests**

```bash
cd python && uv run pytest j2ee/jspmap/tests/test_jspmap_el_engine.py -x -v
```
Expected: all 5 tests pass.

- [ ] **Step 9: Run the full jspmap test suite**

```bash
cd python && uv run pytest j2ee/jspmap/tests/ -x -v
```
Expected: all pass. Tests that called `_candidate_names` directly are deleted; tests that called `run()` pass because `run()` accepts `classpath` now and `ElPrecompute` is mocked.

- [ ] **Step 10: Commit**

```bash
cd python && git add org/mojo/tools/j2ee/jspmap/jspmap.py \
  j2ee/jspmap/tests/test_jspmap_el_engine.py \
  j2ee/jspmap/tests/test_jspmap.py \
  j2ee/jspmap/tests/test_jspmap_unresolved.py
git rm org/mojo/tools/j2ee/jspmap/jsp_parser.py \
  j2ee/jspmap/tests/test_jsp_parser.py
git commit -m "feat(jspmap): replace classify_el with ElPrecompute; add --classpath"

cd java && git add bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CLI.java
git commit -m "feat(bytecode-cli): register el-precompute subcommand"
```

---

### Task 5: End-to-end smoke test on a real application

**Files:**
- No new files. Run against the the-corpus-app app already used during the experiment.

**Interfaces:**
- Consumes: the real `bean-registry` + `jspmap --classpath` pipeline against the the-corpus-app corpus app.
- Produces: observable evidence that the new pipeline resolves more EL expressions than the old one and emits correct `kind` labels.

- [ ] **Step 1: Build bean registry for the-corpus-app**

```bash
APP=~/code/corpus/java/<APP_DIR>

cd ~/code/java-bytecode-tools/python
uv run bean-registry \
  --web-xml "$APP/WebContent/WEB-INF/web.xml" \
  --source-roots "$APP/src" \
  --output /tmp/the-corpus-app-beans.json
```

- [ ] **Step 2: Build classpath string**

```bash
python3 -c "
import json
for l in open('~/code/tools/output/out-corpus-java-cg/extra-cp.jsonl'):
    d = json.loads(l)
    if 'bpthe-corpus-app' in d['jar'].lower():
        print(':'.join([
            '~/code/tools/build/jars/' + d['jar'],
            '~/code/tools/build/was85/plugins/com.ibm.ws.jsf.jar',
            '~/code/tools/build/was85/plugins/javax.j2ee.jsf.jar',
            '$APP/WebContent/WEB-INF/lib/VendorComponent.jar',
        ] + d['extra_jars']))
        break
" > /tmp/the-corpus-app-cp.txt
```

- [ ] **Step 3: Run jspmap with real EL engine**

```bash
cd ~/code/java-bytecode-tools/python
uv run jspmap \
  --beans /tmp/the-corpus-app-beans.json \
  --classpath "$(cat /tmp/the-corpus-app-cp.txt)" \
  --call-graph ~/code/tools/output/out-corpus-java-cg/cg/<APP_CG>.json \
  --jsp-dir "$APP/WebContent" \
  --extensions xhtml \
  --on-unresolved skip \
  --output /tmp/jspmap-the-corpus-app-new.json 2>&1 | tail -5
```

- [ ] **Step 4: Verify the output is richer than the old run**

```bash
python3 - << 'EOF'
import json
new = json.loads(open('/tmp/jspmap-the-corpus-app-new.json').read())
el_nodes = {k: v for k, v in new['nodes'].items() if v.get('node_type') == 'el_expression'}
action_count = sum(1 for v in el_nodes.values() if v.get('kind') == 'action')
value_count  = sum(1 for v in el_nodes.values() if v.get('kind') == 'value')
cond_count   = sum(1 for v in el_nodes.values() if v.get('kind') == 'conditional')
chain3plus   = sum(1 for v in el_nodes.values() if len(v.get('chain', [])) >= 3)
print(f"el_expression nodes: {len(el_nodes)}")
print(f"  action:      {action_count}")
print(f"  value:       {value_count}")
print(f"  conditional: {cond_count}")
print(f"  chain 3+:    {chain3plus}")
print(f"total nodes: {len(new['nodes'])}")
print(f"total calls: {len(new['calls'])}")
# Spot-check: wrDetBean[0].ahgMonthsWorked should be a value with 3-step chain
deep = [v for v in el_nodes.values() if len(v.get('chain', [])) == 3]
if deep:
    print(f"\nSample 3-step chain:")
    print(json.dumps(deep[0]['chain'], indent=2))
EOF
```

Expected: `action` and `value` counts are non-zero; `chain 3+` is non-zero (the bracket chains from the experiment); `conditional` is non-zero (ternary expressions). The overall node/call count may differ from the old run but should be comparable or larger.

- [ ] **Step 5: Commit smoke result note (no code change)**

```bash
git commit --allow-empty -m "chore: smoke tested jspmap el-engine on the-corpus-app — chain depth and kind labels verified"
```
