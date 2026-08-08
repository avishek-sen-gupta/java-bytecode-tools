# Agent Identity and Linkage Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make `logging-agent` emit the identity and linkage facts it already holds at weave time —
method descriptor, source file, probe site, and explicit call events — so that downstream trace
analysis reads them instead of inferring them.

**Architecture:** Unit 1 of the trace-explanation design. Three additions attach fields to events the
agent already emits; one adds a new `call` probe at each `INVOKE*` site. All weaving lives in
`LoggingMethodVisitor`; the `class` event is emitted at transform time from `LoggingClassVisitor` and
is woven into nothing. Output stays NDJSON.

**Tech Stack:** Java 21, ASM 9.10.1 (`org.objectweb.asm`), JUnit 5, Maven.

**Spec:** `docs/superpowers/specs/2026-08-08-trace-explanation-design.md`

## Global Constraints

- Module is standalone. Run all Maven commands from `logging-agent/`. There is no aggregator POM.
- The agent may not gain dependencies. JSON is built with the existing `JsonEvent` builder and
  `jsonStr` escaper — do not add Jackson/Gson.
- Runtime probe methods on `LoggingAgent` **must** be `public static`: woven bytecode can only
  `INVOKESTATIC`. This is the established exception to the project's no-static-methods rule.
- `LoggingAgent.java` uses 4-space indentation and aligned constant blocks. Test sources are
  google-java-format. The pre-commit hook enforces both. Never `git commit --no-verify`.
- **The spec says `bcOffset`; this plan implements `site` instead.** `Label.getOffset()` throws
  `IllegalStateException` during a `ClassReader`-driven visit, verified by spike, so true bytecode
  offsets are unavailable without moving the transformer to ASM's tree API. `site` is a per-method
  monotonic probe ordinal serving the same purpose: a stable discriminator between multiple probes
  on one source line. It is bytecode order, not source order.
- Text (non-JSON) output format is **not** changed by any task. Only the JSON events gain fields.
  Existing text-mode assertions must keep passing untouched.
- Every task changes an event schema, so **expect existing tests to need updating**. A schema change
  that breaks no existing assertion means the assertion was not checking the schema. Grep before
  assuming: `grep -rn '"t":"enter"\|"t":"exit"\|"t":"trace"' src/test/`.

## File Structure

- `src/main/java/tools/bytecode/agent/LoggingAgent.java` — **modify.** All four changes: constants,
  runtime probe methods, `LoggingClassVisitor`, `LoggingMethodVisitor`.
- `src/test/java/tools/bytecode/agent/TraceIdentityTest.java` — **create.** One test class covering
  all four additions, reusing the `FixtureLoader` + `HookFixture` harness from
  `CallHookInstrumentationTest`.
- `src/test/java/tools/bytecode/agent/fixtures/HookFixture.java` — **modify** in Task 4 only, to add
  a method containing two calls on one source line.
- `docs/tools/logging-agent.md` — **modify** in each task, to keep the documented event schemas true.

---

### Task 1: Method descriptor on enter, exit and throw

**Files:**
- Modify: `src/main/java/tools/bytecode/agent/LoggingAgent.java`
- Modify: `docs/tools/logging-agent.md`
- Test: `src/test/java/tools/bytecode/agent/TraceIdentityTest.java` (create)

**Interfaces:**
- Consumes: nothing.
- Produces: `public static void logEnter(String location, String desc)`;
  `public static void logExit(String location, String desc)`;
  `public static void logThrow(String location, int line, String desc)`;
  `LoggingMethodVisitor(MethodVisitor mv, Set<String> targetMethods, String className,
  String methodName, String methodDesc, boolean doEnterExit, CallHookBinding hook)` —
  the existing six-argument constructor is **replaced**, not overloaded.

- [ ] **Step 1: Write the failing test**

Create `src/test/java/tools/bytecode/agent/TraceIdentityTest.java`:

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
import java.util.Set;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassWriter;

/**
 * The identity and linkage fields the agent emits so downstream trace analysis does not have to
 * infer them: method descriptor, source file, probe site, and explicit call events.
 */
class TraceIdentityTest {

  private static final String FIXTURE = "tools.bytecode.agent.fixtures.HookFixture";
  private static final String FIXTURE_RESOURCE = FIXTURE.replace('.', '/') + ".class";
  private static final String SIG = "(ILjava/lang/String;J)Ljava/lang/String;";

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
    LoggingAgent.HOOK = new NoCallHook();
    LoggingAgent.DEPTH.set(0);
  }

  @Test
  void enter_and_exit_carry_the_method_descriptor() throws Exception {
    System.setProperty("logging.agent.json", "true");

    invoke(instrumentedFixture(), "viaBaseType", 7, "abc", 99L);

    assertEquals(
        List.of(
            "{\"t\":\"enter\",\"cls\":\"" + FIXTURE + "\",\"m\":\"viaBaseType\",\"desc\":\"" + SIG
                + "\",\"depth\":1}",
            "{\"t\":\"exit\",\"cls\":\"" + FIXTURE + "\",\"m\":\"viaBaseType\",\"desc\":\"" + SIG
                + "\",\"depth\":1}"),
        eventsOfMethod("viaBaseType", "enter", "exit"));
  }

  @Test
  void the_constructor_is_distinguishable_from_the_methods_by_descriptor() throws Exception {
    System.setProperty("logging.agent.json", "true");

    invoke(instrumentedFixture(), "viaBaseType", 7, "abc", 99L);

    // <init> runs before the method under test and must carry its own descriptor, not the method's.
    assertEquals(
        List.of("<init>|()V", "viaBaseType|" + SIG),
        eventsOfTypes("enter").stream().map(this::methodAndDesc).toList());
  }

  // -------------------------------------------------------------------------
  // Harness
  // -------------------------------------------------------------------------

  private Object invoke(Class<?> fixture, String method, int id, String label, long size)
      throws Exception {
    Method m = fixture.getMethod(method, int.class, String.class, long.class);
    return m.invoke(fixture.getDeclaredConstructor().newInstance(), id, label, size);
  }

  private Class<?> instrumentedFixture() throws IOException, ClassNotFoundException {
    ClassReader cr = new ClassReader(fixtureBytes());
    ClassWriter cw =
        new ClassWriter(ClassWriter.COMPUTE_FRAMES) {
          @Override
          protected String getCommonSuperClass(String type1, String type2) {
            return "java/lang/Object";
          }
        };
    cr.accept(
        new LoggingAgent.LoggingClassVisitor(cw, Set.of(), new NoCallHook()),
        ClassReader.SKIP_FRAMES);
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

  private List<String> stderrLines() {
    String out = captured.toString(StandardCharsets.UTF_8);
    return out.isEmpty() ? List.of() : Arrays.asList(out.split("\\R"));
  }

  /** JSON payloads of every event whose "t" is one of the given types, in emission order. */
  private List<String> eventsOfTypes(String... types) {
    List<String> wanted = Arrays.stream(types).map(t -> "[J] {\"t\":\"" + t + "\"").toList();
    return stderrLines().stream()
        .filter(l -> wanted.stream().anyMatch(l::startsWith))
        .map(l -> l.substring("[J] ".length()))
        .toList();
  }

  /**
   * Events of the given types emitted from one method. The fixture's constructor is instrumented
   * too and runs before every invocation, so an unfiltered list always carries its events as well.
   */
  private List<String> eventsOfMethod(String method, String... types) {
    return eventsOfTypes(types).stream()
        .filter(e -> e.contains("\"m\":\"" + method + "\""))
        .toList();
  }

  private String methodAndDesc(String event) {
    return field(event, "m") + "|" + field(event, "desc");
  }

  private String field(String event, String key) {
    int start = event.indexOf("\"" + key + "\":\"") + key.length() + 4;
    return event.substring(start, event.indexOf('"', start));
  }
}
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd logging-agent && mvn -q test -Dtest=TraceIdentityTest`
Expected: FAIL. Both tests fail on the emitted JSON lacking a `desc` field — the first with an
assertion diff, the second with a `StringIndexOutOfBoundsException` from `field(event, "desc")`
because the key is absent.

- [ ] **Step 3: Add the field-name constant**

In `LoggingAgent.java`, in the JSON field-name block (beside `F_SUBJECT`):

```java
    private static final String F_DESC     = "desc";
```

- [ ] **Step 4: Change the three runtime probe methods**

Replace `logEnter` (line ~447), `logThrow` (line ~471) and `logExit` (line ~484). The `desc`
argument is appended so the existing `location` parsing is untouched:

```java
    /** Mode enter: emitted at method entry. Increments depth before logging. */
    public static void logEnter(String location, String desc) {
        int d = DEPTH.get() + 1;
        DEPTH.set(d);
        guarded(() -> {
            if (Boolean.getBoolean(PROP_JSON)) {
                int sep = location.indexOf("::");
                String cls = sep >= 0 ? location.substring(0, sep) : location;
                String mth = sep >= 0 ? location.substring(sep + 2) : "";
                JsonEvent ev = new JsonEvent(T_ENTER)
                        .str(F_CLS, cls)
                        .str(F_M, mth)
                        .str(F_DESC, desc)
                        .num(F_DEPTH, d);
                String subject = resolveSubjectClass(cls);
                if (!subject.isEmpty()) {
                    ev.str(F_SUBJECT, subject);
                }
                ev.emit();
            } else if (isTraceOrBranchEnabled()) {
                out().println("[Enter] " + location + " @D=" + d);
            }
        });
    }

    /** Emitted before every ATHROW: logs the throw site with line number and decrements call depth. */
    public static void logThrow(String location, int line, String desc) {
        int d = DEPTH.get();
        guarded(() -> {
            if (Boolean.getBoolean(PROP_JSON)) {
                jsonEvent(T_THROW, location, line).str(F_DESC, desc).num(F_DEPTH, d).stack().emit();
            } else if (isTraceOrBranchEnabled()) {
                out().println("[Throw] " + location + ":" + line + " @D=" + d);
            }
        });
        DEPTH.set(Math.max(0, d - 1));
    }

    /** Mode exit: emitted at method exit (normal return only). Decrements depth after logging. */
    public static void logExit(String location, String desc) {
        int d = DEPTH.get();
        guarded(() -> {
            if (Boolean.getBoolean(PROP_JSON)) {
                int sep = location.indexOf("::");
                new JsonEvent(T_EXIT)
                        .str(F_CLS, sep >= 0 ? location.substring(0, sep)  : location)
                        .str(F_M,   sep >= 0 ? location.substring(sep + 2) : "")
                        .str(F_DESC, desc)
                        .num(F_DEPTH, d).emit();
            } else if (isTraceOrBranchEnabled()) {
                out().println("[Exit] " + location + " @D=" + d);
            }
        });
        DEPTH.set(Math.max(0, d - 1));
    }
```

Note the field order: `desc` sits after `m` and before `depth` in all three, which the test asserts
verbatim.

- [ ] **Step 5: Thread the descriptor through the visitors and weave it**

In `LoggingClassVisitor.visitMethod` (line ~806), pass the descriptor it already receives:

```java
            return new LoggingMethodVisitor(
                    mv, targetMethods, className, name, descriptor, doEnterExit, hook);
```

In `LoggingMethodVisitor`, update the two descriptor constants and add the field:

```java
        private static final String LOG_ENTER_EXIT_DESC    = "(Ljava/lang/String;Ljava/lang/String;)V";
        private static final String LOG_THROW_DESC         = "(Ljava/lang/String;ILjava/lang/String;)V";
```

```java
        private final String methodDesc;

        LoggingMethodVisitor(MethodVisitor mv, Set<String> targetMethods,
                             String className, String methodName, String methodDesc,
                             boolean doEnterExit, CallHookBinding hook) {
            super(Opcodes.ASM9, mv);
            this.targetMethods = targetMethods;
            this.locationLabel = className + "::" + methodName;
            this.methodDesc    = methodDesc;
            this.doEnterExit   = doEnterExit;
            this.hook          = hook;
        }
```

In `visitCode` (line ~846), push the descriptor after the location:

```java
            if (doEnterExit) {
                mv.visitLdcInsn(locationLabel);
                mv.visitLdcInsn(methodDesc);
                mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logEnter",
                        LOG_ENTER_EXIT_DESC, false);
            }
```

In `visitInsn` (line ~857), the return case and the throw case:

```java
                    case Opcodes.ARETURN:
                        mv.visitLdcInsn(locationLabel);
                        mv.visitLdcInsn(methodDesc);
                        mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logExit",
                                LOG_ENTER_EXIT_DESC, false);
                        break;
                    case Opcodes.ATHROW:
                        mv.visitLdcInsn(locationLabel);
                        mv.visitIntInsn(Opcodes.SIPUSH, currentLine);
                        mv.visitLdcInsn(methodDesc);
                        mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logThrow",
                                LOG_THROW_DESC, false);
                        break;
```

`LOG_LINE_DESC` was previously shared by `logLine` and `logThrow`; `logThrow` now has its own
constant and `LOG_LINE_DESC` belongs to `logLine` alone.

- [ ] **Step 6: Run the new test to verify it passes**

Run: `cd logging-agent && mvn -q test -Dtest=TraceIdentityTest`
Expected: PASS, 2 tests.

- [ ] **Step 7: Find and update the existing assertions this broke**

Run: `cd logging-agent && grep -rn 'enter\|exit' src/test/java --include=*.java | grep '"t":"'`

Every assertion matching a full `enter` or `exit` JSON object now needs `"desc":"..."` inserted
after `"m"`. Assertions that merely check `l.contains("\"t\":\"enter\"")` are unaffected.

Update them, then run the whole suite:

Run: `cd logging-agent && mvn -q test`
Expected: PASS.

If **no** existing test needed changing, stop and investigate — the enter/exit schema changed, so
something should have noticed. Report what you find rather than proceeding.

- [ ] **Step 8: Update the event schema docs**

In `docs/tools/logging-agent.md`, find the documented `enter`, `exit` and `throw` event examples and
add the `desc` field to each, matching the emitted order (`cls`, `m`, `desc`, `depth`). Add one line
noting that `desc` is the JVM method descriptor and disambiguates overloads and lambdas.

Also update the same three examples in the `LoggingAgent` class javadoc (around lines 83-91).

- [ ] **Step 9: Commit**

```bash
git add logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java \
        logging-agent/src/test/java/tools/bytecode/agent/TraceIdentityTest.java \
        docs/tools/logging-agent.md
# plus any existing test files updated in Step 7
git commit -m "feat(agent): emit method descriptor on enter, exit and throw"
```

---

### Task 2: Source file per class

**Files:**
- Modify: `src/main/java/tools/bytecode/agent/LoggingAgent.java`
- Modify: `docs/tools/logging-agent.md`
- Test: `src/test/java/tools/bytecode/agent/TraceIdentityTest.java` (extend)

**Interfaces:**
- Consumes: `LoggingClassVisitor` from Task 1.
- Produces: `public static void logClass(String cls, String file)` — called at **transform time**
  from `LoggingClassVisitor.visitSource`, not woven into bytecode.

- [ ] **Step 1: Write the failing test**

Append to `TraceIdentityTest.java`:

```java
  @Test
  void a_class_event_names_the_source_file_once_per_transformed_class() throws Exception {
    System.setProperty("logging.agent.json", "true");

    instrumentedFixture();

    assertEquals(
        List.of("{\"t\":\"class\",\"cls\":\"" + FIXTURE + "\",\"file\":\"HookFixture.java\"}"),
        eventsOfTypes("class"));
  }

  @Test
  void the_class_event_is_emitted_at_transform_time_not_on_invocation() throws Exception {
    System.setProperty("logging.agent.json", "true");

    Class<?> fixture = instrumentedFixture();
    invoke(fixture, "viaBaseType", 7, "abc", 99L);
    invoke(fixture, "viaBaseType", 8, "def", 11L);

    // Two invocations, still exactly one class event — it is not woven into the method body.
    assertEquals(1, eventsOfTypes("class").size(), String.join("\n", stderrLines()));
  }
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd logging-agent && mvn -q test -Dtest=TraceIdentityTest`
Expected: FAIL. `a_class_event_names_the_source_file_once_per_transformed_class` fails comparing
`[]` against the expected single event; no `class` events exist yet.

- [ ] **Step 3: Add the constants**

In `LoggingAgent.java`, in the JSON event-type block:

```java
    private static final String T_CLASS  = "class";
```

and in the field-name block:

```java
    private static final String F_FILE     = "file";
```

- [ ] **Step 4: Add the emitter**

In `LoggingAgent.java`, immediately before `logEnter`:

```java
    /**
     * Emitted once per instrumented class, at transform time rather than from woven bytecode —
     * the SourceFile attribute is a property of the class, not of any execution of it. Consumers
     * use this to locate the source without searching source roots for a matching file name.
     */
    public static void logClass(String cls, String file) {
        guarded(() -> {
            if (Boolean.getBoolean(PROP_JSON)) {
                new JsonEvent(T_CLASS).str(F_CLS, cls).str(F_FILE, file).emit();
            } else if (isTraceOrBranchEnabled()) {
                out().println("[Class] " + cls + " " + file);
            }
        });
    }
```

- [ ] **Step 5: Call it from the class visitor**

In `LoggingClassVisitor`, add the override. It sits after `visit(...)` has run, so `className` is
already populated:

```java
        @Override
        public void visitSource(String source, String debug) {
            if (source != null && !source.isEmpty()) {
                logClass(className, source);
            }
            super.visitSource(source, debug);
        }
```

A class compiled without debug information has no `SourceFile` attribute, so `visitSource` is never
called and no `class` event is emitted. That is the correct outcome: there is no source file to
name, and inventing one from the class name would be a guess.

- [ ] **Step 6: Run the tests to verify they pass**

Run: `cd logging-agent && mvn -q test -Dtest=TraceIdentityTest`
Expected: PASS, 4 tests.

- [ ] **Step 7: Run the whole suite**

Run: `cd logging-agent && mvn -q test`
Expected: PASS. If any test asserts an exact *list* of all emitted events for a transformed class,
it now sees an extra `class` event and needs updating.

- [ ] **Step 8: Update the docs**

In `docs/tools/logging-agent.md` and the `LoggingAgent` class javadoc, document the new event:

```
Class event (emitted once per instrumented class, at class-load time):
  [J] {"t":"class","cls":"com.example.MyClass","file":"MyClass.java"}
```

State that it is emitted at transform time, that it appears once per class regardless of how many
times the class is used, and that a class compiled without debug info produces none.

- [ ] **Step 9: Commit**

```bash
git add logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java \
        logging-agent/src/test/java/tools/bytecode/agent/TraceIdentityTest.java \
        docs/tools/logging-agent.md
git commit -m "feat(agent): emit a class event naming the source file"
```

---

### Task 3: Probe site ordinal on line events

**Files:**
- Modify: `src/main/java/tools/bytecode/agent/LoggingAgent.java`
- Modify: `docs/tools/logging-agent.md`
- Test: `src/test/java/tools/bytecode/agent/TraceIdentityTest.java` (extend)

**Interfaces:**
- Consumes: `LoggingMethodVisitor` from Task 1.
- Produces: `public static void logLine(String location, int line, int site)`; a
  `private int nextSite = 0;` counter on `LoggingMethodVisitor`, shared with Task 4's call probe so
  site ids are unique within a method.

- [ ] **Step 1: Write the failing test**

Append to `TraceIdentityTest.java`:

```java
  @Test
  void line_events_carry_a_site_ordinal_unique_within_the_method() throws Exception {
    System.setProperty("logging.agent.json", "true");
    System.setProperty("logging.agent.trace", "true");

    invoke(instrumentedFixture(), "viaBaseType", 7, "abc", 99L);

    // viaBaseType spans two source lines; each gets its own site, numbered from 0 per method.
    assertEquals(List.of("14|0", "15|1"), lineAndSite("viaBaseType"));
  }

  @Test
  void site_numbering_restarts_for_each_method() throws Exception {
    System.setProperty("logging.agent.json", "true");
    System.setProperty("logging.agent.trace", "true");

    Class<?> fixture = instrumentedFixture();
    invoke(fixture, "viaBaseType", 7, "abc", 99L);
    invoke(fixture, "viaImplicitThis", 7, "abc", 99L);

    // viaImplicitThis is a single-line method, so its own first probe is site 0 again — a site is
    // only meaningful together with the method that contains it.
    assertEquals(List.of("14|0", "15|1"), lineAndSite("viaBaseType"));
    assertEquals(List.of("19|0"), lineAndSite("viaImplicitThis"));
  }

  private List<String> lineAndSite(String method) {
    return eventsOfMethod(method, "trace").stream()
        .map(e -> numField(e, "l") + "|" + numField(e, "site"))
        .toList();
  }

  private String numField(String event, String key) {
    int start = event.indexOf("\"" + key + "\":") + key.length() + 3;
    int end = start;
    while (end < event.length() && (Character.isDigit(event.charAt(end)) || event.charAt(end) == '-')) {
      end++;
    }
    return event.substring(start, end);
  }
```

The line numbers 14, 15 and 19 come from `HookFixture.java` as it stands. Count them in the file
before running; if the fixture has drifted, correct the constants rather than the production code.

- [ ] **Step 2: Run the test to verify it fails**

Run: `cd logging-agent && mvn -q test -Dtest=TraceIdentityTest`
Expected: FAIL — `numField(e, "site")` returns an empty string because no `site` field exists, so
the comparison sees `["14|", "15|"]`.

- [ ] **Step 3: Add the field-name constant**

In `LoggingAgent.java`, in the field-name block:

```java
    private static final String F_SITE     = "site";
```

- [ ] **Step 4: Change the runtime probe**

Replace `logLine`:

```java
    /** Mode 2: line execution trace. */
    public static void logLine(String location, int line, int site) {
        if (!isTraceEnabled()) return;
        guarded(() -> {
            int d = DEPTH.get();
            if (Boolean.getBoolean(PROP_JSON)) {
                jsonEvent(T_TRACE, location, line)
                        .num(F_SITE, site)
                        .num(F_DEPTH, d).stack().emit();
            } else if (Boolean.getBoolean(PROP_TRACE)) {
                out().println("[Trace] " + location + ":" + line + " @D=" + d);
            }
        });
    }
```

Text mode is deliberately unchanged: `site` is a machine-consumption field and would be noise in the
human-readable stream.

- [ ] **Step 5: Weave the ordinal**

In `LoggingMethodVisitor`, change the line descriptor constant and add the counter:

```java
        private static final String LOG_LINE_DESC          = "(Ljava/lang/String;II)V";
```

```java
        /**
         * Per-method probe ordinal. Distinguishes several probes reporting the same source line —
         * a short-circuit condition emits one per operand. Bytecode order, not source order: javac
         * emits a for-loop's condition after its body.
         */
        private int nextSite = 0;
```

and in `visitLineNumber`:

```java
        @Override
        public void visitLineNumber(int line, Label start) {
            currentLine = line;
            mv.visitLdcInsn(locationLabel);
            mv.visitIntInsn(Opcodes.SIPUSH, line);
            mv.visitIntInsn(Opcodes.SIPUSH, nextSite++);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logLine", LOG_LINE_DESC, false);
            super.visitLineNumber(line, start);
        }
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `cd logging-agent && mvn -q test -Dtest=TraceIdentityTest`
Expected: PASS, 6 tests.

- [ ] **Step 7: Run the whole suite**

Run: `cd logging-agent && mvn -q test`
Expected: PASS. Any test asserting a full `trace` event JSON now needs `"site":N` between `"l"` and
`"depth"`.

- [ ] **Step 8: Update the docs**

In `docs/tools/logging-agent.md` and the class javadoc, add `site` to the documented trace event:

```
  [J] {"t":"trace","cls":"...","m":"...","l":89,"site":3,"depth":1}
```

Document it as a per-method probe ordinal that distinguishes multiple probes on one source line, in
bytecode order, meaningful only together with the enclosing method. State plainly that it is not a
bytecode offset — `Label.getOffset()` is unresolved during a `ClassReader` visit, so a true offset
is unavailable without the tree API.

- [ ] **Step 9: Commit**

```bash
git add logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java \
        logging-agent/src/test/java/tools/bytecode/agent/TraceIdentityTest.java \
        docs/tools/logging-agent.md
git commit -m "feat(agent): emit a per-method probe site on line events"
```

---

### Task 4: Explicit call events

**Files:**
- Modify: `src/main/java/tools/bytecode/agent/LoggingAgent.java`
- Modify: `src/test/java/tools/bytecode/agent/fixtures/HookFixture.java`
- Modify: `docs/tools/logging-agent.md`
- Test: `src/test/java/tools/bytecode/agent/TraceIdentityTest.java` (extend)

**Interfaces:**
- Consumes: `nextSite` from Task 3, `LoggingMethodVisitor` from Task 1.
- Produces: `public static void logInvoke(String location, int line, int site, String targetOwner,
  String targetName, String targetDesc)`.

Named `logInvoke`, not `logCall`, because `logCallSite` already exists for Mode 1 and the two are
unrelated: Mode 1 logs a *String argument* of selected methods, this logs the *identity* of every
call target.

- [ ] **Step 1: Add a two-calls-on-one-line fixture method**

In `src/test/java/tools/bytecode/agent/fixtures/HookFixture.java`, append:

```java
  /** Two calls on one source line — the case caller→callee inference cannot order. */
  public String nested(int id, String label, long size) {
    return record(id, record(id, label, size), size);
  }
```

Note this changes line numbers *below* it only, so Task 3's constants (14, 15, 19) are unaffected as
long as the method is appended at the end of the class.

- [ ] **Step 2: Write the failing test**

Append to `TraceIdentityTest.java`:

```java
  @Test
  void a_call_event_names_the_target_of_every_invocation() throws Exception {
    System.setProperty("logging.agent.json", "true");
    System.setProperty("logging.agent.trace", "true");

    invoke(instrumentedFixture(), "viaBaseType", 7, "abc", 99L);

    assertEquals(
        List.of("tools/bytecode/agent/fixtures/HookBase|record|" + SIG),
        eventsOfMethod("viaBaseType", "call").stream().map(this::callTarget).toList());
  }

  @Test
  void the_instrumented_constructor_reports_its_super_call() throws Exception {
    System.setProperty("logging.agent.json", "true");
    System.setProperty("logging.agent.trace", "true");

    invoke(instrumentedFixture(), "viaBaseType", 7, "abc", 99L);

    // <init> is instrumented too, and its implicit super() is a real INVOKESPECIAL. Asserting it
    // here pins the fact that call events are not silently limited to "interesting" callees.
    assertEquals(
        List.of("tools/bytecode/agent/fixtures/HookBase|<init>|()V"),
        eventsOfMethod("<init>", "call").stream().map(this::callTarget).toList());
  }

  @Test
  void two_calls_on_one_line_are_ordered_and_distinguished_by_site() throws Exception {
    System.setProperty("logging.agent.json", "true");
    System.setProperty("logging.agent.trace", "true");

    Class<?> fixture = instrumentedFixture();
    Method m = fixture.getMethod("nested", int.class, String.class, long.class);
    m.invoke(fixture.getDeclaredConstructor().newInstance(), 7, "abc", 99L);

    // Both calls report the same line; only the site tells them apart, and emission order is
    // inner-then-outer because the inner call's result is an argument to the outer one.
    List<String> events = eventsOfMethod("nested", "call");
    List<String> lines = events.stream().map(e -> numField(e, "l")).toList();
    List<String> sites = events.stream().map(e -> numField(e, "site")).toList();

    assertEquals(2, events.size(), String.join("\n", stderrLines()));
    assertEquals(1, lines.stream().distinct().count(), "both calls are on one line: " + lines);
    assertEquals(sites.stream().distinct().toList(), sites, "sites must be distinct: " + sites);
  }

  private String callTarget(String event) {
    return field(event, "targetOwner")
        + "|"
        + field(event, "targetName")
        + "|"
        + field(event, "targetDesc");
  }
```

- [ ] **Step 3: Run the test to verify it fails**

Run: `cd logging-agent && mvn -q test -Dtest=TraceIdentityTest`
Expected: FAIL — `eventsOfTypes("call")` returns `[]`; the first test compares an empty list against
the expected single target, the second fails its size assertion with `0`.

- [ ] **Step 4: Add the constants**

In `LoggingAgent.java`, in the event-type block:

```java
    private static final String T_CALL   = "call";
```

and in the field-name block:

```java
    private static final String F_TARGET_OWNER = "targetOwner";
    private static final String F_TARGET_NAME  = "targetName";
    private static final String F_TARGET_DESC  = "targetDesc";
```

- [ ] **Step 5: Add the runtime probe**

In `LoggingAgent.java`, immediately after `logLine`:

```java
    /**
     * Emitted before every INVOKE* in an instrumented method, naming the static call target.
     * Makes caller→callee linkage observed rather than reconstructed from "the last line seen
     * before the callee's enter" — an inference that cannot order the two calls in f(g(x)).
     *
     * <p>The target is the call site's static triple, so it identifies the *instruction*, not the
     * dispatched method. The callee's own enter event carries the runtime class.
     *
     * <p>Distinct from logCallSite (Mode 1), which logs a String argument of selected methods.
     */
    public static void logInvoke(String location, int line, int site, String targetOwner,
                                 String targetName, String targetDesc) {
        if (!isTraceEnabled()) return;
        guarded(() -> {
            int d = DEPTH.get();
            if (Boolean.getBoolean(PROP_JSON)) {
                jsonEvent(T_CALL, location, line)
                        .num(F_SITE, site)
                        .str(F_TARGET_OWNER, targetOwner)
                        .str(F_TARGET_NAME, targetName)
                        .str(F_TARGET_DESC, targetDesc)
                        .num(F_DEPTH, d).emit();
            } else if (Boolean.getBoolean(PROP_TRACE)) {
                out().println("[Call] " + location + ":" + line + " → "
                        + targetOwner + "." + targetName + " @D=" + d);
            }
        });
    }
```

Gated on trace mode, matching `logLine`: a call event is part of the execution trace, and gating it
separately would add a config knob nobody asked for. The probe is always woven; the gate is at
runtime, exactly as `logLine` already works.

- [ ] **Step 6: Weave the probe**

In `LoggingMethodVisitor`, add the descriptor constant:

```java
        private static final String LOG_INVOKE_DESC =
                "(Ljava/lang/String;IILjava/lang/String;Ljava/lang/String;Ljava/lang/String;)V";
```

In `visitMethodInsn`, insert **after** the existing hook block and **before** the `targetMethods`
block, so the probe fires before the call it describes:

```java
            mv.visitLdcInsn(locationLabel);
            mv.visitIntInsn(Opcodes.SIPUSH, currentLine);
            mv.visitIntInsn(Opcodes.SIPUSH, nextSite++);
            mv.visitLdcInsn(owner);
            mv.visitLdcInsn(name);
            mv.visitLdcInsn(descriptor);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logInvoke",
                    LOG_INVOKE_DESC, false);
```

All six arguments are constants, so the operand stack holding the call's own receiver and arguments
is untouched — no pop/rebuild is needed, unlike the Mode 7 hook capture.

Guard against self-recursion: the probe is itself an `INVOKESTATIC`, but it is emitted through `mv`
directly rather than by calling this visitor's `visitMethodInsn`, so it is not re-instrumented.

- [ ] **Step 7: Run the tests to verify they pass**

Run: `cd logging-agent && mvn -q test -Dtest=TraceIdentityTest`
Expected: PASS, 9 tests.

- [ ] **Step 8: Run the whole suite**

Run: `cd logging-agent && mvn -q test`
Expected: PASS. `CallHookInstrumentationTest` and `SwitchInstrumentationTest` both run instrumented
fixtures with trace mode off, so their event lists are unaffected. If a test does enable trace mode
and assert an exact event list, it now sees `call` events and needs updating.

- [ ] **Step 9: Verify end-to-end on a real JVM**

Every test so far transforms in-process. Confirm the four additions survive a real `premain` run.
Work in the scratchpad
`/private/tmp/claude-501/-home-dev-code-java-bytecode-tools/889b1243-0402-4f9a-ad50-2b870c61e202/scratchpad`,
not the repo.

```bash
cd logging-agent && mvn -q -DskipTests package

WORK=/private/tmp/claude-501/-home-dev-code-java-bytecode-tools/889b1243-0402-4f9a-ad50-2b870c61e202/scratchpad/identity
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
  public String work(int id) { return work(id, "x", 1L); }
  public static void main(String[] args) { System.out.println(new Child().work(7)); }
}
EOF

cat > "$WORK/patterns.json" <<'EOF'
{"class_patterns": ["demo\\.Child"]}
EOF

javac -d "$WORK" "$WORK"/demo/*.java

java -javaagent:target/logging-agent-1.0.jar=class_patterns="$WORK/patterns.json" \
     -Dlogging.agent.json=true -Dlogging.agent.trace=true \
     -cp "$WORK" demo.Child 2>&1 | grep '^\[J\]'
```

Confirm in the output:
- exactly one `"t":"class"` line, with `"file":"Child.java"`
- two *different* `"desc"` values on the `enter` events for the two `work` overloads —
  `(ILjava/lang/String;J)Ljava/lang/String;` and `(I)Ljava/lang/String;`. This is the overload
  disambiguation the whole task exists for; if both show the same descriptor, the wiring is wrong.
- `"site"` present on every `trace` event, ascending within each method and restarting per method
- a `"t":"call"` line with `"targetOwner":"demo/Base"`, `"targetName":"record"`

**Prove the gate can fail:** run again without `-Dlogging.agent.trace=true` and confirm zero `trace`
and zero `call` lines, while `enter`, `exit` and `class` still appear. Record both observed outputs
in the commit message.

- [ ] **Step 10: Update the docs**

In `docs/tools/logging-agent.md` and the class javadoc, document the call event:

```
Call event (emitted before every INVOKE* in an instrumented method; trace mode):
  [J] {"t":"call","cls":"...","m":"...","l":88,"site":4,
       "targetOwner":"com/example/B","targetName":"record",
       "targetDesc":"(ILjava/lang/String;J)Ljava/lang/String;","depth":2}
  Human-readable: [Call] com.example.C::doWork:88 → com/example/B.record @D=2
```

State that the target triple is the call site's *static* type, so it names the instruction rather
than the dispatched method, and that the callee's `enter` event carries the runtime class. Note it
is gated on trace mode, and distinguish it from Mode 1's `sql` event.

- [ ] **Step 11: Commit**

```bash
git add logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java \
        logging-agent/src/test/java/tools/bytecode/agent/TraceIdentityTest.java \
        logging-agent/src/test/java/tools/bytecode/agent/fixtures/HookFixture.java \
        docs/tools/logging-agent.md
git commit -m "feat(agent): emit explicit call events naming each invocation target"
```

---

## Spec amendment

After Task 4, update `docs/superpowers/specs/2026-08-08-trace-explanation-design.md` to replace
`bcOffset` with `site` throughout, recording the spike result (`Label.getOffset()` throws during a
`ClassReader`-driven visit) and the consequence that `site` is bytecode order rather than source
order. Commit separately:

```bash
git add docs/superpowers/specs/2026-08-08-trace-explanation-design.md
git commit -m "docs(spec): bcOffset is unobtainable via ASM's streaming API; use a probe site"
```
