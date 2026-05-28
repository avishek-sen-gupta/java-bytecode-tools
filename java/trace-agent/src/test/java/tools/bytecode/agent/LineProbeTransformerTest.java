package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.*;

import java.lang.reflect.Method;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

class LineProbeTransformerTest {

  static final String FIXTURE_INTERNAL = "tools/bytecode/agent/TargetFixture";
  static final String FIXTURE_DOTTED = "tools.bytecode.agent.TargetFixture";

  @BeforeEach
  @AfterEach
  void reset() {
    TraceCollector.reset();
  }

  @Test
  void transform_returnsNull_forNonWhitelistedClass() throws Exception {
    var transformer = new LineProbeTransformer(Map.of());
    byte[] original = loadBytes(FIXTURE_INTERNAL);
    assertNull(transformer.transform(null, FIXTURE_INTERNAL, null, null, original));
  }

  @Test
  void transform_injectsProbes_recordsEntriesOnInvocation() throws Exception {
    Map<String, Integer> whitelist = Map.of(FIXTURE_INTERNAL, 0);
    TraceCollector.init(new String[] {FIXTURE_DOTTED}, null);

    byte[] original = loadBytes(FIXTURE_INTERNAL);
    var transformer = new LineProbeTransformer(whitelist);
    byte[] transformed = transformer.transform(null, FIXTURE_INTERNAL, null, null, original);

    assertNotNull(transformed, "transform must return non-null for whitelisted class");

    // Load the transformed class in an isolated ClassLoader
    Object instance = loadAndInstantiate(transformed, FIXTURE_DOTTED);
    Method m = instance.getClass().getMethod("compute", int.class);
    m.invoke(instance, 3);

    List<int[]> trace = TraceCollector.getTrace();
    assertFalse(trace.isEmpty(), "trace must be non-empty after method invocation");
    assertTrue(trace.stream().allMatch(e -> e[0] == 0), "all entries must use classId 0");
    // Lines must be in non-decreasing order
    for (int i = 1; i < trace.size(); i++) {
      assertTrue(trace.get(i)[1] >= trace.get(i - 1)[1], "line numbers must be non-decreasing");
    }
    // At least two line probes for a method with multiple statements
    assertTrue(trace.size() >= 2, "expected at least 2 line probe hits for compute()");
    // All line numbers should be plausible (positive)
    assertTrue(trace.stream().allMatch(e -> e[1] > 0), "all line numbers must be positive");
  }

  // --- helpers ---

  private static byte[] loadBytes(String internalName) throws Exception {
    try (var is =
        Thread.currentThread()
            .getContextClassLoader()
            .getResourceAsStream(internalName + ".class")) {
      assertNotNull(is, "Could not find " + internalName + ".class on classpath");
      return is.readAllBytes();
    }
  }

  private static Object loadAndInstantiate(byte[] classBytes, String dottedName) throws Exception {
    ClassLoader isolated =
        new ClassLoader(null) {
          @Override
          public Class<?> loadClass(String name, boolean resolve) throws ClassNotFoundException {
            if (name.equals(dottedName)) {
              return defineClass(name, classBytes, 0, classBytes.length);
            }
            return ClassLoader.getSystemClassLoader().loadClass(name);
          }
        };
    Class<?> cls = isolated.loadClass(dottedName);
    return cls.getDeclaredConstructor().newInstance();
  }
}
