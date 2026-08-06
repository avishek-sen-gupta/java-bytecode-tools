# Agent Call Hook Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let a user-supplied class, named by a system property and resolved by method shape rather
than by type, observe selected call sites in instrumented classes and append its own records to the
agent's NDJSON stream.

**Architecture:** Selection happens at transform time (`interestedIn`, once per `INVOKE*`
instruction while weaving); observation happens at runtime (`onCall`, only at accepted sites). Woven
bytecode calls `LoggingAgent.onCallHook(...)` via `INVOKESTATIC` and the agent dispatches to the
hook, so the instrumented class never references the hook type and no class-loader visibility
problem arises.

**Tech Stack:** Java 21, ASM 9 (`org.objectweb.asm`), JUnit 5 (`junit-jupiter`), Maven. The agent
has no dependencies beyond ASM and must not gain any.

**Spec:** `docs/superpowers/specs/2026-08-06-agent-call-hook-design.md`

## Global Constraints

- Module is standalone: all commands run from `logging-agent/`. There is no aggregator POM.
- The agent may not gain dependencies. JSON is built with the existing hand-rolled `JsonEvent`
  builder and `jsonStr` escaper — do not add Jackson/Gson.
- `LoggingAgent.onCallHook` **must** be `public static`: woven bytecode can only `INVOKESTATIC`.
  This is the one sanctioned exception to the project's no-static-methods rule, and it exists
  already for `logCallSite`, `logEnter`, `logLine` and the rest. Everything the dispatcher delegates
  to is instance code.
- Null-object pattern throughout. No `null` checks, no `Optional`. An unconfigured hook is a
  `NoCallHook` instance, never `null`.
- Hook fields are emitted in **sorted key order**. A user's `Map` is typically a `HashMap` whose
  iteration order is unspecified; unsorted output makes assertions flaky and diffs unstable.
- The receiver is excluded from `args`: `args.length == Type.getArgumentTypes(descriptor).length`
  and `args[i]` is parameter *i*.
- Scratch local slots for the hook capture start at **600**. Mode 1's existing multi-arg path uses
  base 500 (`LoggingAgent.java:900`); the two must not overlap because both can fire on one
  instruction.
- Formatting is google-java-format via pre-commit hook. Never commit with `--no-verify`.

## File Structure

- `src/main/java/tools/bytecode/agent/CallHookBinding.java` — **create.** The interface the agent
  calls; its two implementations get their own files.
- `src/main/java/tools/bytecode/agent/NoCallHook.java` — **create.** Inert null object.
- `src/main/java/tools/bytecode/agent/ReflectiveCallHook.java` — **create.** Duck-typed resolution
  of a user class by method shape, plus delegation.
- `src/main/java/tools/bytecode/agent/LoggingAgent.java` — **modify.** New constants, `HOOK` field,
  `onCallHook` dispatcher, `JsonEvent.obj`, weaving in `LoggingMethodVisitor.visitMethodInsn`,
  binding threaded through `LoggingClassVisitor`, `premain` wiring and banner.
- `src/test/java/tools/bytecode/agent/FixtureLoader.java` — **create** by extracting the private
  nested class currently at `SwitchInstrumentationTest.java:328-350`, so two tests can share it.
- `src/test/java/tools/bytecode/agent/SwitchInstrumentationTest.java` — **modify.** Drop the nested
  loader, use the extracted one; update the `LoggingClassVisitor` constructor call.
- `src/test/java/tools/bytecode/agent/fixtures/HookBase.java` — **create.** Un-instrumented base.
- `src/test/java/tools/bytecode/agent/fixtures/HookFixture.java` — **create.** Instrumented subclass
  whose body invokes the base's method.
- `src/test/java/tools/bytecode/agent/fixtures/RecordingHook.java` — **create.** Well-shaped hook.
- `src/test/java/tools/bytecode/agent/fixtures/MisshapenHook.java` — **create.** Wrong signature.
- `src/test/java/tools/bytecode/agent/ReflectiveCallHookTest.java` — **create.**
- `src/test/java/tools/bytecode/agent/CallHookEmissionTest.java` — **create.**
- `src/test/java/tools/bytecode/agent/CallHookInstrumentationTest.java` — **create.**
- `docs/tools/logging-agent.md` — **modify.** This is the agent's user-facing doc; the repo README
  only links to it and needs no change. The E2E suite (`test-fixtures/run-e2e.sh`) does **not**
  exercise the agent, so there is no E2E file to touch.

---

### Task 1: Duck-typed hook binding

**Files:**
- Create: `src/main/java/tools/bytecode/agent/CallHookBinding.java`
- Create: `src/main/java/tools/bytecode/agent/NoCallHook.java`
- Create: `src/main/java/tools/bytecode/agent/ReflectiveCallHook.java`
- Create: `src/test/java/tools/bytecode/agent/fixtures/RecordingHook.java`
- Create: `src/test/java/tools/bytecode/agent/fixtures/MisshapenHook.java`
- Test: `src/test/java/tools/bytecode/agent/ReflectiveCallHookTest.java`

**Interfaces:**
- Consumes: nothing.
- Produces: `interface CallHookBinding { boolean interestedIn(String owner, String name, String descriptor); Map<String,String> onCall(String owner, String name, String descriptor, Object[] args); }`;
  `class NoCallHook implements CallHookBinding` with a no-arg constructor;
  `class ReflectiveCallHook implements CallHookBinding` with constructor `ReflectiveCallHook(String className)`.

- [ ] **Step 1: Write the hook fixtures**

`src/test/java/tools/bytecode/agent/fixtures/RecordingHook.java`:

```java
package tools.bytecode.agent.fixtures;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * A well-shaped hook: no interface, no agent import — resolved purely by method shape.
 *
 * <p>Accepts calls to a method named {@code record} and reports its arguments. Emits nothing for a
 * call whose first argument is 0, which is how the "empty map emits nothing" path is exercised.
 */
public class RecordingHook {

  public boolean interestedIn(String owner, String name, String descriptor) {
    return name.equals("record");
  }

  public Map<String, String> onCall(String owner, String name, String descriptor, Object[] args) {
    if (args[0].equals(0)) {
      return Map.of();
    }
    Map<String, String> fields = new LinkedHashMap<>();
    fields.put("id", String.valueOf(args[0]));
    fields.put("label", String.valueOf(args[1]));
    fields.put("size", String.valueOf(args[2]));
    fields.put("argc", String.valueOf(args.length));
    return fields;
  }
}
```

`src/test/java/tools/bytecode/agent/fixtures/MisshapenHook.java`:

```java
package tools.bytecode.agent.fixtures;

import java.util.Map;

/** Wrong shape: {@code onCall} is missing its {@code Object[]} parameter. */
public class MisshapenHook {

  public boolean interestedIn(String owner, String name, String descriptor) {
    return true;
  }

  public Map<String, String> onCall(String owner, String name, String descriptor) {
    return Map.of();
  }
}
```

- [ ] **Step 2: Write the failing test**

`src/test/java/tools/bytecode/agent/ReflectiveCallHookTest.java`:

```java
package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Map;
import org.junit.jupiter.api.Test;

class ReflectiveCallHookTest {

  private static final String RECORDING = "tools.bytecode.agent.fixtures.RecordingHook";
  private static final String MISSHAPEN = "tools.bytecode.agent.fixtures.MisshapenHook";

  @Test
  void resolves_a_hook_by_method_shape_and_delegates_both_calls() {
    CallHookBinding binding = new ReflectiveCallHook(RECORDING);

    assertTrue(binding.interestedIn("com/example/B", "record", "(ILjava/lang/String;J)V"));
    assertFalse(binding.interestedIn("com/example/B", "other", "(ILjava/lang/String;J)V"));
    assertEquals(
        Map.of("id", "7", "label", "abc", "size", "99", "argc", "3"),
        binding.onCall("com/example/B", "record", "(ILjava/lang/String;J)V",
            new Object[] {7, "abc", 99L}));
  }

  @Test
  void an_inert_binding_accepts_nothing_and_emits_nothing() {
    CallHookBinding binding = new NoCallHook();

    assertFalse(binding.interestedIn("com/example/B", "record", "()V"));
    assertEquals(Map.of(), binding.onCall("com/example/B", "record", "()V", new Object[0]));
  }

  @Test
  void a_missing_class_names_the_property_that_configured_it() {
    IllegalStateException e =
        assertThrows(IllegalStateException.class, () -> new ReflectiveCallHook("com.nope.Absent"));

    assertTrue(e.getMessage().contains("com.nope.Absent"), e.getMessage());
    assertTrue(e.getMessage().contains("logging.agent.hook"), e.getMessage());
  }

  @Test
  void a_wrong_signature_names_the_expected_shape() {
    IllegalStateException e =
        assertThrows(IllegalStateException.class, () -> new ReflectiveCallHook(MISSHAPEN));

    assertTrue(e.getMessage().contains("onCall"), e.getMessage());
    assertTrue(
        e.getMessage()
            .contains(
                "Map<String,String> onCall(String owner, String name, String descriptor,"
                    + " Object[] args)"),
        e.getMessage());
  }

  @Test
  void an_exception_thrown_by_the_hook_propagates_unwrapped() {
    CallHookBinding binding = new ReflectiveCallHook(RECORDING);

    // RecordingHook.onCall reads args[0]; an empty array makes it throw.
    assertThrows(
        ArrayIndexOutOfBoundsException.class,
        () -> binding.onCall("com/example/B", "record", "()V", new Object[0]));
  }
}
```

- [ ] **Step 3: Run the test to verify it fails**

Run: `cd logging-agent && mvn -q test -Dtest=ReflectiveCallHookTest`
Expected: compilation failure — `cannot find symbol: class CallHookBinding`.

- [ ] **Step 4: Write the interface and the null object**

`src/main/java/tools/bytecode/agent/CallHookBinding.java`:

```java
package tools.bytecode.agent;

import java.util.Map;

/**
 * The agent's view of a user-supplied call hook.
 *
 * <p>{@code interestedIn} runs at transform time, once per {@code INVOKE*} instruction visited while
 * weaving a class; returning true causes the argument-capture sequence to be woven at that site.
 * {@code onCall} runs at runtime, only at accepted sites, and an empty map emits nothing.
 */
public interface CallHookBinding {

  boolean interestedIn(String owner, String name, String descriptor);

  Map<String, String> onCall(String owner, String name, String descriptor, Object[] args);
}
```

`src/main/java/tools/bytecode/agent/NoCallHook.java`:

```java
package tools.bytecode.agent;

import java.util.Map;

/** The binding in force when -Dlogging.agent.hook is unset: nothing is woven, nothing is emitted. */
public final class NoCallHook implements CallHookBinding {

  @Override
  public boolean interestedIn(String owner, String name, String descriptor) {
    return false;
  }

  @Override
  public Map<String, String> onCall(String owner, String name, String descriptor, Object[] args) {
    return Map.of();
  }
}
```

- [ ] **Step 5: Write the reflective binding**

`src/main/java/tools/bytecode/agent/ReflectiveCallHook.java`:

```java
package tools.bytecode.agent;

import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.Map;

/**
 * Binds a user class by method shape rather than by type, so the hook needs no compile-time
 * knowledge of the agent and the application's build is untouched.
 *
 * <p>Resolution happens once, in premain. A missing class, a missing no-arg constructor, or either
 * method absent with the exact signature aborts the JVM rather than degrading silently.
 */
public final class ReflectiveCallHook implements CallHookBinding {

  private static final String EXPECTED_SHAPE =
      "expected exactly:\n"
          + "  public boolean interestedIn(String owner, String name, String descriptor)\n"
          + "  public Map<String,String> onCall(String owner, String name, String descriptor,"
          + " Object[] args)";

  private final Object hook;
  private final Method interestedIn;
  private final Method onCall;

  public ReflectiveCallHook(String className) {
    Class<?> type = load(className);
    this.hook = instantiate(type, className);
    this.interestedIn =
        method(type, className, "interestedIn", String.class, String.class, String.class);
    this.onCall =
        method(type, className, "onCall", String.class, String.class, String.class, Object[].class);
  }

  @Override
  public boolean interestedIn(String owner, String name, String descriptor) {
    return (boolean) invoke(interestedIn, owner, name, descriptor);
  }

  @Override
  @SuppressWarnings("unchecked")
  public Map<String, String> onCall(
      String owner, String name, String descriptor, Object[] args) {
    return (Map<String, String>) invoke(onCall, owner, name, descriptor, args);
  }

  private Class<?> load(String className) {
    try {
      return Class.forName(className, true, ClassLoader.getSystemClassLoader());
    } catch (ClassNotFoundException e) {
      throw new IllegalStateException(
          "logging.agent.hook=" + className + " is not on the system classpath");
    }
  }

  private Object instantiate(Class<?> type, String className) {
    try {
      return type.getDeclaredConstructor().newInstance();
    } catch (ReflectiveOperationException e) {
      throw new IllegalStateException(
          "logging.agent.hook=" + className + " needs a public no-arg constructor", e);
    }
  }

  private Method method(Class<?> type, String className, String name, Class<?>... params) {
    try {
      return type.getMethod(name, params);
    } catch (NoSuchMethodException e) {
      throw new IllegalStateException(
          "logging.agent.hook=" + className + " has no usable " + name + " — " + EXPECTED_SHAPE);
    }
  }

  /**
   * Unwraps InvocationTargetException so a hook's own failure surfaces as itself. A hook that
   * swallowed or disguised its exceptions would let conclusions be drawn from an event stream with
   * unmarked holes in it.
   */
  private Object invoke(Method method, Object... args) {
    try {
      return method.invoke(hook, args);
    } catch (InvocationTargetException e) {
      Throwable cause = e.getCause();
      if (cause instanceof RuntimeException runtime) {
        throw runtime;
      }
      if (cause instanceof Error error) {
        throw error;
      }
      throw new IllegalStateException(cause);
    } catch (IllegalAccessException e) {
      throw new IllegalStateException(e);
    }
  }
}
```

- [ ] **Step 6: Run the test to verify it passes**

Run: `cd logging-agent && mvn -q test -Dtest=ReflectiveCallHookTest`
Expected: PASS, 5 tests.

- [ ] **Step 7: Commit**

```bash
git add logging-agent/src/main/java/tools/bytecode/agent/CallHookBinding.java \
        logging-agent/src/main/java/tools/bytecode/agent/NoCallHook.java \
        logging-agent/src/main/java/tools/bytecode/agent/ReflectiveCallHook.java \
        logging-agent/src/test/java/tools/bytecode/agent/ReflectiveCallHookTest.java \
        logging-agent/src/test/java/tools/bytecode/agent/fixtures/RecordingHook.java \
        logging-agent/src/test/java/tools/bytecode/agent/fixtures/MisshapenHook.java
git commit -m "feat(agent): duck-typed call hook binding"
```

---

### Task 2: Runtime dispatcher and event emission

**Files:**
- Modify: `src/main/java/tools/bytecode/agent/LoggingAgent.java` (constants block near line 137;
  `JsonEvent` class near line 617; new dispatcher beside `logCallSite` at line 360)
- Test: `src/test/java/tools/bytecode/agent/CallHookEmissionTest.java` (create)

**Interfaces:**
- Consumes: `CallHookBinding`, `NoCallHook` from Task 1.
- Produces: package-private field `static CallHookBinding HOOK = new NoCallHook();` on
  `LoggingAgent`; `public static void onCallHook(String owner, String name, String descriptor,
  Object[] args, String location, int line)`; `JsonEvent.obj(String key, Map<String,String> fields)`.

- [ ] **Step 1: Write the failing test**

`src/test/java/tools/bytecode/agent/CallHookEmissionTest.java`:

```java
package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/** The dispatcher in isolation: the hook's map in, an agent-framed event out. */
class CallHookEmissionTest {

  private PrintStream realErr;
  private ByteArrayOutputStream captured;

  @BeforeEach
  void setUp() {
    LoggingAgent.DEPTH.set(2);
    realErr = System.err;
    captured = new ByteArrayOutputStream();
    System.setErr(new PrintStream(captured, true, StandardCharsets.UTF_8));
  }

  @AfterEach
  void tearDown() {
    System.setErr(realErr);
    System.clearProperty("logging.agent.json");
    LoggingAgent.HOOK = new NoCallHook();
    LoggingAgent.DEPTH.set(0);
  }

  @Test
  void json_mode_nests_the_hook_fields_under_h_inside_the_agent_envelope() {
    System.setProperty("logging.agent.json", "true");
    LoggingAgent.HOOK = fixedFields();

    LoggingAgent.onCallHook(
        "com/example/B", "foo", "()V", new Object[0], "com.example.C::doWork", 88);

    assertEquals(
        List.of(
            "[J] {\"t\":\"hook\",\"cls\":\"com.example.C\",\"m\":\"doWork\",\"l\":88,"
                + "\"depth\":2,\"target\":\"com/example/B.foo\","
                + "\"h\":{\"rows\":\"3\",\"sql\":\"SELECT \\\"x\\\"\"}}"),
        stderrLines());
  }

  @Test
  void text_mode_writes_the_fields_flat_in_sorted_order() {
    LoggingAgent.HOOK = fixedFields();

    LoggingAgent.onCallHook(
        "com/example/B", "foo", "()V", new Object[0], "com.example.C::doWork", 88);

    assertEquals(
        List.of("[Hook] com.example.C::doWork:88 target=com/example/B.foo rows=3 sql=SELECT \"x\""),
        stderrLines());
  }

  @Test
  void an_empty_map_emits_nothing() {
    System.setProperty("logging.agent.json", "true");
    LoggingAgent.HOOK = new NoCallHook();

    LoggingAgent.onCallHook(
        "com/example/B", "foo", "()V", new Object[0], "com.example.C::doWork", 88);

    assertEquals(List.of(), stderrLines());
  }

  /**
   * Insertion order is deliberately the reverse of sorted order: a pass-through implementation
   * would emit sql before rows and fail both assertions above.
   */
  private CallHookBinding fixedFields() {
    Map<String, String> fields = new LinkedHashMap<>();
    fields.put("sql", "SELECT \"x\"");
    fields.put("rows", "3");
    return new CallHookBinding() {
      @Override
      public boolean interestedIn(String owner, String name, String descriptor) {
        return true;
      }

      @Override
      public Map<String, String> onCall(
          String owner, String name, String descriptor, Object[] args) {
        return fields;
      }
    };
  }

  private List<String> stderrLines() {
    String out = captured.toString(StandardCharsets.UTF_8);
    return out.isEmpty() ? List.of() : Arrays.asList(out.split("\\R"));
  }
}
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd logging-agent && mvn -q test -Dtest=CallHookEmissionTest`
Expected: compilation failure — `cannot find symbol: variable HOOK`.

- [ ] **Step 3: Add the constants**

In `LoggingAgent.java`, in the system-property block (after `PROP_JFR_JSON`, around line 138):

```java
    private static final String PROP_HOOK        = "logging.agent.hook";
```

In the JSON event-type block (after `T_SQL`):

```java
    private static final String T_HOOK   = "hook";
```

In the JSON field-name block (after `F_SUBJECT`):

```java
    private static final String F_TARGET = "target";
    private static final String F_H      = "h";
```

- [ ] **Step 4: Add the HOOK field**

In `LoggingAgent.java`, immediately after the `DEPTH` declaration (around line 175):

```java
    /**
     * The active call hook. Replaced in premain when -Dlogging.agent.hook is set; otherwise inert.
     * Static because woven bytecode reaches it only through the static onCallHook dispatcher.
     */
    static volatile CallHookBinding HOOK = new NoCallHook();
```

- [ ] **Step 5: Add JsonEvent.obj**

In the `JsonEvent` class, after the `bool` method (around line 634):

```java
        /** A nested object of hook-supplied fields, keys sorted so output is deterministic. */
        JsonEvent obj(String key, Map<String, String> fields) {
            sb.append(",").append(jsonStr(key)).append(":{");
            String separator = "";
            for (String k : new java.util.TreeSet<>(fields.keySet())) {
                sb.append(separator).append(jsonStr(k)).append(":").append(jsonStr(fields.get(k)));
                separator = ",";
            }
            sb.append("}");
            return this;
        }
```

- [ ] **Step 6: Add the dispatcher**

In `LoggingAgent.java`, immediately after `logCallSite` (around line 368):

```java
    /**
     * Call-hook probe: woven at call sites the hook accepted at transform time. The args array holds
     * the resolved arguments only, boxed, in descriptor order — the receiver is excluded, so
     * args[i] is parameter i.
     *
     * <p>An exception thrown by the hook propagates into the traced application. A hook that
     * silently swallowed failures would let conclusions be drawn from a stream with unmarked holes.
     */
    public static void onCallHook(String owner, String name, String descriptor,
                                  Object[] args, String location, int line) {
        guarded(() -> {
            Map<String, String> fields = HOOK.onCall(owner, name, descriptor, args);
            if (fields.isEmpty()) return;
            String target = owner + "." + name;
            if (Boolean.getBoolean(PROP_JSON)) {
                jsonEvent(T_HOOK, location, line)
                        .num(F_DEPTH, DEPTH.get())
                        .str(F_TARGET, target)
                        .obj(F_H, fields)
                        .emit();
            } else {
                out().println("[Hook] " + location + ":" + line + " target=" + target
                        + " " + flatten(fields));
            }
        });
    }

    /** Hook fields as "k=v k=v", keys sorted to match the JSON form. */
    private static String flatten(Map<String, String> fields) {
        return new java.util.TreeSet<>(fields.keySet()).stream()
                .map(k -> k + "=" + fields.get(k))
                .collect(java.util.stream.Collectors.joining(" "));
    }
```

- [ ] **Step 7: Run the test to verify it passes**

Run: `cd logging-agent && mvn -q test -Dtest=CallHookEmissionTest`
Expected: PASS, 3 tests.

- [ ] **Step 8: Run the whole suite**

Run: `cd logging-agent && mvn -q test`
Expected: PASS, no regressions.

- [ ] **Step 9: Commit**

```bash
git add logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java \
        logging-agent/src/test/java/tools/bytecode/agent/CallHookEmissionTest.java
git commit -m "feat(agent): call-hook dispatcher and event emission"
```

---

### Task 3: Call-site weaving

**Files:**
- Modify: `src/main/java/tools/bytecode/agent/LoggingAgent.java` (`LoggingClassVisitor` constructor
  at line 698, `visitMethod` at line 713, `LoggingMethodVisitor` constructor at line 738,
  `visitMethodInsn` at line 882)
- Create: `src/test/java/tools/bytecode/agent/FixtureLoader.java`
- Modify: `src/test/java/tools/bytecode/agent/SwitchInstrumentationTest.java` (remove nested loader
  at lines 328-350, update the visitor construction at line 253)
- Create: `src/test/java/tools/bytecode/agent/fixtures/HookBase.java`
- Create: `src/test/java/tools/bytecode/agent/fixtures/HookFixture.java`
- Test: `src/test/java/tools/bytecode/agent/CallHookInstrumentationTest.java`

**Interfaces:**
- Consumes: `CallHookBinding` (Task 1), `LoggingAgent.HOOK` and `LoggingAgent.onCallHook` (Task 2).
- Produces: `LoggingClassVisitor(ClassWriter cw, Set<String> targetMethods, CallHookBinding hook)`
  — the two-argument constructor is **replaced**, not overloaded; every call site updates.

- [ ] **Step 1: Write the fixtures**

`src/test/java/tools/bytecode/agent/fixtures/HookBase.java`:

```java
package tools.bytecode.agent.fixtures;

/** The un-instrumented base. Never transformed; only its call sites in HookFixture are. */
public class HookBase {

  public String record(int id, String label, long size) {
    return label + ":" + id + ":" + size;
  }
}
```

`src/test/java/tools/bytecode/agent/fixtures/HookFixture.java`:

```java
package tools.bytecode.agent.fixtures;

/**
 * Instrumented subclass. Loaded as raw bytes and transformed in-process; HookBase is resolved
 * through the parent loader and stays untouched, mirroring a base class outside the traced prefix.
 *
 * <p>{@code viaBaseType} qualifies the call with a variable typed as the base, so javac is obliged
 * to emit {@code HookBase} as the instruction's owner. {@code viaImplicitThis} leaves the call
 * unqualified; which owner javac picks there is a compiler detail the test pins rather than assumes.
 */
public class HookFixture extends HookBase {

  public String viaBaseType(int id, String label, long size) {
    HookBase base = this;
    return base.record(id, label, size);
  }

  public String viaImplicitThis(int id, String label, long size) {
    return record(id, label, size);
  }
}
```

- [ ] **Step 2: Extract FixtureLoader**

Create `src/test/java/tools/bytecode/agent/FixtureLoader.java` with the body currently nested in
`SwitchInstrumentationTest`:

```java
package tools.bytecode.agent;

/**
 * Child-first for one named class only: the target is defined from the transformed bytes, and
 * everything else — including an instrumented class's superclass — delegates to the parent, so the
 * parent never loads an uninstrumented copy of the target.
 */
final class FixtureLoader extends ClassLoader {

  private final String target;
  private final byte[] bytes;

  FixtureLoader(ClassLoader parent, String target, byte[] bytes) {
    super(parent);
    this.target = target;
    this.bytes = bytes;
  }

  @Override
  protected Class<?> loadClass(String name, boolean resolve) throws ClassNotFoundException {
    if (!name.equals(target)) {
      return super.loadClass(name, resolve);
    }
    Class<?> loaded = findLoadedClass(name);
    Class<?> c = loaded != null ? loaded : defineClass(name, bytes, 0, bytes.length);
    if (resolve) {
      resolveClass(c);
    }
    return c;
  }
}
```

Then delete lines 328-350 of `SwitchInstrumentationTest.java` (the `private static final class
FixtureLoader` block). The call site at line 253 already reads `new FixtureLoader(...)` and needs no
change beyond the constructor update in Step 3.

- [ ] **Step 3: Write the failing test**

`src/test/java/tools/bytecode/agent/CallHookInstrumentationTest.java`:

```java
package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.PrintStream;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;

/**
 * End-to-end: real javac output for a subclass whose base is never instrumented, run through the
 * agent's own visitor, loaded, invoked, and asserted on the events actually written to stderr.
 */
class CallHookInstrumentationTest {

  private static final String FIXTURE = "tools.bytecode.agent.fixtures.HookFixture";
  private static final String FIXTURE_RESOURCE = FIXTURE.replace('.', '/') + ".class";
  private static final String BASE = "tools/bytecode/agent/fixtures/HookBase";
  private static final String RECORDING = "tools.bytecode.agent.fixtures.RecordingHook";

  /** Source line of `base.record(...)` in HookFixture.viaBaseType. */
  private static final int VIA_BASE_TYPE_LINE = 16;

  private PrintStream realErr;
  private ByteArrayOutputStream captured;

  @BeforeEach
  void setUp() {
    LoggingAgent.DEPTH.set(0);
    realErr = System.err;
    captured = new ByteArrayOutputStream();
    System.setErr(new PrintStream(captured, true, StandardCharsets.UTF_8));
  }

  @AfterEach
  void tearDown() {
    System.setErr(realErr);
    System.clearProperty("logging.agent.json");
    LoggingAgent.HOOK = new NoCallHook();
    LoggingAgent.DEPTH.set(0);
  }

  @Test
  void the_woven_capture_leaves_the_original_call_unchanged() throws Exception {
    CallHookBinding hook = new ReflectiveCallHook(RECORDING);
    LoggingAgent.HOOK = hook;

    Class<?> fixture = instrumentedFixture(hook);

    assertEquals("abc:7:99", invoke(fixture, "viaBaseType", 7, "abc", 99L));
    assertEquals("abc:7:99", invoke(fixture, "viaImplicitThis", 7, "abc", 99L));
  }

  @Test
  void reports_the_resolved_arguments_of_the_intercepted_call() throws Exception {
    System.setProperty("logging.agent.json", "true");
    CallHookBinding hook = new ReflectiveCallHook(RECORDING);
    LoggingAgent.HOOK = hook;

    invoke(instrumentedFixture(hook), "viaBaseType", 7, "abc", 99L);

    assertEquals(
        List.of(
            "{\"t\":\"hook\",\"cls\":\""
                + FIXTURE
                + "\",\"m\":\"viaBaseType\",\"l\":"
                + VIA_BASE_TYPE_LINE
                + ",\"depth\":1,\"target\":\""
                + BASE
                + ".record\","
                + "\"h\":{\"argc\":\"3\",\"id\":\"7\",\"label\":\"abc\",\"size\":\"99\"}}"),
        hookEvents());
  }

  @Test
  void an_unqualified_call_to_an_inherited_method_reports_the_subclass_as_owner() throws Exception {
    System.setProperty("logging.agent.json", "true");
    CallHookBinding hook = new ReflectiveCallHook(RECORDING);
    LoggingAgent.HOOK = hook;

    invoke(instrumentedFixture(hook), "viaImplicitThis", 7, "abc", 99L);

    // javac emits the qualifying expression's static type as the owner, not the declaring class.
    assertEquals(
        List.of("tools/bytecode/agent/fixtures/HookFixture.record"), targetsOf(hookEvents()));
  }

  @Test
  void a_hook_that_declines_the_site_produces_no_events() throws Exception {
    System.setProperty("logging.agent.json", "true");
    CallHookBinding hook = new NoCallHook();
    LoggingAgent.HOOK = hook;

    assertEquals("abc:7:99", invoke(instrumentedFixture(hook), "viaBaseType", 7, "abc", 99L));
    assertEquals(List.of(), hookEvents());
  }

  @Test
  void an_empty_map_from_an_accepted_site_produces_no_events() throws Exception {
    System.setProperty("logging.agent.json", "true");
    CallHookBinding hook = new ReflectiveCallHook(RECORDING);
    LoggingAgent.HOOK = hook;

    // RecordingHook returns an empty map when the first argument is 0.
    assertEquals("abc:0:99", invoke(instrumentedFixture(hook), "viaBaseType", 0, "abc", 99L));
    assertEquals(List.of(), hookEvents());
  }

  // -------------------------------------------------------------------------
  // Harness
  // -------------------------------------------------------------------------

  private Object invoke(Class<?> fixture, String method, int id, String label, long size)
      throws Exception {
    Method m = fixture.getMethod(method, int.class, String.class, long.class);
    return m.invoke(fixture.getDeclaredConstructor().newInstance(), id, label, size);
  }

  private Class<?> instrumentedFixture(CallHookBinding hook)
      throws IOException, ClassNotFoundException {
    ClassReader cr = new ClassReader(fixtureBytes());
    ClassWriter cw =
        new ClassWriter(ClassWriter.COMPUTE_FRAMES) {
          @Override
          protected String getCommonSuperClass(String type1, String type2) {
            return "java/lang/Object";
          }
        };
    cr.accept(
        new LoggingAgent.LoggingClassVisitor(cw, Set.of(), hook), ClassReader.SKIP_FRAMES);
    return new FixtureLoader(getClass().getClassLoader(), FIXTURE, cw.toByteArray())
        .loadClass(FIXTURE);
  }

  private byte[] fixtureBytes() throws IOException {
    try (InputStream in = getClass().getClassLoader().getResourceAsStream(FIXTURE_RESOURCE)) {
      if (in == null) {
        throw new IOException("fixture not on the test classpath: " + FIXTURE_RESOURCE);
      }
      return in.readAllBytes();
    }
  }

  private List<String> hookEvents() {
    String out = captured.toString(StandardCharsets.UTF_8);
    List<String> lines = out.isEmpty() ? List.of() : Arrays.asList(out.split("\\R"));
    return lines.stream()
        .filter(l -> l.startsWith("[J] {\"t\":\"hook\""))
        .map(l -> l.substring("[J] ".length()))
        .toList();
  }

  private List<String> targetsOf(List<String> events) {
    return events.stream()
        .map(
            e -> {
              int start = e.indexOf("\"target\":\"") + "\"target\":\"".length();
              return e.substring(start, e.indexOf('"', start));
            })
        .toList();
  }
}
```

Note on `VIA_BASE_TYPE_LINE`: it is the source line of `return base.record(id, label, size);` in
`HookFixture.java` as written in Step 1 — count it in the file rather than trusting this constant,
and correct it if the file drifts. `Map` and `Set` imports are used by the harness.

- [ ] **Step 4: Run the test to verify it fails**

Run: `cd logging-agent && mvn -q test -Dtest=CallHookInstrumentationTest`
Expected: compilation failure — `LoggingClassVisitor` has no three-argument constructor.

- [ ] **Step 5: Thread the binding through the visitors**

In `LoggingAgent.java`, `LoggingClassVisitor` (line 695):

```java
    static class LoggingClassVisitor extends ClassVisitor {
        private final Set<String> targetMethods;
        private final CallHookBinding hook;
        private String className;

        LoggingClassVisitor(ClassWriter cw, Set<String> targetMethods, CallHookBinding hook) {
            super(Opcodes.ASM9, cw);
            this.targetMethods = targetMethods;
            this.hook = hook;
        }
```

and in its `visitMethod`:

```java
            return new LoggingMethodVisitor(mv, targetMethods, className, name, doEnterExit, hook);
```

In `LoggingMethodVisitor`, add the descriptor constant beside the others:

```java
        private static final String HOOK_CALL_DESC =
                "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;[Ljava/lang/Object;Ljava/lang/String;I)V";

        /** Scratch locals for the hook capture. Base 500 belongs to the multi-arg Mode 1 path. */
        private static final int HOOK_TEMP_BASE = 600;
```

the field and constructor parameter:

```java
        private final CallHookBinding hook;

        LoggingMethodVisitor(MethodVisitor mv, Set<String> targetMethods,
                             String className, String methodName, boolean doEnterExit,
                             CallHookBinding hook) {
            super(Opcodes.ASM9, mv);
            this.targetMethods = targetMethods;
            this.locationLabel = className + "::" + methodName;
            this.doEnterExit   = doEnterExit;
            this.hook          = hook;
        }
```

- [ ] **Step 6: Weave the capture sequence**

In `LoggingMethodVisitor.visitMethodInsn` (line 882), insert as the **first** statement of the
method body, before the existing `targetMethods` block:

```java
            if (hook.interestedIn(owner, name, descriptor)) {
                weaveHookCapture(owner, name, descriptor);
            }
```

and add these methods to `LoggingMethodVisitor`:

```java
        /**
         * Captures the call's arguments without disturbing the call itself: the args are popped into
         * scratch locals, boxed into an Object[], handed to the probe, then reloaded in order so the
         * operand stack is exactly as it was. The receiver sits below the args and is never touched.
         */
        private void weaveHookCapture(String owner, String name, String descriptor) {
            Type[] argTypes = Type.getArgumentTypes(descriptor);
            int[] slots = new int[argTypes.length];

            int offset = 0;
            for (int i = argTypes.length - 1; i >= 0; i--) {
                slots[i] = HOOK_TEMP_BASE + offset;
                mv.visitVarInsn(argTypes[i].getOpcode(Opcodes.ISTORE), slots[i]);
                offset += argTypes[i].getSize();
            }

            mv.visitLdcInsn(owner);
            mv.visitLdcInsn(name);
            mv.visitLdcInsn(descriptor);
            mv.visitIntInsn(Opcodes.SIPUSH, argTypes.length);
            mv.visitTypeInsn(Opcodes.ANEWARRAY, "java/lang/Object");
            for (int i = 0; i < argTypes.length; i++) {
                mv.visitInsn(Opcodes.DUP);
                mv.visitIntInsn(Opcodes.SIPUSH, i);
                mv.visitVarInsn(argTypes[i].getOpcode(Opcodes.ILOAD), slots[i]);
                box(argTypes[i]);
                mv.visitInsn(Opcodes.AASTORE);
            }
            mv.visitLdcInsn(locationLabel);
            mv.visitIntInsn(Opcodes.SIPUSH, currentLine);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "onCallHook",
                    HOOK_CALL_DESC, false);

            for (int i = 0; i < argTypes.length; i++) {
                mv.visitVarInsn(argTypes[i].getOpcode(Opcodes.ILOAD), slots[i]);
            }
        }

        /** Wraps a primitive on the stack in its box type; reference types are left alone. */
        private void box(Type type) {
            switch (type.getSort()) {
                case Type.BOOLEAN: valueOf("java/lang/Boolean",   "(Z)Ljava/lang/Boolean;");   break;
                case Type.BYTE:    valueOf("java/lang/Byte",      "(B)Ljava/lang/Byte;");      break;
                case Type.CHAR:    valueOf("java/lang/Character", "(C)Ljava/lang/Character;"); break;
                case Type.SHORT:   valueOf("java/lang/Short",     "(S)Ljava/lang/Short;");     break;
                case Type.INT:     valueOf("java/lang/Integer",   "(I)Ljava/lang/Integer;");   break;
                case Type.LONG:    valueOf("java/lang/Long",      "(J)Ljava/lang/Long;");      break;
                case Type.FLOAT:   valueOf("java/lang/Float",     "(F)Ljava/lang/Float;");     break;
                case Type.DOUBLE:  valueOf("java/lang/Double",    "(D)Ljava/lang/Double;");    break;
                default: break;
            }
        }

        private void valueOf(String boxType, String descriptor) {
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, boxType, "valueOf", descriptor, false);
        }
```

- [ ] **Step 7: Update the existing visitor call site**

In `SwitchInstrumentationTest.java` line 253, change:

```java
    cr.accept(new LoggingAgent.LoggingClassVisitor(cw, Set.of()), ClassReader.SKIP_FRAMES);
```

to:

```java
    cr.accept(
        new LoggingAgent.LoggingClassVisitor(cw, Set.of(), new NoCallHook()),
        ClassReader.SKIP_FRAMES);
```

- [ ] **Step 8: Run the new test to verify it passes**

Run: `cd logging-agent && mvn -q test -Dtest=CallHookInstrumentationTest`
Expected: PASS, 5 tests. If
`an_unqualified_call_to_an_inherited_method_reports_the_subclass_as_owner` fails with
`.../HookBase.record`, that is javac behaving differently from the comment — update the expected
value to what was observed and keep the test, since its purpose is to pin the behaviour rather than
assert a preference.

- [ ] **Step 9: Run the whole suite**

Run: `cd logging-agent && mvn -q test`
Expected: PASS, no regressions. `SwitchInstrumentationTest` in particular must stay green — it is
the guard that the shared `FixtureLoader` extraction was faithful.

- [ ] **Step 10: Commit**

```bash
git add logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java \
        logging-agent/src/test/java/tools/bytecode/agent/FixtureLoader.java \
        logging-agent/src/test/java/tools/bytecode/agent/SwitchInstrumentationTest.java \
        logging-agent/src/test/java/tools/bytecode/agent/CallHookInstrumentationTest.java \
        logging-agent/src/test/java/tools/bytecode/agent/fixtures/HookBase.java \
        logging-agent/src/test/java/tools/bytecode/agent/fixtures/HookFixture.java
git commit -m "feat(agent): weave call-hook argument capture at accepted call sites"
```

---

### Task 4: Premain wiring and documentation

**Files:**
- Modify: `src/main/java/tools/bytecode/agent/LoggingAgent.java` (`premain` at line 257, banner at
  lines 280-292, transformer's visitor construction at line 335, class javadoc around line 100)
- Modify: `docs/tools/logging-agent.md`
- Test: `src/test/java/tools/bytecode/agent/CallHookEmissionTest.java` (extend)

**Interfaces:**
- Consumes: everything from Tasks 1-3.
- Produces: no new API. `-Dlogging.agent.hook=<fqcn>` becomes live.

- [ ] **Step 1: Write the failing test**

Append to `CallHookEmissionTest.java`:

```java
  @Test
  void the_binding_is_inert_until_the_property_configures_one() {
    System.setProperty("logging.agent.json", "true");

    LoggingAgent.onCallHook(
        "com/example/B", "foo", "()V", new Object[0], "com.example.C::doWork", 88);

    assertEquals(List.of(), stderrLines());
    assertEquals(NoCallHook.class, LoggingAgent.HOOK.getClass());
  }
```

- [ ] **Step 2: Run it to verify it passes already**

Run: `cd logging-agent && mvn -q test -Dtest=CallHookEmissionTest`
Expected: PASS — the default from Task 2 already holds. This test is a regression guard on the
default, not a driver for new code; the property wiring below is exercised by the E2E run in Step 5.

- [ ] **Step 3: Wire premain**

In `premain`, immediately before `inst.addTransformer(...)` (around line 317):

```java
        String hookClass = System.getProperty(PROP_HOOK, "");
        final CallHookBinding hook = hookClass.isEmpty()
                ? new NoCallHook()
                : new ReflectiveCallHook(hookClass);
        if (!hookClass.isEmpty()) {
            HOOK = hook;
            System.err.println("[LoggingAgent] call hook → " + hookClass);
        }
```

and in the transformer body, change the visitor construction:

```java
                    LoggingClassVisitor visitor = new LoggingClassVisitor(cw, methods, hook);
```

Add to the banner block, after the `logging.agent.output` line:

```java
        System.err.println("[LoggingAgent] -Dlogging.agent.hook=<fqcn>          → user call hook (see README)");
```

- [ ] **Step 4: Document the mode in the class javadoc**

In the `LoggingAgent` class javadoc, after the Mode 6 block (around line 118):

```java
 * --- Mode 7: Call hook (-Dlogging.agent.hook=<fqcn>) ---
 *
 * Loads a user class from the system classpath and lets it observe selected call
 * sites. The class implements no interface and is resolved by method shape:
 *
 *   public boolean interestedIn(String owner, String name, String descriptor)
 *   public Map<String,String> onCall(String owner, String name, String descriptor, Object[] args)
 *
 * interestedIn runs once per INVOKE* instruction at transform time; onCall runs
 * only at the sites it accepted. args holds the resolved arguments, boxed, in
 * descriptor order — the receiver is excluded. An empty map emits nothing.
 *
 *   [J] {"t":"hook","cls":"...","m":"...","l":88,"depth":2,
 *        "target":"com/example/B.foo","h":{"rows":"3","sql":"SELECT ..."}}
 *   Human-readable: [Hook] com.example.C::doWork:88 target=com/example/B.foo rows=3 sql=SELECT ...
 *
 * The hook class is loaded during premain and is therefore never itself
 * instrumented; the same applies to its transitive dependencies, so keep its
 * imports to the JDK.
```

- [ ] **Step 5: Verify the property end-to-end on a real JVM**

Every preceding test injects `LoggingAgent.HOOK` directly. Nothing so far has exercised the
`premain` path that reads the property, so this step runs the real agent on a real JVM. Work in the
scratchpad, not the repo.

```bash
cd logging-agent && mvn -q -DskipTests package

WORK=$(mktemp -d)
mkdir -p "$WORK/demo"

cat > "$WORK/demo/Base.java" <<'EOF'
package demo;
public class Base {
  public String record(int id, String label, long size) { return label + ":" + id + ":" + size; }
}
EOF

cat > "$WORK/demo/Child.java" <<'EOF'
package demo;
public class Child extends Base {
  public String work(int id, String label, long size) {
    Base base = this;
    return base.record(id, label, size);
  }
  public static void main(String[] args) { System.out.println(new Child().work(7, "abc", 99L)); }
}
EOF

cat > "$WORK/demo/DemoHook.java" <<'EOF'
package demo;
import java.util.LinkedHashMap;
import java.util.Map;
public class DemoHook {
  public boolean interestedIn(String owner, String name, String descriptor) {
    return name.equals("record");
  }
  public Map<String, String> onCall(String owner, String name, String descriptor, Object[] args) {
    Map<String, String> f = new LinkedHashMap<>();
    f.put("id", String.valueOf(args[0]));
    f.put("label", String.valueOf(args[1]));
    return f;
  }
}
EOF

cat > "$WORK/patterns.json" <<'EOF'
{"class_patterns": ["demo\\.Child"]}
EOF

javac -d "$WORK" "$WORK"/demo/*.java

java -javaagent:target/logging-agent-1.0.jar=class_patterns="$WORK/patterns.json" \
     -Dlogging.agent.json=true \
     -Dlogging.agent.hook=demo.DemoHook \
     -cp "$WORK" demo.Child
```

Expected on stderr: `[LoggingAgent] call hook → demo.DemoHook`, then a line containing
`"t":"hook"`, `"target":"demo/Base.record"` and `"h":{"id":"7","label":"abc"}`. Expected on stdout:
`abc:7:99` — the application's own result, unchanged.

Note `class_patterns` lists only `demo.Child`. `demo.Base` is deliberately excluded, which is the
whole point: the call site is woven, the declaring class is never touched.

**Prove the gate can fail.** Two negative runs, both required:

```bash
# 1. Wrong class name → JVM must abort with the message from Task 1.
java -javaagent:target/logging-agent-1.0.jar=class_patterns="$WORK/patterns.json" \
     -Dlogging.agent.hook=com.nope.Absent -cp "$WORK" demo.Child

# 2. No hook property → must print abc:7:99 with no "t":"hook" line anywhere.
java -javaagent:target/logging-agent-1.0.jar=class_patterns="$WORK/patterns.json" \
     -Dlogging.agent.json=true -cp "$WORK" demo.Child
```

Run 1 must exit non-zero. If it succeeds, the startup check is not running and Step 3's wiring is
wrong. Record both observed outputs in the commit message — a check never seen rejecting anything
is an unvalidated check.

```bash
rm -rf "$WORK"
```

- [ ] **Step 6: Document the mode**

In `docs/tools/logging-agent.md`, add a row to the "Feature Flags" table:

```markdown
| `-Dlogging.agent.hook=<fqcn>` | Call hook — a user class on the system classpath observes selected call sites and appends its own records (see below) |
```

and a `## Call Hook (Mode 7)` section after the flag table containing: the two method signatures;
that the class implements no interface and needs no build dependency on the agent; that
`interestedIn` runs once per `INVOKE*` at transform time while `onCall` runs only at accepted sites;
that `args` excludes the receiver so `args[i]` is parameter *i*; that an empty map emits nothing;
that hook fields are emitted under `"h"` with keys sorted; that an exception from `onCall` propagates
into the traced application; and that the hook class **and its transitive dependencies** are loaded
during `premain` and are therefore never instrumented, so its imports should stay JDK-only. Include
the `DemoHook` example and the sample event line from Step 5.

- [ ] **Step 7: Run the whole suite**

Run: `cd logging-agent && mvn -q test`
Expected: PASS.

- [ ] **Step 8: Commit**

```bash
git add logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java \
        logging-agent/src/test/java/tools/bytecode/agent/CallHookEmissionTest.java \
        docs/tools/logging-agent.md
git commit -m "feat(agent): -Dlogging.agent.hook wiring and docs"
```
