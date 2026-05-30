package org.mojo.tools.bytecode.index;

import static org.junit.jupiter.api.Assertions.*;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class TsvTableWriterTest {

  @TempDir Path tmp;

  @Test
  void writesRowsToTsvFile() throws IOException {
    TsvTableWriter writer = new TsvTableWriter(tmp, "method");
    writer.addRow(
        List.of(
            "uuid-1",
            "<Foo: void bar()>",
            "Foo",
            "bar",
            "void",
            "false",
            "false",
            "false",
            "public",
            "app"));
    writer.addRow(
        List.of(
            "uuid-2",
            "<Baz: int qux()>",
            "Baz",
            "qux",
            "int",
            "true",
            "false",
            "false",
            "private",
            "dep"));
    writer.close();

    List<String> lines = Files.readAllLines(tmp.resolve("method.tsv"));
    assertEquals(2, lines.size());
    assertTrue(lines.get(0).startsWith("uuid-1\t<Foo: void bar()>"));
    assertTrue(lines.get(1).startsWith("uuid-2\t<Baz: int qux()>"));
  }

  @Test
  void escapesTabsWithinValues() throws IOException {
    TsvTableWriter writer = new TsvTableWriter(tmp, "clazz");
    writer.addRow(
        List.of(
            "uuid-3",
            "com.example.Foo\tBad",
            "java.lang.Object",
            "false",
            "false",
            "false",
            "app"));
    writer.close();

    String line = Files.readAllLines(tmp.resolve("clazz.tsv")).get(0);
    // tab inside value must be escaped as \t literal (two chars: backslash + t)
    assertTrue(line.contains("com.example.Foo\\tBad"));
  }

  @Test
  void concurrentAddRowsProduceCorrectCount() throws Exception {
    TsvTableWriter writer = new TsvTableWriter(tmp, "concurrent");
    int n = 200;
    List<Thread> threads = new java.util.ArrayList<>();
    for (int i = 0; i < n; i++) {
      final int idx = i;
      threads.add(
          Thread.ofVirtual().start(() -> writer.addRow(List.of("id-" + idx, "value-" + idx))));
    }
    for (Thread t : threads) t.join();
    writer.close();

    List<String> lines = Files.readAllLines(tmp.resolve("concurrent.tsv"));
    assertEquals(n, lines.size());
  }
}
