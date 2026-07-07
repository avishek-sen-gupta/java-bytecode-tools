# WAR File Support Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Let the `bytecode` CLI accept `--war <path>` and analyze a deployed WAR's `WEB-INF/classes` + `WEB-INF/lib/*.jar` directly, without the user manually unzipping first.

**Architecture:** A pure `ClasspathExpander` turns an already-extracted WAR root into two SootUp classpath entries (`WEB-INF/classes`, `WEB-INF/lib/*` — SootUp's own wildcard expansion enumerates the jars). A `WarUnpacker` interface + `ZipWarUnpacker` impl does the actual unzip (imperative shell, no cleanup). `CLI` gains `--war`/`--extract-to` options and an `effectiveClasspath()` method that the three existing `parent.classpath` call sites switch to. `BytecodeTracer.buildView()` is untouched.

**Tech Stack:** Java 21, JUnit 5 (`junit-jupiter`), picocli, `java.util.zip` (`ZipOutputStream`/`ZipFile`), Maven multi-module (`bytecode-analysis`, `bytecode-cli`).

## Global Constraints

- No static methods — instance methods + DI only (per CLAUDE.md).
- No `null`/`Optional` checks as control flow — use concrete defaults (e.g. empty string, not `null`, for unset options).
- TDD: write the failing test before the implementation, for every step.
- Functional core / imperative shell: `ClasspathExpander` has no filesystem access; all I/O lives in `ZipWarUnpacker`.
- Concrete assertions in tests — assert exact values/paths, never just "not null."
- One logical commit per task, each with its own passing tests.
- Existing `BytecodeTracer` public constructor signature (`BytecodeTracer(String classpath, String prefix, Path callGraphCache)`) must not change — `BaseCommand.createTracer()` and friends must not need edits beyond the classpath source switch.

---

### Task 1: `ClasspathExpander` (pure classpath-entry logic)

**Files:**
- Create: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ClasspathExpander.java`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/ClasspathExpanderTest.java`

**Interfaces:**
- Produces: `class ClasspathExpander { List<String> warEntries(Path extractedRoot) }` — pure, no I/O, no existence checks. Given an extracted WAR root, returns exactly `List.of(extractedRoot.resolve("WEB-INF/classes").toString(), extractedRoot.resolve("WEB-INF/lib/*").toString())`.

- [ ] **Step 1: Write the failing test**

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import org.junit.jupiter.api.Test;

class ClasspathExpanderTest {

  private final ClasspathExpander expander = new ClasspathExpander();

  @Test
  void warEntries_returns_classes_dir_and_lib_wildcard() {
    Path root = Paths.get("/fake/extracted");

    List<String> entries = expander.warEntries(root);

    assertEquals(
        List.of(
            Paths.get("/fake/extracted/WEB-INF/classes").toString(),
            Paths.get("/fake/extracted/WEB-INF/lib/*").toString()),
        entries);
  }

  @Test
  void warEntries_returns_unmodifiable_list() {
    List<String> entries = expander.warEntries(Paths.get("/fake/extracted"));

    assertThrows(UnsupportedOperationException.class, () -> entries.add("extra"));
  }

  @Test
  void warEntries_resolves_relative_to_given_root_not_cwd() {
    Path root = Paths.get("some/relative/root");

    List<String> entries = expander.warEntries(root);

    assertEquals(root.resolve("WEB-INF/classes").toString(), entries.get(0));
    assertEquals(root.resolve("WEB-INF/lib/*").toString(), entries.get(1));
  }
}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd java && mvn -pl bytecode-analysis -am test -Dtest=ClasspathExpanderTest`
Expected: FAIL to compile — `ClasspathExpander` does not exist.

- [ ] **Step 3: Write minimal implementation**

```java
package org.mojo.tools.bytecode;

import java.nio.file.Path;
import java.util.List;

/** Turns an already-extracted WAR root into SootUp classpath entry strings. Pure — no I/O. */
public class ClasspathExpander {

  public List<String> warEntries(Path extractedRoot) {
    return List.of(
        extractedRoot.resolve("WEB-INF/classes").toString(),
        extractedRoot.resolve("WEB-INF/lib/*").toString());
  }
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd java && mvn -pl bytecode-analysis -am test -Dtest=ClasspathExpanderTest`
Expected: PASS (3 tests)

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ClasspathExpander.java java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/ClasspathExpanderTest.java
git commit -m "feat: add pure ClasspathExpander for WAR classpath entries"
```

---

### Task 2: `WarUnpacker` interface + `ZipWarUnpacker` (imperative shell)

**Files:**
- Create: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/WarUnpacker.java`
- Create: `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ZipWarUnpacker.java`
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/ZipWarUnpackerTest.java`

**Interfaces:**
- Consumes: nothing from Task 1.
- Produces: `interface WarUnpacker { Path unpack(Path warFile, Path targetDir); }` and `class ZipWarUnpacker implements WarUnpacker`. `unpack` extracts every entry in `warFile` into `targetDir` (creating subdirectories as needed) and returns `targetDir`. Task 4 depends on this exact signature.

- [ ] **Step 1: Write the failing test**

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class ZipWarUnpackerTest {

  private final ZipWarUnpacker unpacker = new ZipWarUnpacker();

  private Path buildFixtureWar(Path dir) throws IOException {
    Path warFile = dir.resolve("app.war");
    try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(warFile))) {
      writeEntry(zos, "WEB-INF/classes/com/example/app/Foo.class", "FAKE_CLASS_BYTES");
      writeEntry(zos, "WEB-INF/lib/dep.jar", "FAKE_JAR_BYTES");
      writeEntry(zos, "WEB-INF/web.xml", "<web-app/>");
    }
    return warFile;
  }

  private void writeEntry(ZipOutputStream zos, String name, String content) throws IOException {
    zos.putNextEntry(new ZipEntry(name));
    zos.write(content.getBytes(StandardCharsets.UTF_8));
    zos.closeEntry();
  }

  @Test
  void unpack_extracts_classes_directory_with_matching_content(@TempDir Path dir) throws Exception {
    Path warFile = buildFixtureWar(dir);
    Path targetDir = dir.resolve("extracted");

    unpacker.unpack(warFile, targetDir);

    Path classFile = targetDir.resolve("WEB-INF/classes/com/example/app/Foo.class");
    assertTrue(Files.exists(classFile), "expected " + classFile + " to exist");
    assertEquals("FAKE_CLASS_BYTES", Files.readString(classFile));
  }

  @Test
  void unpack_extracts_lib_jar_with_matching_content(@TempDir Path dir) throws Exception {
    Path warFile = buildFixtureWar(dir);
    Path targetDir = dir.resolve("extracted");

    unpacker.unpack(warFile, targetDir);

    Path jarFile = targetDir.resolve("WEB-INF/lib/dep.jar");
    assertTrue(Files.exists(jarFile), "expected " + jarFile + " to exist");
    assertEquals("FAKE_JAR_BYTES", Files.readString(jarFile));
  }

  @Test
  void unpack_returns_the_target_directory(@TempDir Path dir) throws Exception {
    Path warFile = buildFixtureWar(dir);
    Path targetDir = dir.resolve("extracted");

    Path result = unpacker.unpack(warFile, targetDir);

    assertEquals(targetDir, result);
  }
}
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd java && mvn -pl bytecode-analysis -am test -Dtest=ZipWarUnpackerTest`
Expected: FAIL to compile — `ZipWarUnpacker` does not exist.

- [ ] **Step 3: Write minimal implementation**

```java
package org.mojo.tools.bytecode;

import java.nio.file.Path;

/** Unpacks a WAR (or any zip) file into a target directory. */
public interface WarUnpacker {
  Path unpack(Path warFile, Path targetDir);
}
```

```java
package org.mojo.tools.bytecode;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/** Unpacks a WAR file's full contents into a target directory using java.util.zip. */
public class ZipWarUnpacker implements WarUnpacker {

  @Override
  public Path unpack(Path warFile, Path targetDir) {
    try (InputStream in = Files.newInputStream(warFile);
        ZipInputStream zis = new ZipInputStream(in)) {
      ZipEntry entry;
      while ((entry = zis.getNextEntry()) != null) {
        Path entryPath = targetDir.resolve(entry.getName()).normalize();
        if (entry.isDirectory()) {
          Files.createDirectories(entryPath);
        } else {
          Files.createDirectories(entryPath.getParent());
          try (OutputStream out = Files.newOutputStream(entryPath)) {
            zis.transferTo(out);
          }
        }
        zis.closeEntry();
      }
      return targetDir;
    } catch (IOException e) {
      throw new RuntimeException("Failed to unpack WAR: " + warFile, e);
    }
  }
}
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd java && mvn -pl bytecode-analysis -am test -Dtest=ZipWarUnpackerTest`
Expected: PASS (3 tests)

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/WarUnpacker.java java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/ZipWarUnpacker.java java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/ZipWarUnpackerTest.java
git commit -m "feat: add ZipWarUnpacker to extract WAR contents to a directory"
```

---

### Task 3: `BytecodeTracer` accepts a WAR-expanded classpath end-to-end

**Files:**
- Test: `java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/BytecodeTracerWarClasspathTest.java`

No production code changes in this task — `BytecodeTracer.buildView()` already handles any colon-separated classpath string, including a `WEB-INF/lib/*` wildcard segment, via SootUp's own expansion. This task proves the full pipeline (unpack → expand → `JavaView`) actually works end-to-end, using `ZipWarUnpacker` + `ClasspathExpander` directly (not yet wired through `CLI`).

**Interfaces:**
- Consumes: `ClasspathExpander.warEntries(Path)` (Task 1), `ZipWarUnpacker.unpack(Path, Path)` (Task 2), `BytecodeTracer(String classpath, String prefix, Path callGraphCache)` (existing, unchanged).

- [ ] **Step 1: Write the failing test**

```java
package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.mojo.tools.bytecode.output.LineMapOutput;

class BytecodeTracerWarClasspathTest {

  private static final Path FIXTURE_CLASS_FILE =
      Paths.get("../../test-fixtures/classes/com/example/app/OrderService.class")
          .toAbsolutePath();

  private Path buildFixtureWar(Path dir) throws IOException {
    Path warFile = dir.resolve("app.war");
    try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(warFile))) {
      zos.putNextEntry(new ZipEntry("WEB-INF/classes/com/example/app/OrderService.class"));
      Files.copy(FIXTURE_CLASS_FILE, zos);
      zos.closeEntry();
    }
    return warFile;
  }

  @Test
  void buildView_resolves_a_class_packaged_inside_a_war(@TempDir Path dir) throws Exception {
    Path warFile = buildFixtureWar(dir);
    Path extractDir = dir.resolve("extracted");

    Path root = new ZipWarUnpacker().unpack(warFile, extractDir);
    List<String> warEntries = new ClasspathExpander().warEntries(root);
    String classpath = String.join(":", warEntries);

    BytecodeTracer tracer = new BytecodeTracer(classpath, "com.example.app", null);

    LineMapOutput result = tracer.dumpLineMap("com.example.app.OrderService");

    assertEquals("com.example.app.OrderService", result.className());
  }
}
```

(If `LineMapOutput` does not expose `className()`, use `tracer.getProjectClasses()` instead and assert the fully-qualified name is present — check `java/bytecode-analysis/src/main/java/org/mojo/tools/bytecode/output/LineMapOutput.java` for the exact accessor before writing this step.)

- [ ] **Step 2: Run test to verify it fails**

Run: `cd java && mvn -pl bytecode-analysis -am test -Dtest=BytecodeTracerWarClasspathTest`
Expected: FAIL — either compile error if the accessor name is wrong, or a resolution failure if the WAR-packaged class isn't found (this would indicate a real bug to fix, not a test bug).

- [ ] **Step 3: Fix minimal issues found**

There is no new production code expected here — `BytecodeTracer.buildView()` already splits on `:` and SootUp already expands `WEB-INF/lib/*`. If the test fails because `WEB-INF/classes` isn't recognized as a valid `JavaClassPathAnalysisInputLocation` root, adjust the test's expectations only after confirming via a quick manual read of `JavaClassPathAnalysisInputLocation`'s directory-handling code — do not add unpacking/expansion logic to `BytecodeTracer` itself (that would violate the design's "buildView untouched" decision).

- [ ] **Step 4: Run test to verify it passes**

Run: `cd java && mvn -pl bytecode-analysis -am test -Dtest=BytecodeTracerWarClasspathTest`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add java/bytecode-analysis/src/test/java/org/mojo/tools/bytecode/BytecodeTracerWarClasspathTest.java
git commit -m "test: verify BytecodeTracer resolves classes from an expanded WAR classpath"
```

---

### Task 4: `CLI` gains `--war` / `--extract-to` and `effectiveClasspath()`

**Files:**
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CLI.java`
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/BaseCommand.java:25`
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CfgIndexCommand.java:46`
- Modify: `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/DdgInterCfgCommand.java:69`
- Test: `java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/WarClasspathIntegrationTest.java`

**Interfaces:**
- Consumes: `ClasspathExpander.warEntries(Path)` (Task 1), `WarUnpacker`/`ZipWarUnpacker` (Task 2).
- Produces: `CLI.effectiveClasspath()` returning `String` — the merged classpath (war-derived entries, if `--war` given, joined with the existing `classpath` field via `:`; unchanged `classpath` if `--war` was not given). Cached in a field after first computation.

- [ ] **Step 1: Write the failing test**

```java
package org.mojo.tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import picocli.CommandLine;

class WarClasspathIntegrationTest {

  private static final Path FIXTURE_CLASS_FILE =
      Paths.get("../../test-fixtures/classes/com/example/app/OrderService.class")
          .toAbsolutePath();

  private Path buildFixtureWar(Path dir) throws IOException {
    Path warFile = dir.resolve("app.war");
    try (ZipOutputStream zos = new ZipOutputStream(Files.newOutputStream(warFile))) {
      zos.putNextEntry(new ZipEntry("WEB-INF/classes/com/example/app/OrderService.class"));
      Files.copy(FIXTURE_CLASS_FILE, zos);
      zos.closeEntry();
    }
    return warFile;
  }

  @Test
  void war_flag_lets_dump_resolve_a_war_packaged_class(@TempDir Path dir) throws Exception {
    Path warFile = buildFixtureWar(dir);
    Path extractTo = dir.resolve("extracted");
    Path output = dir.resolve("dump.json");

    int exit =
        new CommandLine(new CLI())
            .execute(
                "--prefix",
                "com.example.app",
                "--war",
                warFile.toString(),
                "--extract-to",
                extractTo.toString(),
                "",
                "dump",
                "com.example.app.OrderService",
                "--output",
                output.toString());

    assertEquals(0, exit, "dump should exit 0 against a WAR-packaged class");
    assertTrue(Files.exists(output), "expected output file to be written");
  }

  @Test
  void war_entries_are_merged_with_explicit_classpath(@TempDir Path dir) throws Exception {
    Path warFile = buildFixtureWar(dir);
    Path extractTo = dir.resolve("extracted");

    CLI cli = new CLI();
    new CommandLine(cli)
        .parseArgs(
            "--prefix",
            "com.example.app",
            "--war",
            warFile.toString(),
            "--extract-to",
            extractTo.toString(),
            Paths.get("../../test-fixtures/classes").toAbsolutePath().toString());

    String effective = cli.effectiveClasspath();

    assertTrue(
        effective.contains(extractTo.resolve("WEB-INF/classes").toString()),
        "effective classpath must include the extracted WEB-INF/classes dir: " + effective);
    assertTrue(
        effective.contains(
            Paths.get("../../test-fixtures/classes").toAbsolutePath().toString()),
        "effective classpath must retain the explicit classpath entry: " + effective);
  }
}
```

`dump` is chosen for this test because it extends `BaseCommand` and calls `createTracer()` directly (`DumpCommand.java:24`), making it the simplest subcommand that exercises `effectiveClasspath()` end-to-end. Its options are confirmed from `java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/DumpCommand.java`: positional `className`, `--output <path>`. The empty string (`""`) positional before `dump` is the top-level `classpath` parameter — left blank because `--war` alone supplies the classpath via `effectiveClasspath()`.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd java && mvn -pl bytecode-cli -am test -Dtest=WarClasspathIntegrationTest`
Expected: FAIL to compile — `--war`/`--extract-to` options and `effectiveClasspath()` do not exist yet.

- [ ] **Step 3: Write minimal implementation**

Modify `CLI.java`:

```java
package org.mojo.tools.bytecode.cli;

import java.nio.file.Files;
import java.nio.file.Path;
import org.mojo.tools.bytecode.ClasspathExpander;
import org.mojo.tools.bytecode.ZipWarUnpacker;
import picocli.CommandLine;
import picocli.CommandLine.*;

@Command(
    name = "bytecode",
    mixinStandardHelpOptions = true,
    description = {
      "SootUp-based interprocedural bytecode analysis.",
      "",
      "Usage: bytecode [--prefix <pkg.>] [--war <path>] <classpath> <subcommand> [options]",
      "",
      "  --prefix     Limit analysis to classes whose FQCN starts with this string.",
      "               Without it, every class visible on the classpath is analyzed.",
      "  --war        Path to a .war file. Its WEB-INF/classes and WEB-INF/lib/*.jar",
      "               are auto-added to the classpath.",
      "  --extract-to Where to unpack --war (default: a fresh system temp directory,",
      "               logged to stderr, never deleted).",
      "  classpath    Colon-separated compiled .class directories or jars.",
      "",
      "Subcommands: buildcg  dump  cfg-index  ddg-inter-cfg  ddg-slice  build-index  symbol-types",
      "",
      "JSON-producing commands write to stdout by default; use --output <file> to write a file.",
      "cfg-index output feeds into the Python post-processing tools:",
      "  cfg-root | xtrace-slice | ftrace-semantic | ftrace-semantic-to-dot",
      "  frames-print"
    },
    subcommands = {
      DumpCommand.class,
      BuildCgCommand.class,
      CfgIndexCommand.class,
      DdgInterCfgCommand.class,
      DdgSliceCommand.class,
      BuildIndexCommand.class,
      SymbolTypesCommand.class
    })
public class CLI implements Runnable {

  @Option(
      names = "--prefix",
      defaultValue = "",
      description = "Limit analysis to classes whose FQCN starts with this prefix")
  String prefix;

  @Option(
      names = "--war",
      defaultValue = "",
      description = "Path to a .war file whose WEB-INF/classes + WEB-INF/lib/*.jar are added"
          + " to the classpath")
  String war;

  @Option(
      names = "--extract-to",
      defaultValue = "",
      description = "Directory to unpack --war into (default: a fresh temp directory, never"
          + " deleted)")
  String extractTo;

  @Parameters(
      index = "0",
      defaultValue = "",
      description = "Classpath (colon-separated directories/jars). Not required for symbol-types.")
  String classpath;

  private String cachedEffectiveClasspath;

  public String effectiveClasspath() {
    if (war.isBlank()) {
      return classpath;
    }
    if (cachedEffectiveClasspath == null) {
      Path targetDir = resolveExtractDir();
      Path root = new ZipWarUnpacker().unpack(Path.of(war), targetDir);
      System.err.println("[war] Extracted " + war + " to " + root);
      var warEntries = new ClasspathExpander().warEntries(root);
      cachedEffectiveClasspath =
          classpath.isBlank()
              ? String.join(":", warEntries)
              : classpath + ":" + String.join(":", warEntries);
    }
    return cachedEffectiveClasspath;
  }

  private Path resolveExtractDir() {
    if (!extractTo.isBlank()) {
      return Path.of(extractTo);
    }
    try {
      return Files.createTempDirectory("bytecode-war-");
    } catch (java.io.IOException e) {
      throw new RuntimeException("Failed to create temp directory for --war extraction", e);
    }
  }

  @Override
  public void run() {
    CommandLine.usage(this, System.err);
  }

  public static void main(String[] args) {
    System.exit(new CommandLine(new CLI()).execute(args));
  }
}
```

Modify `BaseCommand.java:25`:

```java
  BytecodeTracer createTracer() {
    return new BytecodeTracer(parent.effectiveClasspath(), parent.prefix, null);
  }
```

Modify `CfgIndexCommand.java:46`:

```java
      BytecodeTracer tracer =
          new BytecodeTracer(parent.effectiveClasspath(), parent.prefix, callGraphFile);
```

Modify `DdgInterCfgCommand.java:69`:

```java
    URL[] urls =
        Arrays.stream(parent.effectiveClasspath().split(":"))
            .filter(p -> !p.isBlank())
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd java && mvn -pl bytecode-cli -am test -Dtest=WarClasspathIntegrationTest`
Expected: PASS (2 tests)

- [ ] **Step 5: Run the full test suite to confirm no regressions**

Run: `cd java && mvn test`
Expected: BUILD SUCCESS, all existing tests (including `CfgIndexCommandIntegrationTest`, `DdgInterCfgCommandParseTest`, `BytecodeTracerTest`) still pass.

- [ ] **Step 6: Commit**

```bash
git add java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CLI.java java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/BaseCommand.java java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/CfgIndexCommand.java java/bytecode-cli/src/main/java/org/mojo/tools/bytecode/cli/DdgInterCfgCommand.java java/bytecode-cli/src/test/java/org/mojo/tools/bytecode/cli/WarClasspathIntegrationTest.java
git commit -m "feat: add --war/--extract-to CLI options that expand into the analysis classpath"
```

---

### Task 5: README documentation

**Files:**
- Modify: `README.md`

- [ ] **Step 1: Find the classpath usage section**

Run: `grep -n "Colon-separated\|classpath" README.md`

- [ ] **Step 2: Add WAR usage documentation**

Add a short subsection near the existing classpath usage docs (exact wording to match surrounding style — read the surrounding paragraph first):

```markdown
### Analyzing a WAR file

Pass `--war <path>` to analyze a deployed WAR directly, without unzipping it yourself:

```bash
bytecode --war myapp.war --prefix com.example dump
```

This extracts the WAR to a temp directory (or `--extract-to <dir>` if given) and adds
`WEB-INF/classes` and every jar under `WEB-INF/lib/` to the analysis classpath. The
extracted directory is never deleted, so you can inspect it afterward. `--war` can be
combined with an explicit classpath argument to add extra jars alongside the WAR's own.

Note: JARs provided by the servlet container itself (e.g. Tomcat's shared `lib/`
directory) are outside the WAR and won't be visible to the analysis.
```

- [ ] **Step 3: Commit**

```bash
git add README.md
git commit -m "docs: document --war/--extract-to CLI options"
```

---

## Self-Review Notes

- **Spec coverage:** CLI surface (`--war`/`--extract-to`, Task 4) ✓; SootUp wildcard reuse — no jar enumeration written (Task 1, confirmed no directory listing code) ✓; `ClasspathExpander` pure (Task 1) ✓; `WarUnpacker`/`ZipWarUnpacker` imperative shell, no cleanup (Task 2) ✓; three call sites switched to `effectiveClasspath()` (Task 4) ✓; `BytecodeTracer.buildView()` untouched (Task 3 confirms end-to-end, no prod changes) ✓; README update (Task 5) ✓; container-lib gap — documented in README note (Task 5) ✓; J2EE Python wiring — explicitly out of scope per spec, no task needed.
- **Type consistency:** `ClasspathExpander.warEntries(Path) -> List<String>` used identically in Task 3 and Task 4. `WarUnpacker.unpack(Path, Path) -> Path` used identically in Task 3 and Task 4 (via `ZipWarUnpacker`). `CLI.effectiveClasspath() -> String` defined once in Task 4, consumed by the same task's call-site edits.
