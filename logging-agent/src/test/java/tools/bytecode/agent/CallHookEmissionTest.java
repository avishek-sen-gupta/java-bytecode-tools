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

  private static final String TID = ",\"tid\":" + Thread.currentThread().threadId();

  private PrintStream realErr;
  private ByteArrayOutputStream captured;

  @BeforeEach
  void setUp() {
    LoggingAgent.ANNOUNCED.set(true);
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

    LoggingAgent.onCallHook("com/example/B", "foo", "()V", new Object[0], "com.example.C::doWork", 88);

    assertEquals(
        List.of(
            "[J] {\"t\":\"hook\"" + TID + ",\"cls\":\"com.example.C\",\"m\":\"doWork\",\"l\":88,"
                + "\"depth\":2,\"target\":\"com/example/B.foo\","
                + "\"h\":{\"rows\":\"3\",\"sql\":\"SELECT \\\"x\\\"\"}}"),
        stderrLines());
  }

  @Test
  void text_mode_writes_the_fields_flat_in_sorted_order() {
    LoggingAgent.HOOK = fixedFields();

    LoggingAgent.onCallHook("com/example/B", "foo", "()V", new Object[0], "com.example.C::doWork", 88);

    assertEquals(
        List.of("[Hook] com.example.C::doWork:88 target=com/example/B.foo rows=3 sql=SELECT \"x\" T=" + Thread.currentThread().threadId()),
        stderrLines());
  }

  @Test
  void an_empty_map_emits_nothing() {
    System.setProperty("logging.agent.json", "true");
    LoggingAgent.HOOK = new NoCallHook();

    LoggingAgent.onCallHook("com/example/B", "foo", "()V", new Object[0], "com.example.C::doWork", 88);

    assertEquals(List.of(), stderrLines());
  }

  @Test
  void the_binding_is_inert_until_the_property_configures_one() {
    System.setProperty("logging.agent.json", "true");

    LoggingAgent.onCallHook("com/example/B", "foo", "()V", new Object[0], "com.example.C::doWork", 88);

    assertEquals(List.of(), stderrLines());
    assertEquals(NoCallHook.class, LoggingAgent.HOOK.getClass());
  }

  /**
   * Insertion order is deliberately the reverse of sorted order: a pass-through implementation would
   * emit sql before rows and fail both assertions above.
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
      public Map<String, String> onCall(String owner, String name, String descriptor, Object[] args) {
        return fields;
      }
    };
  }

  private List<String> stderrLines() {
    String out = captured.toString(StandardCharsets.UTF_8);
    return out.isEmpty() ? List.of() : Arrays.asList(out.split("\\R"));
  }
}
