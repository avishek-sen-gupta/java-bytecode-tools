package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertTrue;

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
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

/**
 * End-to-end test of TABLESWITCH / LOOKUPSWITCH instrumentation: reads the fixture's real javac
 * output, runs it through the agent's own {@link LoggingAgent.LoggingClassVisitor}, loads the
 * transformed bytes, invokes them, and asserts on the events actually written to stderr.
 */
class SwitchInstrumentationTest {

  private static final String TID = ",\"tid\":" + Thread.currentThread().threadId();

  private static final String FIXTURE = "tools.bytecode.agent.fixtures.SwitchFixture";
  private static final String FIXTURE_RESOURCE = FIXTURE.replace('.', '/') + ".class";

  /** Source line of the `switch (k)` keyword in each fixture method. */
  private static final int DENSE_SWITCH_LINE = 16;

  private static final int SPARSE_SWITCH_LINE = 30;

  /** Source line of the `default:` arm's statement — the label a switch jumps to when unmatched. */
  private static final int DENSE_DEFAULT_LINE = 24;

  private static final int SPARSE_DEFAULT_LINE = 38;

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
    System.clearProperty("logging.agent.branch");
    System.clearProperty("logging.agent.json");
    LoggingAgent.DEPTH.set(0);
  }

  // --- the fixture must really contain the opcodes under test ---

  @Test
  void dense_fixture_compiles_to_a_tableswitch() throws IOException {
    assertEquals(1, countSwitchOpcodes().tableSwitches());
  }

  @Test
  void sparse_fixture_compiles_to_a_lookupswitch() throws IOException {
    assertEquals(1, countSwitchOpcodes().lookupSwitches());
  }

  // --- TABLESWITCH ---

  @Test
  void tableswitch_reports_key_and_matched_arm() throws Exception {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");

    invokeFixture("dense", 2);

    assertEquals(
        List.of(
            "{\"t\":\"branch\"" + TID + ",\"cls\":\""
                + FIXTURE
                + "\",\"m\":\"dense\",\"l\":"
                + DENSE_SWITCH_LINE
                + ",\"site\":1,\"op\":\"TABLESWITCH\",\"key\":2,\"arm\":1,\"targetLine\":"
                + DENSE_DEFAULT_LINE
                + ",\"depth\":1}"),
        branchEvents());
  }

  @Test
  void tableswitch_reports_arm_minus_one_when_key_is_outside_the_range() throws Exception {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");

    invokeFixture("dense", 9);

    assertEquals(
        List.of(
            "{\"t\":\"branch\"" + TID + ",\"cls\":\""
                + FIXTURE
                + "\",\"m\":\"dense\",\"l\":"
                + DENSE_SWITCH_LINE
                + ",\"site\":1,\"op\":\"TABLESWITCH\",\"key\":9,\"arm\":-1,\"targetLine\":"
                + DENSE_DEFAULT_LINE
                + ",\"depth\":1}"),
        branchEvents());
  }

  @Test
  void tableswitch_arm_is_the_index_into_the_label_array_not_the_case_value() throws Exception {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");

    invokeFixture("dense", 1);

    // case 1 is the first arm: min == 1, so arm == 0, not 1.
    assertEquals(
        List.of("\"key\":1,\"arm\":0,\"targetLine\":" + DENSE_DEFAULT_LINE), branchFields());
  }

  // --- LOOKUPSWITCH ---

  @Test
  void lookupswitch_reports_key_and_matched_arm() throws Exception {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");

    invokeFixture("sparse", 500);

    assertEquals(
        List.of(
            "{\"t\":\"branch\"" + TID + ",\"cls\":\""
                + FIXTURE
                + "\",\"m\":\"sparse\",\"l\":"
                + SPARSE_SWITCH_LINE
                + ",\"site\":1,\"op\":\"LOOKUPSWITCH\",\"key\":500,\"arm\":1,\"targetLine\":"
                + SPARSE_DEFAULT_LINE
                + ",\"depth\":1}"),
        branchEvents());
  }

  @Test
  void lookupswitch_reports_arm_minus_one_for_an_unlisted_key() throws Exception {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");

    invokeFixture("sparse", 7);

    assertEquals(
        List.of("\"key\":7,\"arm\":-1,\"targetLine\":" + SPARSE_DEFAULT_LINE), branchFields());
  }

  @Test
  void lookupswitch_matches_the_last_key_in_the_array() throws Exception {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");

    invokeFixture("sparse", 50000);

    assertEquals(
        List.of("\"key\":50000,\"arm\":2,\"targetLine\":" + SPARSE_DEFAULT_LINE), branchFields());
  }

  // --- exactly one probe fires per switch execution ---

  @Test
  void emits_exactly_one_branch_event_per_switch_executed() throws Exception {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");

    Class<?> fixture = instrumentedFixture();
    invoke(fixture, "dense", 3);
    invoke(fixture, "sparse", 5);

    assertEquals(
        List.of(
            "\"key\":3,\"arm\":2,\"targetLine\":" + DENSE_DEFAULT_LINE,
            "\"key\":5,\"arm\":0,\"targetLine\":" + SPARSE_DEFAULT_LINE),
        branchFields());
  }

  // --- text mode ---

  @Test
  void text_mode_reports_the_matched_arm() throws Exception {
    System.setProperty("logging.agent.branch", "true");

    invokeFixture("dense", 3);

    assertEquals(
        List.of("[Branch] " + FIXTURE + "::dense:" + DENSE_SWITCH_LINE + " TABLESWITCH key=3 → ARM 2 @D=1 T=" + Thread.currentThread().threadId()),
        linesStartingWith("[Branch]"));
  }

  @Test
  void text_mode_reports_default_when_no_arm_matches() throws Exception {
    System.setProperty("logging.agent.branch", "true");

    invokeFixture("sparse", 7);

    assertEquals(
        List.of(
            "[Branch] "
                + FIXTURE
                + "::sparse:"
                + SPARSE_SWITCH_LINE
                + " LOOKUPSWITCH key=7 → DEFAULT @D=1 T=" + Thread.currentThread().threadId()),
        linesStartingWith("[Branch]"));
  }

  // --- the flag really gates ---

  @Test
  void emits_no_branch_events_when_branch_mode_is_off() throws Exception {
    System.setProperty("logging.agent.json", "true");

    invokeFixture("dense", 2);

    assertEquals(List.of(), branchEvents());
    // …but the class was still instrumented and did run.
    assertTrue(
        stderrLines().stream().anyMatch(l -> l.contains("\"t\":\"enter\"")),
        "expected enter events, got: " + stderrLines());
  }

  // --- instrumentation must not change what the method computes ---

  @Test
  void instrumented_switch_returns_the_same_values_as_the_original() throws Exception {
    Class<?> fixture = instrumentedFixture();
    assertEquals(11, invoke(fixture, "dense", 1));
    assertEquals(33, invoke(fixture, "dense", 3));
    assertEquals(-1, invoke(fixture, "dense", 9));
    assertEquals(55, invoke(fixture, "sparse", 5));
    assertEquals(555, invoke(fixture, "sparse", 50000));
    assertEquals(-1, invoke(fixture, "sparse", 7));
  }

  // -------------------------------------------------------------------------
  // Harness
  // -------------------------------------------------------------------------

  private void invokeFixture(String method, int arg) throws Exception {
    invoke(instrumentedFixture(), method, arg);
  }

  private int invoke(Class<?> fixture, String method, int arg) throws Exception {
    Method m = fixture.getMethod(method, int.class);
    return (int) m.invoke(fixture.getDeclaredConstructor().newInstance(), arg);
  }

  /** Transforms the fixture's real class bytes and defines them in a child-first loader. */
  private Class<?> instrumentedFixture() throws IOException, ClassNotFoundException {
    ClassLoader loader = getClass().getClassLoader();
    byte[] woven = LoggingAgent.instrument(loader, fixtureBytes(), Set.of(), new NoCallHook());
    return new FixtureLoader(loader, FIXTURE, woven).loadClass(FIXTURE);
  }

  private byte[] fixtureBytes() throws IOException {
    try (InputStream in = getClass().getClassLoader().getResourceAsStream(FIXTURE_RESOURCE)) {
      if (in == null) {
        throw new IOException("fixture not on the test classpath: " + FIXTURE_RESOURCE);
      }
      return in.readAllBytes();
    }
  }

  private SwitchCounts countSwitchOpcodes() throws IOException {
    SwitchCounter counter = new SwitchCounter();
    new ClassReader(fixtureBytes()).accept(counter, ClassReader.SKIP_FRAMES);
    return new SwitchCounts(counter.tableSwitches, counter.lookupSwitches);
  }

  private List<String> stderrLines() {
    String out = captured.toString(StandardCharsets.UTF_8);
    return out.isEmpty() ? List.of() : Arrays.asList(out.split("\\R"));
  }

  private List<String> linesStartingWith(String prefix) {
    return stderrLines().stream().filter(l -> l.startsWith(prefix)).toList();
  }

  /** The JSON payload of every branch event, in emission order. */
  private List<String> branchEvents() {
    return stderrLines().stream()
        .filter(l -> l.startsWith("[J] {\"t\":\"branch\""))
        .map(l -> l.substring("[J] ".length()))
        .toList();
  }

  /** The key/arm/targetLine fields of every branch event — where the source line is incidental. */
  private List<String> branchFields() {
    return branchEvents().stream()
        .map(
            e -> {
              int start = e.indexOf("\"key\":");
              int end = e.indexOf(",\"depth\"");
              return e.substring(start, end);
            })
        .toList();
  }

  private record SwitchCounts(int tableSwitches, int lookupSwitches) {}

  private static final class SwitchCounter extends ClassVisitor {
    private int tableSwitches;
    private int lookupSwitches;

    SwitchCounter() {
      super(Opcodes.ASM9);
    }

    @Override
    public MethodVisitor visitMethod(
        int access, String name, String descriptor, String signature, String[] exceptions) {
      return new MethodVisitor(Opcodes.ASM9) {
        @Override
        public void visitTableSwitchInsn(int min, int max, Label dflt, Label... labels) {
          tableSwitches++;
        }

        @Override
        public void visitLookupSwitchInsn(Label dflt, int[] keys, Label[] labels) {
          lookupSwitches++;
        }
      };
    }
  }
}
