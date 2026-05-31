# trace-agent Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a JVM agent that reads a `xtrace-src-flat-paths` path JSON, instruments only the classes on that path using ASM line probes, and writes an ordered `[{"class":..., "line":...}]` JSON trace at JVM shutdown.

**Architecture:** Three classes — `TraceCollector` (static trace store + JSON flush), `LineProbeTransformer` (ASM `ClassFileTransformer` that inserts `TraceCollector.record` calls at each `LineNumberNode`), and `TraceAgent` (`premain` entry point that parses args, reads path JSON, and wires everything together). Jackson is shaded into the agent jar to avoid classpath conflicts.

**Tech Stack:** Java 21, ASM 9.7 (already in Maven cache via SootUp), Jackson 2.18.3 (shaded), maven-shade-plugin, JUnit Jupiter.

---

## File structure

```
java/
  pom.xml                                          ← add <module>trace-agent</module>
  trace-agent/
    pom.xml                                        ← new module with shade plugin + manifest
    src/
      main/java/tools/bytecode/agent/
        TraceAgent.java                            ← premain, arg parsing, path JSON loading, wiring
        LineProbeTransformer.java                  ← ASM ClassFileTransformer
        TraceCollector.java                        ← static trace store, flush to JSON
      test/java/tools/bytecode/agent/
        TraceCollectorTest.java
        LineProbeTransformerTest.java
        TraceAgentArgsTest.java
        TargetFixture.java                         ← tiny class used as instrumentation target in tests
```

---

### Task 1: Module scaffold

**Files:**
- Modify: `java/pom.xml`
- Create: `java/trace-agent/pom.xml`

- [ ] **Step 1: Add module to parent pom**

In `java/pom.xml`, add `<module>trace-agent</module>` to the `<modules>` block alongside the existing modules.

- [ ] **Step 2: Create `java/trace-agent/pom.xml`**

```xml
<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 http://maven.apache.org/xsd/maven-4.0.0.xsd">
    <modelVersion>4.0.0</modelVersion>

    <parent>
        <groupId>tools.bytecode</groupId>
        <artifactId>java-bytecode-tools-parent</artifactId>
        <version>1.0-SNAPSHOT</version>
    </parent>

    <artifactId>trace-agent</artifactId>
    <name>Trace Agent</name>
    <description>JVM agent that records ordered line-level execution traces for CFG path validation</description>

    <dependencies>
        <dependency>
            <groupId>org.ow2.asm</groupId>
            <artifactId>asm</artifactId>
            <version>9.7</version>
        </dependency>
        <dependency>
            <groupId>com.fasterxml.jackson.core</groupId>
            <artifactId>jackson-databind</artifactId>
        </dependency>
        <dependency>
            <groupId>org.junit.jupiter</groupId>
            <artifactId>junit-jupiter</artifactId>
            <scope>test</scope>
        </dependency>
    </dependencies>

    <build>
        <plugins>
            <plugin>
                <groupId>org.apache.maven.plugins</groupId>
                <artifactId>maven-jar-plugin</artifactId>
                <configuration>
                    <archive>
                        <manifestEntries>
                            <Premain-Class>tools.bytecode.agent.TraceAgent</Premain-Class>
                            <Can-Redefine-Classes>true</Can-Redefine-Classes>
                            <Can-Retransform-Classes>true</Can-Retransform-Classes>
                        </manifestEntries>
                    </archive>
                </configuration>
            </plugin>
            <plugin>
                <groupId>org.apache.maven.plugins</groupId>
                <artifactId>maven-shade-plugin</artifactId>
                <version>3.6.0</version>
                <executions>
                    <execution>
                        <phase>package</phase>
                        <goals><goal>shade</goal></goals>
                        <configuration>
                            <shadedArtifactAttached>false</shadedArtifactAttached>
                            <relocations>
                                <relocation>
                                    <pattern>com.fasterxml.jackson</pattern>
                                    <shadedPattern>tools.bytecode.agent.shaded.jackson</shadedPattern>
                                </relocation>
                            </relocations>
                            <filters>
                                <filter>
                                    <artifact>*:*</artifact>
                                    <excludes>
                                        <exclude>META-INF/*.SF</exclude>
                                        <exclude>META-INF/*.DSA</exclude>
                                        <exclude>META-INF/*.RSA</exclude>
                                    </excludes>
                                </filter>
                            </filters>
                        </configuration>
                    </execution>
                </executions>
            </plugin>
        </plugins>
    </build>
</project>
```

- [ ] **Step 3: Verify the module compiles (no sources yet — just scaffold)**

```bash
cd java && mvn compile -pl trace-agent -q
```

Expected: `BUILD SUCCESS` (nothing to compile yet)

- [ ] **Step 4: Commit**

```bash
git add java/pom.xml java/trace-agent/pom.xml
git commit -m "feat(trace-agent): scaffold new Maven module"
```

---

### Task 2: TraceCollector

**Files:**
- Create: `java/trace-agent/src/main/java/tools/bytecode/agent/TraceCollector.java`
- Create: `java/trace-agent/src/test/java/tools/bytecode/agent/TraceCollectorTest.java`

- [ ] **Step 1: Write the failing tests**

Create `java/trace-agent/src/test/java/tools/bytecode/agent/TraceCollectorTest.java`:

```java
package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class TraceCollectorTest {

  @BeforeEach
  void reset() {
    TraceCollector.reset();
  }

  @Test
  void record_appendsEntry() {
    TraceCollector.init(new String[]{"com.example.Foo"}, null);
    TraceCollector.record(0, 42);

    var trace = TraceCollector.getTrace();
    assertEquals(1, trace.size());
    assertArrayEquals(new int[]{0, 42}, trace.get(0));
  }

  @Test
  void reset_clearsTrace() {
    TraceCollector.init(new String[]{"com.example.Foo"}, null);
    TraceCollector.record(0, 10);
    TraceCollector.reset();

    assertTrue(TraceCollector.getTrace().isEmpty());
  }

  @Test
  void flush_writesJsonArray(@TempDir Path tmp) throws Exception {
    Path out = tmp.resolve("trace.json");
    TraceCollector.init(new String[]{"com.example.Foo", "com.example.Bar"}, out);
    TraceCollector.record(0, 10);
    TraceCollector.record(1, 42);
    TraceCollector.flush();

    String content = Files.readString(out);
    assertTrue(content.contains("\"class\":\"com.example.Foo\""));
    assertTrue(content.contains("\"line\":10"));
    assertTrue(content.contains("\"class\":\"com.example.Bar\""));
    assertTrue(content.contains("\"line\":42"));
    // Foo entry comes before Bar entry in the output
    assertTrue(content.indexOf("com.example.Foo") < content.indexOf("com.example.Bar"));
  }

  @Test
  void flush_withNullOutput_doesNotThrow() {
    TraceCollector.init(new String[]{"com.example.Foo"}, null);
    TraceCollector.record(0, 10);
    assertDoesNotThrow(TraceCollector::flush);
  }
}
```

- [ ] **Step 2: Run to verify failure**

```bash
cd java && mvn test -pl trace-agent -Dtest=TraceCollectorTest -q 2>&1 | tail -5
```

Expected: compilation error — `TraceCollector` not found.

- [ ] **Step 3: Implement TraceCollector**

Create `java/trace-agent/src/main/java/tools/bytecode/agent/TraceCollector.java`:

```java
package tools.bytecode.agent;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;

/** Static trace store. Collects (classId, line) probe hits; flushes to JSON on demand. */
public final class TraceCollector {

  private static String[] classIdToName = new String[0];
  private static Path outputPath;
  private static final ArrayList<int[]> trace = new ArrayList<>();

  public static void init(String[] names, Path output) {
    classIdToName = names;
    outputPath = output;
  }

  public static void record(int classId, int line) {
    trace.add(new int[]{classId, line});
  }

  public static List<int[]> getTrace() {
    return List.copyOf(trace);
  }

  public static void reset() {
    trace.clear();
    classIdToName = new String[0];
    outputPath = null;
  }

  public static void flush() {
    if (outputPath == null) return;
    StringBuilder sb = new StringBuilder("[");
    for (int i = 0; i < trace.size(); i++) {
      int[] entry = trace.get(i);
      if (i > 0) sb.append(",");
      sb.append("\n  {\"class\":\"")
        .append(classIdToName[entry[0]])
        .append("\",\"line\":")
        .append(entry[1])
        .append("}");
    }
    sb.append("\n]");
    try {
      if (outputPath.getParent() != null) {
        Files.createDirectories(outputPath.getParent());
      }
      Files.writeString(outputPath, sb.toString());
    } catch (IOException e) {
      System.err.println("[trace-agent] Failed to write trace: " + e.getMessage());
    }
  }
}
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd java && mvn test -pl trace-agent -Dtest=TraceCollectorTest -q 2>&1 | tail -5
```

Expected: `Tests run: 4, Failures: 0, Errors: 0`

- [ ] **Step 5: Commit**

```bash
git add java/trace-agent/src/
git commit -m "feat(trace-agent): add TraceCollector with record/flush/reset"
```

---

### Task 3: LineProbeTransformer

**Files:**
- Create: `java/trace-agent/src/main/java/tools/bytecode/agent/LineProbeTransformer.java`
- Create: `java/trace-agent/src/test/java/tools/bytecode/agent/TargetFixture.java`
- Create: `java/trace-agent/src/test/java/tools/bytecode/agent/LineProbeTransformerTest.java`

- [ ] **Step 1: Create TargetFixture — the class the test will instrument**

Create `java/trace-agent/src/test/java/tools/bytecode/agent/TargetFixture.java`:

```java
package tools.bytecode.agent;

/** Simple class used as an ASM instrumentation target in tests. */
public class TargetFixture {

  public int compute(int x) {
    int a = x + 1;
    int b = a * 2;
    return b;
  }
}
```

- [ ] **Step 2: Write the failing test**

Create `java/trace-agent/src/test/java/tools/bytecode/agent/LineProbeTransformerTest.java`:

```java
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
  static final String FIXTURE_DOTTED   = "tools.bytecode.agent.TargetFixture";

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
    TraceCollector.init(new String[]{FIXTURE_DOTTED}, null);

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
    assertTrue(trace.stream().allMatch(e -> e[0] == 0),
        "all entries must use classId 0");
    // Lines must be in non-decreasing order
    for (int i = 1; i < trace.size(); i++) {
      assertTrue(trace.get(i)[1] >= trace.get(i - 1)[1],
          "line numbers must be non-decreasing");
    }
  }

  // --- helpers ---

  private static byte[] loadBytes(String internalName) throws Exception {
    try (var is = Thread.currentThread().getContextClassLoader()
        .getResourceAsStream(internalName + ".class")) {
      assertNotNull(is, "Could not find " + internalName + ".class on classpath");
      return is.readAllBytes();
    }
  }

  private static Object loadAndInstantiate(byte[] classBytes, String dottedName) throws Exception {
    ClassLoader isolated = new ClassLoader(null) {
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
```

- [ ] **Step 3: Run to verify failure**

```bash
cd java && mvn test -pl trace-agent -Dtest=LineProbeTransformerTest -q 2>&1 | tail -5
```

Expected: compilation error — `LineProbeTransformer` not found.

- [ ] **Step 4: Implement LineProbeTransformer**

Create `java/trace-agent/src/main/java/tools/bytecode/agent/LineProbeTransformer.java`:

```java
package tools.bytecode.agent;

import java.lang.instrument.ClassFileTransformer;
import java.security.ProtectionDomain;
import java.util.Map;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

/**
 * ASM-based ClassFileTransformer. For each class in the whitelist, inserts a
 * {@code TraceCollector.record(classId, line)} call at every source-line boundary.
 */
public final class LineProbeTransformer implements ClassFileTransformer {

  private static final String COLLECTOR_INTERNAL = "tools/bytecode/agent/TraceCollector";
  private static final String RECORD_DESCRIPTOR = "(II)V";

  private final Map<String, Integer> internalNameToClassId;

  public LineProbeTransformer(Map<String, Integer> internalNameToClassId) {
    this.internalNameToClassId = internalNameToClassId;
  }

  @Override
  public byte[] transform(
      ClassLoader loader,
      String className,
      Class<?> classBeingRedefined,
      ProtectionDomain domain,
      byte[] classfileBuffer) {
    Integer classId = internalNameToClassId.get(className);
    if (classId == null) return null;

    ClassReader cr = new ClassReader(classfileBuffer);
    ClassWriter cw = new ClassWriter(cr, 0);
    cr.accept(new ProbeClassVisitor(cw, classId), 0);
    return cw.toByteArray();
  }

  private static final class ProbeClassVisitor extends ClassVisitor {
    private final int classId;

    ProbeClassVisitor(ClassVisitor cv, int classId) {
      super(Opcodes.ASM9, cv);
      this.classId = classId;
    }

    @Override
    public MethodVisitor visitMethod(
        int access, String name, String descriptor, String signature, String[] exceptions) {
      MethodVisitor mv = super.visitMethod(access, name, descriptor, signature, exceptions);
      return new ProbeMethodVisitor(mv, classId);
    }
  }

  private static final class ProbeMethodVisitor extends MethodVisitor {
    private final int classId;

    ProbeMethodVisitor(MethodVisitor mv, int classId) {
      super(Opcodes.ASM9, mv);
      this.classId = classId;
    }

    @Override
    public void visitLineNumber(int line, Label start) {
      super.visitLineNumber(line, start);
      mv.visitIntInsn(Opcodes.SIPUSH, classId);
      mv.visitIntInsn(Opcodes.SIPUSH, line);
      mv.visitMethodInsn(
          Opcodes.INVOKESTATIC, COLLECTOR_INTERNAL, "record", RECORD_DESCRIPTOR, false);
    }
  }
}
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
cd java && mvn test -pl trace-agent -Dtest=LineProbeTransformerTest -q 2>&1 | tail -5
```

Expected: `Tests run: 2, Failures: 0, Errors: 0`

- [ ] **Step 6: Commit**

```bash
git add java/trace-agent/src/
git commit -m "feat(trace-agent): add LineProbeTransformer with ASM line probe injection"
```

---

### Task 4: TraceAgent

**Files:**
- Create: `java/trace-agent/src/main/java/tools/bytecode/agent/TraceAgent.java`
- Create: `java/trace-agent/src/test/java/tools/bytecode/agent/TraceAgentArgsTest.java`

- [ ] **Step 1: Write the failing tests**

Create `java/trace-agent/src/test/java/tools/bytecode/agent/TraceAgentArgsTest.java`:

```java
package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class TraceAgentArgsTest {

  @Test
  void parseArgs_extractsKeyValuePairs() {
    Map<String, String> args = TraceAgent.parseArgs("path=/tmp/p.json,path_index=1,output=/tmp/t.json");
    assertEquals("/tmp/p.json", args.get("path"));
    assertEquals("1", args.get("path_index"));
    assertEquals("/tmp/t.json", args.get("output"));
  }

  @Test
  void parseArgs_returnsEmptyMap_forNull() {
    assertTrue(TraceAgent.parseArgs(null).isEmpty());
  }

  @Test
  void parseArgs_returnsEmptyMap_forBlank() {
    assertTrue(TraceAgent.parseArgs("   ").isEmpty());
  }

  @Test
  void extractPath_returnsStepsAtIndex(@TempDir Path tmp) throws Exception {
    // Write a path JSON with two paths
    String json = "[[" +
        "{\"line\":10,\"class\":\"com.example.Foo\",\"source\":\"x = 1\"}," +
        "{\"line\":15,\"class\":\"com.example.Bar\",\"source\":\"y = 2\"}" +
        "],[" +
        "{\"line\":20,\"class\":\"com.example.Baz\",\"source\":\"z = 3\"}" +
        "]]";
    Path pathFile = tmp.resolve("paths.json");
    Files.writeString(pathFile, json);

    List<Map<String, Object>> path = TraceAgent.loadPath(pathFile.toString(), 0);
    assertEquals(2, path.size());
    assertEquals(10, path.get(0).get("line"));
    assertEquals("com.example.Foo", path.get(0).get("class"));
  }

  @Test
  void extractClassWhitelist_returnsUniqueInternalNames(@TempDir Path tmp) throws Exception {
    String json = "[[" +
        "{\"line\":10,\"class\":\"com.example.Foo\",\"source\":\"\"}," +
        "{\"line\":15,\"class\":\"com.example.Foo\",\"source\":\"\"}," +
        "{\"line\":20,\"class\":\"com.example.Bar\",\"source\":\"\"}" +
        "]]";
    Path pathFile = tmp.resolve("paths.json");
    Files.writeString(pathFile, json);

    List<Map<String, Object>> path = TraceAgent.loadPath(pathFile.toString(), 0);
    Map<String, Integer> whitelist = TraceAgent.buildClassIdMap(path);

    // Two distinct classes
    assertEquals(2, whitelist.size());
    // Internal name format (slashes)
    assertTrue(whitelist.containsKey("com/example/Foo"));
    assertTrue(whitelist.containsKey("com/example/Bar"));
    // Different IDs
    assertNotEquals(whitelist.get("com/example/Foo"), whitelist.get("com/example/Bar"));
  }
}
```

- [ ] **Step 2: Run to verify failure**

```bash
cd java && mvn test -pl trace-agent -Dtest=TraceAgentArgsTest -q 2>&1 | tail -5
```

Expected: compilation error — `TraceAgent` not found.

- [ ] **Step 3: Implement TraceAgent**

Create `java/trace-agent/src/main/java/tools/bytecode/agent/TraceAgent.java`:

```java
package tools.bytecode.agent;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.File;
import java.lang.instrument.Instrumentation;
import java.nio.file.Paths;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;

/** JVM agent entry point. Reads path JSON, scopes instrumentation, wires TraceCollector. */
public final class TraceAgent {

  private static final ObjectMapper MAPPER = new ObjectMapper();

  public static void premain(String agentArgs, Instrumentation inst) throws Exception {
    Map<String, String> args = parseArgs(agentArgs);
    String pathFile = args.get("path");
    int pathIndex = Integer.parseInt(args.getOrDefault("path_index", "0"));
    String output = args.getOrDefault("output", "/tmp/trace.json");

    List<Map<String, Object>> path = loadPath(pathFile, pathIndex);
    Map<String, Integer> internalNameToClassId = buildClassIdMap(path);
    String[] classIdToName = buildClassIdToName(internalNameToClassId);

    TraceCollector.init(classIdToName, Paths.get(output));
    Runtime.getRuntime().addShutdownHook(new Thread(TraceCollector::flush));
    inst.addTransformer(new LineProbeTransformer(internalNameToClassId));
  }

  static Map<String, String> parseArgs(String agentArgs) {
    Map<String, String> map = new HashMap<>();
    if (agentArgs == null || agentArgs.isBlank()) return map;
    for (String pair : agentArgs.split(",")) {
      int eq = pair.indexOf('=');
      if (eq > 0) {
        map.put(pair.substring(0, eq).strip(), pair.substring(eq + 1).strip());
      }
    }
    return map;
  }

  static List<Map<String, Object>> loadPath(String pathFile, int pathIndex) throws Exception {
    List<List<Map<String, Object>>> allPaths =
        MAPPER.readValue(new File(pathFile), new TypeReference<>() {});
    return allPaths.get(pathIndex);
  }

  static Map<String, Integer> buildClassIdMap(List<Map<String, Object>> path) {
    LinkedHashSet<String> dotNames = new LinkedHashSet<>();
    for (Map<String, Object> step : path) {
      dotNames.add((String) step.get("class"));
    }
    Map<String, Integer> map = new HashMap<>();
    int id = 0;
    for (String dotName : dotNames) {
      map.put(dotName.replace('.', '/'), id++);
    }
    return map;
  }

  private static String[] buildClassIdToName(Map<String, Integer> internalNameToClassId) {
    String[] names = new String[internalNameToClassId.size()];
    for (Map.Entry<String, Integer> e : internalNameToClassId.entrySet()) {
      names[e.getValue()] = e.getKey().replace('/', '.');
    }
    return names;
  }
}
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd java && mvn test -pl trace-agent -Dtest=TraceAgentArgsTest -q 2>&1 | tail -5
```

Expected: `Tests run: 4, Failures: 0, Errors: 0`

- [ ] **Step 5: Run all tests in the module**

```bash
cd java && mvn test -pl trace-agent -q 2>&1 | tail -5
```

Expected: `Tests run: 10, Failures: 0, Errors: 0` (4 collector + 2 transformer + 4 agent)

- [ ] **Step 6: Build the agent jar**

```bash
cd java && mvn package -pl trace-agent -q 2>&1 | tail -5
```

Expected: `BUILD SUCCESS`. The fat jar is at `java/trace-agent/target/trace-agent-1.0-SNAPSHOT.jar`. Verify the manifest:

```bash
jar tf java/trace-agent/target/trace-agent-1.0-SNAPSHOT.jar | grep -i "MANIFEST\|premain" || \
unzip -p java/trace-agent/target/trace-agent-1.0-SNAPSHOT.jar META-INF/MANIFEST.MF
```

Expected output includes `Premain-Class: tools.bytecode.agent.TraceAgent`.

- [ ] **Step 7: Commit**

```bash
git add java/trace-agent/src/
git commit -m "feat(trace-agent): add TraceAgent premain with arg parsing and path JSON loading"
```

---

## Verification

```bash
# Full module build + test
cd java && mvn test -pl trace-agent

# Build fat jar
cd java && mvn package -pl trace-agent -q

# Smoke-test agent against a real JVM run (requires a path.json and a class to run)
# Example path.json for OrderService:
cat > /tmp/path.json << 'EOF'
[[
  {"line":17,"class":"com.example.app.OrderService","source":"String order = repo.findById(id);"},
  {"line":21,"class":"com.example.app.OrderService","source":"String result = transform(order);"},
  {"line":22,"class":"com.example.app.OrderService","source":"repo.save(result);"},
  {"line":23,"class":"com.example.app.OrderService","source":"return result;"}
]]
EOF
```
