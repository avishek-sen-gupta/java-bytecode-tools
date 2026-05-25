# Usages Endpoint Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add `POST /usages` to the bytecode API server, returning statement-level field read/write or method call-site usages across the scanned project.

**Architecture:** A new `UsagesBuilder` in `bytecode-analysis` scans all project methods using existing SootUp field-ref and invoke patterns from `UsageRowExtractor`/`StmtAnalyzer`. A thin `UsagesHandler` in `bytecode-api` wires the request to the builder. No changes to `StmtAnalyzer` needed.

**Tech Stack:** Java 21, SootUp 2.0, Javalin, JUnit 5, Maven.

---

## File Map

| File | Action | Responsibility |
|------|--------|---------------|
| `bytecode-analysis/src/main/java/tools/bytecode/UsagesBuilder.java` | Create | Scans project classes; field mode + method mode |
| `bytecode-analysis/src/test/java/tools/bytecode/UsagesBuilderTest.java` | Create | Unit tests against test-fixtures classes |
| `bytecode-api/src/main/java/tools/bytecode/api/handlers/UsagesHandler.java` | Create | HTTP handler: validates request, delegates to builder |
| `bytecode-api/src/main/java/tools/bytecode/api/ApiServer.java` | Modify | Register `POST /usages` |

---

### Task 1: `UsagesBuilder` — field mode

**Files:**
- Create: `java/bytecode-analysis/src/main/java/tools/bytecode/UsagesBuilder.java`
- Create: `java/bytecode-analysis/src/test/java/tools/bytecode/UsagesBuilderTest.java`

#### Background

`OrderService` (in test-fixtures) has a private field `repo` of type `OrderRepository`:
- Written once in `<init>` (the constructor)
- Read in `processOrder` (twice: `repo.findById` and `repo.save`) and `orderExists` (once: `repo.findById`)

The SootUp field-ref pattern (from `UsageRowExtractor`):
- Write: `stmt instanceof JAssignStmt` and `assignStmt.getLeftOp() instanceof JInstanceFieldRef`
- Read: `stmt instanceof JAssignStmt` and `assignStmt.getRightOp() instanceof JInstanceFieldRef`
- Static write/read: same but `JStaticFieldRef`

`FieldSignature` (import: `sootup.core.signatures.FieldSignature`) has:
- `.getDeclClassType().getFullyQualifiedName()` → declaring class FQN
- `.getName()` → field name

- [ ] **Step 1: Write the failing test**

File: `java/bytecode-analysis/src/test/java/tools/bytecode/UsagesBuilderTest.java`

```java
package tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;

class UsagesBuilderTest {

  private static final String CP =
      Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();

  @Nested
  class FieldMode {

    private static UsagesBuilder builder;

    @BeforeAll
    static void setUp() {
      builder = new UsagesBuilder(new BytecodeTracer(CP, "com.example.app", null));
    }

    @Test
    @SuppressWarnings("unchecked")
    void findsFieldReadAndWriteUsages() {
      Map<String, Object> result =
          builder.buildForField("com.example.app.OrderService", "repo");

      List<Map<String, Object>> usages = (List<Map<String, Object>>) result.get("usages");
      assertFalse(usages.isEmpty(), "should find at least one usage");

      // constructor writes to repo
      assertTrue(
          usages.stream().anyMatch(u -> "write".equals(u.get("kind"))),
          "should have at least one write");

      // processOrder and orderExists read repo
      assertTrue(
          usages.stream().anyMatch(u -> "read".equals(u.get("kind"))),
          "should have at least one read");
    }

    @Test
    @SuppressWarnings("unchecked")
    void usageRecordHasRequiredFields() {
      Map<String, Object> result =
          builder.buildForField("com.example.app.OrderService", "repo");

      List<Map<String, Object>> usages = (List<Map<String, Object>>) result.get("usages");
      Map<String, Object> first = usages.get(0);

      assertTrue(first.containsKey("class"), "must have class");
      assertTrue(first.containsKey("method"), "must have method");
      assertTrue(first.containsKey("method_signature"), "must have method_signature");
      assertTrue(first.containsKey("line"), "must have line");
      assertTrue(first.containsKey("kind"), "must have kind");
    }

    @Test
    @SuppressWarnings("unchecked")
    void returnsEmptyUsagesForUnknownField() {
      Map<String, Object> result =
          builder.buildForField("com.example.app.OrderService", "nonExistentField");

      List<Map<String, Object>> usages = (List<Map<String, Object>>) result.get("usages");
      assertTrue(usages.isEmpty(), "unknown field should yield no usages");
    }

    @Test
    @SuppressWarnings("unchecked")
    void metadataContainsToolClassAndField() {
      Map<String, Object> result =
          builder.buildForField("com.example.app.OrderService", "repo");

      Map<String, Object> metadata = (Map<String, Object>) result.get("metadata");
      assertEquals("usages", metadata.get("tool"));
      assertEquals("com.example.app.OrderService", metadata.get("class"));
      assertEquals("repo", metadata.get("field"));
    }
  }
}
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd java
mvn test -pl bytecode-analysis -Dtest=UsagesBuilderTest -q 2>&1 | tail -5
```

Expected: compilation failure — `UsagesBuilder` doesn't exist yet.

- [ ] **Step 3: Create `UsagesBuilder` with field mode**

File: `java/bytecode-analysis/src/main/java/tools/bytecode/UsagesBuilder.java`

```java
package tools.bytecode;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import sootup.core.jimple.common.ref.JInstanceFieldRef;
import sootup.core.jimple.common.ref.JStaticFieldRef;
import sootup.core.jimple.common.stmt.JAssignStmt;
import sootup.core.model.SootMethod;
import sootup.core.signatures.FieldSignature;

public class UsagesBuilder {

  private final BytecodeTracer tracer;
  private final StmtAnalyzer analyzer;

  public UsagesBuilder(BytecodeTracer tracer) {
    this.tracer = tracer;
    this.analyzer = new StmtAnalyzer();
  }

  public Map<String, Object> buildForField(String className, String fieldName) {
    List<Map<String, Object>> usages = new ArrayList<>();

    tracer
        .getProjectClasses()
        .forEach(
            cls ->
                cls.getMethods().stream()
                    .filter(SootMethod::hasBody)
                    .forEach(
                        method -> {
                          String callerSig = method.getSignature().toString();
                          String callerClass =
                              method.getDeclaringClassType().getFullyQualifiedName();
                          String callerMethod = method.getName();

                          method
                              .getBody()
                              .getStmtGraph()
                              .getNodes()
                              .forEach(
                                  stmt -> {
                                    if (!(stmt instanceof JAssignStmt assignStmt)) return;
                                    int line = analyzer.stmtLine(stmt);

                                    if (assignStmt.getLeftOp() instanceof JInstanceFieldRef ref
                                        && fieldMatches(
                                            ref.getFieldSignature(), className, fieldName)) {
                                      usages.add(
                                          entry(callerClass, callerMethod, callerSig, line, "write"));
                                    } else if (assignStmt.getLeftOp() instanceof JStaticFieldRef ref
                                        && fieldMatches(
                                            ref.getFieldSignature(), className, fieldName)) {
                                      usages.add(
                                          entry(callerClass, callerMethod, callerSig, line, "write"));
                                    }

                                    if (assignStmt.getRightOp() instanceof JInstanceFieldRef ref
                                        && fieldMatches(
                                            ref.getFieldSignature(), className, fieldName)) {
                                      usages.add(
                                          entry(callerClass, callerMethod, callerSig, line, "read"));
                                    } else if (assignStmt.getRightOp() instanceof JStaticFieldRef ref
                                        && fieldMatches(
                                            ref.getFieldSignature(), className, fieldName)) {
                                      usages.add(
                                          entry(callerClass, callerMethod, callerSig, line, "read"));
                                    }
                                  });
                        }));

    Map<String, Object> metadata = new LinkedHashMap<>();
    metadata.put("tool", "usages");
    metadata.put("class", className);
    metadata.put("field", fieldName);
    return Map.of("usages", usages, "metadata", metadata);
  }

  private boolean fieldMatches(FieldSignature sig, String className, String fieldName) {
    return sig.getDeclClassType().getFullyQualifiedName().equals(className)
        && sig.getName().equals(fieldName);
  }

  private Map<String, Object> entry(
      String cls, String method, String sig, int line, String kind) {
    Map<String, Object> e = new LinkedHashMap<>();
    e.put("class", cls);
    e.put("method", method);
    e.put("method_signature", sig);
    e.put("line", line);
    e.put("kind", kind);
    return e;
  }
}
```

- [ ] **Step 4: Run the test to verify it passes**

```bash
cd java
mvn test -pl bytecode-analysis -Dtest=UsagesBuilderTest#FieldMode -q 2>&1 | tail -5
```

Expected: `BUILD SUCCESS`

- [ ] **Step 5: Commit**

```bash
cd java
git add bytecode-analysis/src/main/java/tools/bytecode/UsagesBuilder.java \
        bytecode-analysis/src/test/java/tools/bytecode/UsagesBuilderTest.java
git commit -m "feat(usages): add UsagesBuilder field mode"
```

---

### Task 2: `UsagesBuilder` — method mode

**Files:**
- Modify: `java/bytecode-analysis/src/main/java/tools/bytecode/UsagesBuilder.java`
- Modify: `java/bytecode-analysis/src/test/java/tools/bytecode/UsagesBuilderTest.java`

#### Background

`StmtAnalyzer.extractInvoke(stmt)` returns `Optional<AbstractInvokeExpr>`. The method signature is accessed via `invoke.getMethodSignature()`, which has:
- `.getDeclClassType().getFullyQualifiedName()` → declaring class FQN
- `.getName()` → method name

`OrderRepository.findById` is called from both `OrderService.processOrder` and `OrderService.orderExists` — a good multi-caller test.

- [ ] **Step 1: Add failing test for method mode**

Add this `@Nested` class inside `UsagesBuilderTest`:

```java
@Nested
class MethodMode {

  private static UsagesBuilder builder;

  @BeforeAll
  static void setUp() {
    builder = new UsagesBuilder(new BytecodeTracer(CP, "com.example.app", null));
  }

  @Test
  @SuppressWarnings("unchecked")
  void findsCallSitesOfMethod() {
    Map<String, Object> result =
        builder.buildForMethod("com.example.app.OrderRepository", "findById");

    List<Map<String, Object>> usages = (List<Map<String, Object>>) result.get("usages");
    assertFalse(usages.isEmpty(), "findById should have callers");

    // processOrder and orderExists both call findById
    assertTrue(
        usages.stream().anyMatch(u -> "processOrder".equals(u.get("method"))),
        "processOrder must appear");
    assertTrue(
        usages.stream().anyMatch(u -> "orderExists".equals(u.get("method"))),
        "orderExists must appear");
  }

  @Test
  @SuppressWarnings("unchecked")
  void allUsagesHaveKindInvoke() {
    Map<String, Object> result =
        builder.buildForMethod("com.example.app.OrderRepository", "findById");

    List<Map<String, Object>> usages = (List<Map<String, Object>>) result.get("usages");
    assertTrue(
        usages.stream().allMatch(u -> "invoke".equals(u.get("kind"))),
        "all method usages must have kind=invoke");
  }

  @Test
  @SuppressWarnings("unchecked")
  void returnsEmptyUsagesForUnknownMethod() {
    Map<String, Object> result =
        builder.buildForMethod("com.example.app.OrderRepository", "nonExistentMethod");

    List<Map<String, Object>> usages = (List<Map<String, Object>>) result.get("usages");
    assertTrue(usages.isEmpty(), "unknown method should yield no usages");
  }

  @Test
  @SuppressWarnings("unchecked")
  void metadataContainsToolClassAndMethod() {
    Map<String, Object> result =
        builder.buildForMethod("com.example.app.OrderRepository", "findById");

    Map<String, Object> metadata = (Map<String, Object>) result.get("metadata");
    assertEquals("usages", metadata.get("tool"));
    assertEquals("com.example.app.OrderRepository", metadata.get("class"));
    assertEquals("findById", metadata.get("method"));
  }
}
```

- [ ] **Step 2: Run the test to verify it fails**

```bash
cd java
mvn test -pl bytecode-analysis -Dtest="UsagesBuilderTest#MethodMode" -q 2>&1 | tail -5
```

Expected: compilation failure — `buildForMethod` doesn't exist yet.

- [ ] **Step 3: Add `buildForMethod` to `UsagesBuilder`**

Add this method to `UsagesBuilder` (after `buildForField`):

```java
public Map<String, Object> buildForMethod(String className, String methodName) {
  List<Map<String, Object>> usages = new ArrayList<>();

  tracer
      .getProjectClasses()
      .forEach(
          cls ->
              cls.getMethods().stream()
                  .filter(SootMethod::hasBody)
                  .forEach(
                      method -> {
                        String callerSig = method.getSignature().toString();
                        String callerClass =
                            method.getDeclaringClassType().getFullyQualifiedName();
                        String callerMethod = method.getName();

                        method
                            .getBody()
                            .getStmtGraph()
                            .getNodes()
                            .forEach(
                                stmt -> {
                                  int line = analyzer.stmtLine(stmt);
                                  analyzer
                                      .extractInvoke(stmt)
                                      .ifPresent(
                                          invoke -> {
                                            var sig = invoke.getMethodSignature();
                                            if (sig.getDeclClassType()
                                                    .getFullyQualifiedName()
                                                    .equals(className)
                                                && sig.getName().equals(methodName)) {
                                              usages.add(
                                                  entry(
                                                      callerClass,
                                                      callerMethod,
                                                      callerSig,
                                                      line,
                                                      "invoke"));
                                            }
                                          });
                                });
                      }));

  Map<String, Object> metadata = new LinkedHashMap<>();
  metadata.put("tool", "usages");
  metadata.put("class", className);
  metadata.put("method", methodName);
  return Map.of("usages", usages, "metadata", metadata);
}
```

- [ ] **Step 4: Run all `UsagesBuilderTest` tests**

```bash
cd java
mvn test -pl bytecode-analysis -Dtest=UsagesBuilderTest -q 2>&1 | tail -5
```

Expected: `BUILD SUCCESS`

- [ ] **Step 5: Commit**

```bash
cd java
git add bytecode-analysis/src/main/java/tools/bytecode/UsagesBuilder.java \
        bytecode-analysis/src/test/java/tools/bytecode/UsagesBuilderTest.java
git commit -m "feat(usages): add UsagesBuilder method mode"
```

---

### Task 3: `UsagesHandler` + `ApiServer` registration

**Files:**
- Create: `java/bytecode-api/src/main/java/tools/bytecode/api/handlers/UsagesHandler.java`
- Modify: `java/bytecode-api/src/main/java/tools/bytecode/api/ApiServer.java`

#### Background

All existing handlers follow this shape (see `RevCallTreeHandler`):
- Inner `record` for request deserialization with `@JsonProperty` for snake_case fields
- Constructor takes `AnalysisContext`
- `handle()` validates then delegates to a builder, returns `ctx.json(result)`

The `AnalysisContext` record exposes `tracer()`. `ApiServer.create()` chains `.post(...)` calls.

- [ ] **Step 1: Create `UsagesHandler`**

File: `java/bytecode-api/src/main/java/tools/bytecode/api/handlers/UsagesHandler.java`

```java
package tools.bytecode.api.handlers;

import com.fasterxml.jackson.annotation.JsonProperty;
import io.javalin.http.Context;
import io.javalin.http.Handler;
import java.util.Map;
import org.jetbrains.annotations.NotNull;
import tools.bytecode.UsagesBuilder;
import tools.bytecode.api.AnalysisContext;

public class UsagesHandler implements Handler {

  record UsagesRequest(
      @JsonProperty("class") String className,
      String field,
      String method) {}

  private final AnalysisContext context;

  public UsagesHandler(AnalysisContext context) {
    this.context = context;
  }

  @Override
  public void handle(@NotNull Context ctx) throws Exception {
    UsagesRequest req = ctx.bodyAsClass(UsagesRequest.class);

    if (req.className() == null) {
      ctx.status(400).json(Map.of("error", "class is required"));
      return;
    }
    boolean hasField = req.field() != null;
    boolean hasMethod = req.method() != null;
    if (hasField == hasMethod) {
      ctx.status(400).json(Map.of("error", "exactly one of 'field' or 'method' must be provided"));
      return;
    }

    var builder = new UsagesBuilder(context.tracer());
    var result =
        hasField
            ? builder.buildForField(req.className(), req.field())
            : builder.buildForMethod(req.className(), req.method());

    ctx.json(result);
  }
}
```

- [ ] **Step 2: Register the endpoint in `ApiServer`**

File: `java/bytecode-api/src/main/java/tools/bytecode/api/ApiServer.java`

Change:
```java
    return Javalin.create(cfg -> cfg.jsonMapper(new JavalinJackson(MAPPER, true)))
        .post("/ftrace", new FtraceHandler(context))
        .post("/fw-calltree", new FwCallTreeHandler(context))
        .post("/rev-calltree", new RevCallTreeHandler(context))
        .post("/ddg-var", new DdgVarHandler(context))
        .post("/reaching-conditions", new ReachingConditionsHandler(context));
```

To:
```java
    return Javalin.create(cfg -> cfg.jsonMapper(new JavalinJackson(MAPPER, true)))
        .post("/ftrace", new FtraceHandler(context))
        .post("/fw-calltree", new FwCallTreeHandler(context))
        .post("/rev-calltree", new RevCallTreeHandler(context))
        .post("/ddg-var", new DdgVarHandler(context))
        .post("/reaching-conditions", new ReachingConditionsHandler(context))
        .post("/usages", new UsagesHandler(context));
```

- [ ] **Step 3: Build the full project**

```bash
cd java
mvn -q package -DskipTests 2>&1 | tail -10
```

Expected: `BUILD SUCCESS`

- [ ] **Step 4: Run full test suite**

```bash
cd java
mvn test -q 2>&1 | tail -10
```

Expected: `BUILD SUCCESS`, no failures.

- [ ] **Step 5: Commit**

```bash
cd java
git add bytecode-api/src/main/java/tools/bytecode/api/handlers/UsagesHandler.java \
        bytecode-api/src/main/java/tools/bytecode/api/ApiServer.java
git commit -m "feat(usages): add POST /usages endpoint"
```
