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

  @Test
  void text_mode_marks_an_unwinding_exit_with_the_exception_and_the_thread() throws Exception {
    System.clearProperty("logging.agent.json");
    System.setProperty("logging.agent.trace", "true");
    Object fixture = newUnwindFixture();
    captured.reset();

    assertThrows(
        InvocationTargetException.class,
        () -> fixture.getClass().getMethod("escapes").invoke(fixture));

    long tid = Thread.currentThread().threadId();
    assertEquals(
        List.of(
            "[Exit] " + UNWIND + "::bottom threw " + ISE + " @D=2 T=" + tid,
            "[Exit] " + UNWIND + "::escapes threw " + ISE + " @D=1 T=" + tid),
        Arrays.stream(captured.toString(StandardCharsets.UTF_8).split("\\R"))
            .filter(l -> l.startsWith("[Exit]"))
            .toList());
  }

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

  private static String text(String event, String field) {
    Matcher m = Pattern.compile("\"" + field + "\":\"([^\"]*)\"").matcher(event);
    return m.find() ? m.group(1) : "";
  }

  private static String number(String event, String field) {
    Matcher m = Pattern.compile("\"" + field + "\":(-?\\d+)").matcher(event);
    return m.find() ? m.group(1) : "";
  }
}
