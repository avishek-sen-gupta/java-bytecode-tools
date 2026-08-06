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
 * End-to-end: real javac output for a subclass whose base is never instrumented, run through the
 * agent's own visitor, loaded, invoked, and asserted on the events actually written to stderr.
 */
class CallHookInstrumentationTest {

  private static final String FIXTURE = "tools.bytecode.agent.fixtures.HookFixture";
  private static final String FIXTURE_RESOURCE = FIXTURE.replace('.', '/') + ".class";
  private static final String BASE = "tools/bytecode/agent/fixtures/HookBase";
  private static final String RECORDING = "tools.bytecode.agent.fixtures.RecordingHook";

  /** Source line of `base.record(...)` in HookFixture.viaBaseType. */
  private static final int VIA_BASE_TYPE_LINE = 15;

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
    cr.accept(new LoggingAgent.LoggingClassVisitor(cw, Set.of(), hook), ClassReader.SKIP_FRAMES);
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
