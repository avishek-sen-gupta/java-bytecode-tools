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
            "{\"t\":\"enter\",\"cls\":\""
                + FIXTURE
                + "\",\"m\":\"viaBaseType\",\"desc\":\""
                + SIG
                + "\",\"depth\":1}",
            "{\"t\":\"exit\",\"cls\":\""
                + FIXTURE
                + "\",\"m\":\"viaBaseType\",\"desc\":\""
                + SIG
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
    while (end < event.length()
        && (Character.isDigit(event.charAt(end)) || event.charAt(end) == '-')) {
      end++;
    }
    return event.substring(start, end);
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
    return eventsOfTypes(types).stream().filter(e -> e.contains("\"m\":\"" + method + "\"")).toList();
  }

  private String methodAndDesc(String event) {
    return field(event, "m") + "|" + field(event, "desc");
  }

  private String field(String event, String key) {
    int start = event.indexOf("\"" + key + "\":\"") + key.length() + 4;
    return event.substring(start, event.indexOf('"', start));
  }
}
