package org.mojo.tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import picocli.CommandLine;

class BuildIndexCommandIntegrationTest {

  static final List<String> TABLE_NAMES =
      List.of(
          "clazz",
          "class_interface",
          "class_annotation",
          "method",
          "method_param",
          "method_annotation",
          "field",
          "local",
          "statement",
          "cfg_block_edge",
          "cfg_trap",
          "cfg_trap_covers",
          "trap",
          "invocation",
          "invocation_arg",
          "field_read",
          "field_write",
          "static_field_read",
          "static_field_write");

  @TempDir Path outputDir;

  @Test
  void allExpectedTsvFilesCreated() throws Exception {
    String fixtures = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    BuildIndexCommand cmd = new BuildIndexCommand();
    CommandLine cli = new CommandLine(cmd);
    int exit =
        cli.execute("--input", fixtures, "--output-dir", outputDir.toString(), "--scope", "app");
    assertEquals(0, exit, "BuildIndexCommand should exit 0");

    for (String table : TABLE_NAMES) {
      Path tsv = outputDir.resolve(table + ".tsv");
      assertTrue(Files.exists(tsv), "Expected TSV: " + tsv);
    }
  }

  @Test
  void methodTsvHasContent() throws Exception {
    String fixtures = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    BuildIndexCommand cmd = new BuildIndexCommand();
    new CommandLine(cmd)
        .execute("--input", fixtures, "--output-dir", outputDir.toString(), "--scope", "app");

    List<String> lines = Files.readAllLines(outputDir.resolve("method.tsv"));
    assertFalse(lines.isEmpty());
    assertTrue(lines.stream().anyMatch(l -> l.contains("com.example.app.OrderService")));
  }
}
