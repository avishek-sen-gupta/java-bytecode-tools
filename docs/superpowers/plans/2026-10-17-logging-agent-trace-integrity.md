# Logging Agent Trace Integrity Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make every `enter` pair with exactly one `exit`, tag every event with its thread, and record every integer exactly, so `trace-walk`, `trace-md` and `trace-narrate` build correct call trees.

**Architecture:** The agent's method visitor is rebased onto ASM's `AdviceAdapter`. That gives `push(int)` for exact constants, `newLocal()` for scratch slots, and `onMethodEnter` plus a catch-all handler for exits on unwind. Events gain `outcome`/`exc` on `exit`, `tid` on every event, and a one-off `thread` event per thread. The Python consumers keep one stack per thread and treat `throw` as a body item.

**Tech Stack:** Java 21, ASM 9.10.1 (`asm`, `asm-tree`, new `asm-commons`), JUnit 5, Maven; Python 3.13, pytest, uv; bash end-to-end harness in `test-fixtures/`.

**Spec:** `docs/superpowers/specs/2026-10-17-logging-agent-trace-integrity-design.md`

## Global Constraints

- Old traces are not supported. `tid` (every event) and `outcome` (every `exit`) are read as required keys; no code accepts or rejects traces without them.
- Event JSON field order: `"t"` first, then `"tid"`, then the event's existing fields. `exit` ends `…,"depth":N,"outcome":"return"}` or `…,"depth":N,"outcome":"throw","exc":"<FQCN>"}`.
- `thread` event: `{"t":"thread","tid":N,"name":"<thread name>"}`, emitted immediately before a thread's first event.
- Text format: every event line ends ` T=<tid>`. Text mode has no thread announcement line.
- `tid` is `Thread.currentThread().threadId()`.
- ASM version stays 9.10.1 for all three ASM artifacts. The shade relocation `org.objectweb.asm` → `tools.bytecode.agent.asm` already covers `asm-commons`.
- `LoggingAgent.java` keeps its 4-space style. Test files use 2-space google-java-format style. The `pretty-format-java` hook only covers `java/`, so nothing reformats `logging-agent/`.
- Never name an external codebase in any tracked file or commit message.
- If Talisman flags something, stop and ask before touching `.talismanrc`.
- Commit on `main`. The pre-commit hook runs `bash run-all-tests.sh` (Java, agent, Python, end-to-end); a commit only lands when it passes.

## Notes on the spec

These are deliberate departures. Each one is flagged so a reviewer can disagree.

1. **Test 5 drops "more than 32,768 probe sites".** Each probe costs at least nine bytes, so one method can hold about 7,000 before the 64K bytecode limit stops the agent. Site ids above 32,767 cannot happen. The test covers line 40,000 and a jump target at line 40,001. Those values could be truncated, and `push(int)` handles sites too.
2. **`logUnwind(Throwable, String, String)`.** The throwable comes first because that is how it sits on the stack at the handler. The spec wrote the arguments in a different order.
3. **The end-to-end test asserts exact lines, not the whole text.** Narration lists every opaque JDK call, such as `Thread.<init>` with its descriptor, and those lines vary by JDK version. The script asserts exact matches on the lines the change is about: the thread headers, the unwinding frames, and the root order.
4. **Text-mode unwinding exit** reads `[Exit] <loc> threw <FQCN> @D=<n> T=<tid>`. The spec only defined the JSON form.
5. **The `trace-md` HTML output also gets thread groups.** Both renderers consume the same outline, so the HTML renderer has to handle the new item.

## Review Focus

These failure modes follow from the spec, but none of the spec's tests exercises them. Each line names the task whose test now covers it.

1. **An exception rethrown from a `finally` block.** javac's own catch-any handler runs first and rethrows. The method must get one `throw` event and exactly one unwinding `exit`, not two exits. (Task 2, `rethrowsThroughFinally`)
2. **An exception that escapes the outermost instrumented frame.** Every frame gets an unwinding exit, and `DEPTH` returns to 0. (Task 2, `escapes`)
3. **A constructor that delegates with `this(...)`.** Each constructor gets one enter and one exit, inner one first. (Task 2, constructor test)
4. **A thread name that needs JSON escaping**, for example one containing `"`. The `thread` event must stay valid JSON. (Task 3, name `worker "a"`)
5. **A trace whose `thread` event was cut off.** `trace-walk` still attributes frames by `tid`, and the root's `thread.name` is `""`. (Task 3, walk test)

---

### Task 1: Rebase the method visitor onto `AdviceAdapter` (exact integers, fresh scratch locals)

The trace format does not change in this task. The `enter` probe stays in `visitCode`; Task 2 moves it.

**Files:**
- Modify: `logging-agent/pom.xml` (add `asm-commons`)
- Modify: `logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java`. Touches `LoggingClassVisitor.visitMethod` (about line 1080) and `LoggingMethodVisitor` (lines 1093–1455).
- Create: `logging-agent/src/test/java/tools/bytecode/agent/WeavingLimitsTest.java`

**Interfaces:**
- Consumes: `LoggingAgent.instrument(ClassLoader, byte[], Set<String>, CallHookBinding)`, `FixtureLoader(ClassLoader, String, byte[])`, `CallHookBinding`, `NoCallHook`.
- Produces:
  - `LoggingMethodVisitor extends org.objectweb.asm.commons.AdviceAdapter`, with one constructor: `LoggingMethodVisitor(MethodVisitor mv, int access, Set<String> targetMethods, String className, String methodName, String methodDesc, boolean doEnterExit, CallHookBinding hook, List<Integer> jumpTargets, Predicate<String> opaque)`.
  - The visitor's own `methodDesc` field is deleted. It uses the `methodDesc` it inherits from `AdviceAdapter`, which holds the same value.

- [ ] **Step 1: Write the failing tests**

Create `logging-agent/src/test/java/tools/bytecode/agent/WeavingLimitsTest.java`:

```java
package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

/**
 * Methods javac rarely produces but real code does: line numbers past a signed short, and more
 * local slots than the agent's old fixed scratch area left free. Both are generated with ASM,
 * because no fixture source file is that long or declares that many locals.
 */
class WeavingLimitsTest {

  private static final int LOCALS = 700;
  private static final int SUM_OF_SLOTS_500_TO_699 = 119_900;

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
    System.clearProperty("logging.agent.trace");
    LoggingAgent.DEPTH.set(0);
  }

  @Test
  void line_numbers_and_jump_targets_above_32767_are_recorded_exactly() throws Exception {
    System.setProperty("logging.agent.json", "true");
    System.setProperty("logging.agent.trace", "true");
    Class<?> generated = load("gen.LargeLines", largeLines(), Set.of(), new NoCallHook());

    generated.getMethod("pick", int.class).invoke(null, 0);

    assertEquals(
        List.of("trace l=40000", "branch l=40000 targetLine=40001", "trace l=40001"),
        events("trace", "branch").stream().map(WeavingLimitsTest::lineSummary).toList());
  }

  @Test
  void a_method_with_hundreds_of_locals_keeps_every_value_across_woven_call_probes()
      throws Exception {
    Class<?> generated =
        load("gen.ManyLocals", manyLocals(), Set.of("prepare"), new InterestedIn("sink"));

    assertEquals(SUM_OF_SLOTS_500_TO_699, generated.getMethod("run").invoke(null));
  }

  // -------------------------------------------------------------------------
  // Generated classes
  // -------------------------------------------------------------------------

  /** pick(x): line 40000 tests x, jumping to line 40001 when it is zero. */
  private static byte[] largeLines() {
    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES);
    cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, "gen/LargeLines", null, "java/lang/Object", null);
    cw.visitSource("LargeLines.java", null);
    MethodVisitor mv =
        cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "pick", "(I)I", null, null);
    mv.visitCode();
    Label start = new Label();
    Label zero = new Label();
    mv.visitLabel(start);
    mv.visitLineNumber(40_000, start);
    mv.visitVarInsn(Opcodes.ILOAD, 0);
    mv.visitJumpInsn(Opcodes.IFEQ, zero);
    mv.visitInsn(Opcodes.ICONST_1);
    mv.visitInsn(Opcodes.IRETURN);
    mv.visitLabel(zero);
    mv.visitLineNumber(40_001, zero);
    mv.visitInsn(Opcodes.ICONST_0);
    mv.visitInsn(Opcodes.IRETURN);
    mv.visitMaxs(0, 0);
    mv.visitEnd();
    cw.visitEnd();
    return cw.toByteArray();
  }

  /**
   * run(): stores i into local slot i for 700 slots, calls a hooked method and a multi-argument
   * Mode 1 method, then sums slots 500..699. Slots 500+ and 600+ were the agent's old scratch area.
   */
  private static byte[] manyLocals() {
    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES);
    cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, "gen/ManyLocals", null, "java/lang/Object", null);
    emptyStatic(cw, "sink", "(IJ)V");
    emptyStatic(cw, "prepare", "(Ljava/lang/String;II)V");

    MethodVisitor mv =
        cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "run", "()I", null, null);
    mv.visitCode();
    for (int slot = 0; slot < LOCALS; slot++) {
      mv.visitLdcInsn(slot);
      mv.visitVarInsn(Opcodes.ISTORE, slot);
    }
    mv.visitInsn(Opcodes.ICONST_1);
    mv.visitInsn(Opcodes.LCONST_1);
    mv.visitMethodInsn(Opcodes.INVOKESTATIC, "gen/ManyLocals", "sink", "(IJ)V", false);
    mv.visitLdcInsn("q");
    mv.visitInsn(Opcodes.ICONST_2);
    mv.visitInsn(Opcodes.ICONST_3);
    mv.visitMethodInsn(
        Opcodes.INVOKESTATIC, "gen/ManyLocals", "prepare", "(Ljava/lang/String;II)V", false);
    mv.visitInsn(Opcodes.ICONST_0);
    for (int slot = 500; slot < LOCALS; slot++) {
      mv.visitVarInsn(Opcodes.ILOAD, slot);
      mv.visitInsn(Opcodes.IADD);
    }
    mv.visitInsn(Opcodes.IRETURN);
    mv.visitMaxs(0, 0);
    mv.visitEnd();
    cw.visitEnd();
    return cw.toByteArray();
  }

  private static void emptyStatic(ClassWriter cw, String name, String desc) {
    MethodVisitor mv =
        cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, name, desc, null, null);
    mv.visitCode();
    mv.visitInsn(Opcodes.RETURN);
    mv.visitMaxs(0, 0);
    mv.visitEnd();
  }

  /** A hook that captures arguments at call sites to one method name and reports nothing. */
  private record InterestedIn(String method) implements CallHookBinding {
    @Override
    public boolean interestedIn(String owner, String name, String descriptor) {
      return name.equals(method);
    }

    @Override
    public Map<String, String> onCall(
        String owner, String name, String descriptor, Object[] args) {
      return Map.of();
    }
  }

  // -------------------------------------------------------------------------
  // Harness
  // -------------------------------------------------------------------------

  private Class<?> load(String name, byte[] bytes, Set<String> methods, CallHookBinding hook)
      throws ClassNotFoundException {
    ClassLoader loader = getClass().getClassLoader();
    byte[] woven = LoggingAgent.instrument(loader, bytes, methods, hook);
    return new FixtureLoader(loader, name, woven).loadClass(name);
  }

  private List<String> events(String... types) {
    List<String> prefixes = Arrays.stream(types).map(t -> "[J] {\"t\":\"" + t + "\"").toList();
    String out = captured.toString(StandardCharsets.UTF_8);
    return Arrays.stream(out.split("\\R"))
        .filter(l -> prefixes.stream().anyMatch(l::startsWith))
        .map(l -> l.substring("[J] ".length()))
        .toList();
  }

  private static String lineSummary(String event) {
    String type = text(event, "t");
    String line = " l=" + number(event, "l");
    return type.equals("branch")
        ? type + line + " targetLine=" + number(event, "targetLine")
        : type + line;
  }

  private static String text(String event, String key) {
    Matcher m = Pattern.compile("\"" + key + "\":\"([^\"]*)\"").matcher(event);
    return m.find() ? m.group(1) : "";
  }

  private static String number(String event, String key) {
    Matcher m = Pattern.compile("\"" + key + "\":(-?\\d+)").matcher(event);
    return m.find() ? m.group(1) : "";
  }
}
```

- [ ] **Step 2: Run the tests and confirm they fail for the right reason**

Run: `cd logging-agent && mvn test -q -Dtest=WeavingLimitsTest`

Expected:
- `line_numbers_…` fails with `trace l=-25536` in the actual list. `SIPUSH` truncates 40000 to a signed short.
- `a_method_with_hundreds_…` fails with a `VerifyError` or a sum other than 119900. The hook capture writes a `long` into slots 600–601, and Mode 1 writes into 500+.

- [ ] **Step 3: Add `asm-commons` to the agent's pom**

In `logging-agent/pom.xml`, add this after the `asm-tree` dependency:

```xml
    <dependency>
      <groupId>org.ow2.asm</groupId>
      <artifactId>asm-commons</artifactId>
      <version>9.10.1</version>
    </dependency>
```

- [ ] **Step 4: Rebase `LoggingMethodVisitor` onto `AdviceAdapter`**

Edit `LoggingAgent.java`.

1. Add `import org.objectweb.asm.commons.AdviceAdapter;`.
2. In `LoggingClassVisitor.visitMethod`, pass `access` through:

```java
            return new LoggingMethodVisitor(
                    mv, access, targetMethods, className, name, descriptor, doEnterExit, hook,
                    jumpTargets.getOrDefault(name + descriptor, List.of()), opaque);
```

3. Change the class header to `static class LoggingMethodVisitor extends AdviceAdapter {`.
4. Delete these:
   - the 8-argument constructor, which has no callers
   - the `methodDesc` field
   - `HOOK_TEMP_BASE`
   - the private `box(Type)` and `valueOf(String, String)` methods. `GeneratorAdapter` already has a public `box(Type)`, and a private method with the same signature does not compile.
5. Replace the remaining constructor with:

```java
        LoggingMethodVisitor(MethodVisitor mv, int access, Set<String> targetMethods,
                             String className, String methodName, String methodDesc,
                             boolean doEnterExit, CallHookBinding hook,
                             List<Integer> jumpTargets,
                             java.util.function.Predicate<String> opaque) {
            super(Opcodes.ASM9, mv, access, methodName, methodDesc);
            this.targetMethods = targetMethods;
            this.locationLabel = className + "::" + methodName;
            this.doEnterExit   = doEnterExit;
            this.hook          = hook;
            this.jumpTargets   = jumpTargets;
            this.opaque        = opaque;
        }
```

6. Replace every `mv.visitIntInsn(Opcodes.SIPUSH, X)` in the visitor with `push(X)`. There are 28 of them, in `visitInsn`, `visitLineNumber`, `visitJumpInsn`, both switch visitors, `visitMethodInsn` and `weaveHookCapture`.
7. In `visitTableSwitchInsn`, replace `mv.visitLdcInsn(min); mv.visitLdcInsn(max);` and the comment above them with `push(min); push(max);`.

`push` emits straight to `mv` (checked against ASM's `GeneratorAdapter` bytecode), so the probes stay invisible to `AdviceAdapter`'s constructor stack simulation. That is the same as the `mv.visit*` calls they replace.

- [ ] **Step 5: Replace the fixed scratch slots with `newLocal`**

In `visitMethodInsn`, replace the multi-arg Mode 1 `else` branch body with:

```java
                    Type[] argTypes = Type.getArgumentTypes(descriptor);
                    int[] extras = new int[argTypes.length];
                    for (int i = argTypes.length - 1; i >= 1; i--) {
                        extras[i] = newLocal(argTypes[i]);
                        storeLocal(extras[i]);
                    }
                    mv.visitInsn(Opcodes.DUP);
                    mv.visitLdcInsn(name);
                    mv.visitInsn(Opcodes.SWAP);
                    mv.visitLdcInsn(locationLabel);
                    push(currentLine);
                    mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logCallSite",
                            LOG_CALL_DESC, false);
                    for (int i = 1; i < argTypes.length; i++) {
                        loadLocal(extras[i]);
                    }
```

Delete the comment above it, which says "slot 500+".

Replace `weaveHookCapture` with:

```java
        private void weaveHookCapture(String owner, String name, String descriptor) {
            Type[] argTypes = Type.getArgumentTypes(descriptor);
            int[] slots = new int[argTypes.length];

            for (int i = argTypes.length - 1; i >= 0; i--) {
                slots[i] = newLocal(argTypes[i]);
                storeLocal(slots[i]);
            }

            mv.visitLdcInsn(owner);
            mv.visitLdcInsn(name);
            mv.visitLdcInsn(descriptor);
            push(argTypes.length);
            mv.visitTypeInsn(Opcodes.ANEWARRAY, "java/lang/Object");
            for (int i = 0; i < argTypes.length; i++) {
                mv.visitInsn(Opcodes.DUP);
                push(i);
                loadLocal(slots[i]);
                valueOf(argTypes[i]);
                mv.visitInsn(Opcodes.AASTORE);
            }
            mv.visitLdcInsn(locationLabel);
            push(currentLine);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "onCallHook",
                    HOOK_CALL_DESC, false);

            for (int i = 0; i < argTypes.length; i++) {
                loadLocal(slots[i]);
            }
        }
```

`newLocal`, `storeLocal` and `loadLocal` work in `LocalVariablesSorter`'s remapped numbering and emit straight to `mv`. `valueOf(Type)` is `GeneratorAdapter`'s boxing via `X.valueOf`, which leaves reference types alone, as the deleted `box` did.

- [ ] **Step 6: Confirm no `SIPUSH` and no fixed slots remain**

Run: `grep -n "SIPUSH\|TEMP_BASE" logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java`
Expected: no output.

- [ ] **Step 7: Run the agent suite**

Run: `cd logging-agent && mvn test -q`

Expected: everything passes, including `WeavingLimitsTest`.

This also clears the spec's risk about the `takeJumpTarget` index:
- The `targetLine` assertions in `SwitchInstrumentationTest` and `TraceIdentityTest` pin it.
- `AdviceAdapter` adds no jump instructions through this visitor, so the index still counts only the original jumps.

If a `targetLine` assertion fails, stop and report it. Do not patch the index.

- [ ] **Step 8: Mutation-check the new tests**

Break each fix temporarily and confirm the test fails, then restore the code:
- Change `push(currentLine)` in `visitLineNumber` back to `mv.visitIntInsn(Opcodes.SIPUSH, line)`. `line_numbers_…` must fail.
- In `weaveHookCapture`, change `slots[i] = newLocal(argTypes[i]);` to `slots[i] = 600 + i * 2;`. `a_method_with_hundreds_…` must fail.

- [ ] **Step 9: Commit**

```bash
git add logging-agent/pom.xml \
  logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java \
  logging-agent/src/test/java/tools/bytecode/agent/WeavingLimitsTest.java
git commit -m "fix(agent): weave on AdviceAdapter: exact integer constants and fresh scratch locals"
```

---

### Task 2: Exception-safe exits

Every invocation gets exactly one `exit`, which records `outcome`. A `throw` event stops changing depth. The agent and every consumer change together in this task, because the format changes.

**Files:**
- Modify: `logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java` (runtime `logThrow`, `logExit`, the new `logUnwind`, the visitor's `visitCode`, `onMethodEnter` and `visitMaxs`, and the header javadoc)
- Create: `logging-agent/src/test/java/tools/bytecode/agent/fixtures/UnwindFixture.java`
- Create: `logging-agent/src/test/java/tools/bytecode/agent/fixtures/CtorBase.java`
- Create: `logging-agent/src/test/java/tools/bytecode/agent/fixtures/CtorFixture.java`
- Create: `logging-agent/src/test/java/tools/bytecode/agent/ExitIntegrityTest.java`
- Modify: `logging-agent/src/test/java/tools/bytecode/agent/TraceIdentityTest.java` (the exact `exit` literal)
- Modify: `python/org/mojo/tools/trace_walk.py`
- Modify: `python/tests/rehydrate.py`
- Modify: `python/tests/test_trace_walk.py`
- Modify: `python/tests/test_pipeline_io.py` (lines 219–220)
- Modify: `python/org/mojo/tools/trace_narrate.py`
- Modify: `python/tests/test_trace_narrate.py`
- Modify docs: `docs/tools/logging-agent.md`, `docs/tools/trace-walk.md`, `docs/tools/trace-narrate.md`

**Interfaces:**
- Consumes: the `LoggingMethodVisitor extends AdviceAdapter` from Task 1.
- Produces:
  - **Agent API:** `public static void logUnwind(Throwable thrown, String location, String desc)`.
  - **Exit JSON:** `{"t":"exit","cls":…,"m":…,"desc":…,"depth":N,"outcome":"return"}`, or the same with `"outcome":"throw","exc":"java.lang.X"`.
  - **`trace_walk` additions:**
    - `class Outcome(Enum): RETURN = "return"; THROW = "throw"; NONE = ""`
    - `Event.outcome: Outcome = Outcome.NONE` and `Event.exception: str = ""`
  - **Node and body shapes:**
    - Every invocation node gains `"exception": str`, which is `""` unless `exitKind` is `threw`.
    - Body item `{"what": "throw", "line": int}`.
  - **`trace_narrate` marker:** `[threw <exception>]`.

- [ ] **Step 1: Write the agent fixtures**

`logging-agent/src/test/java/tools/bytecode/agent/fixtures/UnwindFixture.java`:

```java
package tools.bytecode.agent.fixtures;

/** Exceptions crossing instrumented frames, caught where thrown, rethrown through finally. */
public class UnwindFixture {

  public int catchesFromTwoFramesDown() {
    try {
      return middle();
    } catch (IllegalStateException e) {
      return -1;
    }
  }

  int middle() {
    return bottom() + 1;
  }

  int bottom() {
    throw new IllegalStateException("boom");
  }

  public int catchesItsOwnThrow(int n) {
    int total = 0;
    try {
      if (n > 0) {
        throw new IllegalArgumentException("local");
      }
    } catch (IllegalArgumentException e) {
      total = 7;
    }
    return total + n;
  }

  public int rethrowsThroughFinally() {
    int[] marker = {0};
    try {
      return bottom();
    } finally {
      marker[0] = 1;
    }
  }

  public void escapes() {
    bottom();
  }
}
```

`logging-agent/src/test/java/tools/bytecode/agent/fixtures/CtorBase.java`:

```java
package tools.bytecode.agent.fixtures;

/** The un-instrumented superclass whose constructor takes the checked argument. */
public class CtorBase {

  protected final int value;

  public CtorBase(int value) {
    this.value = value;
  }
}
```

`logging-agent/src/test/java/tools/bytecode/agent/fixtures/CtorFixture.java`:

```java
package tools.bytecode.agent.fixtures;

/** Constructors that throw before super(...), after it, and one that delegates with this(...). */
public class CtorFixture extends CtorBase {

  public CtorFixture(int v) {
    super(checked(v));
    if (v == 0) {
      throw new IllegalStateException("after super");
    }
  }

  public CtorFixture() {
    this(5);
  }

  static int checked(int v) {
    if (v < 0) {
      throw new IllegalArgumentException("before super");
    }
    return v;
  }
}
```

- [ ] **Step 2: Write the failing agent tests**

`logging-agent/src/test/java/tools/bytecode/agent/ExitIntegrityTest.java`:

```java
package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.PrintStream;
import java.lang.reflect.InvocationTargetException;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * One enter, one exit, however a method ends: by returning, by an exception passing through it,
 * or by a constructor failing before or after its super(...) call.
 */
class ExitIntegrityTest {

  private static final String UNWIND = "tools.bytecode.agent.fixtures.UnwindFixture";
  private static final String CTOR = "tools.bytecode.agent.fixtures.CtorFixture";
  private static final String ISE = "java.lang.IllegalStateException";
  private static final String IAE = "java.lang.IllegalArgumentException";

  private PrintStream realErr;
  private ByteArrayOutputStream captured;

  @BeforeEach
  void setUp() {
    LoggingAgent.DEPTH.set(0);
    realErr = System.err;
    captured = new ByteArrayOutputStream();
    System.setErr(new PrintStream(captured, true, StandardCharsets.UTF_8));
    System.setProperty("logging.agent.json", "true");
  }

  @AfterEach
  void tearDown() {
    System.setErr(realErr);
    System.clearProperty("logging.agent.json");
    System.clearProperty("logging.agent.trace");
    LoggingAgent.DEPTH.set(0);
  }

  @Test
  void an_exception_crossing_two_frames_closes_each_with_an_unwinding_exit() throws Exception {
    Object fixture = newUnwindFixture();
    captured.reset();

    fixture.getClass().getMethod("catchesFromTwoFramesDown").invoke(fixture);

    assertEquals(
        List.of(
            "enter catchesFromTwoFramesDown()I 1",
            "enter middle()I 2",
            "enter bottom()I 3",
            "throw bottom()I 3",
            "exit bottom()I 3 throw " + ISE,
            "exit middle()I 2 throw " + ISE,
            "exit catchesFromTwoFramesDown()I 1 return"),
        summaries());
    assertEquals(0, LoggingAgent.DEPTH.get());
  }

  @Test
  void an_exception_escaping_the_outermost_frame_still_closes_it() throws Exception {
    Object fixture = newUnwindFixture();
    captured.reset();

    assertThrows(
        InvocationTargetException.class,
        () -> fixture.getClass().getMethod("escapes").invoke(fixture));

    assertEquals(
        List.of(
            "enter escapes()V 1",
            "enter bottom()I 2",
            "throw bottom()I 2",
            "exit bottom()I 2 throw " + ISE,
            "exit escapes()V 1 throw " + ISE),
        summaries());
    assertEquals(0, LoggingAgent.DEPTH.get());
  }

  @Test
  void a_throw_caught_in_the_same_method_leaves_its_depth_alone() throws Exception {
    System.setProperty("logging.agent.trace", "true");
    Object fixture = newUnwindFixture();
    captured.reset();

    fixture.getClass().getMethod("catchesItsOwnThrow", int.class).invoke(fixture, 3);

    assertEquals(
        List.of(
            "enter catchesItsOwnThrow(I)I 1",
            "throw catchesItsOwnThrow(I)I 1",
            "exit catchesItsOwnThrow(I)I 1 return"),
        summaries());
    assertEquals(
        Set.of("1"),
        events("trace").stream().map(e -> number(e, "depth")).collect(Collectors.toSet()));
  }

  @Test
  void an_exception_rethrown_from_finally_gets_one_throw_and_one_exit() throws Exception {
    Object fixture = newUnwindFixture();
    captured.reset();

    assertThrows(
        InvocationTargetException.class,
        () -> fixture.getClass().getMethod("rethrowsThroughFinally").invoke(fixture));

    assertEquals(
        List.of(
            "enter rethrowsThroughFinally()I 1",
            "enter bottom()I 2",
            "throw bottom()I 2",
            "exit bottom()I 2 throw " + ISE,
            "throw rethrowsThroughFinally()I 1",
            "exit rethrowsThroughFinally()I 1 throw " + ISE),
        summaries());
  }

  @Test
  void constructors_are_entered_after_super_and_exit_once_however_they_end() throws Exception {
    Class<?> ctor = instrumented(CTOR);

    assertThrows(
        InvocationTargetException.class,
        () -> ctor.getDeclaredConstructor(int.class).newInstance(0));
    assertEquals(
        List.of(
            "enter checked(I)I 1",
            "exit checked(I)I 1 return",
            "enter <init>(I)V 1",
            "throw <init>(I)V 1",
            "exit <init>(I)V 1 throw " + ISE),
        summaries());

    captured.reset();
    assertThrows(
        InvocationTargetException.class,
        () -> ctor.getDeclaredConstructor(int.class).newInstance(-1));
    assertEquals(
        List.of("enter checked(I)I 1", "throw checked(I)I 1", "exit checked(I)I 1 throw " + IAE),
        summaries());

    captured.reset();
    ctor.getDeclaredConstructor().newInstance();
    assertEquals(
        List.of(
            "enter checked(I)I 1",
            "exit checked(I)I 1 return",
            "enter <init>(I)V 1",
            "exit <init>(I)V 1 return",
            "enter <init>()V 1",
            "exit <init>()V 1 return"),
        summaries());
    assertEquals(0, LoggingAgent.DEPTH.get());
  }

  // -------------------------------------------------------------------------
  // Harness
  // -------------------------------------------------------------------------

  private Object newUnwindFixture() throws Exception {
    return instrumented(UNWIND).getDeclaredConstructor().newInstance();
  }

  private Class<?> instrumented(String name) throws IOException, ClassNotFoundException {
    ClassLoader loader = getClass().getClassLoader();
    byte[] woven = LoggingAgent.instrument(loader, bytesOf(name), Set.of(), new NoCallHook());
    return new FixtureLoader(loader, name, woven).loadClass(name);
  }

  private byte[] bytesOf(String name) throws IOException {
    String resource = name.replace('.', '/') + ".class";
    try (InputStream in = getClass().getClassLoader().getResourceAsStream(resource)) {
      if (in == null) {
        throw new IOException("fixture not on the test classpath: " + resource);
      }
      return in.readAllBytes();
    }
  }

  /** enter, exit and throw events as "t m+desc depth [outcome exc]", in emission order. */
  private List<String> summaries() {
    return events("enter", "exit", "throw").stream()
        .map(
            e ->
                Stream.of(
                        text(e, "t"),
                        text(e, "m") + text(e, "desc"),
                        number(e, "depth"),
                        text(e, "outcome"),
                        text(e, "exc"))
                    .filter(s -> !s.isEmpty())
                    .collect(Collectors.joining(" ")))
        .toList();
  }

  private List<String> events(String... types) {
    List<String> prefixes = Arrays.stream(types).map(t -> "[J] {\"t\":\"" + t + "\"").toList();
    String out = captured.toString(StandardCharsets.UTF_8);
    return Arrays.stream(out.split("\\R"))
        .filter(l -> prefixes.stream().anyMatch(l::startsWith))
        .map(l -> l.substring("[J] ".length()))
        .toList();
  }

  private static String text(String event, String key) {
    Matcher m = Pattern.compile("\"" + key + "\":\"([^\"]*)\"").matcher(event);
    return m.find() ? m.group(1) : "";
  }

  private static String number(String event, String key) {
    Matcher m = Pattern.compile("\"" + key + "\":(-?\\d+)").matcher(event);
    return m.find() ? m.group(1) : "";
  }
}
```

- [ ] **Step 3: Run the tests and confirm they fail**

Run: `cd logging-agent && mvn test -q -Dtest=ExitIntegrityTest`

Expected: all five fail.
- The crossing-frames and escaping tests show no `exit … throw` lines, and the depths drift after the `throw` events.
- The constructor test shows `enter <init>(I)V 1` before `enter checked(I)I 2`.

- [ ] **Step 4: Implement exits in the agent runtime**

In `LoggingAgent.java`, add these next to the other field and value constants:

```java
    private static final String F_OUTCOME = "outcome";
    private static final String F_EXC     = "exc";
    private static final String OUTCOME_RETURN = "return";
    private static final String OUTCOME_THROW  = "throw";
```

Replace `logThrow` and `logExit` with these, and add `logUnwind` and `exitEvent`:

```java
    /** Emitted before every ATHROW: the throw site and its line. Depth is left to the exit. */
    public static void logThrow(String location, int line, String desc) {
        int d = DEPTH.get();
        guarded(() -> {
            if (Boolean.getBoolean(PROP_JSON)) {
                jsonEvent(T_THROW, location, line).str(F_DESC, desc).num(F_DEPTH, d).stack().emit();
            } else if (isTraceOrBranchEnabled()) {
                out().println("[Throw] " + location + ":" + line + " @D=" + d);
            }
        });
    }

    /** Emitted before every *RETURN. Decrements depth after logging. */
    public static void logExit(String location, String desc) {
        int d = DEPTH.get();
        guarded(() -> {
            if (Boolean.getBoolean(PROP_JSON)) {
                exitEvent(location, desc, d).str(F_OUTCOME, OUTCOME_RETURN).emit();
            } else if (isTraceOrBranchEnabled()) {
                out().println("[Exit] " + location + " @D=" + d);
            }
        });
        DEPTH.set(Math.max(0, d - 1));
    }

    /**
     * Emitted by the catch-all handler woven around every entered method body, as an exception
     * leaves the method. The handler rethrows, so the program sees the exception unchanged.
     */
    public static void logUnwind(Throwable thrown, String location, String desc) {
        int d = DEPTH.get();
        String exc = thrown.getClass().getName();
        guarded(() -> {
            if (Boolean.getBoolean(PROP_JSON)) {
                exitEvent(location, desc, d).str(F_OUTCOME, OUTCOME_THROW).str(F_EXC, exc).emit();
            } else if (isTraceOrBranchEnabled()) {
                out().println("[Exit] " + location + " threw " + exc + " @D=" + d);
            }
        });
        DEPTH.set(Math.max(0, d - 1));
    }

    private static JsonEvent exitEvent(String location, String desc, int d) {
        int sep = location.indexOf("::");
        return new JsonEvent(T_EXIT)
                .str(F_CLS, sep >= 0 ? location.substring(0, sep)  : location)
                .str(F_M,   sep >= 0 ? location.substring(sep + 2) : "")
                .str(F_DESC, desc)
                .num(F_DEPTH, d);
    }
```

- [ ] **Step 5: Weave the enter at `onMethodEnter` and the catch-all at `visitMaxs`**

In `LoggingMethodVisitor`:
- Add `private static final String LOG_UNWIND_DESC = "(Ljava/lang/Throwable;Ljava/lang/String;Ljava/lang/String;)V";` and the field `private final Label bodyStart = new Label();`.
- Delete the `visitCode` override.
- Add:

```java
        /**
         * Runs at the top of a method, or straight after super(...)/this(...) in a constructor.
         * The try range starts here: before super(...) `this` is uninitialized, and a handler
         * covering it is legal bytecode that javac never emits and verifiers handle badly.
         */
        @Override
        protected void onMethodEnter() {
            if (!doEnterExit) return;
            mv.visitLdcInsn(locationLabel);
            mv.visitLdcInsn(methodDesc);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logEnter",
                    LOG_ENTER_EXIT_DESC, false);
            mv.visitLabel(bodyStart);
        }

        /**
         * Appends the catch-all after every handler the method already has, so it only sees
         * exceptions the method itself does not catch: it logs the unwinding exit and rethrows.
         */
        @Override
        public void visitMaxs(int maxStack, int maxLocals) {
            if (doEnterExit) {
                Label handler = new Label();
                mv.visitTryCatchBlock(bodyStart, handler, handler, null);
                mv.visitLabel(handler);
                mv.visitInsn(Opcodes.DUP);
                mv.visitLdcInsn(locationLabel);
                mv.visitLdcInsn(methodDesc);
                mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logUnwind",
                        LOG_UNWIND_DESC, false);
                mv.visitInsn(Opcodes.ATHROW);
            }
            super.visitMaxs(maxStack, maxLocals);
        }
```

Notes on this weaving:
- Everything goes to `mv` directly. That keeps the handler's own `ATHROW` out of this visitor's `visitInsn`, which would otherwise weave a `logThrow` in front of it.
- Leave the `visitInsn` override as it is. It still weaves `logExit` before `*RETURN` and `logThrow` before `ATHROW`.

- [ ] **Step 6: Run the agent suite and fix the one exact `exit` literal**

Run: `cd logging-agent && mvn test -q`

Expected: `ExitIntegrityTest` passes, and `TraceIdentityTest.enter_and_exit_carry_the_method_descriptor` fails, because `exit` now ends with `outcome`. That failure is the intended format change, not a weakened assertion.

Change the expected exit literal's tail from `+ "\",\"depth\":1}"` to `+ "\",\"depth\":1,\"outcome\":\"return\"}"`. Re-run and confirm everything passes.

- [ ] **Step 7: Mutation-check**

Temporarily change each of these, confirm the named test fails, then restore it:
- Comment out `mv.visitTryCatchBlock(…)`. The crossing-frames and escaping tests must fail.
- Restore `DEPTH.set(Math.max(0, d - 1));` in `logThrow`. `a_throw_caught_in_the_same_method…` must fail.

- [ ] **Step 8: Write the failing `trace_walk` tests**

In `python/tests/test_trace_walk.py`:

Change the `_exit` helper to:

```python
def _exit(cls="com.example.C", m="work", desc="(I)V", depth=1):
    return {
        "t": "exit",
        "cls": cls,
        "m": m,
        "desc": desc,
        "depth": depth,
        "outcome": "return",
    }
```

Add these helpers beside it:

```python
def _unwind(exc, cls="com.example.C", m="work", desc="(I)V", depth=1):
    return {**_exit(cls, m, desc, depth), "outcome": "throw", "exc": exc}


def _throw(line, cls="com.example.C", m="work", desc="(I)V", depth=1):
    return {"t": "throw", "cls": cls, "m": m, "desc": desc, "l": line, "depth": depth}
```

Replace `test_a_throwing_invocation_is_marked_as_such` with these three tests, which reverse its expectation:

```python
    def test_a_throw_is_a_body_item_and_does_not_close_the_frame(self):
        (inv,) = _walk(
            _enter(), _step(14, 0), _throw(15), _step(16, 1), _exit()
        )["roots"]
        assert inv["exitKind"] == "normal"
        assert inv["exception"] == ""
        assert inv["body"] == [
            {"what": "step", "line": 14, "site": 0},
            {"what": "throw", "line": 15},
            {"what": "step", "line": 16, "site": 1},
        ]

    def test_an_unwinding_exit_marks_the_frame_threw_and_names_the_exception(self):
        (inv,) = _walk(
            _enter(),
            _call(15, 1),
            _enter(cls="com.example.B", m="record", depth=2),
            _throw(20, cls="com.example.B", m="record", depth=2),
            _unwind(
                "java.lang.IllegalStateException",
                cls="com.example.B",
                m="record",
                depth=2,
            ),
            _exit(),
        )["roots"]
        assert (inv["exitKind"], inv["exception"]) == ("normal", "")
        (callee,) = inv["body"][0]["callees"]
        assert callee == {
            "method": {"cls": "com.example.B", "method": "record", "desc": "(I)V"},
            "exitKind": "threw",
            "exception": "java.lang.IllegalStateException",
            "body": [{"what": "throw", "line": 20}],
        }

    def test_an_exit_without_an_outcome_is_not_accepted(self):
        bare = {"t": "exit", "cls": "com.example.C", "m": "work", "depth": 1}
        with pytest.raises(KeyError):
            tuple(read_events(_ndjson(_enter(), bare)))
```

Add `import pytest` at the top of the file. In `TestReadEvents.test_reads_an_enter_with_its_full_identity`, the expected `Event` stays as it is, because the new fields default.

In `python/tests/test_pipeline_io.py`, replace lines 219–220 with:

```python
                '[J] {"t": "exit", "depth": 1, "outcome": "return"}',
                '[J] {"t": "exit", "depth": 0, "outcome": "return"}',
```

In `python/tests/rehydrate.py`, add `"exception": node["exception"],` to `_nest`'s dict, after `"exitKind"`.

- [ ] **Step 9: Run them and confirm they fail**

Run: `cd python && uv run pytest tests/test_trace_walk.py -q`

Expected:
- the three new tests fail
- the rest error in `rehydrate` with `KeyError: 'exception'`

- [ ] **Step 10: Implement in `trace_walk.py`**

Add the `Outcome` enum after `EventKind`:

```python
class Outcome(Enum):
    RETURN = "return"
    THROW = "throw"
    NONE = ""
```

Append two fields to `Event`: `outcome: Outcome = Outcome.NONE` and `exception: str = ""`.

Add these functions and wire them into `_event_of`, as `outcome=_outcome_of(raw), exception=raw.get("exc", ""),`:

```python
def _outcome_of(raw: dict) -> Outcome:
    if raw.get("t", "") != EventKind.EXIT.value:
        return Outcome.NONE
    return Outcome(raw["outcome"])
```

Add this after `ExitKind`:

```python
_EXIT_KIND = {Outcome.RETURN: ExitKind.NORMAL, Outcome.THROW: ExitKind.THREW}
```

In `walk_lines`, replace the combined `EXIT`/`THROW` branch with:

```python
        elif event.kind is EventKind.THROW and stack:
            stack[-1].body.append({"what": "throw", "line": event.line})
        elif event.kind is EventKind.EXIT and stack:
            yield from _emit(stack, _EXIT_KIND[event.outcome], event.exception, files)
```

The end-of-stream loop becomes `yield from _emit(stack, ExitKind.UNTERMINATED, "", files)`.

Change `_emit` to `_emit(stack, exit_kind, exception, files)`, and add `"exception": exception,` after `"exitKind"` in the node fields.

Update the module docstring's second paragraph so it says that throws are body items and that an `exit` carries how the invocation ended.

- [ ] **Step 11: Run the Python walk and pipeline tests**

Run: `cd python && uv run pytest tests/test_trace_walk.py tests/test_pipeline_io.py tests/test_trace_project.py tests/test_trace_fold.py -q`
Expected: all pass.

- [ ] **Step 12: Write the failing `trace_narrate` test**

In `python/tests/test_trace_narrate.py`:
- Add `"exception": "",` to the `_node` helper's dict, after `"exitKind"`.
- In the test around line 266 that sets `"exitKind": "threw"`, add `"exception": "java.lang.IllegalStateException",` to that node.
- Change the expected string to `"demo.Demo.m()V [threw java.lang.IllegalStateException]"`.

Run: `cd python && uv run pytest tests/test_trace_narrate.py -q`
Expected: that one test fails, with `[threw]` in the actual output.

- [ ] **Step 13: Implement the narrate marker**

In `trace_narrate.py`, change the last line of `_exit_marker` to:

```python
    return f" [threw {inv['exception']}]"
```

Run: `cd python && uv run pytest tests/test_trace_narrate.py -q`
Expected: all pass.

- [ ] **Step 14: Update the docs**

- **`LoggingAgent.java` header javadoc:**
  - Replace the exit-event block with both forms: `[J] {"t":"exit",…,"depth":1,"outcome":"return"}` and `[J] {"t":"exit",…,"depth":1,"outcome":"throw","exc":"java.lang.IllegalStateException"}`.
  - Add one sentence: every enter is matched by exactly one exit; an exception leaving the method produces the `throw` outcome.
  - Change the throw-event description to "identifies the throw site; does not end the method — the exit does".
- **`docs/tools/logging-agent.md`:**
  - Line 110: replace the exit example with the two forms above.
  - Line 111: keep the throw example.
  - In the event reference, document `outcome` (`return` or `throw`) and `exc` (fully qualified exception class, `throw` only).
  - Add `[Exit] com.example.MyClass::myMethod threw java.lang.IllegalStateException @D=1` to the text examples.
- **`docs/tools/trace-walk.md`:**
  - Add `"exception"` to the node shape on line 33 and the example on line 83.
  - Line 90: `threw` now means "ended by an exception leaving the method; `exception` names its class".
  - Add the `{"what": "throw", "line"}` body item wherever the body items are listed.
- **`docs/tools/trace-narrate.md`** line 94: `… [threw <exception class>]`.

- [ ] **Step 15: Commit**

```bash
git add logging-agent/src python/org/mojo/tools/trace_walk.py python/org/mojo/tools/trace_narrate.py \
  python/tests/rehydrate.py python/tests/test_trace_walk.py python/tests/test_pipeline_io.py \
  python/tests/test_trace_narrate.py docs/tools/logging-agent.md docs/tools/trace-walk.md \
  docs/tools/trace-narrate.md
git commit -m "feat(agent): every enter gets one exit, recording whether it returned or threw"
```

---

### Task 3: Thread identity

Every event carries `tid`, and each thread is announced once. The consumers keep one stack per thread.

**Files:**
- Modify: `logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java` (`JsonEvent`, a new `ANNOUNCED` and `text(…)`, every text-mode `println`, the header javadoc)
- Create: `logging-agent/src/test/java/tools/bytecode/agent/ThreadIdentityTest.java`
- Modify the existing agent tests that compare whole lines: `FileSinkTest.java`, `CallHookEmissionTest.java`, `CallHookInstrumentationTest.java`, `SwitchInstrumentationTest.java`, `TraceIdentityTest.java`
- Modify: `python/org/mojo/tools/trace_walk.py`, `python/tests/rehydrate.py`, `python/tests/test_trace_walk.py`, `python/tests/test_pipeline_io.py`
- Modify: `python/org/mojo/tools/trace_md.py`, `python/org/mojo/tools/trace_md_html.py`, `python/tests/test_trace_md.py`, `python/tests/test_trace_md_html.py`
- Modify: `python/org/mojo/tools/trace_narrate.py`, `python/tests/test_trace_narrate.py`
- Create: `test-fixtures/src/com/example/app/ThreadedUnwindDemo.java`, `test-fixtures/tests/test_trace_threads.sh`
- Modify docs: `docs/tools/logging-agent.md`, `docs/tools/trace-walk.md`, `docs/tools/trace-md.md`, `docs/tools/trace-narrate.md`

**Interfaces:**
- Consumes: the Task 2 exit format, `walk_lines`'s `_emit(stack, exit_kind, exception, files)`, and the `_node` helper in the narrate tests.
- Produces:
  - **Agent:**
    - `static final ThreadLocal<Boolean> ANNOUNCED`, package-private like `DEPTH`. Tests reset it.
    - Every JSON event starts `{"t":"<type>","tid":N,`.
  - **`trace_walk`:**
    - `EventKind.THREAD = "thread"`
    - `Event.tid: int = 0` and `Event.name: str = ""`
  - **Walk nodes:**
    - Every invocation node gains `"tid": int`.
    - Root nodes also gain `"thread": {"tid": int, "name": str}`.
  - **`trace_md`:**
    - `EventType.THREAD`
    - `Event.tid: int` and `Event.name: str`
    - `@dataclass(frozen=True) class ThreadGroup: tid: int; name: str; items: tuple[OutlineItem, ...]`
    - `build_thread_outlines(events: Sequence[Event]) -> tuple[ThreadGroup, ...]`
    - `thread_view(groups: Sequence[ThreadGroup]) -> tuple[OutlineItem, ...]`
    - `OutlineItem` includes `ThreadGroup`.
  - **`trace_narrate`:** a `Thread <name> (<tid>)` header per thread when roots span more than one thread.

- [ ] **Step 1: Write the failing thread test**

`logging-agent/src/test/java/tools/bytecode/agent/ThreadIdentityTest.java`:

```java
package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicLong;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/** Each thread is announced once, by name, before its first event; every event names its thread. */
class ThreadIdentityTest {

  private static final String UNWIND = "tools.bytecode.agent.fixtures.UnwindFixture";

  private PrintStream realErr;
  private ByteArrayOutputStream captured;

  @BeforeEach
  void setUp() {
    LoggingAgent.DEPTH.set(0);
    LoggingAgent.ANNOUNCED.set(true);
    realErr = System.err;
    captured = new ByteArrayOutputStream();
    System.setErr(new PrintStream(captured, true, StandardCharsets.UTF_8));
    System.setProperty("logging.agent.json", "true");
  }

  @AfterEach
  void tearDown() {
    System.setErr(realErr);
    System.clearProperty("logging.agent.json");
    LoggingAgent.DEPTH.set(0);
  }

  @Test
  void each_thread_is_announced_once_and_tags_every_event_it_emits() throws Exception {
    Class<?> fixture = instrumented();
    Object a = fixture.getDeclaredConstructor().newInstance();
    Object b = fixture.getDeclaredConstructor().newInstance();
    captured.reset();

    long first = runOnThread(fixture, a, "worker \"a\"");
    long second = runOnThread(fixture, b, "worker-b");

    assertEquals(
        List.of(
            "{\"t\":\"thread\",\"tid\":" + first + ",\"name\":\"worker \\\"a\\\"\"}",
            "{\"t\":\"thread\",\"tid\":" + second + ",\"name\":\"worker-b\"}"),
        events("thread"));
    assertEquals(
        List.of(
            "thread " + first,
            "enter " + first,
            "throw " + first,
            "exit " + first,
            "thread " + second,
            "enter " + second,
            "throw " + second,
            "exit " + second),
        events("thread", "enter", "throw", "exit").stream()
            .map(e -> text(e, "t") + " " + number(e, "tid"))
            .toList());
  }

  /**
   * Runs catchesItsOwnThrow on a fresh named thread, waits for it, and returns its id. The
   * subjects are built on the test thread beforehand, so only the workers' events are captured.
   */
  private long runOnThread(Class<?> fixture, Object subject, String name) throws Exception {
    AtomicLong tid = new AtomicLong();
    Thread worker =
        new Thread(
            () -> {
              tid.set(Thread.currentThread().threadId());
              try {
                fixture.getMethod("catchesItsOwnThrow", int.class).invoke(subject, 3);
              } catch (ReflectiveOperationException e) {
                throw new IllegalStateException(e);
              }
            },
            name);
    worker.start();
    worker.join();
    return tid.get();
  }

  private Class<?> instrumented() throws IOException, ClassNotFoundException {
    ClassLoader loader = getClass().getClassLoader();
    byte[] woven = LoggingAgent.instrument(loader, bytesOf(), Set.of(), new NoCallHook());
    return new FixtureLoader(loader, UNWIND, woven).loadClass(UNWIND);
  }

  private byte[] bytesOf() throws IOException {
    String resource = UNWIND.replace('.', '/') + ".class";
    try (InputStream in = getClass().getClassLoader().getResourceAsStream(resource)) {
      if (in == null) {
        throw new IOException("fixture not on the test classpath: " + resource);
      }
      return in.readAllBytes();
    }
  }

  private List<String> events(String... types) {
    List<String> prefixes = Arrays.stream(types).map(t -> "[J] {\"t\":\"" + t + "\"").toList();
    String out = captured.toString(StandardCharsets.UTF_8);
    return Arrays.stream(out.split("\\R"))
        .filter(l -> prefixes.stream().anyMatch(l::startsWith))
        .map(l -> l.substring("[J] ".length()))
        .toList();
  }

  private static String text(String event, String key) {
    Matcher m = Pattern.compile("\"" + key + "\":\"([^\"]*)\"").matcher(event);
    return m.find() ? m.group(1) : "";
  }

  private static String number(String event, String key) {
    Matcher m = Pattern.compile("\"" + key + "\":(-?\\d+)").matcher(event);
    return m.find() ? m.group(1) : "";
  }
}
```

- [ ] **Step 2: Run it and confirm it fails**

Run: `cd logging-agent && mvn test -q -Dtest=ThreadIdentityTest`
Expected: a compile error on `LoggingAgent.ANNOUNCED`.

- [ ] **Step 3: Implement `tid`, the announcement and the text suffix**

In `LoggingAgent.java`:

1. Add the constants `T_THREAD = "thread"`, `F_TID = "tid"` and `F_NAME = "name"`.
2. Next to `DEPTH`, add:

```java
    /** Per-thread flag: whether this thread's "thread" event has been written. */
    static final ThreadLocal<Boolean> ANNOUNCED = ThreadLocal.withInitial(() -> false);

    private static long tid() {
        return Thread.currentThread().threadId();
    }

    /** One text-mode event line, tagged with the emitting thread. */
    private static void text(String line) {
        out().println(line + " T=" + tid());
    }
```

3. In every runtime log method, replace `out().println(` with `text(`. That covers:
   - `logCallSite`, `onCallHook`, `logClass`
   - `logEnter`, `logThrow`, `logExit`, `logUnwind`
   - `logLine`, `logInvoke`
   - `logBranch`, `logNullBranch`, `logRefCmpBranch`, `logCmpBranch`, `emitSwitch`
4. In `JsonEvent`, change the constructor and `emit`:

```java
        JsonEvent(String type) {
            sb = new StringBuilder("{\"t\":").append(jsonStr(type))
                    .append(",").append(jsonStr(F_TID)).append(":").append(tid());
        }

        /** Bare NDJSON to a file sink; "[J] "-framed on the shared stderr stream. */
        void emit() {
            announceThread();
            write(sb + "}");
        }

        /**
         * The first event a thread emits is preceded by its "thread" event. Both lines are written
         * from the emitting thread, so the announcement always comes before that thread's events.
         */
        private static void announceThread() {
            if (ANNOUNCED.get()) return;
            ANNOUNCED.set(true);
            write(new JsonEvent(T_THREAD).str(F_NAME, Thread.currentThread().getName()).sb + "}");
        }

        private static void write(String json) {
            out().println(FILE_SINK ? json : "[J] " + json);
        }
```

5. Check: `grep -c 'out().println' logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java` prints `2`, one in `text` and one in `JsonEvent.write`.

- [ ] **Step 4: Run the agent suite and update the whole-line assertions**

Run: `cd logging-agent && mvn test -q`

Expected:
- `ThreadIdentityTest` passes.
- The whole-line comparisons in the five existing test files fail, because they lack `tid`, ` T=` or the main thread's `thread` line.

These are format changes, not weakened assertions. Update them as follows.

- **In each of the five files**, add `private static final String TID = ",\"tid\":" + Thread.currentThread().threadId();`. Then, in every expected JSON literal, split after `{"t":"<type>"` and insert `+ TID +`. For example:

```java
            "{\"t\":\"branch\"" + TID + ",\"cls\":\"com.example.MyClass\",\"m\":\"myMethod\",\"l\":58,\"site\":0,"
```

  JUnit runs these tests on the thread that loads the class, so `TID` matches.
- **For every expected text literal** (`[Branch] …`, `[Trace] …`, `[Hook] …`), append `+ " T=" + Thread.currentThread().threadId()`.
- **`FileSinkTest`:**
  - `setUp` gains `LoggingAgent.ANNOUNCED.set(false);`.
  - Add `private static final String THREAD = "{\"t\":\"thread\"" + TID + ",\"name\":\"" + Thread.currentThread().getName() + "\"}";`.
  - The JSON whole-file expectations change as follows:
    - `json_events_are_written_to_the_file_without_the_stderr_prefix` expects `List.of(THREAD, <branch line>)`.
    - `every_file_line_is_standalone_json` expects size `4`.
    - `no_events_reach_stderr_while_a_file_sink_is_open` expects size `4`.
    - `buffered_events_are_flushed_by_close` expects size `2`.
    - `without_a_file_sink_json_events_keep_the_stderr_prefix` expects `List.of("[J] " + THREAD, "[J] " + <branch line>)`.
    - `closing_restores_the_default_stderr_sink` expects size `2`.
  - Text mode writes no thread line, so the text expectations only gain ` T=`.
- **`CallHookEmissionTest`, `CallHookInstrumentationTest`, `SwitchInstrumentationTest`, `TraceIdentityTest`:** `setUp` gains `LoggingAgent.ANNOUNCED.set(true);`. These tests are not about the announcement. They filter by event type or compare one event, and a stray `thread` line would make the result depend on test order.

Confirm nothing was missed. This command prints any expected literal still lacking `TID`:

```bash
grep -n '{\\"t\\":\\"[a-z]*\\",' logging-agent/src/test/java/tools/bytecode/agent/*.java
```

Expected: no output. The `events(...)` prefix filters build `{"t":"<type>"` with no trailing comma, so they do not match.

Re-run `mvn test -q`. Everything passes.

- [ ] **Step 5: Mutation-check**

Temporarily make each change below, confirm `each_thread_is_announced…` fails, and restore the code each time:
- Delete `announceThread();` from `emit`.
- Change `tid()` to return `0`.

- [ ] **Step 6: Write the failing `trace_walk` tests**

In `python/tests/test_trace_walk.py`:
- Give every event helper (`_enter`, `_exit`, `_step`, `_call`, `_throw`; `_unwind` inherits) a `tid=1` keyword, and add `"tid": tid` to the dict it returns.
- Add `"tid": 1` to every other event literal in the file, whether a dict or a JSON string. `grep -n '"t":' tests/test_trace_walk.py` finds them; there are 11 outside the helpers.
- Add a helper:

```python
def _thread(tid, name):
    return {"t": "thread", "tid": tid, "name": name}
```

Add this class:

```python
class TestThreads:
    def test_interleaved_threads_build_separate_trees_tagged_with_their_thread(self):
        doc = _walk(
            _thread(1, "main"),
            _enter(m="a", tid=1),
            _thread(7, "worker"),
            _enter(m="b", tid=7),
            _step(14, 0, m="a", tid=1),
            _step(30, 0, m="b", tid=7),
            _exit(m="a", tid=1),
            _exit(m="b", tid=7),
        )
        assert [
            (r["method"]["method"], r["tid"], r["thread"], r["body"])
            for r in doc["roots"]
        ] == [
            ("a", 1, {"tid": 1, "name": "main"}, [{"what": "step", "line": 14, "site": 0}]),
            ("b", 7, {"tid": 7, "name": "worker"}, [{"what": "step", "line": 30, "site": 0}]),
        ]

    def test_a_callee_carries_its_tid_and_only_the_root_carries_the_thread(self):
        (root,) = _walk(
            _thread(3, "pool-1"),
            _enter(tid=3),
            _call(15, 1, tid=3),
            _enter(cls="com.example.B", m="record", depth=2, tid=3),
            _exit(cls="com.example.B", m="record", depth=2, tid=3),
            _exit(tid=3),
        )["roots"]
        (callee,) = root["body"][0]["callees"]
        assert (root["tid"], root["thread"]) == (3, {"tid": 3, "name": "pool-1"})
        assert callee["tid"] == 3
        assert "thread" not in callee

    def test_a_thread_whose_announcement_was_cut_off_keeps_its_tid_with_no_name(self):
        (root,) = _walk(_enter(tid=9), _exit(tid=9))["roots"]
        assert root["thread"] == {"tid": 9, "name": ""}

    def test_frames_left_open_are_closed_unterminated_per_thread(self):
        doc = _walk(
            _enter(m="a", tid=1),
            _enter(m="b", tid=2),
            _exit(m="a", tid=1),
        )
        assert [(r["method"]["method"], r["exitKind"]) for r in doc["roots"]] == [
            ("a", "normal"),
            ("b", "unterminated"),
        ]

    def test_an_event_without_a_tid_is_not_accepted(self):
        with pytest.raises(KeyError):
            tuple(read_events(_ndjson({"t": "enter", "cls": "C", "m": "m"})))
```

In `TestReadEvents.test_reads_an_enter_with_its_full_identity`, add `tid=1` to the expected `Event`.

In `python/tests/rehydrate.py`, `_nest` returns:

```python
    return {
        "method": node["method"],
        "tid": node["tid"],
        **({"thread": node["thread"]} if "thread" in node else {}),
        "exitKind": node["exitKind"],
        "exception": node["exception"],
        "body": [ ... unchanged ... ],
    }
```

In `python/tests/test_pipeline_io.py`, add `"tid": 1` to every event on lines 214–220, and insert `'[J] {"t": "thread", "tid": 1, "name": "main"}',` before line 214.

Run: `cd python && uv run pytest tests/test_trace_walk.py -q`
Expected: fails, with `KeyError: 'tid'` from `rehydrate` and the new tests failing.

- [ ] **Step 7: Implement per-thread walking**

In `trace_walk.py`:
- Add `THREAD = "thread"` to `EventKind`.
- Append `tid: int = 0` and `name: str = ""` to `Event`, and set `tid=raw["tid"], name=raw.get("name", ""),` in `_event_of`.
- Add `tid: int` to `_Frame`, after `id`, so its fields are `id, tid, method, body, open_call`.

Replace `walk_lines`' state and loop head with:

```python
    ids = Ids()
    stacks: dict[int, list[_Frame]] = {}
    names: dict[int, str] = {}
    files: dict[str, str] = {}

    for event in events:
        stack = stacks.setdefault(event.tid, [])
        if event.kind is EventKind.THREAD:
            names[event.tid] = event.name
        elif event.kind is EventKind.CLASS and event.file:
            files[event.method.cls] = event.file
        elif event.kind is EventKind.ENTER:
            stack.append(_Frame(ids.next(), event.tid, event.method, []))
```

The remaining branches are unchanged. They already use `stack`, which is now that thread's stack. Pass `names` as the last argument of both `_emit` calls. The end of the stream becomes:

```python
    for stack in stacks.values():
        while stack:
            yield from _emit(stack, ExitKind.UNTERMINATED, "", files, names)
```

`_emit` becomes:

```python
def _emit(
    stack: list[_Frame],
    exit_kind: ExitKind,
    exception: str,
    files: dict[str, str],
    names: dict[int, str],
) -> Iterator[str]:
    frame = stack.pop()
    thread = {} if stack else {"thread": {"tid": frame.tid, "name": names.get(frame.tid, "")}}
    yield node_line(
        NodeKind.INVOCATION,
        frame.id,
        {
            "depth": len(stack),
            "tid": frame.tid,
            **thread,
            "method": _method_json(frame.method),
            "file": files.get(frame.method.cls, ""),
            "exitKind": exit_kind.value,
            "exception": exception,
            "body": frame.body,
        },
    )
    if not stack:
        return
    yield edge_line(EdgeKind.CALL, stack[-1].id, frame.id, _link_slot(stack[-1]))
```

Add one sentence to the module docstring: events are grouped into one call stack per `tid`, so interleaved threads build separate trees.

Run: `cd python && uv run pytest tests/test_trace_walk.py tests/test_pipeline_io.py tests/test_trace_project.py tests/test_trace_fold.py -q`
Expected: all pass.

- [ ] **Step 8: Write the failing `trace_md` tests**

In `python/tests/test_trace_md.py`:
- Add `MAIN_TID = 1`.
- Give every event helper (`_enter`, `_exit`, `_trace`, `_branch`, `_sql`) a `tid: int = MAIN_TID` parameter that sets `"tid": tid`.
- Add `"tid": MAIN_TID` to every other event literal, whether a dict or a JSON string. `grep -n '"t":' tests/test_trace_md.py` lists all 11 sites, the helpers included.
- Add `"outcome": "return"` to `_exit`'s dict, so the fixture matches the agent's format.
- Add a helper:

```python
def _thread(tid: int, name: str) -> dict[str, object]:
    return {"t": "thread", "tid": tid, "name": name}
```

Import `ThreadGroup`, `build_thread_outlines` and `thread_view`, and add:

```python
def test_build_thread_outlines_gives_each_thread_its_own_tree(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [
            _thread(1, "main"),
            _enter("outer", tid=1),
            _thread(7, "worker"),
            _enter("inner", tid=7),
            _trace(4, "outer", tid=1),
            _trace(20, "inner", tid=7),
            _exit("outer", tid=1),
            _exit("inner", tid=7),
        ],
    )

    groups = build_thread_outlines(read_events(ndjson_file))

    assert [(g.tid, g.name) for g in groups] == [(1, "main"), (7, "worker")]
    assert [[(f.method, f.items[0].start_line) for f in g.items] for g in groups] == [
        [("outer", 4)],
        [("inner", 20)],
    ]


def test_thread_view_is_the_bare_outline_for_a_single_thread(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(ndjson_file, [_thread(1, "main"), _enter(), _trace(4), _exit()])

    view = thread_view(build_thread_outlines(read_events(ndjson_file)))

    assert [type(item).__name__ for item in view] == ["Frame"]


def test_render_markdown_heads_each_thread_when_there_are_several(tmp_path: Path) -> None:
    ndjson_file = tmp_path / "run.ndjson"
    _write_ndjson(
        ndjson_file,
        [
            _thread(1, "main"),
            _enter("outer", tid=1),
            _thread(7, "worker"),
            _enter("inner", tid=7),
            _exit("outer", tid=1),
            _exit("inner", tid=7),
        ],
    )
    outline = thread_view(build_thread_outlines(read_events(ndjson_file)))

    report = render_markdown(ndjson_file, outline, events_read=6, events_kept=6)

    body = report.split("```")[1].strip("\n").splitlines()
    assert body == [
        "Thread main (1)",
        "  CALL Flow.outer",
        "Thread worker (7)",
        "  CALL Flow.inner",
    ]
```

In `python/tests/test_trace_md_html.py`, import `ThreadGroup` and add:

```python
def test_a_thread_group_renders_as_an_open_disclosure_headed_by_the_thread() -> None:
    page = _render(ThreadGroup(tid=7, name="worker", items=(_code(),)))

    assert '<details class="thread" open>' in page
    assert '<summary><span class="kind">THREAD</span> worker (7)</summary>' in page
```

Run: `cd python && uv run pytest tests/test_trace_md.py tests/test_trace_md_html.py -q`
Expected: an `ImportError` on `ThreadGroup`.

- [ ] **Step 9: Implement thread groups in `trace_md`**

In `trace_md.py`:
- Add `THREAD = "thread"` to `EventType`.
- Append `tid: int` and `name: str` to `Event`.
- In `_to_event`, set `tid=int(raw["tid"]), name=str(raw.get("name", "")),`.
- Add the dataclass after `Repeat`:

```python
@dataclass(frozen=True)
class ThreadGroup:
    """One thread's share of the outline, shown under its own heading when a run used several."""

    tid: int
    name: str
    items: tuple[OutlineItem, ...]
```

- Change `OutlineItem` to `CodeBlock | Branch | Query | QueryGroup | Throw | Frame | Repeat | ThreadGroup`.
- Add after `build_outline`:

```python
def build_thread_outlines(events: Sequence[Event]) -> tuple[ThreadGroup, ...]:
    """One call tree per thread, in the order threads first emitted an event.

    Frames nest only within a thread, so a single stack across threads would hang one thread's
    calls inside another's.
    """
    names = {e.tid: e.name for e in events if e.event_type == EventType.THREAD}
    activity = tuple(e for e in events if e.event_type != EventType.THREAD)
    tids = tuple(dict.fromkeys(e.tid for e in activity))
    return tuple(
        ThreadGroup(
            tid=tid,
            name=names.get(tid, ""),
            items=build_outline(e for e in activity if e.tid == tid),
        )
        for tid in tids
    )


def thread_view(groups: Sequence[ThreadGroup]) -> tuple[OutlineItem, ...]:
    """The outline to render: a single thread's tree bare, several threads each under a heading."""
    if len(groups) == 1:
        return groups[0].items
    return tuple(groups)
```

- In `_walk`, recurse into a thread group: add `elif isinstance(item, ThreadGroup): yield from _walk(item.items, multiplier)`.
- In `_render_item`, add:

```python
        case ThreadGroup():
            return [
                f"{pad}Thread {item.name} ({item.tid})",
                *_render_items(item.items, style, depth + 1),
            ]
```

- In `main`, replace the `outline = collapse_repeats(...)` expression with:

```python
    groups = tuple(
        replace(
            group,
            items=collapse_repeats(
                mark_program_entries(
                    group_loose_queries(fold_straight_line(group.items)),
                    entry_patterns=tuple(args.program_entry),
                ),
                max_period=max(1, args.max_period),
            ),
        )
        for group in build_thread_outlines(kept)
    )
    outline = thread_view(groups)
```

The passes run per thread, before grouping, so none of them ever sees a `ThreadGroup`.

In `trace_md_html.py`:
- Import `ThreadGroup`.
- Add `case ThreadGroup(): return sum(map(_weight_of, item.items))` to `_weight_of`.
- Add `case ThreadGroup(): return any(map(_leads_to_entry, item.items))` to `_leads_to_entry`.
- In `_render_item`, add:

```python
        case ThreadGroup():
            return [
                '<details class="thread" open>',
                f'<summary>{_kind("THREAD")} {_escape(item.name)} ({item.tid})</summary>',
                *_render_items(item.items, style, depth),
                "</details>",
            ]
```

The items render at the same `depth`, so open-by-depth behaves as it would without the group.

Run: `cd python && uv run pytest tests/test_trace_md.py tests/test_trace_md_html.py -q`
Expected: all pass.

- [ ] **Step 10: Write the failing `trace_narrate` tests**

In `python/tests/test_trace_narrate.py`:
- Give `_node` two parameters, `tid=1` and `thread_name="main"`.
- Add `"tid": tid,` and `"thread": {"tid": tid, "name": thread_name},` to every node it builds. Only roots are read for `thread`, so putting it on children as well is harmless.

Then add to `TestNarrate`:

```python
    def test_roots_on_different_threads_are_grouped_under_thread_headers(self, tmp_path):
        folded = tmp_path / "fold.jsonl"
        folded.write_text(
            "\n".join(
                [
                    _node(1, {"cls": "demo.Demo", "method": "a", "desc": "()V"}, [], "s1"),
                    _node(
                        2,
                        {"cls": "demo.Demo", "method": "b", "desc": "()V"},
                        [],
                        "s2",
                        tid=7,
                        thread_name="worker",
                    ),
                    _node(3, {"cls": "demo.Demo", "method": "c", "desc": "()V"}, [], "s3"),
                ]
            )
            + "\n"
        )
        assert narrate_file(folded) == dedent(
            """\
            Thread main (1)
              demo.Demo.a()V
              demo.Demo.c()V
            Thread worker (7)
              demo.Demo.b()V"""
        )

    def test_a_single_thread_gets_no_header(self, tmp_path):
        folded = tmp_path / "fold.jsonl"
        folded.write_text(
            _node(1, {"cls": "demo.Demo", "method": "a", "desc": "()V"}, [], "s1") + "\n"
        )
        assert narrate_file(folded) == "demo.Demo.a()V"
```

Run: `cd python && uv run pytest tests/test_trace_narrate.py -q`
Expected: the grouping test fails, with no header lines in the output.

- [ ] **Step 11: Implement thread headers in narrate**

In `trace_narrate.py`, replace `_narrate` with:

```python
def _thread_of(root: dict) -> tuple[int, str]:
    return root["thread"]["tid"], root["thread"]["name"]


def _narrate(path: Path, index: Index) -> str:
    """Render roots by seeking, given a prebuilt index, grouped by thread when there are several.

    Roots are read twice -- once for their thread, once to render -- rather than held in memory,
    because a root's body is as large as the run it records.
    """
    with path.open("rb") as handle:
        threads = {root_id: _thread_of(_load(handle, index, root_id)) for root_id in index.roots}
        order = tuple(dict.fromkeys(threads.values()))
        depth = 0 if len(order) <= 1 else 1
        groups = [
            ([] if depth == 0 else [f"Thread {name} ({tid})"])
            + _collapse(
                [
                    _invocation_lines(_load(handle, index, root_id), depth, index, handle)
                    for root_id in index.roots
                    if threads[root_id] == (tid, name)
                ]
            )
            for tid, name in order
        ]
        return "\n".join(line for group in groups for line in group)


def _load(handle: BinaryIO, index: Index, node_id: int) -> dict:
    handle.seek(index.offsets[node_id])
    return json.loads(handle.readline())
```

Run: `cd python && uv run pytest tests/test_trace_narrate.py -q`
Expected: all pass.

- [ ] **Step 12: Add the end-to-end run**

Create `test-fixtures/src/com/example/app/ThreadedUnwindDemo.java`:

```java
package com.example.app;

/** Two named threads, run one after the other, each throwing two frames down and recovering. */
public class ThreadedUnwindDemo {

  public static void main(String[] args) throws InterruptedException {
    Thread first = new Thread(ThreadedUnwindDemo::work, "first");
    first.start();
    first.join();
    Thread second = new Thread(ThreadedUnwindDemo::work, "second");
    second.start();
    second.join();
  }

  static void work() {
    try {
      middle();
    } catch (IllegalStateException e) {
      recover();
    }
  }

  static void middle() {
    bottom();
  }

  static void bottom() {
    throw new IllegalStateException("boom");
  }

  static void recover() {}
}
```

Create `test-fixtures/tests/test_trace_threads.sh`:

```bash
#!/usr/bin/env bash
# Test: threads and unwinding end to end -- agent NDJSON through walk, project, fold, narrate.
source "$(cd "$(dirname "$0")/.." && pwd)/lib-test.sh"

echo "trace_threads"

AGENT="$REPO_ROOT/logging-agent/target/logging-agent-1.0.jar"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

if [ ! -f "$AGENT" ]; then
    echo "  Building logging-agent (mvn package)…"
    (cd "$REPO_ROOT/logging-agent" && mvn -q package -DskipTests)
fi

javac --release 21 -g -d "$WORK/classes" "$FIXTURE/src/com/example/app/ThreadedUnwindDemo.java"

cat > "$WORK/patterns.json" <<'JSON'
{
  "class_patterns": ["com\\.example\\.app\\.ThreadedUnwindDemo"],
  "opaque_call_patterns": ["java\\..*"],
  "method_patterns": []
}
JSON

java -javaagent:"$AGENT"=class_patterns="$WORK/patterns.json" \
     -Xbootclasspath/a:"$AGENT" \
     -Dlogging.agent.json=true -Dlogging.agent.trace=true \
     -Dlogging.agent.output="$WORK/trace.ndjson" \
     -cp "$WORK/classes" com.example.app.ThreadedUnwindDemo

$UV trace-walk    --input "$WORK/trace.ndjson" --output "$WORK/walk.jsonl"
$UV trace-project --input "$WORK/walk.jsonl" --source-dir "$FIXTURE/src" --output "$WORK/proj.jsonl"
$UV trace-fold    --input "$WORK/proj.jsonl" --output "$WORK/fold.jsonl"
$UV trace-narrate --input "$WORK/fold.jsonl" --output "$WORK/narrated.txt"

assert_json_field <(jq -sc '[.[] | select(.n=="inv" and has("thread")) | .thread.name]' "$WORK/walk.jsonl") \
    'join(",")' "first,second,main" "one root per thread, in post-order"
assert_json_field <(jq -sc '[.[] | select(.n=="inv" and .method.method=="bottom") | "\(.exitKind) \(.exception)"]' "$WORK/walk.jsonl") \
    'join(",")' "threw java.lang.IllegalStateException,threw java.lang.IllegalStateException" \
    "bottom unwinds on both threads"
assert_json_field <(jq -sc '[.[] | select(.n=="inv" and .method.method=="work") | .exitKind]' "$WORK/walk.jsonl") \
    'join(",")' "normal,normal" "work catches and returns on both threads"

assert_file_contains <(grep '^Thread ' "$WORK/narrated.txt" | sed 's/ ([0-9]*)$//' | paste -sd, -) \
    "^Thread first,Thread second,Thread main$" "narration heads each thread once, in root order"
assert_file_contains <(grep -c '^ *com\.example\.app\.ThreadedUnwindDemo\.bottom()V \[threw java\.lang\.IllegalStateException\]$' "$WORK/narrated.txt") \
    "^2$" "narration marks bottom as threw, once per thread"
assert_file_contains <(grep -c '^ *com\.example\.app\.ThreadedUnwindDemo\.middle()V \[threw java\.lang\.IllegalStateException\]$' "$WORK/narrated.txt") \
    "^2$" "narration marks middle as threw, once per thread"

report
```

`chmod +x test-fixtures/tests/test_trace_threads.sh`.

Run: `(cd logging-agent && mvn -q package -DskipTests) && bash test-fixtures/tests/test_trace_threads.sh`
Expected: every assertion passes.

If a narration line carries ` [no source]`, the projection did not find the source, and the two `grep -c` lines report `0`. Read `narrated.txt` and fix the cause. Do not loosen the regex.

Check the gate can fail: change `"first,second,main"` to `"main,first,second"`, confirm the script reports a failure, then restore it.

- [ ] **Step 13: Update the docs**

- **`LoggingAgent.java` header javadoc:**
  - Add `"tid":N` after `"t"` in every JSON example.
  - Add the thread event: `[J] {"t":"thread","tid":1,"name":"main"}`, emitted once per thread before its first event.
  - Append ` T=1` to every text example.
  - Say that `tid` is `Thread.threadId()`, unique for the JVM's lifetime and never reused.
- **`docs/tools/logging-agent.md`:**
  - Line 69: "Every event carries `tid` and `depth`".
  - Add `"tid":1` to every JSON example (lines 101–111 and 206).
  - Add the thread event to the list.
  - Append ` T=1` to every text example (lines 63 and 137–143).
  - Add a short "Threads" paragraph covering:
    - `tid` attributes every event, even in a filtered trace.
    - The `thread` event gives the name.
    - Lines never interleave mid-line, because each event is one `println`.
- **`docs/tools/trace-walk.md`:**
  - Node shape and example gain `"tid"`, and roots gain `"thread": {"tid", "name"}`.
  - Add one bullet: one call stack per thread, so interleaved threads give separate root trees.
- **`docs/tools/trace-md.md`:** a run with several threads shows one `Thread <name> (<tid>)` group per thread. A single-thread run looks as before.
- **`docs/tools/trace-narrate.md`:** add a row: `Thread <name> (<tid>)` heads each thread's roots when the run used more than one thread.

- [ ] **Step 14: Run everything**

Run: `bash run-all-tests.sh`
Expected: `All test suites passed.`

- [ ] **Step 15: Commit**

```bash
git add logging-agent/src python/org/mojo/tools/trace_walk.py python/org/mojo/tools/trace_md.py \
  python/org/mojo/tools/trace_md_html.py python/org/mojo/tools/trace_narrate.py python/tests \
  test-fixtures/src/com/example/app/ThreadedUnwindDemo.java test-fixtures/tests/test_trace_threads.sh \
  docs/tools/logging-agent.md docs/tools/trace-walk.md docs/tools/trace-md.md docs/tools/trace-narrate.md
git commit -m "feat(agent): tag every event with its thread; consumers keep one stack per thread"
```
