package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.PrintStream;
import java.lang.reflect.Method;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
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

  private static final String TID = ",\"tid\":" + Thread.currentThread().threadId();

  private static final String FIXTURE = "tools.bytecode.agent.fixtures.HookFixture";
  private static final String FIXTURE_RESOURCE = FIXTURE.replace('.', '/') + ".class";
  private static final String SIG = "(ILjava/lang/String;J)Ljava/lang/String;";

  private PrintStream realErr;
  private ByteArrayOutputStream captured;

  @BeforeEach
  void setUp() {
    LoggingAgent.ANNOUNCED.set(true);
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
    System.clearProperty("logging.agent.branch");
    LoggingAgent.HOOK = new NoCallHook();
    LoggingAgent.DEPTH.set(0);
  }

  @Test
  void enter_and_exit_carry_the_method_descriptor() throws Exception {
    System.setProperty("logging.agent.json", "true");

    invoke(instrumentedFixture(), "viaBaseType", 7, "abc", 99L);

    assertEquals(
        List.of(
            "{\"t\":\"enter\"" + TID + ",\"cls\":\""
                + FIXTURE
                + "\",\"m\":\"viaBaseType\",\"desc\":\""
                + SIG
                + "\",\"depth\":1}",
            "{\"t\":\"exit\"" + TID + ",\"cls\":\""
                + FIXTURE
                + "\",\"m\":\"viaBaseType\",\"desc\":\""
                + SIG
                + "\",\"depth\":1,\"outcome\":\"return\"}"),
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
        List.of("{\"t\":\"class\"" + TID + ",\"cls\":\"" + FIXTURE + "\",\"file\":\"HookFixture.java\"}"),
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

  @Test
  void branch_events_carry_the_line_control_reaches_when_the_jump_is_taken() throws Exception {
    System.setProperty("logging.agent.json", "true");
    System.setProperty("logging.agent.branch", "true");

    Class<?> fixture = instrumentedFixture();
    fixture
        .getMethod("oneLineIf", int.class)
        .invoke(fixture.getDeclaredConstructor().newInstance(), -1);

    // n > 0 is false, so the jump IS taken and control reaches the `return total;` line.
    List<String> events = eventsOfMethod("oneLineIf", "branch");
    assertEquals(1, events.size(), String.join("\n", stderrLines()));
    assertTrue(events.get(0).contains("\"taken\":true"), events.get(0));
    assertEquals(
        returnLineOf("oneLineIf"), Integer.parseInt(numField(events.get(0), "targetLine")));
  }

  @Test
  void the_target_line_is_the_same_whichever_way_the_branch_goes() throws Exception {
    System.setProperty("logging.agent.json", "true");
    System.setProperty("logging.agent.branch", "true");

    Class<?> fixture = instrumentedFixture();
    fixture
        .getMethod("oneLineIf", int.class)
        .invoke(fixture.getDeclaredConstructor().newInstance(), 5);

    // targetLine is a static property of the instruction; only `taken` varies at runtime.
    List<String> events = eventsOfMethod("oneLineIf", "branch");
    assertTrue(events.get(0).contains("\"taken\":false"), events.get(0));
    assertEquals(
        returnLineOf("oneLineIf"), Integer.parseInt(numField(events.get(0), "targetLine")));
  }

  /** Source line of `return total;` in the named fixture method. */
  private int returnLineOf(String method) throws IOException {
    List<String> src =
        Files.readAllLines(Path.of("src/test/java/tools/bytecode/agent/fixtures/HookFixture.java"));
    int start = 0;
    for (int i = 0; i < src.size(); i++) {
      if (src.get(i).contains(method + "(int n)")) {
        start = i;
      }
    }
    for (int i = start; i < src.size(); i++) {
      if (src.get(i).contains("return total;")) {
        return i + 1;
      }
    }
    throw new IllegalStateException("no `return total;` after " + method);
  }

  private String callTarget(String event) {
    return field(event, "targetOwner")
        + "|"
        + field(event, "targetName")
        + "|"
        + field(event, "targetDesc");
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

  @Test
  void trace_mode_enables_branch_events_without_asking_for_them() throws Exception {
    // Branch outcomes are part of an execution trace, not a separate feature: a construct whose
    // arms share a source line cannot be resolved downstream without them. Requiring a second flag
    // made an incomplete capture the default.
    System.setProperty("logging.agent.json", "true");
    System.setProperty("logging.agent.trace", "true");

    Class<?> fixture = instrumentedFixture();
    fixture
        .getMethod("oneLineIf", int.class)
        .invoke(fixture.getDeclaredConstructor().newInstance(), 5);

    assertEquals(1, eventsOfMethod("oneLineIf", "branch").size(), String.join("\n", stderrLines()));
  }

  @Test
  void no_flags_at_all_still_emits_no_branch_events() throws Exception {
    // Trace implying branch must not make a flagless run chatty.
    System.setProperty("logging.agent.json", "true");

    Class<?> fixture = instrumentedFixture();
    fixture
        .getMethod("oneLineIf", int.class)
        .invoke(fixture.getDeclaredConstructor().newInstance(), 5);

    assertEquals(List.of(), eventsOfMethod("oneLineIf", "branch"));
  }

  @Test
  void a_jump_landing_mid_line_reports_the_line_it_lands_in() throws Exception {
    // A ternary's arms are compiled inside the condition's own LineNumberTable range: the jump
    // target is not the start of a line entry. Walking forward to the next LineNumberNode names
    // the FOLLOWING line -- a real line of the same method, so the wrong answer looks right.
    System.setProperty("logging.agent.json", "true");
    System.setProperty("logging.agent.branch", "true");

    Class<?> fixture = instrumentedFixture();
    fixture
        .getMethod("ternary", int.class)
        .invoke(fixture.getDeclaredConstructor().newInstance(), 5);

    List<String> events = eventsOfMethod("ternary", "branch");
    int ternaryLine = lineOf("n > 0 ? ");
    assertEquals(
        ternaryLine,
        Integer.parseInt(numField(events.get(0), "targetLine")),
        "the arm is inside the ternary's own line: " + events.get(0));
  }

  /** Source line of the first fixture line containing `needle`. */
  private int lineOf(String needle) throws IOException {
    List<String> src =
        Files.readAllLines(
            Path.of("src/test/java/tools/bytecode/agent/fixtures/HookFixture.java"));
    for (int i = 0; i < src.size(); i++) {
      if (src.get(i).contains(needle)) {
        return i + 1;
      }
    }
    throw new IllegalStateException("not found: " + needle);
  }

  @Test
  void branch_events_carry_a_site_so_conditions_sharing_a_line_are_distinguishable() throws Exception {
    // `if (a) { if (b) ... }` on one line emits two branches with the same line number. Without an
    // ordinal nothing says which condition each came from, and both constructs claim both events.
    System.setProperty("logging.agent.json", "true");
    System.setProperty("logging.agent.branch", "true");

    Class<?> fixture = instrumentedFixture();
    fixture
        .getMethod("nestedOneLine", int.class)
        .invoke(fixture.getDeclaredConstructor().newInstance(), 20);

    List<String> events = eventsOfMethod("nestedOneLine", "branch");
    assertEquals(2, events.size(), String.join("\n", stderrLines()));
    List<String> sites = events.stream().map(e -> numField(e, "site")).toList();
    assertEquals(sites.stream().distinct().toList(), sites, "sites must differ: " + sites);
  }

  @Test
  void a_branch_site_is_stable_across_invocations_of_the_same_method() throws Exception {
    // The ordinal identifies a program point, so the same condition reports the same site every
    // time -- that is what lets outcomes be grouped by condition.
    System.setProperty("logging.agent.json", "true");
    System.setProperty("logging.agent.branch", "true");

    Class<?> fixture = instrumentedFixture();
    Object subject = fixture.getDeclaredConstructor().newInstance();
    fixture.getMethod("nestedOneLine", int.class).invoke(subject, 20);
    fixture.getMethod("nestedOneLine", int.class).invoke(subject, 3);

    List<String> sites =
        eventsOfMethod("nestedOneLine", "branch").stream()
            .map(e -> numField(e, "site"))
            .toList();
    assertEquals(4, sites.size(), String.join("\n", stderrLines()));
    assertEquals(sites.subList(0, 2), sites.subList(2, 4), "same conditions, same sites");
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
    byte[] bytes = fixtureBytes();
    ClassReader cr = new ClassReader(bytes);
    ClassWriter cw =
        new ClassWriter(ClassWriter.COMPUTE_FRAMES) {
          @Override
          protected String getCommonSuperClass(String type1, String type2) {
            return "java/lang/Object";
          }
        };
    cr.accept(
        new LoggingAgent.LoggingClassVisitor(
            cw, Set.of(), new NoCallHook(), LoggingAgent.jumpTargetLines(bytes)),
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
