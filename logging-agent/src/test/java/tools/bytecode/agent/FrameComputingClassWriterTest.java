package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import java.io.IOException;
import java.io.InputStream;
import java.lang.reflect.InvocationTargetException;
import java.lang.reflect.Method;
import java.util.Set;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/**
 * The verifier only checks frames on first use of a method, so these invoke the woven method rather
 * than merely loading the class.
 */
class FrameComputingClassWriterTest {

  private static final String FIXTURE = "tools.bytecode.agent.fixtures.MergeFixture";
  private static final String FIXTURE_RESOURCE = FIXTURE.replace('.', '/') + ".class";
  private static final String RECORDING = "tools.bytecode.agent.fixtures.RecordingHook";

  @BeforeEach
  void setUp() {
    LoggingAgent.DEPTH.set(0);
  }

  @AfterEach
  void tearDown() {
    LoggingAgent.HOOK = new NoCallHook();
    LoggingAgent.DEPTH.set(0);
  }

  @Test
  void a_call_on_a_value_merged_from_two_sibling_types_still_verifies() throws Exception {
    CallHookBinding hook = new ReflectiveCallHook(RECORDING);
    LoggingAgent.HOOK = hook;

    Class<?> woven = weave(hook);

    assertEquals("abc:7:99", merge(woven, 7, "abc", 99L));
    assertEquals("abc:0:99", merge(woven, 0, "abc", 99L));
  }

  @Test
  void an_unresolvable_merge_is_reported_rather_than_silently_mistyped() throws Exception {
    ClassLoader blind =
        new ClassLoader(null) {
          @Override
          protected Class<?> findClass(String name) throws ClassNotFoundException {
            throw new ClassNotFoundException(name);
          }
        };

    TypeNotPresentException thrown =
        assertThrows(
            TypeNotPresentException.class,
            () -> LoggingAgent.instrument(blind, fixtureBytes(), Set.of(), new NoCallHook()));

    assertEquals("tools/bytecode/agent/fixtures/HookSubBase", thrown.typeName());
  }

  private Object merge(Class<?> woven, int id, String label, long size) throws Exception {
    Method m = woven.getMethod("merge", int.class, String.class, long.class);
    try {
      return m.invoke(woven.getDeclaredConstructor().newInstance(), id, label, size);
    } catch (InvocationTargetException e) {
      throw (Exception) e.getCause();
    }
  }

  private Class<?> weave(CallHookBinding hook) throws Exception {
    ClassLoader loader = getClass().getClassLoader();
    byte[] woven = LoggingAgent.instrument(loader, fixtureBytes(), Set.of(), hook);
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
}
