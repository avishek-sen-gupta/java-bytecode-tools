# Spoon Source-Level CFG CLI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a standalone `src-cfg` CLI command that uses Spoon's `ControlFlowBuilder` to produce a source-level CFG for a single Java method, emitting xtrace-compatible JSON that feeds directly into `ftrace-semantic → ftrace-semantic-to-dot`.

**Architecture:** `SrcCfgCommand` is a standalone picocli `@Command` with its own `main()` — not a subcommand of the existing `bytecode` CLI (which requires a classpath positional arg). `SourceCfgAdapter` is a pure static class that translates Spoon's `ControlFlowGraph` into the xtrace JSON envelope. Both live in the `bytecode-cli` module so they share its existing jar and Jackson setup.

**Tech Stack:** Java 21, Spoon 11.2.0 (`spoon-core` + `spoon-control-flow`), picocli 4.7.6, Jackson 2.18.3, Maven.

---

## Pre-work: Install spoon-control-flow locally

`spoon-control-flow` is not on Maven Central. Run this once before starting:

```bash
git clone https://github.com/INRIA/spoon.git /tmp/spoon
cd /tmp/spoon
mvn install -pl spoon-control-flow -am -DskipTests -q
```

Verify it worked:
```bash
ls ~/.m2/repository/fr/inria/gforge/spoon/spoon-control-flow/
# Should show a version directory, e.g. 11.2.0/ or similar
```

Note the exact version number that got installed — you'll need it in Task 1.

---

## File Map

| File | Action | Responsibility |
|---|---|---|
| `java/bytecode-cli/pom.xml` | Modify | Add `spoon-core` + `spoon-control-flow` deps |
| `java/bytecode-cli/src/main/java/tools/bytecode/cfg/SourceCfgAdapter.java` | Create | Translate Spoon CFG → xtrace `Map` |
| `java/bytecode-cli/src/main/java/tools/bytecode/cli/SrcCfgCommand.java` | Create | picocli command + `main()` |
| `scripts/src-cfg.sh` | Create | Launch script (same classpath as `bytecode.sh`) |

---

## Task 1: Add Spoon dependencies to pom.xml

**Files:**
- Modify: `java/bytecode-cli/pom.xml`
- Modify: `java/pom.xml` (parent — add version properties)

- [ ] **Step 1: Add Spoon version property to parent pom**

Open `java/pom.xml`. Inside `<properties>`, add:

```xml
<spoon.version>11.2.0</spoon.version>
```

Replace `11.2.0` with the exact version installed in pre-work if different (check `ls ~/.m2/repository/fr/inria/gforge/spoon/spoon-control-flow/`).

- [ ] **Step 2: Add Spoon to dependencyManagement in parent pom**

In `java/pom.xml`, inside `<dependencyManagement><dependencies>`, add after the existing entries:

```xml
<!-- Spoon source-level analysis -->
<dependency>
    <groupId>fr.inria.gforge.spoon</groupId>
    <artifactId>spoon-core</artifactId>
    <version>${spoon.version}</version>
</dependency>
<dependency>
    <groupId>fr.inria.gforge.spoon</groupId>
    <artifactId>spoon-control-flow</artifactId>
    <version>${spoon.version}</version>
</dependency>
```

- [ ] **Step 3: Add Spoon to bytecode-cli dependencies**

In `java/bytecode-cli/pom.xml`, inside `<dependencies>`, add:

```xml
<dependency>
    <groupId>fr.inria.gforge.spoon</groupId>
    <artifactId>spoon-core</artifactId>
</dependency>
<dependency>
    <groupId>fr.inria.gforge.spoon</groupId>
    <artifactId>spoon-control-flow</artifactId>
</dependency>
```

- [ ] **Step 4: Verify Maven resolves dependencies**

```bash
cd /home/dev/code/java-bytecode-tools/java
mvn dependency:resolve -pl bytecode-cli -q 2>&1 | grep -i "error\|spoon"
```

Expected: lines mentioning `spoon-core` and `spoon-control-flow` with no ERROR lines.

- [ ] **Step 5: Commit**

```bash
git add java/pom.xml java/bytecode-cli/pom.xml
git commit -m "build: add spoon-core and spoon-control-flow dependencies"
```

---

## Task 2: SourceCfgAdapter

**Files:**
- Create: `java/bytecode-cli/src/main/java/tools/bytecode/cfg/SourceCfgAdapter.java`
- Create: `java/bytecode-cli/src/test/java/tools/bytecode/cfg/SourceCfgAdapterTest.java`

This is a pure static adapter. Given a Spoon `ControlFlowGraph` and class/method names, it returns the xtrace-compatible `Map<String, Object>`.

- [ ] **Step 1: Write the failing test**

Create `java/bytecode-cli/src/test/java/tools/bytecode/cfg/SourceCfgAdapterTest.java`:

```java
package tools.bytecode.cfg;

import static org.junit.jupiter.api.Assertions.*;

import fr.inria.gforge.spoon.control_flow.ControlFlowBuilder;
import fr.inria.gforge.spoon.control_flow.ControlFlowGraph;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import spoon.Launcher;
import spoon.reflect.declaration.CtClass;
import spoon.reflect.declaration.CtMethod;

class SourceCfgAdapterTest {

  // Inline Java source with a simple if/else method
  private static final String FIXTURE = """
      package com.example;
      public class Greeter {
          public String greet(boolean flag) {
              if (flag) {
                  return "hello";
              } else {
                  return "bye";
              }
          }
      }
      """;

  private CtMethod<?> parseMethod() {
    Launcher launcher = new Launcher();
    launcher.addInputResource(
        new spoon.support.compiler.VirtualFile(FIXTURE, "com/example/Greeter.java"));
    launcher.getEnvironment().setNoClasspath(true);
    launcher.buildModel();
    CtClass<?> cls = launcher.getFactory().Class().get("com.example.Greeter");
    return cls.getMethodsByName("greet").get(0);
  }

  @Test
  void adapt_returns_trace_envelope() {
    CtMethod<?> method = parseMethod();
    ControlFlowGraph cfg = new ControlFlowBuilder().build(method);
    Map<String, Object> result = SourceCfgAdapter.adapt(cfg, "com.example.Greeter", "greet");
    assertTrue(result.containsKey("trace"));
    assertTrue(result.containsKey("refIndex"));
  }

  @Test
  void trace_has_required_fields() {
    CtMethod<?> method = parseMethod();
    ControlFlowGraph cfg = new ControlFlowBuilder().build(method);
    @SuppressWarnings("unchecked")
    Map<String, Object> trace =
        (Map<String, Object>) SourceCfgAdapter.adapt(cfg, "com.example.Greeter", "greet").get("trace");
    assertEquals("com.example.Greeter", trace.get("class"));
    assertEquals("greet", trace.get("method"));
    assertTrue(trace.containsKey("blocks"));
    assertTrue(trace.containsKey("edges"));
    assertEquals(List.of(), trace.get("traps"));
    assertEquals(List.of(), trace.get("children"));
  }

  @Test
  void blocks_are_non_empty_and_have_ids_and_stmts() {
    CtMethod<?> method = parseMethod();
    ControlFlowGraph cfg = new ControlFlowBuilder().build(method);
    @SuppressWarnings("unchecked")
    Map<String, Object> trace =
        (Map<String, Object>) SourceCfgAdapter.adapt(cfg, "com.example.Greeter", "greet").get("trace");
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> blocks = (List<Map<String, Object>>) trace.get("blocks");
    assertFalse(blocks.isEmpty());
    Map<String, Object> first = blocks.get(0);
    assertTrue(first.containsKey("id"));
    assertTrue(first.containsKey("stmts"));
  }

  @Test
  void branch_edges_carry_T_or_F_label() {
    CtMethod<?> method = parseMethod();
    ControlFlowGraph cfg = new ControlFlowBuilder().build(method);
    @SuppressWarnings("unchecked")
    Map<String, Object> trace =
        (Map<String, Object>) SourceCfgAdapter.adapt(cfg, "com.example.Greeter", "greet").get("trace");
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> edges = (List<Map<String, Object>>) trace.get("edges");
    long labelledEdges = edges.stream().filter(e -> e.containsKey("label")).count();
    // if/else produces a T and an F edge
    assertTrue(labelledEdges >= 2, "Expected at least 2 labelled edges, got: " + labelledEdges);
    edges.stream()
        .filter(e -> e.containsKey("label"))
        .forEach(e -> assertTrue(
            e.get("label").equals("T") || e.get("label").equals("F"),
            "label must be T or F, got: " + e.get("label")));
  }

  @Test
  void stmts_carry_line_numbers() {
    CtMethod<?> method = parseMethod();
    ControlFlowGraph cfg = new ControlFlowBuilder().build(method);
    @SuppressWarnings("unchecked")
    Map<String, Object> trace =
        (Map<String, Object>) SourceCfgAdapter.adapt(cfg, "com.example.Greeter", "greet").get("trace");
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> blocks = (List<Map<String, Object>>) trace.get("blocks");
    blocks.forEach(b -> {
      @SuppressWarnings("unchecked")
      List<Map<String, Object>> stmts = (List<Map<String, Object>>) b.get("stmts");
      stmts.forEach(s -> assertTrue(
          ((int) s.get("line")) > 0, "line must be positive, got: " + s.get("line")));
    });
  }
}
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd /home/dev/code/java-bytecode-tools/java
mvn test -pl bytecode-cli -Dtest=SourceCfgAdapterTest -q 2>&1 | tail -20
```

Expected: compilation error — `SourceCfgAdapter` does not exist.

- [ ] **Step 3: Create SourceCfgAdapter.java**

Create `java/bytecode-cli/src/main/java/tools/bytecode/cfg/SourceCfgAdapter.java`:

```java
package tools.bytecode.cfg;

import fr.inria.gforge.spoon.control_flow.ControlFlowGraph;
import fr.inria.gforge.spoon.control_flow.ControlFlowNode;
import fr.inria.gforge.spoon.control_flow.ControlFlowEdge;
import fr.inria.gforge.spoon.control_flow.BranchKind;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import spoon.reflect.code.CtStatement;

/** Translates a Spoon ControlFlowGraph into an xtrace-compatible Map envelope. */
public class SourceCfgAdapter {

  private SourceCfgAdapter() {}

  /**
   * Adapt a Spoon CFG to the xtrace JSON envelope:
   * {@code {"trace": {class, method, blocks, edges, traps, children}, "refIndex": {}}}
   *
   * <p>Synthetic entry/exit nodes (no statements) are skipped. Block IDs are B0, B1, ...
   * assigned in graph node traversal order.
   */
  public static Map<String, Object> adapt(
      ControlFlowGraph cfg, String className, String methodName) {
    List<ControlFlowNode> nodes = cfg.vertexSet().stream()
        .filter(n -> !n.getStatements().isEmpty())
        .toList();

    // Assign stable IDs: B0, B1, ...
    Map<ControlFlowNode, String> nodeIds = new LinkedHashMap<>();
    for (int i = 0; i < nodes.size(); i++) {
      nodeIds.put(nodes.get(i), "B" + i);
    }

    List<Map<String, Object>> blocks = nodes.stream()
        .map(n -> buildBlock(nodeIds.get(n), n))
        .toList();

    List<Map<String, Object>> edges = cfg.edgeSet().stream()
        .filter(e -> nodeIds.containsKey(e.getSourceNode())
            && nodeIds.containsKey(e.getTargetNode()))
        .map(e -> buildEdge(nodeIds.get(e.getSourceNode()),
            nodeIds.get(e.getTargetNode()), e.getKind()))
        .toList();

    Map<String, Object> trace = new LinkedHashMap<>();
    trace.put("class", className);
    trace.put("method", methodName);
    trace.put("methodSignature", className + "." + methodName + "()");
    trace.put("blocks", blocks);
    trace.put("edges", edges);
    trace.put("traps", List.of());
    trace.put("children", List.of());

    return Map.of("trace", trace, "refIndex", Map.of());
  }

  private static Map<String, Object> buildBlock(String id, ControlFlowNode node) {
    List<Map<String, Object>> stmts = node.getStatements().stream()
        .filter(s -> s.getPosition().isValidPosition())
        .map(s -> Map.<String, Object>of("line", s.getPosition().getLine()))
        .toList();
    return Map.of("id", id, "stmts", stmts);
  }

  private static Map<String, Object> buildEdge(String from, String to, BranchKind kind) {
    Map<String, Object> edge = new LinkedHashMap<>();
    edge.put("fromBlock", from);
    edge.put("toBlock", to);
    if (kind == BranchKind.WAS_TRUE) {
      edge.put("label", "T");
    } else if (kind == BranchKind.WAS_FALSE) {
      edge.put("label", "F");
    }
    return edge;
  }
}
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
cd /home/dev/code/java-bytecode-tools/java
mvn test -pl bytecode-cli -Dtest=SourceCfgAdapterTest 2>&1 | tail -20
```

Expected: `BUILD SUCCESS`, 5 tests passing.

**Troubleshooting:** If Spoon's API differs from what's shown (class/method names changed between versions), check the actual API:
```bash
jar tf ~/.m2/repository/fr/inria/gforge/spoon/spoon-control-flow/*/spoon-control-flow-*.jar | grep "\.class" | head -30
```
This lists all classes in the jar so you can find the real names.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-cli/src/main/java/tools/bytecode/cfg/SourceCfgAdapter.java \
        java/bytecode-cli/src/test/java/tools/bytecode/cfg/SourceCfgAdapterTest.java
git commit -m "feat(src-cfg): SourceCfgAdapter translates Spoon CFG to xtrace JSON"
```

---

## Task 3: SrcCfgCommand

**Files:**
- Create: `java/bytecode-cli/src/main/java/tools/bytecode/cli/SrcCfgCommand.java`

This is the picocli entry point. It wires source discovery, Spoon model building, CFG construction, adaptation, and JSON output.

- [ ] **Step 1: Create SrcCfgCommand.java**

Create `java/bytecode-cli/src/main/java/tools/bytecode/cli/SrcCfgCommand.java`:

```java
package tools.bytecode.cli;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.SerializationFeature;
import fr.inria.gforge.spoon.control_flow.ControlFlowBuilder;
import fr.inria.gforge.spoon.control_flow.ControlFlowGraph;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import picocli.CommandLine;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;
import spoon.Launcher;
import spoon.reflect.declaration.CtClass;
import spoon.reflect.declaration.CtMethod;
import tools.bytecode.cfg.SourceCfgAdapter;

@Command(
    name = "src-cfg",
    mixinStandardHelpOptions = true,
    description = {
      "Build a source-level CFG for a single Java method using Spoon.",
      "",
      "Scans <source-root> for */src subdirectories and builds a Spoon model.",
      "Emits xtrace-compatible JSON: {trace: {class, method, blocks, edges, ...}, refIndex: {}}",
    })
public class SrcCfgCommand implements Runnable {

  @Option(
      names = "--source-root",
      required = true,
      description = "Top-level project directory; all <module>/src subdirs are added as sources")
  Path sourceRoot;

  @Option(names = "--class", required = true, description = "Fully qualified class name")
  String className;

  @Option(names = "--method", required = true, description = "Method name (first match by name)")
  String methodName;

  @Option(names = "--output", description = "Write JSON to file (default: stdout)")
  Path output;

  private final ObjectMapper mapper =
      new ObjectMapper()
          .setPropertyNamingStrategy(PropertyNamingStrategies.LOWER_CAMEL_CASE)
          .enable(SerializationFeature.INDENT_OUTPUT);

  @Override
  public void run() {
    try {
      List<Path> sourceDirs = discoverSourceDirs(sourceRoot);
      System.err.println("[src-cfg] Found " + sourceDirs.size() + " source directories");

      Launcher launcher = new Launcher();
      launcher.getEnvironment().setNoClasspath(true);
      sourceDirs.forEach(d -> launcher.addInputResource(d.toString()));

      System.err.println("[src-cfg] Building Spoon model...");
      launcher.buildModel();

      CtClass<?> cls = launcher.getFactory().Class().get(className);
      if (cls == null) {
        System.err.println("[src-cfg] ERROR: class not found: " + className);
        System.exit(1);
      }

      List<CtMethod<?>> methods = cls.getMethodsByName(methodName);
      if (methods.isEmpty()) {
        System.err.println("[src-cfg] ERROR: method not found: " + methodName);
        System.exit(1);
      }
      CtMethod<?> method = methods.get(0);
      System.err.println("[src-cfg] Building CFG for " + className + "." + methodName);

      ControlFlowGraph cfg = new ControlFlowBuilder().build(method);
      Map<String, Object> result = SourceCfgAdapter.adapt(cfg, className, methodName);

      String json = mapper.writeValueAsString(result);
      if (output != null) {
        Files.createDirectories(output.getParent());
        Files.writeString(output, json);
        System.err.println("[src-cfg] Written to " + output);
      } else {
        System.out.println(json);
      }
    } catch (IOException e) {
      System.err.println("Error: " + e.getMessage());
      throw new RuntimeException(e);
    }
  }

  private List<Path> discoverSourceDirs(Path root) throws IOException {
    try (var dirs = Files.list(root)) {
      return dirs
          .filter(Files::isDirectory)
          .map(d -> d.resolve("src"))
          .filter(Files::isDirectory)
          .toList();
    }
  }

  public static void main(String[] args) {
    System.exit(new CommandLine(new SrcCfgCommand()).execute(args));
  }
}
```

- [ ] **Step 2: Build to verify it compiles**

```bash
cd /home/dev/code/java-bytecode-tools/java
mvn compile -pl bytecode-cli -q 2>&1 | tail -10
```

Expected: `BUILD SUCCESS` with no errors.

- [ ] **Step 3: Commit**

```bash
git add java/bytecode-cli/src/main/java/tools/bytecode/cli/SrcCfgCommand.java
git commit -m "feat(src-cfg): standalone picocli command for Spoon source-level CFG"
```

---

## Task 4: Launch script

**Files:**
- Create: `scripts/src-cfg.sh`

- [ ] **Step 1: Create scripts/src-cfg.sh**

```bash
#!/usr/bin/env bash
# Thin launcher for the Spoon source-level CFG command.
set -e

REPO_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
JAVA_HOME_DIR="$REPO_ROOT/java"
JAVA_CP="$JAVA_HOME_DIR/bytecode-cli/target/classes:\
$JAVA_HOME_DIR/bytecode-analysis/target/classes:\
$JAVA_HOME_DIR/bytecode-el/target/classes:\
$JAVA_HOME_DIR/bytecode-model/target/classes:\
$JAVA_HOME_DIR/bytecode-cli/target/dependency/*"

exec java \
  -Dorg.slf4j.simpleLogger.defaultLogLevel=warn \
  -cp "$JAVA_CP" tools.bytecode.cli.SrcCfgCommand "$@"
```

- [ ] **Step 2: Make executable**

```bash
chmod +x /home/dev/code/java-bytecode-tools/scripts/src-cfg.sh
```

- [ ] **Step 3: Build the full jar with dependencies**

```bash
cd /home/dev/code/java-bytecode-tools/java
mvn package -pl bytecode-cli -am -DskipTests -q
```

Expected: `BUILD SUCCESS`. Dependencies land in `bytecode-cli/target/dependency/`.

- [ ] **Step 4: Smoke-test the script with --help**

```bash
/home/dev/code/java-bytecode-tools/scripts/src-cfg.sh --help
```

Expected: usage text showing `--source-root`, `--class`, `--method`, `--output`.

- [ ] **Step 5: Commit**

```bash
git add scripts/src-cfg.sh
git commit -m "feat(src-cfg): add src-cfg.sh launch script"
```

---

## Task 5: End-to-end run and visualisation

No code changes — this task runs the full pipeline and produces the SVG.

- [ ] **Step 1: Run src-cfg on the target codebase**

```bash
/home/dev/code/java-bytecode-tools/scripts/src-cfg.sh \
  --source-root ~/code/my-project \
  --class com.example.app.OrderAction \
  --method processOrder \
  --output /tmp/src-cfg.json
```

Expected: `[src-cfg] Written to /tmp/src-cfg.json` with no errors.

- [ ] **Step 2: Inspect output**

```bash
python3 -c "
import json
d = json.load(open('/tmp/src-cfg.json'))
t = d['trace']
print('blocks:', len(t['blocks']))
print('edges:', len(t['edges']))
print('first block:', t['blocks'][0])
"
```

Expected: non-zero block and edge counts, first block has `id` and `stmts` with positive line numbers.

- [ ] **Step 3: Run ftrace-semantic**

```bash
uv --directory ~/code/java-bytecode-tools/python run ftrace-semantic \
  --input /tmp/src-cfg.json \
  --output /tmp/src-cfg-semantic.json
```

Expected: writes `/tmp/src-cfg-semantic.json` without errors.

- [ ] **Step 4: Render to SVG**

```bash
uv --directory ~/code/java-bytecode-tools/python run ftrace-semantic-to-dot \
  --input /tmp/src-cfg-semantic.json \
  --output /tmp/src-cfg.svg
```

Expected: writes `/tmp/src-cfg.svg`.

- [ ] **Step 5: Open the SVG**

```bash
open /tmp/src-cfg.svg
```

Expected: SVG renders in browser/Preview showing the source-level CFG nodes and edges.

- [ ] **Step 6: Commit any README or doc updates if behaviour changed**

If the pipeline worked cleanly, update `README.md` to mention `src-cfg` in the Tools at a Glance table:

```markdown
| `src-cfg` | `scripts/src-cfg.sh` | Build source-level CFG for one method via Spoon |
```

```bash
git add README.md
git commit -m "docs: add src-cfg to Tools at a Glance"
```
