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

  private static String text(String event, String field) {
    Matcher m = Pattern.compile("\"" + field + "\":\"([^\"]*)\"").matcher(event);
    return m.find() ? m.group(1) : "";
  }

  private static String number(String event, String field) {
    Matcher m = Pattern.compile("\"" + field + "\":(-?\\d+)").matcher(event);
    return m.find() ? m.group(1) : "";
  }
}
