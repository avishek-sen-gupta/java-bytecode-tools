package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import java.util.Map;
import org.junit.jupiter.api.Test;

class ReflectiveCallHookTest {

  private static final String RECORDING = "tools.bytecode.agent.fixtures.RecordingHook";
  private static final String MISSHAPEN = "tools.bytecode.agent.fixtures.MisshapenHook";

  @Test
  void resolves_a_hook_by_method_shape_and_delegates_both_calls() {
    CallHookBinding binding = new ReflectiveCallHook(RECORDING);

    assertTrue(binding.interestedIn("com/example/B", "record", "(ILjava/lang/String;J)V"));
    assertFalse(binding.interestedIn("com/example/B", "other", "(ILjava/lang/String;J)V"));
    assertEquals(
        Map.of("id", "7", "label", "abc", "size", "99", "argc", "3"),
        binding.onCall(
            "com/example/B", "record", "(ILjava/lang/String;J)V", new Object[] {7, "abc", 99L}));
  }

  @Test
  void an_inert_binding_accepts_nothing_and_emits_nothing() {
    CallHookBinding binding = new NoCallHook();

    assertFalse(binding.interestedIn("com/example/B", "record", "()V"));
    assertEquals(Map.of(), binding.onCall("com/example/B", "record", "()V", new Object[0]));
  }

  @Test
  void a_missing_class_names_the_property_that_configured_it() {
    IllegalStateException e =
        assertThrows(IllegalStateException.class, () -> new ReflectiveCallHook("com.nope.Absent"));

    assertTrue(e.getMessage().contains("com.nope.Absent"), e.getMessage());
    assertTrue(e.getMessage().contains("logging.agent.hook"), e.getMessage());
  }

  @Test
  void a_wrong_signature_names_the_expected_shape() {
    IllegalStateException e =
        assertThrows(IllegalStateException.class, () -> new ReflectiveCallHook(MISSHAPEN));

    assertTrue(e.getMessage().contains("onCall"), e.getMessage());
    assertTrue(
        e.getMessage()
            .contains(
                "Map<String,String> onCall(String owner, String name, String descriptor,"
                    + " Object[] args)"),
        e.getMessage());
  }

  @Test
  void an_exception_thrown_by_the_hook_propagates_unwrapped() {
    CallHookBinding binding = new ReflectiveCallHook(RECORDING);

    // RecordingHook.onCall reads args[0]; an empty array makes it throw.
    assertThrows(
        ArrayIndexOutOfBoundsException.class,
        () -> binding.onCall("com/example/B", "record", "()V", new Object[0]));
  }
}
