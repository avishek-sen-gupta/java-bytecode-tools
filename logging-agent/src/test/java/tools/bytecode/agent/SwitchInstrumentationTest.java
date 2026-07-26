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
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

/**
 * End-to-end test of TABLESWITCH / LOOKUPSWITCH instrumentation: reads the fixture's real javac
 * output, runs it through the agent's own {@link LoggingAgent.LoggingClassVisitor}, loads the
 * transformed bytes, invokes them, and asserts on the events actually written to stderr.
 */
class SwitchInstrumentationTest {

  private static final String FIXTURE = "tools.bytecode.agent.fixtures.SwitchFixture";
  private static final String FIXTURE_RESOURCE = FIXTURE.replace('.', '/') + ".class";

  /** Source line of the `switch (k)` keyword in each fixture method. */
  private static final int DENSE_SWITCH_LINE = 16;

  private static final int SPARSE_SWITCH_LINE = 30;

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
            "{\"t\":\"branch\",\"cls\":\""
                + FIXTURE
                + "\",\"m\":\"dense\",\"l\":"
                + DENSE_SWITCH_LINE
                + ",\"op\":\"TABLESWITCH\",\"key\":2,\"arm\":1,\"depth\":1}"),
        branchEvents());
  }

  @Test
  void tableswitch_reports_arm_minus_one_when_key_is_outside_the_range() throws Exception {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");

    invokeFixture("dense", 9);

    assertEquals(
        List.of(
            "{\"t\":\"branch\",\"cls\":\""
                + FIXTURE
                + "\",\"m\":\"dense\",\"l\":"
                + DENSE_SWITCH_LINE
                + ",\"op\":\"TABLESWITCH\",\"key\":9,\"arm\":-1,\"depth\":1}"),
        branchEvents());
  }

  @Test
  void tableswitch_arm_is_the_index_into_the_label_array_not_the_case_value() throws Exception {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");

    invokeFixture("dense", 1);

    // case 1 is the first arm: min == 1, so arm == 0, not 1.
    assertEquals(List.of("\"key\":1,\"arm\":0"), branchFields());
  }

  // --- LOOKUPSWITCH ---

  @Test
  void lookupswitch_reports_key_and_matched_arm() throws Exception {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");

    invokeFixture("sparse", 500);

    assertEquals(
        List.of(
            "{\"t\":\"branch\",\"cls\":\""
                + FIXTURE
                + "\",\"m\":\"sparse\",\"l\":"
                + SPARSE_SWITCH_LINE
                + ",\"op\":\"LOOKUPSWITCH\",\"key\":500,\"arm\":1,\"depth\":1}"),
        branchEvents());
  }

  @Test
  void lookupswitch_reports_arm_minus_one_for_an_unlisted_key() throws Exception {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");

    invokeFixture("sparse", 7);

    assertEquals(List.of("\"key\":7,\"arm\":-1"), branchFields());
  }

  @Test
  void lookupswitch_matches_the_last_key_in_the_array() throws Exception {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");

    invokeFixture("sparse", 50000);

    assertEquals(List.of("\"key\":50000,\"arm\":2"), branchFields());
  }

  // --- exactly one probe fires per switch execution ---

  @Test
  void emits_exactly_one_branch_event_per_switch_executed() throws Exception {
    System.setProperty("logging.agent.branch", "true");
    System.setProperty("logging.agent.json", "true");

    Class<?> fixture = instrumentedFixture();
    invoke(fixture, "dense", 3);
    invoke(fixture, "sparse", 5);

    assertEquals(List.of("\"key\":3,\"arm\":2", "\"key\":5,\"arm\":0"), branchFields());
  }

  // --- text mode ---

  @Test
  void text_mode_reports_the_matched_arm() throws Exception {
    System.setProperty("logging.agent.branch", "true");

    invokeFixture("dense", 3);

    assertEquals(
        List.of("[Branch] " + FIXTURE + "::dense:" + DENSE_SWITCH_LINE + " TABLESWITCH key=3 → ARM 2 @D=1"),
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
                + " LOOKUPSWITCH key=7 → DEFAULT @D=1"),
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
    ClassReader cr = new ClassReader(fixtureBytes());
    ClassWriter cw =
        new ClassWriter(ClassWriter.COMPUTE_FRAMES) {
          @Override
          protected String getCommonSuperClass(String type1, String type2) {
            return "java/lang/Object";
          }
        };
    cr.accept(new LoggingAgent.LoggingClassVisitor(cw, Set.of()), ClassReader.SKIP_FRAMES);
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

  /** Just the key/arm fields of every branch event — for assertions where the line is incidental. */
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

  /** Loads exactly one class from given bytes; everything else delegates to the parent. */
  private static final class FixtureLoader extends ClassLoader {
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
}
