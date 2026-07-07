# WAR File Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prove and document that the `bytecode` CLI already resolves classes from a `.war` file passed as a plain classpath entry — no code changes needed, since SootUp's own `PathBasedAnalysisInputLocation.create` already dispatches `.war` paths to its `WarArchiveAnalysisInputLocation`.

**Architecture:** No new classes. One regression test in `bytecode-analysis` builds a realistic fixture `.war` (with proper zip directory entries) and constructs the existing, unmodified `BytecodeTracer` with the `.war` path as its classpath string, asserting a packaged class resolves. One README update documents the capability.

**Tech Stack:** Java 21, JUnit 5 (`junit-jupiter`), `java.util.zip` (`ZipOutputStream`, `JarOutputStream`).

## Global Constraints

- No production code changes — this plan only adds a test and documentation.
- Concrete assertions in tests — assert exact values, never just "not null."
- Fixture `.war` files built in tests must include explicit zip directory entries (`WEB-INF/`, `WEB-INF/classes/`, etc.) — SootUp's `WarArchiveAnalysisInputLocation.extractWarFile` only creates directories for explicit `ZipEntry.isDirectory()` entries, not implicitly from nested file paths. A zip built without them fails extraction with `NoSuchFileException`, as verified directly against SootUp 2.0.0.
- One logical commit per task, each with its own passing tests.

---

### Task 1: Regression test proving `.war` classpath support

**Files:**
- Create: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/BytecodeTracerWarClasspathTest.java`

**Interfaces:**
- Consumes: `BytecodeTracer(String classpath, String prefix, Path callGraphCache)` (existing, unchanged) — the `.war` file's path (as a `String`) is passed directly as `classpath`.
- Uses test fixtures: `test-fixtures/classes/com/example/app/OrderService.class` and `test-fixtures/classes/com/example/app/OrderRepository.class` (both already exist in the repo).

- [ ] **Step 1: Write the failing test**

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.jar.JarEntry;
import java.util.jar.JarOutputStream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.mojo.tools.bytecode.output.LineMapOutput;

class BytecodeTracerWarClasspathTest {

  private static final Path ORDER_SERVICE =
      Paths.get("../../test-fixtures/classes/com/example/app/OrderService.class")
          .toAbsolutePath();
  private static final Path ORDER_REPOSITORY =
      Paths.get("../../test-fixtures/classes/com/example/app/OrderRepository.class")
          .toAbsolutePath();

  /**
   * Builds a WAR with explicit zip directory entries (WEB-INF/, WEB-INF/classes/, etc.) —
   * SootUp's WarArchiveAnalysisInputLocation.extractWarFile only creates directories for
   * explicit ZipEntry.isDirectory() entries, not implicitly from nested file paths. Real
   * WAR-building tools (e.g. the Maven WAR plugin) always include these; a fixture that omits
   * them fails extraction with NoSuchFileException.
   */
  private Path buildFixtureWar(Path dir) throws IOException {
    Path warFile = dir.resolve("app.war");
    try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(warFile))) {
      for (String d :
          new String[] {
            "WEB-INF/",
            "WEB-INF/classes/",
            "WEB-INF/classes/com/",
            "WEB-INF/classes/com/example/",
            "WEB-INF/classes/com/example/app/",
            "WEB-INF/lib/"
          }) {
        zos.putNextEntry(new ZipEntry(d));
        zos.closeEntry();
      }

      zos.putNextEntry(new ZipEntry("WEB-INF/classes/com/example/app/OrderService.class"));
      Files.copy(ORDER_SERVICE, zos);
      zos.closeEntry();

      zos.putNextEntry(new ZipEntry("WEB-INF/lib/dep.jar"));
      zos.write(buildDependencyJarBytes());
      zos.closeEntry();
    }
    return warFile;
  }

  private byte[] buildDependencyJarBytes() throws IOException {
    ByteArrayOutputStream jarBytesOut = new ByteArrayOutputStream();
    try (JarOutputStream jos = new JarOutputStream(jarBytesOut)) {
      jos.putNextEntry(new JarEntry("com/example/app/OrderRepository.class"));
      Files.copy(ORDER_REPOSITORY, jos);
      jos.closeEntry();
    }
    return jarBytesOut.toByteArray();
  }

  @Test
  void war_file_as_classpath_entry_resolves_a_packaged_class(@TempDir Path dir) throws Exception {
    Path warFile = buildFixtureWar(dir);

    BytecodeTracer tracer = new BytecodeTracer(warFile.toString(), "com.example.app", null);

    LineMapOutput result = tracer.dumpLineMap("com.example.app.OrderService");

    assertEquals("com.example.app.OrderService", result.className());
  }
}
```

- [ ] **Step 2: Run test to verify it fails without the directory-entry fix**

This step documents why the fixture needs explicit directory entries — it is not a RED step in the usual TDD sense (no production code is being added), but a verification that the fixture itself is correct. Temporarily remove the `for` loop that writes directory entries, run:

Run: `cd java && mvn -pl bytecode-analysis test -Dtest=BytecodeTracerWarClasspathTest`
Expected: FAIL with `java.nio.file.NoSuchFileException: .../WEB-INF/classes/com/example/app/OrderService.class` (nested directories were never created during extraction).

Restore the directory-entry loop before continuing.

- [ ] **Step 3: Run test to verify it passes**

Run: `cd java && mvn -pl bytecode-analysis test -Dtest=BytecodeTracerWarClasspathTest`
Expected: PASS — `Tests run: 1, Failures: 0, Errors: 0`

- [ ] **Step 4: Run the full test suite to confirm no regressions**

Run: `cd java && mvn test`
Expected: BUILD SUCCESS, all existing tests still pass.

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/BytecodeTracerWarClasspathTest.java
git commit -m "test: verify .war files work as plain classpath entries"
```

---

### Task 2: README documentation

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Find the classpath usage section**

Run: `grep -n "Colon-separated\|classpath" README.md`

- [ ] **Step 2: Add WAR usage documentation**

Add a short subsection near the existing classpath usage docs (match surrounding style — read the surrounding paragraph first):

```markdown
### Analyzing a WAR file

A `.war` file can be passed directly as a classpath entry — no need to unzip it yourself:

```bash
bytecode myapp.war --prefix com.example dump
```

SootUp detects the `.war` extension and extracts `WEB-INF/classes` and every jar under
`WEB-INF/lib/` internally (to a temp directory, with zip-slip and archive-bomb protection
built in). It can be combined with other classpath entries: `bytecode myapp.war:extra-lib.jar ...`.

Note: JARs provided by the servlet container itself (e.g. Tomcat's shared `lib/`
directory) are outside the WAR and won't be visible to the analysis.
```

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: document that .war files work as classpath entries"
```

---

## Self-Review Notes

- **Spec coverage:** Regression test proving `.war` classpath support (Task 1) ✓; README documentation (Task 2) ✓; container-lib known gap — documented in README note (Task 2) ✓; J2EE Python wiring — explicitly out of scope per spec, no task needed; no CLI flag — explicit user decision, no task needed.
- **Type consistency:** N/A — no new types or interfaces introduced; only consumes the existing, unchanged `BytecodeTracer` constructor.
- **Prior abandoned work:** An earlier plan revision added `ClasspathExpander`/`WarUnpacker`/`ZipWarUnpacker` (bytecode-analysis) to work around a suspected SootUp wildcard-expansion gap. That code was reverted (commits `e587fab`, `79eefab`) once direct verification showed SootUp already handles `.war` classpath entries natively via `PathBasedAnalysisInputLocation.create`. No trace of that abandoned approach should reappear in this plan's tasks.
